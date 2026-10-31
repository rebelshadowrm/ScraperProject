import copy
import json
import tempfile
import unittest
from pathlib import Path

from common.organizer_contract import digest, envelope, validate_envelope, validate_plan
from common.organizer_profile_contract import normalize_profile_group, official_social_label
from common.organizer_refresh import refresh
from common.organizer_delivery import deliver
from common.organizer_source import Fetcher
from common.organizer_store import OrganizerStore
import test_organizer_profile_proposals as proposal_fixtures


def group_fixture():
    return normalize_profile_group(dict(contacts=[dict(name='Pat Café 🥎', role='Office coordinator',
        email='office@example.test', phone='555-555-0100', sourceUrl='https://official.example.test/about')],
        socialLinks=[dict(label='Facebook', url='https://www.facebook.com/fixture-association')],
        sourceLinks=[dict(label='Contact', url='https://official.example.test/help/contact?team=softball')]))


class V2Tests(unittest.TestCase):
    def test_shared_v2_canonical_fixture_and_catalog_parity(self):
        fixture = json.loads(Path('test_suite/fixtures/organizer_observation_v2.json').read_text(encoding='utf-8'))
        validate_envelope(fixture)
        self.assertEqual(fixture['schema_version'], 2)
        for item in json.loads(Path('test_suite/fixtures/organizer_social_catalog.json').read_text()):
            self.assertEqual(official_social_label(item['url']), item['label'])

    def test_empty_removals_unsupported_keys_and_ambiguous_contacts_are_rejected(self):
        for value in ({'contacts': []}, {'socialLinks': []}, {'name': 'Other organization'},
                      {'sourceLinks': [{'label': 'Contact', 'url': 'file:///contact'}]},
                      {'contacts': [{'role': 'Director', 'sourceUrl': 'https://official.example.test/about'}]},
                      {'socialLinks': [{'label': 'Facebook', 'url': 'https://facebook.com.evil.test/profile'}]}):
            with self.assertRaises(ValueError):
                normalize_profile_group(value)
        fixture = group_fixture()
        duplicate = dict(fixture['contacts'][0]); duplicate.pop('phone')
        fixture['contacts'].append(duplicate)
        with self.assertRaises(ValueError):
            normalize_profile_group(fixture)

    def test_explicit_v2_fetch_emit_and_v1_delivery_gate(self):
        recipe = proposal_fixtures.ProposalTests(); recipe.setUp()
        p = copy.deepcopy(recipe.plan)
        p['pages'] = [dict(recipe.page, rules={'description': {'selector': 'h1'}})]
        p['observation_version'] = 2
        p['permission']['public_contacts'] = True
        p['authority']['profileDetails'] = 'automatic'
        with tempfile.TemporaryDirectory() as directory:
            store = OrganizerStore(Path(directory) / 'state.sqlite3')
            try:
                store.register([p])
                def request(url, headers, timeout):
                    return (200, {}, b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200, {'content-type': 'text/html'}, proposal_fixtures.HTML.encode())
                fetcher = Fetcher(store, request=request); fetcher.domain_delay = 0
                report = refresh(store, dry_run=False, fetcher=fetcher)
                self.assertEqual(report['failed'], 0)
                item = validate_envelope(json.loads(store.pending()[0]['envelope']))
                self.assertTrue(item['idempotency_key'].startswith('organizer-v2:'))
                group = next(fact for fact in item['field_candidates'] if fact['field_key'] == 'profileDetails')['value']
                self.assertEqual(group['contacts'][0]['role'], 'Office coordinator')
                self.assertEqual(group['sourceLinks'][0]['label'], 'Contact')
                self.assertEqual(deliver(store, {'protocol': 'organizer_observation.v1'}, dry_run=True)['disabled'], 1)
                self.assertEqual(store.request_refresh(p['destination'], p['sport'], dict(organizer_id=p['organizer_id'],
                    source_id=p['source_id'], field_key='profileDetails', requested_at='2026-10-30T19:00:00Z')), 'queued')
                legacy = copy.deepcopy(p); legacy.pop('observation_version')
                store.register([legacy])
                self.assertEqual(store.request_refresh(p['destination'], p['sport'], dict(organizer_id=p['organizer_id'],
                    source_id=p['source_id'], field_key='profileDetails', requested_at='2026-10-30T20:00:00Z')), 'review_missing_recipe')
            finally:
                store.close()

    def test_v2_group_requires_one_explicit_evidence_page_per_source_mapping(self):
        recipe = proposal_fixtures.ProposalTests(); recipe.setUp()
        p = copy.deepcopy(recipe.plan)
        p['observation_version'] = 2
        p['pages'] = [recipe.page, dict(recipe.page, url='https://official.example.test/contact')]
        with self.assertRaises(ValueError):
            validate_plan(p)

    def test_contact_permission_and_failed_group_recipe_preserve_group_while_scalar_progresses(self):
        for failed_recipe in (False, True):
            recipe = proposal_fixtures.ProposalTests(); recipe.setUp()
            p = copy.deepcopy(recipe.plan)
            p['pages'] = [dict(recipe.page, rules={'description': {'selector': 'h1'}})]
            p['observation_version'] = 2
            p['current']['profileDetails'] = group_fixture()
            p['authority']['profileDetails'] = 'automatic'
            p['permission']['public_contacts'] = failed_recipe
            if failed_recipe:
                p['pages'][0]['review_rules']['contacts']['fields']['role']['selector'] = '.missing-role'
            with tempfile.TemporaryDirectory() as directory:
                store = OrganizerStore(Path(directory) / 'state.sqlite3')
                try:
                    store.register([p])
                    def request(url, headers, timeout):
                        return (200, {}, b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200, {'content-type': 'text/html'}, proposal_fixtures.HTML.encode())
                    fetcher = Fetcher(store, request=request); fetcher.domain_delay = 0
                    report = refresh(store, dry_run=False, fetcher=fetcher)
                    item = json.loads(store.pending()[0]['envelope'])
                    self.assertEqual([fact['field_key'] for fact in item['field_candidates']], ['description','profileDetails'])
                    group=next(fact['value'] for fact in item['field_candidates'] if fact['field_key']=='profileDetails')
                    self.assertNotIn('contacts',group)
                    self.assertTrue(group.get('sourceLinks'))
                    if failed_recipe: self.assertTrue(report['proposal_holds'])
                    self.assertEqual(p['current']['profileDetails'], group_fixture())
                finally:
                    store.close()


if __name__ == '__main__':
    unittest.main()
