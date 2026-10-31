"""Read-only organizer qualification. Never creates identities or changes events."""
from collections import Counter, defaultdict
from urllib.parse import urlsplit, urlunsplit

from common.organizer_profile_contract import official_social_label


def official_url(value):
    try:
        parsed = urlsplit(value or '')
        if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password or parsed.port:
            return None
        return urlunsplit((parsed.scheme, parsed.hostname.lower(), parsed.path or '/', parsed.query, ''))
    except (TypeError, ValueError):
        return None


def meaningful_about(value):
    text = ' '.join((value or '').split())
    return len(text) >= 60 and not any(pattern in text.lower() for pattern in (
        'publishes information about', 'publishes fastpitch tournament schedules and event information',
        'official website provides information about', 'new and improved website', 'better look easier registration',
        'synthetic', 'demo fixture', 'on its official website'))


def audit_inventory(snapshot, *, second_pass=False):
    result = dict(version=1, captured_at=snapshot['captured_at'], scope=snapshot['scope'],
                  read_only=True, second_pass=second_pass, organizations=[], summary={})
    for sport, inventory in snapshot['sports'].items():
        aliases, domains, providers = defaultdict(list), defaultdict(list), defaultdict(list)
        sources = {row['id']: row for row in inventory['sources']}
        for row in inventory['aliases']:
            aliases[row['organization_id']].append(row)
        for row in inventory['domains']:
            domains[row['organization_id']].append(row)
        for row in inventory['provider_associations']:
            providers[row['assigned_organization_id']].append({**row, 'source_key': sources.get(row['source_id'], {}).get('key')})
        rows = []
        for current in inventory['organizations']:
            details = current.get('profile_details') or {}
            details = details if isinstance(details, dict) else {}
            website = official_url(current.get('canonical_website_url'))
            website_origin = 'canonical_profile' if website else None
            # Only explicit existing website evidence is used. A domain/name is
            # not enough to manufacture a homepage or a cross-sport mapping.
            if second_pass and not website:
                evidence = (current.get('field_sources') or {}).get('canonicalWebsiteUrl') or {}
                if evidence.get('mode') == 'automatic' and evidence.get('value') and official_url(evidence['value']):
                    website, website_origin = official_url(evidence['value']), 'retained_automatic_website_evidence'
            social = []
            for link in details.get('socialLinks') or []:
                if not isinstance(link, dict):
                    continue
                try:
                    if official_social_label(link.get('url', '')):
                        social.append(link)
                except (ValueError, TypeError):
                    pass
            contacts = [entry for entry in details.get('contacts') or [] if isinstance(entry, dict) and (entry.get('email') or entry.get('phone'))]
            contact_pages = [entry['url'] for entry in details.get('sourceLinks') or [] if isinstance(entry, dict)
                             and entry.get('label', '').strip().lower() in ('contact', 'contact us') and official_url(entry.get('url'))]
            has = dict(official_url=bool(website), about=meaningful_about(current.get('description')),
                       social=bool(social), geography=bool(current.get('primary_region') or current.get('city') or current.get('state')),
                       contact_path=bool(contact_pages or contacts or current.get('contact_email') or current.get('contact_phone')))
            holds = [key + '_missing' for key, present in has.items() if not present]
            host = urlsplit(website).hostname if website else None
            # A generic platform homepage is not the operator's official site.
            platform = host in ('playncs.com', 'www.playncs.com', 'htosports.com', 'www.htosports.com') and not (urlsplit(website).path or '/').strip('/')
            if platform and 'national championship sports' not in current['name'].lower():
                has['official_url'] = False
                holds.append('provider_homepage_not_independent_identity')
            excluded = bool(current['merged_into_organization_id']) or current['record_kind'] != 'organization'
            managed = bool(current['managers']) or current['creation_source'] == 'member'
            qualified = all(has[key] for key in ('official_url', 'about', 'social')) and (has['geography'] or has['contact_path'])
            classification = ('historical_or_nonorganization' if excluded else 'already_legitimate_managed' if managed
                              else 'qualified_independent_needing_enrichment' if qualified else 'plausible_candidate_lacking_evidence' if website
                              else 'unresolved')
            pages = sorted({value.get('sourceUrl') for value in (current.get('field_sources') or {}).values()
                            if isinstance(value, dict) and official_url(value.get('sourceUrl'))})
            rows.append(dict(sport=sport, organizer_id=current['id'], name=current['name'], classification=classification,
                             eligible_inventory=not excluded, eligible_seed=not excluded and current.get('status') in ('confirmed','provisional'), qualification_complete=qualified,
                             canonical_url=website, canonical_url_basis=website_origin, known_source_pages=pages,
                             contact_page_urls=contact_pages, social_accounts=social, business_contacts=contacts,
                             aliases=aliases[current['id']], domains=domains[current['id']], provider_sources=providers[current['id']],
                             completeness=has, completeness_count=sum(has.values()), holds=holds, current=current,
                             provenance='Read-only canonical snapshot; existing values are not a new source verification'))
        active = [row for row in rows if row['eligible_inventory']]
        reasons = Counter(reason for row in active for reason in row['holds'])
        result['summary'][sport] = dict(all_records=len(rows), inventory_candidates=len(active),
            eligible_seed_candidates=sum(row['eligible_seed'] for row in active),
            statuses=dict(Counter(row['current'].get('status','unknown') for row in active)),
            excluded_records=len(rows)-len(active), known_ingestion_sources=len(sources), organizer_source_mappings=len(inventory['mappings']),
            qualified_independent=sum(row['qualification_complete'] for row in active),
            classifications=dict(Counter(row['classification'] for row in active)), holds=dict(reasons),
            mechanical_priority=[reason for reason, count in reasons.items() if count >= len(active)*.2],
            fields={field:sum(row['completeness'][field] for row in active) for field in ('official_url','about','social','geography','contact_path')},
            known_source_pages=len({page for row in active for page in row['known_source_pages']}),
            provider_associations=dict(Counter(source['source_key'] or source['source_id'] for row in active for source in row['provider_sources'])))
        result['organizations'].extend(rows)
    return result
