from datetime import date, timedelta
import unittest
from bs4 import BeautifulSoup

from common.ncs_season import resolve_dates
from scrapers.ncs_fastpitch_scraper import NCSFastpitchScraper


class NCSSeasonTests(unittest.TestCase):
    def test_every_collection_month_and_event_month_across_future_seasons(self):
        for year in (2026, 2027, 2032):
            for collected_month in range(1, 13):
                today = date(year, collected_month, 15)
                season = year if collected_month >= 10 else year - 1
                for event_month in range(1, 13):
                    with self.subTest(today=today, event_month=event_month):
                        label = date(2000, event_month, 12).strftime('%b 12-13')
                        start, end, facts = resolve_dates(label, collected_on=today)
                        self.assertEqual(start.year, season if event_month >= 10 else season + 1)
                        self.assertEqual(end, start + timedelta(days=1))
                        self.assertTrue(facts['inferred'])

    def test_every_calendar_month_boundary_pins_active_season(self):
        for month in range(1, 13):
            day = date(2027, month, 1)
            previous = day - timedelta(days=1)
            for today in (previous, day):
                start, _, _ = resolve_dates('Jan 5', collected_on=today)
                self.assertEqual(start.year, today.year + (today.month >= 10))

    def test_december_january_and_explicit_year_precedence(self):
        cases = [('Dec 31-Jan 2', (2026, 2027)), ('Dec 31 2030-Jan 2 2031', (2030, 2031)),
                 ('Dec 31-Jan 2, 2031', (2030, 2031)), ('Dec 31 2030-Jan 2', (2030, 2031)),
                 ('Oct 17-18, 2030', (2030, 2030))]
        for label, years in cases:
            start, end, facts = resolve_dates(label, collected_on=date(2026, 10, 25), override=2025, provider_season=2026)
            self.assertEqual((start.year, end.year), years)
            self.assertGreaterEqual(end, start)
            self.assertEqual(facts['inferred'], label == 'Dec 31-Jan 2')

    def test_provider_season_overrides_operator_and_collection(self):
        start, _, facts = resolve_dates('Feb 10-11', collected_on=date(2026, 10, 25),
            provider_season='2027-2028', override=2024, calendar_year=2020)
        self.assertEqual(start, date(2028, 2, 10))
        self.assertEqual(facts['basis'], 'provider_season')
        start, _, facts = resolve_dates('Oct 10-11', override='2024/2025')
        self.assertEqual(start.year, 2024)
        self.assertEqual(facts['basis'], 'operator_season')

    def test_parser_uses_published_season_and_retains_inference_metadata(self):
        soup = BeautifulSoup('<meta name="ncs-season" content="2027-2028"><hgroup>'
            '<h1 class="mv-sm">Next Season</h1><h3 class="inline-block m0">Jan 3-4</h3></hgroup>', 'html.parser')
        scraper = NCSFastpitchScraper(collected_on=date(2026, 10, 25))
        name, start, end = scraper._parse_details_page(soup)
        self.assertEqual((name, start, end), ('Next Season', 'Jan 03 2028', 'Jan 04 2028'))
        self.assertTrue(scraper._date_resolution['inferred'])

    def test_invalid_chronology_leap_days_and_bad_overrides(self):
        for label in ('Feb 30-31', 'Jan 5-3', 'Dec 31 2027-Jan 1 2027'):
            with self.assertRaises(ValueError):
                resolve_dates(label, collected_on=date(2026, 10, 25))
        start, _, _ = resolve_dates('Feb 29', provider_season='2027-2028')
        self.assertEqual(start, date(2028, 2, 29))
        start, end, _ = resolve_dates('Sep 30-Oct 1', collected_on=date(2026, 10, 25))
        self.assertEqual((start, end), (date(2027, 9, 30), date(2027, 10, 1)))
        for value in (True, 'next', '2026-2029'):
            with self.assertRaises(ValueError):
                resolve_dates('Jan 5', override=value)


if __name__ == '__main__':
    unittest.main()
