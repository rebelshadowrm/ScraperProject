import unittest
import json
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

from common.identity import event_identity
from common.validation import is_future_event
from scrapers.ncs_fastpitch_scraper import NCSFastpitchScraper
from scrapers.pgf_scraper import PGFScraper


class ManualSourceChecks(unittest.TestCase):
    def test_ncs_source_explicit_year_matches_frozen_parser(self):
        baseline=json.loads((Path(__file__).parent/'fixtures/softball_manual_baseline.json').read_text())
        case=baseline['ncs_explicit_year']
        result=NCSFastpitchScraper(assumed_year=2026)._parse_details_page(BeautifulSoup(case['html'],'html.parser'))
        self.assertEqual(list(result),case['result'])

    def test_pgf_observed_encoded_ids_preserve_distinct_registrations(self):
        scraper=PGFScraper()
        html=(Path(__file__).parent/'fixtures/softball_pgf.html').read_text()
        links=scraper.parse_listing(html,scraper.DISCOVERY_URL)
        self.assertFalse(links.complete)
        self.assertEqual([scraper.get_event_identity(url) for url in links],['1439271','1439371'])
        self.assertNotEqual(event_identity(scraper,links[0]),event_identity(scraper,links[1]))
        result=scraper.inspect_detail_html(links[0],html)
        self.assertEqual(result['start'],'07/27/2026')
        self.assertEqual(result['fee_label'],'$1195.00')
        self.assertFalse(result['ingestion_ready'])
        self.assertFalse(is_future_event({'Start-date':result['start']},today=date(2026,10,19)))
        with self.assertRaises(ValueError):
            scraper.inspect_detail_html(links[0],html.replace('07/27/2026','July 27'))

    def test_pgf_malformed_ambiguous_or_foreign_ids_fail(self):
        scraper=PGFScraper()
        prefix='https://www.premiergirlsfastpitch.com/sam/bundles/ltd/server/index.php?'
        for url in [prefix,prefix+'regEventId=bad',prefix+'regEventId=MTQzOTI3MQ==&regEventId=MTQzOTM3MQ==',
                    prefix.replace('www.premiergirlsfastpitch.com','foreign.example')+'regEventId=MTQzOTI3MQ==']:
            with self.assertRaises(ValueError):
                scraper.get_event_identity(url)

    @staticmethod
    def ncs_soup(label='Oct 17-18'):
        return BeautifulSoup('<hgroup><h1 class="mv-sm">2027 Season Fixture</h1>'
            f'<h3 class="inline-block m0">{label}</h3></hgroup>','html.parser')

    def test_ncs_explicit_assumption_is_marked_and_source_year_wins(self):
        scraper=NCSFastpitchScraper(assumed_year=2026)
        _,start,end=scraper._parse_details_page(self.ncs_soup())
        self.assertEqual((start,end),('Oct 17 2026','Oct 18 2026'))
        self.assertTrue(scraper._date_resolution['assumed'])
        self.assertEqual(scraper._date_resolution['year'],2026)
        # An expired October event is not rolled into next year.
        self.assertFalse(is_future_event({'Start-date':start},today=date(2026,10,19)))
        _,start,end=scraper._parse_details_page(self.ncs_soup('Oct 17-18, 2027'))
        self.assertIn('2027',start)
        self.assertFalse(scraper._date_resolution['assumed'])

    def test_ncs_current_year_is_pinned_to_instance(self):
        with patch('scrapers.ncs_fastpitch_scraper.datetime') as clock:
            clock.now.side_effect=[datetime(2026,12,31),datetime(2027,1,1,tzinfo=timezone.utc)]
            scraper=NCSFastpitchScraper(assumed_year='current')
            _,start,_=scraper._parse_details_page(self.ncs_soup())
        self.assertIn('2026',start)
        self.assertEqual(scraper._date_resolution['basis'],'operator_current_calendar_year')

    def test_ncs_default_uses_active_season_and_december_rollover(self):
        with patch.dict('os.environ',{'SCRAPER_NCS_FASTPITCH_ASSUMED_YEAR':''}):
            result = NCSFastpitchScraper(collected_on=date(2026,10,25))._parse_details_page(self.ncs_soup())
            self.assertEqual(result[1:], ('Oct 17 2026', 'Oct 18 2026'))
        result = NCSFastpitchScraper(assumed_year=2026)._parse_details_page(self.ncs_soup('Dec 31-Jan 1'))
        self.assertEqual(result[1:], ('Dec 31 2026', 'Jan 01 2027'))
        for year in (True,'next','2026/27'):
            with self.assertRaises(ValueError):
                NCSFastpitchScraper(assumed_year=year)
