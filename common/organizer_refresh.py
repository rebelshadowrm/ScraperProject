"""One sport-configured organizer refresh service, independent of tournament jobs."""
import json
import time
from urllib.parse import urlsplit

from common.organizer_contract import CONTACT_FIELDS, digest, key, validate_plan
from common.organizer_source import Fetcher, SourceFailure, extract_page


def preview(plan, facts):
    rows = []
    for field, fact in facts.items():
        authority = plan['authority'].get(field, 'unknown')
        current = plan['current'].get(field)
        action = 'propose_update' if current != fact['value'] else 'unchanged'
        if authority == 'human':
            action = 'protected'
        elif authority != 'automatic':
            action = 'review_authority'
        if field in CONTACT_FIELDS and plan['permission'].get('public_contacts') is not True:
            action = 'review_contact_permission'
        elif plan['recipe_status'] != 'verified':
            action = 'review_recipe'
        rows.append(dict(organizer_id=plan['organizer_id'], sport=plan['sport'], field=field,
                         source_page=fact['source_url'], current=current, observed=fact['value'],
                         authority=authority, proposed_action=action, evidence=fact['evidence']))
    return rows


def refresh(store, *, limit=10, sport=None, source=None, organizer=None, dry_run=True,
            all_items=False, force_observation=False, request_budget=12, byte_budget=4_000_000,
            seconds=90, fetcher=None):
    if not 1 <= limit <= 200 or not 1 <= request_budget <= 100 or not 1 <= seconds <= 120:
        raise ValueError('Organizer count/request/time bounds exceeded')
    started = time.monotonic()
    report = dict(dry_run=dry_run, checked=0, changed=0, failed=0, deferred=0, deliveries=0, extractions=0, extraction_cache_hits=0, protected_fields=0,
                  review_fields=0, preview=[], errors=[])
    # Lease outlives the strictly bounded run plus worst-case final socket read.
    with store.lease(seconds=seconds + 30):
        fetcher = fetcher or Fetcher(store, request_budget=request_budget, byte_budget=byte_budget, seconds=seconds)
        fetcher.cooldown.update({r['host']: r['until_at'] for r in store.db.execute('SELECT * FROM organizer_domain_backoff')})
        due = store.due(sport=sport, source=source, organizer=organizer, limit=limit, all_items=all_items)
        for row in due:
            plan = json.loads(row['plan'])
            report['checked'] += 1
            try:
                validate_plan(plan)  # permissions can be revoked after backfill
                facts = {}
                for page in plan['pages']:
                    url, body = fetcher.page(page['url'], {p['url'] for p in plan['pages']})
                    cache_key = digest(dict(engine=1, url=url, body_digest=digest(body.replace('\r\n', '\n')),
                                            recipe=plan['recipe_version'], rules=page['rules']))
                    observed = store.extracted_get(cache_key)
                    if observed is None:
                        observed = extract_page(dict(page, url=url), body, plan['recipe_version'])
                        store.extracted_put(cache_key, observed)
                        report['extractions'] += 1
                    else:
                        report['extraction_cache_hits'] += 1
                    for field, value in observed.items():
                        if field in facts and facts[field]['value'] != value['value']:
                            raise SourceFailure('Conflicting planned pages require field-source review')
                        facts[field] = value
                if not facts:
                    raise SourceFailure('No supported facts; last known values retained')
                report['preview'].extend(preview(plan, facts))
                eligible = {f: v for f, v in facts.items() if plan['recipe_status'] == 'verified'
                            and (f not in CONTACT_FIELDS or plan['permission'].get('public_contacts') is True)}
                # Retain blocked proposals in preview, not in an actionable envelope.
                if eligible:
                    changed = row['digest'] != digest(eligible)
                    report['changed'] += int(changed)
                    if not dry_run:
                        store.observed(plan, eligible, force=force_observation)
            except (ValueError, SourceFailure, OSError, RuntimeError) as exc:
                report['failed'] += 1
                report['errors'].append(dict(identity=key(plan), reason=str(exc)[:400]))
                if not dry_run:
                    store.failed(plan, exc, getattr(exc, 'retry_after', 0))
            if time.monotonic() >= fetcher.deadline:
                break
        report['deferred'] = len(due) - report['checked']
        with store.db:
            for host, until in fetcher.cooldown.items():
                store.db.execute('INSERT OR REPLACE INTO organizer_domain_backoff VALUES (?,?)', (host, until))
        report.update(fetcher.metrics)
    report['protected_fields'] = sum(r['proposed_action'] == 'protected' for r in report['preview'])
    report['review_fields'] = sum(r['proposed_action'].startswith('review_') for r in report['preview'])
    report['elapsed_seconds'] = round(time.monotonic() - started, 3)
    return report
