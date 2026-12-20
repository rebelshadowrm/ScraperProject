import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup
from common.softball_access import require_access, ProviderAccessError
from common.softball_transport import source_transport
from common.softball_existing_national import discover_existing, BrowserBudget
from common.softball_national import NATIONAL_STRATEGIES
from common.config import OUTPUT_COLUMNS
from common.delivery import DeliveryStore
from common.json_utils import load_events
from scripts.acquire_softball_national import acquire
from scrapers.ncs_fastpitch_scraper import NCSFastpitchScraper
from scrapers.topgun_fastpitch_scraper import TopGunFastpitchScraper
from test_suite.test_softball_acquisition import FixtureDriver


def feed():
    base = dict(SportID=2, LocationID=5, TournamentTypeID=7, TournamentName='Fixture Fastpitch',
        StartDate='2099-10-20', EndDate='2099-10-21', FullName='Fixture Contact', Email='fixture@example.test',
        CellPhone='5125550100', GameGuarantee=3,
        TFeeObj=json.dumps([{'Fee': 0, 'AgeGroups': ['12U B']}, {'Fee': 450, 'AgeGroups': ['14U A']}]),
        TExtraFeesArr=json.dumps([{'description': 'Team Admin Fee', 'amount': 200, 'sequence': 1}]),
        TComplexArr=json.dumps([{'name': 'Fixture Park', 'location': '100 Main St, Irving, TX 75060'}]))
    return [dict(base, TournamentID=i) for i in range(1, 33)] + [dict(base, TournamentID=999, SportID=1)]


def fixture_fetch(url, **kwargs):
    if 'tournament-filter-data' in url:
        return json.dumps({'locations': [{'LocationID': 5, 'CityState': 'Irving, TX'}],
            'types': [{'TournamentTypeID': 7, 'TournamentTypeName': 'Qualifier'}]})
    return json.dumps(feed())


class FixtureBrowser(FixtureDriver):
    def __init__(self):
        super().__init__()
        self.closed = False

    def get(self, url):
        if 'countryState=US-CA' in url:
            raise RuntimeError('fixture state failure')
        super().get(url)

    def quit(self):
        self.closed = True


