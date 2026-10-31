"""Offline reconciliation decisions must not become creation/delivery authority."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common.organizer_contract import envelope
from common.organizer_integration import (
    build_manifest, read_json, validate_manifest, validate_schema, verify_evidence, write_batches,
)
from scripts.organizer_integration_manifest import main

ROOT = Path(__file__).resolve().parents[1]


class IntegrationManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.schema = read_json(ROOT/'schemas/organizer-integration.v1.schema.json')
        fixture = read_json(ROOT/'test_suite/fixtures/organizer_observation_v2.json')
        self.rows, raw, self.plans, receipts = [], [], [], []
        for index in range(1, 7):
            identity = f'00000000-0000-4000-8000-{index:012d}'
            qualified, extracted = index in (1, 3), index <= 3
            name = 'USSSA FixtureState Fastpitch' if index == 1 else f'Fixture {index}'
            creation = 'member' if index in (5, 6) else 'migration'
            status = 'suspended' if index == 6 else 'confirmed'
            row = dict(current_inventory=True, sport='softball', organizer_id=identity,
                       name=name, slug=f'fixture-{index}', record_kind='organization',
                       inventory_status=status, creation_source=creation, merged_into=None,
                       eligible=index != 6, receiver_applied=extracted, extraction_success=extracted,
                       qualified=qualified, source_publication_hold=dict(reason='Actual fixture restriction') if index == 3 else None,
                       has_verified_source_recipe=index in (1, 2), receipt_count=int(extracted),
                       evidence_directory=str(self.directory) if extracted else None,
                       proof_runtime_commit='b'*40, manager_count=int(creation == 'member'),
                       tournament_associations=0, canonical_url='https://official.example.test/',
                       aliases=[], domains=[], provider_associations=[],
                       source_qualification=dict(qualified=qualified, identity_verified=extracted),
                       missing_source_fields=[] if qualified else ['social'],
                       successful_source_pages=[], successful_source_assets=[], authority={},
                       effective_readback=dict(about='Retained legacy description', official_url='https://official.example.test/',
                           email=None, phone=None, region=None, city=None, state=None,
                           contacts=[], social=[], contact_url=[]),
                       public_api_organization=None, discovered_field_candidates=[],
                       source_access_details=[], holds=[] if index == 1 else ['specific_fixture_hold'],
                       quality_flags=[], entry_authority_holds=[], next_action='Preserve and reconcile',
                       reviewed_field_candidates=[])
            raw.append(dict(id=identity, sport='softball', name=name, status=status,
                            creation_source=creation, merged_into_organization_id=None))
            if extracted:
                plan = dict(organizer_id=identity, sport='softball', destination='softball_connected',
                            source_id='official-fixture', recipe_status='review' if index == 3 else 'verified',
                            permission=dict(fetch=True, public_contacts=True),
                            pages=[dict(url=fact['source_url']) for fact in fixture['field_candidates']])
                self.plans.append(plan)
                item = envelope(dict(plan, observation_version=2),
                                {fact['field_key']: dict(value=fact['value'], source_url=fact['source_url'],
                                  recipe=fact['recipe_id'], digest=fact['content_digest']) for fact in fixture['field_candidates']},
                                1, fixture['observed_at'])
                receipt = {key: value for key, value in item.items()
                           if key in ('destination','sport_key','organizer_id','source_id','sequence','revision','observation_id','idempotency_key')}
                receipt.update(status='committed', fields={fact['field_key']:dict(outcome='applied', reason='Fixture official fact')
                                                          for fact in item['field_candidates']})
                receipts.append(dict(sport='softball', organizer_id=identity, source_id=item['source_id'],
                                     sequence=1, observation=item, receipt=receipt))
                row['reviewed_field_candidates'] = [dict(field=fact['field_key'], source_url=fact['source_url'],
                    observed=fact['value'], evidence='Fixture source text', source_checked_at=item['observed_at'])
                    for fact in item['field_candidates']]
            self.rows.append(row)
        self.report = dict(organizations=self.rows, totals=dict(current_inventory_candidates=6),
                           generated_at='2026-10-31T00:00:00Z', commits=dict(scraper='a'*40),
                           usssa=dict(state_affiliates=1), integration_dependencies={})
        self.snapshot = dict(captured_at='2026-10-30T00:00:00Z', sports=dict(softball=dict(organizations=raw)))
        self.inventory = dict(sports=dict(softball=dict(destination='softball_connected')), organizers=self.plans)
        self.write('report.json', self.report)
        self.write('snapshot.json', self.snapshot)
        self.write('plans.json', self.inventory)
        self.write('receipts.json', receipts)

    def write(self, name, value):
        (self.directory/name).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def build(self):
        return build_manifest(self.directory/'report.json', self.directory/'snapshot.json',
                              self.directory/'plans.json', builder_commit='a'*40)

    def test_decisions_separate_eligibility_extraction_qualification_and_publication(self):
        result = self.build()
        validate_schema(result, self.schema)
        summary = result['summary']['softball']
        self.assertEqual((summary['candidates'], summary['investigation_eligible'],
                          summary['extracted_profiles'], summary['independently_qualified'],
                          summary['source_ready_for_public_auto_seeding'], summary['new_creation_ready']), (6,5,3,2,1,0))
        self.assertEqual(summary['legacy_reconciliation_required'], 6)
        self.assertEqual(result, self.build())
        verify_evidence(result)

    def test_member_publication_and_suspended_status_are_not_requalified_or_reenabled(self):
        result = self.build()
        active, suspended = result['candidates'][4:]
        self.assertEqual(active['authorship']['classification'], 'recorded_member_authored')
        self.assertTrue(active['authorship']['preserve_existing_human_publication_without_scraper_qualification'])
        self.assertEqual(active['identity']['status'], 'confirmed')
        self.assertEqual(suspended['disposition'], 'suspended_preserve')
        self.assertFalse(suspended['eligibility']['new_creation_ready'])

    def test_unchanged_profile_is_successfully_extracted_without_a_new_value_gain(self):
        self.report['organizations'][0]['receiver_applied'] = False
        self.write('report.json', self.report)
        result = self.build()
        row = result['candidates'][0]
        self.assertTrue(row['eligibility']['successful_extraction'])
        self.assertTrue(row['eligibility']['source_ready_for_public_auto_seeding'])
        self.assertFalse(row['eligibility']['isolated_value_gain'])

    def test_migration_authorship_is_unknown_and_current_ids_never_merge_on_domain(self):
        result = self.build()
        self.assertEqual(result['candidates'][0]['authorship']['classification'], 'authorship_unresolved')
        self.assertEqual(len({row['organization_id'] for row in result['candidates']}), 6)
        self.assertEqual(result['usssa_softball_state_affiliate_ids'], [self.rows[0]['organizer_id']])

    def test_fetched_or_partial_or_source_held_records_cannot_be_promoted(self):
        for index in (1, 2, 3, 5):
            result = self.build()
            result['candidates'][index]['eligibility']['source_ready_for_public_auto_seeding'] = True
            with self.assertRaisesRegex(ValueError, 'decisions disagree'):
                validate_manifest(result)

    def test_receipt_and_provenance_tampering_are_rejected(self):
        for field, value in [('source_url','https://other.example.test/'), ('recipe_id','forged'),
                             ('observed_at','2026-11-01T00:00:00Z'), ('receiver_result',dict(outcome='applied',reason='forged'))]:
            result = self.build()
            assertion = next(iter(result['candidates'][0]['observed_fields'].values()))[0]
            assertion[field] = value
            with self.assertRaisesRegex(ValueError, 'provenance/result'):
                validate_manifest(result)
        result = self.build()
        result['candidates'][0]['delivery_evidence'][0]['observation']['sport_key'] = 'baseball'
        with self.assertRaises(ValueError):
            validate_manifest(result)

    def test_changed_or_missing_original_receipts_do_not_produce_success(self):
        result = self.build()
        records = read_json(self.directory/'receipts.json')
        self.write('receipts.json', records[1:])
        with self.assertRaisesRegex(ValueError, 'Missing per-organization'):
            self.build()
        with self.assertRaisesRegex(ValueError, 'digest changed'):
            verify_evidence(result)

    def test_schema_rejects_extra_properties_and_boolean_version(self):
        for mutation in (lambda result: result.update(schema_version=True),
                         lambda result: result['candidates'][0].update(overwrite_authority=True),
                         lambda result: result['policy'].update(shared_delivery_authorized=True)):
            result = self.build()
            mutation(result)
            with self.assertRaises(ValueError):
                validate_schema(result, self.schema)

    def test_assertion_values_and_destination_registry_are_verified(self):
        result = self.build()
        next(iter(result['candidates'][0]['observed_fields'].values()))[0]['value'] = 'fabricated'
        with self.assertRaisesRegex(ValueError, 'assertions differ'):
            validate_manifest(result)
        self.inventory['sports']['softball']['destination'] = 'other_connected'
        self.write('plans.json', self.inventory)
        with self.assertRaisesRegex(ValueError, 'registry'):
            self.build()

    def test_batches_include_only_ready_ids_and_enforce_mapping_limit(self):
        result = self.build()
        batches = write_batches(result, self.directory/'batches')
        self.assertEqual(batches, [[self.rows[0]['organizer_id']]])
        self.assertEqual(read_json(self.directory/'batches/index.json')['batches'][0]['organizer_ids'], batches[0])
        bundle = read_json(self.directory/'batches/source-ready-observations.json')
        self.assertEqual(bundle, [result['candidates'][0]['delivery_evidence'][0]['observation']])
        config = read_json(self.directory/'batches/delivery.disabled.example.json')
        self.assertTrue(all(row['enabled'] is False for row in config['destinations'].values()))
        result['candidates'][0]['observation_source_ids'] = [str(i) for i in range(25)]
        with self.assertRaisesRegex(ValueError, 'mapping budget'):
            write_batches(result, self.directory/'other-batches')

    def test_portable_validate_only_needs_no_original_files_or_source_connections(self):
        result = self.build()
        output = self.directory/'manifest.json'
        self.write(output.name, result)
        for name in ('report.json', 'snapshot.json', 'plans.json', 'receipts.json'):
            (self.directory/name).unlink()
        with patch('socket.create_connection', side_effect=AssertionError('No network')):
            self.assertEqual(main(['--validate-only',str(output)]), 0)
        with self.assertRaises(FileNotFoundError):
            verify_evidence(result)

    def test_cli_cannot_replace_original_receipt_or_schema(self):
        for target in (self.directory/'receipts.json', ROOT/'schemas/organizer-integration.v1.schema.json'):
            before = target.read_bytes()
            with patch('scripts.organizer_integration_manifest.subprocess.check_output', return_value='a'*40), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main(['--completeness',str(self.directory/'report.json'),
                          '--snapshot',str(self.directory/'snapshot.json'),
                          '--plans',str(self.directory/'plans.json'),'--output',str(target)])
            self.assertEqual(target.read_bytes(),before)

    def test_stale_batch_files_are_not_in_the_current_index(self):
        directory = self.directory/'batches'
        directory.mkdir()
        self.write('batches/source-ready-99.selection.json', ['old'])
        write_batches(self.build(), directory)
        self.assertEqual([row['file'] for row in read_json(directory/'index.json')['batches']],
                         ['source-ready-01.selection.json'])
        self.assertTrue((directory/'source-ready-99.selection.json').exists())

    def test_source_opt_out_and_contact_permission_are_not_overridden_by_export(self):
        result = self.build()
        plan = result['candidates'][0]['official_sources']['source_plans'][0]
        plan['permission']['fetch'] = False
        with self.assertRaisesRegex(ValueError, 'decisions disagree'):
            validate_manifest(result)
        plan['permission'].update(fetch=True, public_contacts=False)
        with self.assertRaisesRegex(ValueError, 'decisions disagree'):
            validate_manifest(result)
        directory = self.directory/'blocked-contacts'
        write_batches(result, directory)
        self.assertEqual(read_json(directory/'source-ready-observations.json'), [])
        self.assertEqual(len(read_json(directory/'index.json')['excluded_observation_ids']), 1)


if __name__ == '__main__':
    unittest.main()
