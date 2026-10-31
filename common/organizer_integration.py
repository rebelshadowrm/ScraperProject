"""Offline organizer reconciliation handoff; never fetch, enqueue or deliver."""
import copy
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from common.organizer_contract import digest, timestamp, validate_envelope, validate_receipt

DISPOSITIONS = (
    'source_ready_pending_reconciliation', 'existing_only_qualification_gap',
    'source_publication_held', 'no_extracted_gain', 'suspended_preserve',
)


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def file_reference(path):
    path = Path(path).resolve()
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def disposition(row):
    if not row['eligible']:
        return 'suspended_preserve'
    if not row['extraction_success']:
        return 'no_extracted_gain'
    if row.get('source_publication_hold'):
        return 'source_publication_held'
    if not row['qualified']:
        return 'existing_only_qualification_gap'
    if not row['has_verified_source_recipe']:
        return 'source_publication_held'
    return 'source_ready_pending_reconciliation'


def plan_available(plan):
    return plan['recipe_status'] == 'verified' and plan.get('permission', {}).get('fetch') is True


def envelope_available(item, plan):
    has_contacts = any(fact['field_key'] in ('contactEmail', 'contactPhone')
                       or fact['field_key'] == 'profileDetails' and bool(fact['value'].get('contacts'))
                       for fact in item['field_candidates'])
    return plan_available(plan) and (not has_contacts or plan.get('permission', {}).get('public_contacts') is True)


def summarize(candidates):
    result = {}
    for sport in sorted({row['sport'] for row in candidates}):
        rows = [row for row in candidates if row['sport'] == sport]
        result[sport] = dict(
            candidates=len(rows),
            investigation_eligible=sum(row['eligibility']['investigation'] for row in rows),
            extracted_profiles=sum(row['eligibility']['successful_extraction'] for row in rows),
            independently_qualified=sum(row['eligibility']['independent_qualification'] for row in rows),
            source_ready_for_public_auto_seeding=sum(row['eligibility']['source_ready_for_public_auto_seeding'] for row in rows),
            new_creation_ready=0, legacy_reconciliation_required=len(rows),
            recorded_member_authored=sum(row['authorship']['classification'] == 'recorded_member_authored' for row in rows),
            dispositions={key: sum(row['disposition'] == key for row in rows) for key in DISPOSITIONS},
        )
    return result


def profile(row, raw):
    """Retained presence is NOT a source assertion or overwrite authorization."""
    value = row['effective_readback']
    return dict(description=value.get('about'), canonicalWebsiteUrl=value.get('official_url'),
                contactEmail=value.get('email'), contactPhone=value.get('phone'),
                primaryRegion=value.get('region'), city=value.get('city'), state=value.get('state'),
                postalCode=raw.get('postal_code'), addressLine1=raw.get('address_line_1'),
                profileDetails=dict(contacts=value.get('contacts', []), socialLinks=value.get('social', []),
                                    sourceLinks=[dict(label='Contact', url=url) for url in value.get('contact_url', [])]))


