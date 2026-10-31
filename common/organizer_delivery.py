"""Authenticated organizer-only outbound HTTPS with exact per-field receipts."""
import ipaddress
import json
import os
import re
import time
from urllib.parse import urlsplit

import requests
from common.organizer_contract import FIELD_LIMITS, ORGANIZER_ID, public_url, timestamp, validate_envelope, validate_plan
from common.organizer_source import retry_after


def receiver_url(endpoint, allow_loopback=False):
    parsed = urlsplit(endpoint)
    if (not parsed.hostname or parsed.username or parsed.password or parsed.fragment or parsed.query
            or parsed.path != '/api/acquisition/organizers'):
        raise ValueError('Expected the supported organizer receiver path without credentials/query')
    try:
        local = ipaddress.ip_address(parsed.hostname).is_loopback
    except ValueError:
        local = False
    if parsed.scheme != 'https' and not (allow_loopback and local and parsed.scheme == 'http'):
        raise ValueError('Organizer receiver requires HTTPS; literal loopback test must be explicit')


def deliver(store, config, *, limit=10, dry_run=True, session=None, allow_loopback=False):
    if not 1 <= limit <= 10 or config.get('protocol') not in ('organizer_observation.v1', 'organizer_observation.v2'):
        raise ValueError('Bounded supported organizer delivery configuration required')
    report = dict(attempted=0, received=0, failed=0, disabled=0, applied=0, unchanged=0,
                  protected=0, invalid=0, review_required=0, stale=0, policy_held=0, dry_run=dry_run)
    own = session is None
    session = session or requests.Session()
    session.trust_env = False
    deadline = time.monotonic() + 90
    try:
        with store.lease(seconds=120):
            if not dry_run:
                for held in store.policy_holds_due(limit):
                    reason = delivery_policy_hold(store, held, validate_envelope(json.loads(held['envelope'])))
                    if reason:
                        store.policy_hold(held, reason)
                        report['policy_held'] += 1
                    else:
                        store.release_policy_hold(held)
            rows = store.pending(limit)
            for row in rows:
                item = validate_envelope(json.loads(row['envelope']))
                reason = delivery_policy_hold(store, row, item)
                if reason:
                    report['policy_held'] += 1
                    if not dry_run:
                        store.policy_hold(row, reason)
                    continue
                if item['schema_version'] == 2 and config['protocol'] != 'organizer_observation.v2':
                    report['disabled'] += 1
                    continue
                target = config.get('destinations', {}).get(item['destination'], {})
                if target.get('enabled') is not True:
                    report['disabled'] += 1
                    continue
                if target.get('sport_key') != item['sport_key']:
                    raise ValueError('Organizer destination sport does not match credential configuration')
                endpoint, variable = target.get('endpoint', ''), target.get('token_env', '')
                receiver_url(endpoint, allow_loopback)
                if not re.fullmatch(r'[A-Z][A-Z0-9_]{2,100}', variable):
                    raise ValueError('Credential must reference an environment variable')
                if dry_run:
                    continue
                token = os.environ.get(variable, '')
                if not token:
                    report['failed'] += 1
                    continue
                store.bind(item['destination'], endpoint)
                report['attempted'] += 1
                try:
                    with session.post(endpoint, json=item, headers={'Authorization': 'Bearer ' + token,
                            'Idempotency-Key': item['idempotency_key']}, timeout=(5, 10),
                            allow_redirects=False, stream=True) as response:
                        if response.status_code != 200:
                            store.delivery_failed(row, 'Organizer receiver HTTP ' + str(response.status_code),
                                                  retry_after(response.headers.get('Retry-After')))
                            report['failed'] += 1
                            continue
                        body = bytearray()
                        for chunk in response.iter_content(16384):
                            body.extend(chunk)
                            if len(body) > 128000 or time.monotonic() >= deadline:
                                raise ValueError('Organizer receipt budget exhausted')
                        receipt = json.loads(bytes(body))
                        store.receipt(row, receipt)
                        report['received'] += 1
                        for outcome in receipt['fields'].values():
                            report[outcome['outcome']] += 1
                except (requests.RequestException, ValueError, OSError) as exc:
                    # Exception messages may contain request/response data. Retain
                    # only class, never headers, credentials or arbitrary body.
                    store.delivery_failed(row, 'Unknown organizer delivery: ' + type(exc).__name__)
                    report['failed'] += 1
                if time.monotonic() >= deadline:
                    break
        return report
    finally:
        if own:
            session.close()


def delivery_policy_hold(store, row, item):
    """Current source permissions still apply to retained, unsent observations.
    A hold is not a delivery receipt and does not discard an unknown outcome.
    """
    from common.organizer_refresh import contact_bearing
    current = store.db.execute('SELECT plan FROM organizer_work WHERE identity=?', (row['identity'],)).fetchone()
    if current is None:
        return 'Current source inventory is unavailable'
    try:
        plan = validate_plan(json.loads(current['plan']))
        if plan['recipe_status'] != 'verified':
            return 'Current source recipe requires review'
        for fact in item['field_candidates']:
            public_url(fact['source_url'], plan['official_hosts'])
            if fact['source_url'] not in {page['url'] for page in plan['pages']}:
                return 'Observation page is no longer planned for this source'
            if contact_bearing(plan, fact['field_key'], fact['value']) and plan['permission'].get('public_contacts') is not True:
                return 'Current organizer-profile source contact permission is blocked'
    except (ValueError, RuntimeError, PermissionError):
        return 'Current source access or official mapping requires review'
    return None


