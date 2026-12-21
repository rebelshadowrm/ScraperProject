import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from common.softball_national import discover_state, discover_pgf
from common.storage import save_json_atomic
from scrapers.usa_fastpitch_scraper import USAFastpitchScraper
from scripts.acquire_softball_national import acquire
from scripts.adopt_softball_bundle import adopt
from common.delivery import DeliveryStore


def record(key, **extra):
    return dict(_key=str(key), sport="FP", starts="2099-10-20", ends="2099-10-21",
                location="Austin, TX", name="Future team event", **extra)


class NationalTests(unittest.TestCase):
    def test_dc_search_and_source_state_are_supported_without_guessing_other_tokens(self):
        from common.softball_rows import source_state
        from common.source_exclusions import SourceEventIncomplete
        scraper = USAFastpitchScraper()
        scraper.configure_search(state="DC", period="d|10|2026")
        self.assertEqual(scraper.discovery_filters["stateID"], "DC")
        self.assertEqual(source_state("DC"), "District of Columbia")
        self.assertEqual(source_state("District of Columbia"), "District of Columbia")
        with self.assertRaises(SourceEventIncomplete):
            source_state("ZZ")
    def test_pgf_full_pagination_and_failed_later_page_preserve_earlier_identities(self):
        from scrapers.pgf_scraper import PGFScraper
        def page(first, count):
            return [{"event": {"eventid": i}} for i in range(first, first + count)]
        with patch("common.softball_tournamentconnect.tc_read", side_effect=[page(1, 5), page(6, 2)]) as request:
            links = discover_pgf(PGFScraper())
        self.assertTrue(links.complete)
        self.assertEqual(len(links), 7)
        self.assertEqual(request.call_args_list[1].args[0]["offset"], 5)
        with patch("common.softball_tournamentconnect.tc_read", side_effect=[page(1, 5), TimeoutError()]):
            links = discover_pgf(PGFScraper())
        self.assertFalse(links.complete)
        self.assertEqual(len(links), 5)
        with patch("common.softball_tournamentconnect.tc_read", return_value=page(1, 5)):
            links = discover_pgf(PGFScraper(), max_pages=1)
        self.assertFalse(links.complete)
        self.assertEqual(len(links), 5)
    def test_adoption_uses_sqlite_backup_and_preserves_receipts_with_wal_open(self):
        from unittest.mock import Mock
        from test_suite.test_independent_delivery import entry, response, committed
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = root / "bundle"
            bundle.mkdir()
            data = {"events": {"FixtureScraper|softball|42": entry("softball")}}
            endpoint = "https://review.example.org/api/acquisition/events"
            save_json_atomic(data, bundle / "acquisition.json")
            save_json_atomic({"endpoint": endpoint, "destination": "softball_connected"}, bundle / "site-target.json")
            save_json_atomic({"status": "delivered"}, bundle / "delivery-report.json")
            source = DeliveryStore(bundle / "website.sqlite3")
            try:
                source.ingest(data)
                with self.assertRaisesRegex(ValueError, "does not confirm"):
                    adopt(bundle, root / "daily/events.json", root / "daily/website.sqlite3")
                self.assertFalse((root / "daily/website.sqlite3").exists())
                self.assertFalse((root / "daily/events.json").exists())
                session = Mock()
                session.post.side_effect = lambda *a, **kw: response(committed(**kw))
                source.send("softball_connected", endpoint, "fixture", session=session)
                before = source.summary()
                adopted = adopt(bundle, root / "daily/events.json", root / "daily/website.sqlite3")
                self.assertEqual(adopted["destinations"], before)
                self.assertEqual(source.summary(), before)
                copied = DeliveryStore(root / "daily/website.sqlite3")
                try:
                    self.assertEqual(copied.summary()["softball_connected"]["delivered"], 1)
                    self.assertEqual(copied.db.execute("select count(*) from attempts").fetchone()[0], 1)
                    copied.bind_target("softball_connected", endpoint)
                finally:
                    copied.close()
                with self.assertRaises(ValueError):
                    adopt(bundle, root / "daily/events.json", root / "daily/website.sqlite3")
            finally:
                source.close()

    def test_entire_state_feed_survives_sample_parser_limit_and_empty_is_success(self):
        scraper = USAFastpitchScraper()
        with patch("common.softball_national.fetch_listing", return_value=json.dumps([record(i) for i in range(1, 64)])):
            links = discover_state(scraper, "TX", today=date(2026, 10, 20))
        self.assertEqual(len(links), 63)
        self.assertTrue(links.complete)
        self.assertEqual(len(scraper.discovery_revisions), 63)
        with patch("common.softball_national.fetch_listing", return_value="[]"):
            links = discover_state(scraper, "TX")
        self.assertEqual(links, [])
        self.assertTrue(links.complete)

    def test_bad_location_and_date_are_held_without_losing_other_records(self):
        rows = [record(1), dict(record(2), location="TBD"), dict(record(3), starts="DATE TBD"),
                dict(record(4), starts="2001-01-01")]
        with patch("common.softball_national.fetch_listing", return_value=json.dumps(rows)):
            links = discover_state(USAFastpitchScraper(), "TX")
        self.assertEqual(len(links), 1)
        self.assertEqual(len(links.held), 2)
        self.assertFalse(links.complete)

    def test_state_failure_and_queued_provider_cannot_erase_checkpoint_or_claim_complete(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ledger = root / "events.json"
            key = "USAFastpitchScraper|softball|1"
            save_json_atomic({"events": {key: {"sport": "softball", "processed": True,
                "export_status": "exported", "excel_delivered_revision": "keep-me", "is_deleted": True}}}, ledger)
            def listing(url, **kwargs):
                if kwargs["json_body"]["stateID"] == "OK":
                    raise TimeoutError()
                return json.dumps([record(1), record(2)])
            def details(scraper, url):
                if url.endswith("/2"):
                    raise TimeoutError()
                scraper.source_details = {url: {"divisions": [{"label": "12uB", "entry_fee": 0}]}}
                return {"Tournament-name": "Future team event", "Start-date": "10/20/2099", "End-date": "10/21/2099",
                        "City": "Austin", "State-FullName": "Texas", "Website-url": url,
                        "Age-groups.1": "12u", "Entry-fee.1": "0"}
            registry = {"usa_fastpitch": USAFastpitchScraper, "unverified": USAFastpitchScraper}
            with patch("common.softball_national.fetch_listing", side_effect=listing), \
                    patch.object(USAFastpitchScraper, "extract_event_details", details):
                report = acquire(run_dir=root / "run", ledger=ledger, registry=registry, state_codes=["TX", "OK"])
            stored = json.loads(ledger.read_text())["events"][key]
            self.assertEqual(report["accepted"], 1)
            self.assertEqual(report["status"], "partial")
            self.assertEqual(report["providers"]["usa_fastpitch"]["states"]["OK"]["status"], "failed")
            self.assertEqual(report["providers"]["unverified"]["status"], "queued")
            self.assertTrue(stored["processed"])
            self.assertTrue(stored["is_deleted"])
            self.assertEqual(stored["excel_delivered_revision"], "keep-me")
            self.assertEqual(stored["export_status"], "exported")


if __name__ == "__main__":
    unittest.main()