def build_manifest(completeness_path, snapshot_path, plans_path, *, builder_commit):
    report, snapshot, inventory = map(read_json, (completeness_path, snapshot_path, plans_path))
    original = {(sport, row['id']): row for sport, group in snapshot['sports'].items()
                for row in group['organizations']}
    if set(original) != {(row['sport'], row['organizer_id']) for row in report['organizations']}:
        raise ValueError('Full report and original snapshot IDs disagree')
    selected = [row for row in report['organizations'] if row['current_inventory']]
    if len({(row['sport'], row['organizer_id']) for row in selected}) != len(selected):
        raise ValueError('Duplicate current sport/organization identity')
    expected = report['totals']['current_inventory_candidates']
    if len(selected) != expected:
        raise ValueError('Current inventory count does not match the frozen report')
    plans = defaultdict(list)
    for plan in inventory['organizers']:
        plans[(plan['sport'], plan['organizer_id'])].append(plan)
    files = {str(Path(path).resolve()): file_reference(path)
             for path in (completeness_path, snapshot_path, plans_path)}
    receipt_cache, candidates = {}, []
    for row in sorted(selected, key=lambda item: (item['sport'], item['organizer_id'])):
        identity = (row['sport'], row['organizer_id'])
        raw = original[identity]
        if not row['eligible'] and raw['status'] != 'suspended':
            raise ValueError('Excluded inventory status needs an explicit disposition')
        if (raw['name'] != row['name'] or raw['status'] != row['inventory_status']
                or raw['creation_source'] != row['creation_source']
                or raw.get('merged_into_organization_id') != row['merged_into']):
            raise ValueError('Snapshot identity/status/authorship mismatch')
        source_plans = sorted(plans[identity], key=lambda plan: plan['source_id'])
        by_source = {plan['source_id']: plan for plan in source_plans}
        if len(by_source) != len(source_plans):
            raise ValueError('Duplicate organization/source mapping')
        if any(inventory['sports'].get(plan['sport'], {}).get('destination') != plan['destination']
               for plan in source_plans):
            raise ValueError('Destination is outside the reviewed sport registry')
        evidence, fields = [], defaultdict(list)
        if row['evidence_directory']:
            path = Path(row['evidence_directory']) / 'receipts.json'
            location = str(path.resolve())
            if location not in receipt_cache:
                receipt_cache[location] = read_json(path)
                files[location] = file_reference(path)
            for record in receipt_cache[location]:
                if (record['sport'], record['organizer_id']) != identity:
                    continue
                item, receipt = record['observation'], record['receipt']
                validate_envelope(item)
                validate_receipt(item, receipt)
                if (item['sport_key'], item['organizer_id'], item['source_id'], item['sequence']) != (
                        record['sport'], record['organizer_id'], record['source_id'], record['sequence']):
                    raise ValueError('Stored receipt wrapper identity mismatch')
                plan = by_source[item['source_id']]
                if plan['destination'] != item['destination']:
                    raise ValueError('Receiver destination differs from reviewed plan')
                pages = {page['url'] for page in plan['pages']}
                for fact in item['field_candidates']:
                    if fact['source_url'] not in pages:
                        raise ValueError('Observation page is outside its reviewed plan')
                    matches = [candidate for candidate in row['reviewed_field_candidates']
                               if candidate['source_url'] == fact['source_url']
                               and candidate['field'] == fact['field_key']
                               and digest(candidate['observed']) == fact['content_digest']]
                    if not matches:
                        raise ValueError('Receipt has no matching reviewed source fact')
                    fields[fact['field_key']].append(dict(
                        value=copy.deepcopy(fact['value']), source_id=item['source_id'],
                        observed_at=item['observed_at'], sequence=item['sequence'],
                        observation_id=item['observation_id'], source_url=fact['source_url'],
                        recipe_id=fact['recipe_id'], content_digest=fact['content_digest'],
                        evidence_ref=fact['evidence_ref'], evidence=[candidate['evidence'] for candidate in matches],
                        source_checked_at=[candidate['source_checked_at'] for candidate in matches],
                        receiver_result=copy.deepcopy(receipt['fields'][fact['field_key']])))
                evidence.append(dict(observation=copy.deepcopy(item), receipt=copy.deepcopy(receipt),
                                     receipt_file=location, runtime_commit=row.get('proof_runtime_commit'),
                                     context='disposable_local_acceptance_not_shared_delivery'))
        if len(evidence) != row['receipt_count']:
            raise ValueError('Missing per-organization receiver receipts')
        state = disposition(row)
        source_ready = state == 'source_ready_pending_reconciliation'
        member = row['creation_source'] == 'member'
        authored = ('recorded_member_authored' if member else 'scraper_created'
                    if row['creation_source'] == 'scraper' else 'authorship_unresolved')
        official_pages = sorted({page['url'] for plan in source_plans if plan['recipe_status'] == 'verified'
                                 for page in plan['pages']})
        # This flag inventories independently evidenced, existing state IDs. It
        # never creates/matches an identity from its name or shared host.
        state_affiliate = (row['sport'] == 'softball' and row['name'].startswith('USSSA ')
                           and row['name'].endswith(' Fastpitch'))
        candidates.append(dict(
            organization_id=row['organizer_id'], sport=row['sport'], name=row['name'],
            identity=dict(slug=row['slug'], status=row['inventory_status'], record_kind=row['record_kind'],
                          canonical_website=row['canonical_url'], aliases=row['aliases'], domains=row['domains'],
                          original_tournament_associations=row['tournament_associations'],
                          usssa_state_affiliate=state_affiliate),
            providers=copy.deepcopy(row['provider_associations']),
            observation_source_ids=[plan['source_id'] for plan in source_plans],
            authorship=dict(creation_source=row['creation_source'], classification=authored,
                            manager_count=row['manager_count'],
                            preserve_existing_human_publication_without_scraper_qualification=True,
                            preserve_existing_status=True),
            eligibility=dict(investigation=row['eligible'], successful_extraction=row['extraction_success'],
                             isolated_value_gain=row['receiver_applied'],
                             independent_qualification=row['qualified'],
                             source_ready_for_public_auto_seeding=source_ready,
                             existing_only_enrichment=state == 'existing_only_qualification_gap',
                             new_creation_evidence_eligible=source_ready, new_creation_ready=False),
            disposition=state,
            qualification=dict(evidence=copy.deepcopy(row['source_qualification']),
                               missing_requirements=row['missing_source_fields']),
            legacy_reconciliation=dict(required=True, status='pending_not_performed',
                                       legacy_organization_id=None, approved_target_organization_id=None,
                                       current_organization_id=row['organizer_id'],
                                       action='preserve_status_only' if not row['eligible'] else 'resolve_existing_identity_before_mutation',
                                       match_by_domain_or_name_only=False),
            official_sources=dict(verified_recipe_urls=official_pages,
                                  captured_pages=copy.deepcopy(row['successful_source_pages']),
                                  captured_assets=copy.deepcopy(row['successful_source_assets']),
                                  source_plans=copy.deepcopy(source_plans)),
            observed_fields={key: sorted(value, key=lambda fact: (timestamp(fact['observed_at']), fact['source_id'], fact['sequence']))
                             for key, value in sorted(fields.items())},
            retained_profile=profile(row, raw),
            retained_profile_basis='isolated_effective_readback_with_legacy_values_not_all_source_verified',
            original_snapshot_profile={key: copy.deepcopy(raw.get(key)) for key in (
                'description', 'canonical_website_url', 'contact_email', 'contact_phone', 'primary_region',
                'city', 'state', 'postal_code', 'address_line_1', 'profile_details', 'public_contact_consent')},
            authority_snapshot=copy.deepcopy(row['authority']),
            public_profile_readback=copy.deepcopy(row['public_api_organization']),
            discovery_candidates_not_approved=copy.deepcopy(row['discovered_field_candidates']),
            restrictions=dict(source_publication_hold=copy.deepcopy(row['source_publication_hold']),
                              source_access_details=copy.deepcopy(row['source_access_details']),
                              holds=row['holds'], quality_flags=row['quality_flags'],
                              entry_authority_holds=copy.deepcopy(row['entry_authority_holds']),
                              next_action=row['next_action']),
            delivery_evidence=evidence))
    states = [row['organization_id'] for row in candidates if row['identity']['usssa_state_affiliate']]
    if len(states) != report['usssa']['state_affiliates']:
        raise ValueError('USSSA state-affiliate inventory changed')
    result = dict(
        schema_version=1, kind='organizer_integration_manifest',
        evidence_scope='internal_offline_reconciliation_not_receiver_payload_or_publication_instruction',
        inventory_captured_at=snapshot['captured_at'], report_generated_at=report['generated_at'],
        builder_commit=builder_commit, evidence_commits=report['commits'],
        input_roles={key: str(Path(path).resolve()) for key, path in (
            ('completeness', completeness_path), ('snapshot', snapshot_path), ('plans', plans_path))},
        inputs=sorted(files.values(), key=lambda item: item['path']),
        policy=dict(shared_delivery_authorized=False, new_organization_creation_authorized=False,
                    recurring_scheduling_enabled=False, legacy_crosswalk_verified=False,
                    receiver_updates_existing_mapped_organizations_only=True,
                    never_copy_snapshot_authority_into_target=True),
        summary=summarize(candidates), usssa_softball_state_affiliate_ids=sorted(states),
        receiver_dependencies=copy.deepcopy(report['integration_dependencies']),
        candidates=candidates)
    validate_manifest(result)
    return result