class ExistingNationalTests(unittest.TestCase):
    def setUp(self):
        guard = patch('requests.sessions.Session.request', side_effect=AssertionError('Offline test attempted network'))
        guard.start()
        self.addCleanup(guard.stop)

    def test_enabled_integration_still_requires_permission(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'provider.json'
            with patch.dict(os.environ, {'SCRAPER_PROVIDER_CONFIG': str(path),
                'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE': ''}):
                for settings, kind in [({'enabled': False}, 'locally_disabled'),
                                       ({'enabled': 'yes'}, 'configuration_invalid')]:
                    path.write_text(json.dumps({'version': 1, 'providers': {'ncs_fastpitch': settings}}))
                    with self.assertRaises(ProviderAccessError) as result:
                        require_access('ncs_fastpitch')
                    self.assertEqual(result.exception.kind, kind)
                settings = {'enabled': True}
                path.write_text(json.dumps({'version': 1, 'providers': {'ncs_fastpitch': settings}}))
                record = Path(temp) / 'permission.txt'
                for value in ('', '   ', 'fixture authorization'):
                    record.write_text(value)
                    with patch.dict(os.environ, {'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE': str(record)}):
                        if value.strip():
                            self.assertTrue(require_access('ncs_fastpitch')['enabled'])
                        else:
                            with self.assertRaises(ProviderAccessError) as result:
                                require_access('ncs_fastpitch')
                            self.assertEqual(result.exception.kind, 'permission_required')
                path.write_text('invalid JSON')
                with self.assertRaises(ProviderAccessError) as result:
                    require_access('ncs_fastpitch')
                self.assertEqual(result.exception.kind, 'configuration_invalid')

    def test_permission_files_cannot_enable_an_integration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            unrelated = root / 'unrelated.json'
            unrelated.write_text('{}')
            with patch.dict(os.environ, {'SCRAPER_PROVIDER_CONFIG': str(root / 'absent.json'),
                    'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE': str(unrelated),
                    'SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE': str(unrelated)}):
                for provider in ('ncs_fastpitch', 'topgun_sports'):
                    with self.assertRaises(ProviderAccessError) as result:
                        require_access(provider)
                    self.assertEqual(result.exception.kind, 'locally_disabled')

    def test_national_registry_and_gates_do_not_start_network_or_browser(self):
        self.assertIn('ncs_fastpitch', NATIONAL_STRATEGIES)
        self.assertIn('topgun_sports', NATIONAL_STRATEGIES)
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            'SCRAPER_PROVIDER_CONFIG': str(Path(temp) / 'absent.json'),
            'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE': '', 'SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE': ''}):
            with source_transport(offline=True):
                result = acquire(run_dir=Path(temp) / 'run', ledger=Path(temp) / 'events.json',
                    registry={'ncs_fastpitch': NCSFastpitchScraper, 'topgun_sports': TopGunFastpitchScraper},
                    driver_factory=lambda: self.fail('Blocked collector started browser'), state_codes=['TX'])
            for provider in result['providers'].values():
                self.assertEqual(provider['status'], 'disabled')
                self.assertEqual(provider['restriction_kind'], 'locally_disabled')
                self.assertEqual(provider['transport']['network_requests'], 0)

    def test_real_parsers_acquire_export_restart_and_keep_provider_failures_independent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            driver = FixtureBrowser()
            registry = {'ncs_fastpitch': NCSFastpitchScraper, 'topgun_sports': TopGunFastpitchScraper}
            config = root / 'providers.json'
            config.write_text(json.dumps({'version': 1, 'providers': {
                'ncs_fastpitch': {'enabled': True}, 'topgun_sports': {'enabled': True}}}))
            record = root / 'permission.txt'
            record.write_text('offline fixture only')
            with patch.dict(os.environ, {'SCRAPER_PROVIDER_CONFIG': str(config),
                    'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE': str(record),
                    'SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE': str(record)}), \
                    source_transport(fixture_fetch):
                result = acquire(run_dir=root / 'run1', ledger=root / 'events.json', registry=registry,
                    state_codes=['CA', 'TX'], driver_factory=lambda: driver)
                self.assertEqual(result['providers']['ncs_fastpitch']['states']['CA']['status'], 'failed')
                self.assertEqual(result['providers']['ncs_fastpitch']['states']['TX']['accepted'], 1)
                self.assertEqual(result['providers']['topgun_sports']['states']['TX']['accepted'], 32)
                self.assertTrue(driver.closed)
                repeated = acquire(run_dir=root / 'run2', ledger=root / 'events.json', registry=registry,
                    state_codes=['TX'], driver_factory=FixtureBrowser)
                self.assertEqual(repeated['accepted'], 0)
                self.assertEqual(repeated['unchanged'], 33)
            data = load_events(root / 'events.json')
            self.assertEqual(len(data['events']), 33)
            for e in data['events'].values():
                self.assertEqual(e['sport'], 'softball')
                self.assertTrue(e['source_details']['directorName'])
                self.assertTrue(e['event_data']['Email'])
                self.assertTrue(e['source_details'].get('site_locations'))
            top = data['events']['TopGunFastpitchScraper|softball|tournament=1']
            self.assertEqual(top['event_data']['Entry-fee.1'], '0')
            self.assertEqual(top['event_data']['Entry-fee.2'], '450')
            self.assertEqual(top['source_details']['source_event_type'], 'Qualifier')
            self.assertEqual(top['source_details']['extra_fees'][0]['amount'], 200)
            store = DeliveryStore(root / 'outbox.sqlite3')
            try:
                self.assertEqual(store.ingest(data)['staged'], 33)
                self.assertEqual(store.ingest(data)['staged'], 0)
                store.export('softball_connected', root / 'export.json')
                exported = json.loads((root / 'export.json').read_text())['events']
                self.assertEqual(len(exported), 33)
                self.assertTrue(all(len(e['fields']) == 56 for e in exported))
                self.assertEqual(set(exported[0]['fields']), set(OUTPUT_COLUMNS))
                self.assertFalse(store.pending('baseball_connected'))
            finally:
                store.close()

    def test_ncs_pagination_repetition_and_navigation_budgets_are_partial(self):
        class Pages(FixtureBrowser):
            def get(self, url):
                super().get(url)
                self.page_source += '<ul class="pagination"><li class="next"><a href="?page=2">Next</a></li></ul>'
        with patch.object(NCSFastpitchScraper, 'require_permission'):
            scraper = NCSFastpitchScraper()
            links = discover_existing('ncs_fastpitch', scraper, 'TX', Pages(), max_pages=1)
            self.assertFalse(links.complete)
            self.assertEqual(len(links), 1)
            driver = BrowserBudget(Pages(), None, limit=1)
            driver.get('https://www.playncs.com/fastpitch/Events?countryState=US-TX')
            with self.assertRaisesRegex(RuntimeError, 'budget'):
                driver.get('https://www.playncs.com/fastpitch/Events?countryState=US-TX&page=2')

    def test_ncs_published_guarantee_classification_and_page_registration_action(self):
        class Fields(FixtureBrowser):
            def get(self, url):
                super().get(url)
                if '/Details/' in url:
                    self.page_source = self.page_source.replace('Fastpitch Classic', 'Fixture 4GG Classic').replace(
                        '</hgroup>', '<h4 class="stature">Tournament</h4><h4 class="mv-sm">DOUBLE POINTS QUALIFIER</h4></hgroup>')
                    self.page_source += '<a href="javascript:void(0)" disabled>Register Now</a>'
        with patch.object(NCSFastpitchScraper, 'require_permission'):
            scraper = NCSFastpitchScraper()
            url = 'https://www.playncs.com/fastpitch/Events/Details/42/classic'
            row = scraper.extract_event_details(url, Fields())
            self.assertEqual(row['Guaranteed-games'], '4')
            self.assertEqual(scraper.source_details[url]['source_event_classification'], 'DOUBLE POINTS QUALIFIER')
            self.assertIsNone(scraper.source_details[url]['registration']['direct_url'])
            self.assertFalse(scraper.source_details[url]['registration']['action_available'])

    def test_ncs_excludes_published_leagues_and_camps_before_other_detail_reads(self):
        from common.source_exclusions import SourceEventOutOfScope
        class NonTournament(FixtureBrowser):
            kind = 'League'
            def get(self, url):
                self.urls = getattr(self, 'urls', []) + [url]
                super().get(url)
                self.page_source = self.page_source.replace('</hgroup>', f'<h4 class="stature">{self.kind}</h4></hgroup>')
        with patch.object(NCSFastpitchScraper, 'require_permission'):
            for kind in ('League', 'Camps and Clinics'):
                browser = NonTournament()
                browser.kind = kind
                with self.assertRaises(SourceEventOutOfScope):
                    NCSFastpitchScraper().extract_event_details('https://www.playncs.com/fastpitch/Events/Details/42/event', browser)
                self.assertEqual(len(browser.urls), 1)

    def test_team_tournament_mentioning_umpires_survives_only_softball_filter(self):
        from scrapers.topgun_scraper import TopGunScraper
        source = feed()[0]
        rows = [dict(source, TournamentID=1, TournamentName='DUNK THE UMP EVENT---DUNK THE UMPIRES IN OUR DUNKING BOOTH'),
                dict(source, TournamentID=2, TournamentName='UMPIRE SPRING TRAINING EVENT--GET READY FOR THE NEW SEASON')]
        for cls, expected in ((TopGunFastpitchScraper, 1), (TopGunScraper, 0)):
            scraper = cls()
            try:
                scraper._filter_loaded = True
                scraper._state_to_location_ids = {'TX': [5]}
                scraper._type_id_to_name = {7: 'Team'}
                scraper._tournaments_cache = rows
                with patch.object(TopGunFastpitchScraper, 'require_permission'):
                    links = scraper.collect_event_links(None, 'https://topgunstats.com/tournaments?state=TX&sport=2')
                self.assertEqual(len(links), expected)
            finally:
                scraper.close()

    def test_local_block_and_remote_forbidden_have_separate_outcomes(self):
        import requests
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(NCSFastpitchScraper, 'require_permission', side_effect=ProviderAccessError('locally_disabled', 'disabled locally')), \
                patch.object(TopGunFastpitchScraper, 'require_permission'), source_transport(fixture_fetch):
            root = Path(temp)
            report = acquire(run_dir=root / 'first', ledger=root / 'events.json', state_codes=['TX'],
                registry={'ncs_fastpitch': NCSFastpitchScraper, 'topgun_sports': TopGunFastpitchScraper})
            self.assertEqual(report['providers']['ncs_fastpitch']['status'], 'disabled')
            self.assertEqual(report['providers']['topgun_sports']['states']['TX']['accepted'], 32)
            response = requests.Response()
            response.status_code = 403
            with source_transport(lambda *a, **kw: (_ for _ in ()).throw(requests.HTTPError(response=response))):
                report = acquire(run_dir=root / 'second', ledger=root / 'events.json', state_codes=['TX'],
                    registry={'topgun_sports': TopGunFastpitchScraper})
            state = report['providers']['topgun_sports']['states']['TX']
            self.assertEqual(state['failure_kind'], 'http_forbidden')
            self.assertEqual(state['http_status'], 403)
            self.assertEqual(len(load_events(root / 'events.json')['events']), 32)

    def test_interruption_reuses_event_checkpoints_and_changed_source_refreshes(self):
        class InterruptedTopGun(TopGunFastpitchScraper):
            interrupted = False
            def extract_event_details(self, url, *args, **kwargs):
                if url.endswith('tournament=2') and not type(self).interrupted:
                    type(self).interrupted = True
                    raise KeyboardInterrupt('fixture interruption')
                return super().extract_event_details(url, *args, **kwargs)
        with tempfile.TemporaryDirectory() as temp, patch.object(InterruptedTopGun, 'require_permission'), source_transport(fixture_fetch):
            root = Path(temp)
            args = dict(ledger=root / 'events.json', state_codes=['TX'], registry={'topgun_sports': InterruptedTopGun})
            with self.assertRaises(KeyboardInterrupt):
                acquire(run_dir=root / 'interrupted', **args)
            self.assertEqual(len(load_events(root / 'events.json')['events']), 1)
            resumed = acquire(run_dir=root / 'resumed', **args)
            self.assertEqual((resumed['accepted'], resumed['unchanged']), (31, 1))
            def changed(url, **kwargs):
                if 'tournament-filter-data' in url:
                    return fixture_fetch(url, **kwargs)
                return json.dumps([dict(record, Notes='updated published note') for record in feed()])
            with source_transport(changed):
                refreshed = acquire(run_dir=root / 'changed', **args)
            self.assertEqual(refreshed['accepted'], 32)
            self.assertEqual(len(load_events(root / 'events.json')['events']), 32)


if __name__ == '__main__':
    unittest.main()
