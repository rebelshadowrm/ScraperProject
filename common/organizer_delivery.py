"""Authenticated organizer-only outbound HTTPS with exact per-field receipts."""
import ipaddress
import json
import os
import re
import time
from urllib.parse import urlsplit

import requests
from common.organizer_contract import validate_envelope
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
    if not 1 <= limit <= 10 or config.get('protocol') != 'organizer_observation.v1':
        raise ValueError('Bounded organizer v1 delivery configuration required')
    report = dict(attempted=0, received=0, failed=0, disabled=0, applied=0, unchanged=0,
                  protected=0, invalid=0, review_required=0, stale=0, dry_run=dry_run)
    own = session is None
    session = session or requests.Session()
    session.trust_env = False
    deadline = time.monotonic() + 90
    try:
        with store.lease(seconds=120):
            rows = store.pending(limit)
            for row in rows:
                item = validate_envelope(json.loads(row['envelope']))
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