def verify_evidence(manifest):
    """Optional original-file verification; standalone validation needs no checkout."""
    for reference in manifest['inputs']:
        if file_reference(reference['path']) != reference:
            raise ValueError('Original evidence file digest changed')
    roles = manifest['input_roles']
    rebuilt = build_manifest(roles['completeness'], roles['snapshot'], roles['plans'],
                             builder_commit=manifest['builder_commit'])
    if digest(rebuilt) != digest(manifest):
        raise ValueError('Manifest differs from independently rebuilt evidence')


def validate_manifest(manifest):
    """Semantic checks supplement the published structural JSON Schema."""
    if manifest['schema_version'] != 1 or manifest['kind'] != 'organizer_integration_manifest':
        raise ValueError('Unsupported integration manifest')
    policy = manifest['policy']
    if any(policy[key] is not False for key in ('shared_delivery_authorized',
            'new_organization_creation_authorized', 'recurring_scheduling_enabled', 'legacy_crosswalk_verified')):
        raise ValueError('This handoff cannot authorize delivery/creation or claim a crosswalk')
    identities, states, sources = set(), set(), set()
    for row in manifest['candidates']:
        identity = row['sport'], row['organization_id']
        if identity in identities:
            raise ValueError('Duplicate sport/organization')
        identities.add(identity)
        eligibility = row['eligibility']
        if eligibility['independent_qualification'] is not bool(row['qualification']['evidence'].get('qualified')):
            raise ValueError('Qualification decision differs from its source audit')
        source_ready = (eligibility['investigation'] and eligibility['successful_extraction']
                        and eligibility['independent_qualification']
                        and any(plan_available(p) for p in row['official_sources']['source_plans'])
                        and any(envelope_available(proof['observation'], plan)
                                for proof in row['delivery_evidence']
                                for plan in row['official_sources']['source_plans']
                                if proof['observation']['source_id'] == plan['source_id'])
                        and not row['restrictions']['source_publication_hold'])
        if (eligibility['source_ready_for_public_auto_seeding'] is not source_ready
                or eligibility['new_creation_evidence_eligible'] is not source_ready
                or eligibility['new_creation_ready'] is not False):
            raise ValueError('Qualification/publication/reconciliation decisions disagree')
        if (not row['legacy_reconciliation']['required']
                or row['legacy_reconciliation']['approved_target_organization_id'] is not None
                or row['legacy_reconciliation']['current_organization_id'] != row['organization_id']):
            raise ValueError('Unverified target reconciliation')
        if not row['authorship']['preserve_existing_human_publication_without_scraper_qualification']:
            raise ValueError('Existing human publication must not depend on scraper qualification')
        if not eligibility['investigation'] and row['disposition'] != 'suspended_preserve':
            raise ValueError('Suspended record must remain excluded without republishing')
        if row['identity']['usssa_state_affiliate']:
            states.add(row['organization_id'])
        plans = {plan['source_id']: plan for plan in row['official_sources']['source_plans']}
        if (len(plans) != len(row['official_sources']['source_plans'])
                or sorted(plans) != sorted(row['observation_source_ids'])
                or any((plan['sport'], plan['organizer_id']) != identity for plan in plans.values())):
            raise ValueError('Source mapping differs from its sport/organization identity')
        assertions, provenance = Counter(), {}
        for proof in row['delivery_evidence']:
            item = validate_envelope(proof['observation'])
            validate_receipt(item, proof['receipt'])
            if (item['sport_key'], item['organizer_id']) != identity:
                raise ValueError('Cross-sport/organization evidence')
            sequence = (*identity, item['source_id'], item['sequence'])
            if sequence in sources:
                raise ValueError('Duplicate observation sequence')
            sources.add(sequence)
            plan = plans[item['source_id']]
            if plan['destination'] != item['destination']:
                raise ValueError('Destination mismatch')
            for fact in item['field_candidates']:
                if fact['source_url'] not in {page['url'] for page in plan['pages']}:
                    raise ValueError('Source evidence is outside its plan')
                assertions[(fact['field_key'], item['observation_id'], fact['content_digest'])] += 1
                provenance[(fact['field_key'], item['observation_id'])] = (item, fact, proof['receipt'])
        proposed = Counter((field, fact['observation_id'], digest(fact['value']))
                           for field, facts in row['observed_fields'].items() for fact in facts)
        if assertions != proposed:
            raise ValueError('Profile assertions differ from exact receiver observations')
        for field, facts in row['observed_fields'].items():
            for assertion in facts:
                item, fact, receipt = provenance[(field, assertion['observation_id'])]
                expected = dict(source_id=item['source_id'], observed_at=item['observed_at'],
                                sequence=item['sequence'], source_url=fact['source_url'],
                                recipe_id=fact['recipe_id'], content_digest=fact['content_digest'],
                                evidence_ref=fact['evidence_ref'], receiver_result=receipt['fields'][field])
                if any(assertion[key] != value for key, value in expected.items()):
                    raise ValueError('Field provenance/result differs from its receipt')
        if eligibility['successful_extraction'] != bool(row['delivery_evidence']):
            raise ValueError('Extraction cannot be inferred from a fetched page')
        if not source_ready and not (row['restrictions']['holds'] or row['qualification']['missing_requirements']):
            raise ValueError('Held candidate needs an explicit reason')
    if states != set(manifest['usssa_softball_state_affiliate_ids']):
        raise ValueError('State affiliate IDs were lost or combined')
    if summarize(manifest['candidates']) != manifest['summary']:
        raise ValueError('Manifest summary does not match per-record decisions')
    return manifest


