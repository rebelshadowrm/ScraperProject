"""One sport-configured organizer refresh service, independent of tournament jobs."""
import json
import time
from urllib.parse import urlsplit

from common.organizer_contract import CONTACT_FIELDS, digest, key, timestamp, validate_plan
from common.organizer_source import Fetcher, SourceFailure, extract_page
from common.organizer_proposals import extract_profile_proposals


def contact_bearing(plan, field, value):
    if field in CONTACT_FIELDS:
        return True
    if field == 'profileDetails':
        return bool(value.get('contacts'))
    return False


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
        if contact_bearing(plan, field, fact['value']) and plan['permission'].get('public_contacts') is not True:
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
    report = dict(dry_run=dry_run, checked=0, changed=0, failed=0, deferred=0, deliveries=0, extractions=0, extraction_cache_hits=0,
                  profile_extractions=0, profile_extraction_cache_hits=0, protected_fields=0,
                  review_fields=0, profile_proposal_reviews=0, preview=[], errors=[], profile_proposals=[], proposal_holds=[])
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
                profile_proposals = []
                checked_times = []
                for page in plan['pages']:
                    document={'json_html':page['json_html']} if page.get('json_html') else {}
                    url, body = fetcher.page(page['url'], {p['url'] for p in plan['pages']}, byte_limit=page.get('byte_limit', 1_000_000),
                                            **({'json_html':True} if document else {}))
                    checked = store.cache_get(url)
                    if checked is None:
                        raise SourceFailure('Observations require retained source check evidence')
                    checked_times.append(checked['checked_at'])
                    if page.get('review_rules'):
                        # Re-extract legacy cached groups with the current source
                        # quality filter; retain old cache/receipt history intact.
                        review_key = digest(dict(engine=3, kind='profile_review', url=url, body_digest=digest(body.replace('\r\n', '\n')),
                            recipe=plan['recipe_version'], rules=page['review_rules'], hosts=plan['official_hosts'],
                            public_contacts=plan['permission'].get('public_contacts') is True, **document))
                        reviewed = store.extracted_get(review_key)
                        if reviewed is None:
                            reviewed = extract_profile_proposals(plan, dict(page, url=url), body, checked['checked_at'])
                            report['profile_extractions'] += 1
                            if not reviewed['holds']:
                                store.extracted_put(review_key, reviewed)
                        else:
                            report['profile_extraction_cache_hits'] += 1
                            for item in reviewed['proposals'] + reviewed['holds']:
                                item['observed_at'] = checked['checked_at']
                        profile_proposals.extend(reviewed['proposals'])
                        report['profile_proposals'].extend(dict(identity=key(plan), **item) for item in reviewed['proposals'])
                        report['proposal_holds'].extend(dict(identity=key(plan), **item) for item in reviewed['holds'])
                        if not dry_run:
                            store.retain_proposals(plan, reviewed['proposals'], reviewed['holds'])
                        transported=set()
                        if plan.get('observation_version', 1) == 2 and plan['recipe_status'] == 'verified':
                            from common.organizer_profile_contract import group_from_proposals
                            group = group_from_proposals(reviewed['proposals'], plan['permission'].get('public_contacts') is True)
                            if group:
                                facts['profileDetails'] = dict(value=group, source_url=url, recipe=plan['recipe_version'],
                                    digest=digest(group), evidence='Deterministic source-backed group; individual evidence retained in review proposals')
                                transported={kind for kind,field in [('contacts','contacts'),('social_links','socialLinks'),('contact_url','sourceLinks')] if field in group}
                        # Retained proposal evidence is not itself pending review
                        # once a verified v2 recipe emits that permitted subgroup.
                        # Identity, v1/unverified and restricted contacts stay held.
                        report['profile_proposal_reviews']+=sum(item['kind'] not in transported for item in reviewed['proposals'])
                    cache_key = digest(dict(engine=1, url=url, body_digest=digest(body.replace('\r\n', '\n')),
                                            recipe=plan['recipe_version'], rules=page['rules'], **document))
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
                if not facts and not profile_proposals:
                    raise SourceFailure('No supported facts; last known values retained')
                report['preview'].extend(preview(plan, facts))
                eligible = {f: v for f, v in facts.items() if plan['recipe_status'] == 'verified'
                            and (not contact_bearing(plan, f, v['value']) or plan['permission'].get('public_contacts') is True)}
                # Retain blocked proposals in preview, not in an actionable envelope.
                if eligible:
                    changed = row['digest'] != digest(eligible)
                    report['changed'] += int(changed)
                    if not dry_run:
                        # A shared in-run cache read predating a new automation
                        # epoch must not acquire the later assembly time. Keep
                        # the earliest actual check for a multi-page observation.
                        store.observed(plan, eligible, force=force_observation,observed_at=min(checked_times,key=timestamp))
                elif not dry_run:
                    store.checked_without_delivery(plan)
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