def poll_refresh_requests(store, config, *, limit=10, max_pages=3, dry_run=True, session=None, allow_loopback=False):
    """Pull bounded durable epochs through the same dedicated receiver token.

    Unknown organizer identities stay review items; polling never creates a plan
    or grants overwrite authority. Partial pagination safely resumes by replay.
    """
    if config.get('protocol') not in ('organizer_observation.v1', 'organizer_observation.v2') or not 1 <= limit <= 50 or not 1 <= max_pages <= 3:
        raise ValueError('Bounded organizer request polling required')
    own = session is None
    session = session or requests.Session()
    session.trust_env = False
    report = dict(pages=0, queued=0, retained=0, review_unknown_plan=0, review_missing_recipe=0, review_items=[], failed=0, disabled=0, deferred=0, dry_run=dry_run)
    deadline = time.monotonic() + 90
    try:
        with store.lease(seconds=120):
            for destination, target in config.get('destinations', {}).items():
                if target.get('enabled') is not True:
                    report['disabled'] += 1
                    continue
                if report['pages'] >= max_pages:
                    report['deferred'] += 1
                    continue
                backoff = store.db.execute('SELECT retry_at FROM organizer_poll_backoff WHERE destination=?', (destination,)).fetchone()
                if backoff and backoff['retry_at'] > time.time():
                    report['deferred'] += 1
                    continue
                endpoint = target.get('endpoint', '')
                receiver_url(endpoint, allow_loopback)
                variable = target.get('token_env', '')
                if not re.fullmatch(r'[A-Z][A-Z0-9_]{2,100}', variable) or not target.get('sport_key'):
                    raise ValueError('Explicit sport and credential variable required')
                token = os.environ.get(variable, '')
                if not token:
                    report['failed'] += 1
                    continue
                prior = store.db.execute('SELECT cursor FROM organizer_poll_cursors WHERE destination=?', (destination,)).fetchone()
                cursor = prior['cursor'] if prior else None
                while report['pages'] < max_pages:
                    params = dict(limit=limit)
                    if cursor:
                        params['cursor'] = cursor
                    report['pages'] += 1
                    delay = 60
                    try:
                        with session.get(endpoint, params=params, headers={'Authorization': 'Bearer ' + token},
                                         timeout=(5, 10), allow_redirects=False, stream=True) as response:
                            if response.status_code != 200:
                                delay = max(60, retry_after(response.headers.get('Retry-After')))
                                raise ValueError('Refresh request receiver did not return HTTP 200')
                            body = bytearray()
                            for chunk in response.iter_content(16384):
                                body.extend(chunk)
                                if len(body) > 128000 or time.monotonic() >= deadline:
                                    raise ValueError('Refresh request response exceeds budget')
                            result = json.loads(bytes(body))
                        if (not isinstance(result, dict) or result.get('protocol') not in ('organizer_refresh_requests.v1','organizer_refresh_requests.v2') or result.get('destination') != destination
                                or result.get('sport_key') != target['sport_key'] or not isinstance(result.get('requests'), list)
                                or len(result['requests']) > limit):
                            raise ValueError('Refresh request scope/response mismatch')
                        for request in result['requests']:
                            if (not isinstance(request, dict) or set(request) - {'organizer_id','source_id','field_key','requested_at','entry_requests'}
                                    or not {'organizer_id','source_id','field_key','requested_at'} <= set(request)
                                    or any(not isinstance(request[field], str) for field in ('organizer_id','source_id','field_key','requested_at'))
                                    or request['field_key'] not in {*FIELD_LIMITS, 'profileDetails'} or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', request['source_id'])):
                                raise ValueError('Invalid refresh request identity/field')
                            if not ORGANIZER_ID.fullmatch(request['organizer_id']):
                                raise ValueError('Invalid organizer request identity')
                            timestamp(request['requested_at'])
                            entries=request.get('entry_requests',[])
                            if (not isinstance(entries,list) or len(entries)>500 or entries and (request['field_key']!='profileDetails' or result['protocol']!='organizer_refresh_requests.v2')):
                                raise ValueError('Invalid bounded entry refresh requests')
                            seen_entries=set()
                            for entry in entries:
                                if (not isinstance(entry,dict) or set(entry)!={'entry_key','requested_at'}
                                        or not isinstance(entry['entry_key'],str) or not isinstance(entry['requested_at'],str) or not 1<=len(entry['entry_key'])<=7000 or entry['entry_key'] in seen_entries):
                                    raise ValueError('Invalid entry refresh identity')
                                seen_entries.add(entry['entry_key'])
                                if timestamp(entry['requested_at'])>timestamp(request['requested_at']):
                                    raise ValueError('Entry refresh epoch exceeds its field request')
                        next_cursor = result.get('next_cursor')
                        if next_cursor is not None and (not isinstance(next_cursor, str) or not 1 <= len(next_cursor) <= 400 or next_cursor == cursor):
                            raise ValueError('Invalid/repeated refresh request cursor')
                        if not dry_run:
                            store.bind(destination, endpoint)
                            for request in result['requests']:
                                outcome = store.request_refresh(destination, target['sport_key'], request)
                                report[outcome] += 1
                                if outcome.startswith('review_'):
                                    report['review_items'].append(dict(request, destination=destination, sport_key=target['sport_key'], reason=outcome))
                            with store.db:
                                store.db.execute('INSERT OR REPLACE INTO organizer_poll_cursors VALUES (?,?)', (destination, next_cursor))
                                store.db.execute('DELETE FROM organizer_poll_backoff WHERE destination=?', (destination,))
                        cursor = next_cursor
                        if cursor is None:
                            break
                    except (requests.RequestException, ValueError, OSError) as exc:
                        report['failed'] += 1
                        with store.db:
                            store.db.execute('INSERT OR REPLACE INTO organizer_poll_backoff VALUES (?,?,?)',
                                             (destination, time.time() + delay, type(exc).__name__))
                        break
        return report
    finally:
        if own:
            session.close()