def validate_schema(value, schema, root=None, path='$'):
    """Validate this schema's deliberately small, dependency-free JSON vocabulary."""
    root = schema if root is None else root
    if '$ref' in schema:
        target = root
        for key in schema['$ref'].removeprefix('#/').split('/'):
            target = target[key]
        return validate_schema(value, target, root, path)
    if 'const' in schema and digest(value) != digest(schema['const']):
        raise ValueError(path + ': constant mismatch')
    if 'enum' in schema and all(digest(value) != digest(item) for item in schema['enum']):
        raise ValueError(path + ': enum mismatch')
    types = dict(object=dict, array=list, string=str, boolean=bool, integer=int, null=type(None))
    if 'type' in schema:
        allowed = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        if not any(type(value) is types[kind] for kind in allowed):
            raise ValueError(path + ': type mismatch')
    if isinstance(value, dict):
        if set(schema.get('required', [])) - value.keys():
            raise ValueError(path + ': missing required properties')
        for key, item in value.items():
            child = schema.get('properties', {}).get(key, schema.get('additionalProperties', {}))
            if child is False:
                raise ValueError(path + ': unexpected property ' + key)
            if isinstance(child, dict):
                validate_schema(item, child, root, path + '/' + key)
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0):
            raise ValueError(path + ': array is too short')
        if schema.get('uniqueItems') and len({digest(item) for item in value}) != len(value):
            raise ValueError(path + ': duplicate array item')
        for index, item in enumerate(value):
            validate_schema(item, schema.get('items', {}), root, path + '/' + str(index))
    if isinstance(value, str) and schema.get('pattern') and not re.search(schema['pattern'], value):
        raise ValueError(path + ': pattern mismatch')


def write_batches(manifest, directory):
    """Frozen wire archive and existing disposable fixture selections; no sender."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    batches, batch, counts = [], [], Counter()
    ready = [row for row in manifest['candidates'] if row['eligibility']['source_ready_for_public_auto_seeding']]
    for row in ready:
        mappings = len(row['observation_source_ids'])
        if mappings > 24:
            raise ValueError('One candidate exceeds the disposable cohort mapping budget')
        if batch and (len(batch) >= 10 or counts[row['sport']] + mappings > 24):
            batches.append(batch)
            batch, counts = [], Counter()
        batch.append(row['organization_id'])
        counts[row['sport']] += mappings
    if batch:
        batches.append(batch)
    for index, values in enumerate(batches, 1):
        (directory / f'source-ready-{index:02d}.selection.json').write_text(
            json.dumps(values, indent=2), encoding='utf-8')
    observations = []
    excluded_observation_ids = []
    for row in ready:
        plans = {plan['source_id']: plan for plan in row['official_sources']['source_plans']}
        for proof in row['delivery_evidence']:
            item = proof['observation']
            plan = plans[item['source_id']]
            if not envelope_available(item, plan):
                excluded_observation_ids.append(item['observation_id'])
            else:
                observations.append(item)
    observations.sort(key=lambda item: (timestamp(item['observed_at']), item['destination'],
                                       item['organizer_id'], item['source_id'], item['sequence']))
    bundle = directory/'source-ready-observations.json'
    bundle.write_text(json.dumps(observations, ensure_ascii=False, indent=2), encoding='utf-8')
    config = dict(protocol='organizer_observation.v2', destinations={})
    for row in ready:
        for plan in row['official_sources']['source_plans']:
            config['destinations'][plan['destination']] = dict(
                enabled=False, sport_key=row['sport'],
                endpoint='https://approved-receiver.example.invalid/api/acquisition/organizers',
                token_env='ORGANIZER_'+re.sub('[^A-Z0-9]', '_', row['sport'].upper())+'_RECEIVER_TOKEN')
    (directory/'delivery.disabled.example.json').write_text(json.dumps(config, indent=2), encoding='utf-8')
    index = dict(manifest_digest=digest(manifest), source_requests=0, shared_writes=0,
                 observation_bundle=dict(file=bundle.name, count=len(observations),
                                         sha256=file_reference(bundle)['sha256'],
                                         executable_delivery_authorized=False),
                 excluded_observation_ids=excluded_observation_ids,
                 batches=[dict(file=f'source-ready-{number:02d}.selection.json',
                               organizer_ids=values,
                               sha256=file_reference(directory/f'source-ready-{number:02d}.selection.json')['sha256'])
                          for number, values in enumerate(batches, 1)])
    # Old selections are preserved, but are never members of the new index.
    (directory/'index.json').write_text(json.dumps(index, indent=2), encoding='utf-8')
    return batches
