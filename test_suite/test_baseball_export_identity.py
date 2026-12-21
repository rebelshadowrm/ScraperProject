import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from common.baseball_export_identity import BaseballExportIndex
from common.config import OUTPUT_COLUMNS
from common.identity import event_identity
from common.json_utils import default_event_entry, load_events
from common.pull_options import PullOptions
from common.runner import process_location
from scrapers.topgun_scraper import TopGunScraper
from test_pull_recovery import FakeScraper, payload


class BaseballExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ledger = self.root / "events.json"
        self.scraper = FakeScraper()
        self.events = {"events": {}}
        self.failed = {"failed_events": []}

    def run_location(self, links, mode="incremental"):
        with patch.object(self.scraper, "collect_event_links", return_value=list(links)), \
                patch.object(self.scraper, "extract_event_details",
                             side_effect=lambda url, **kw: dict(links[url])) as extract:
            process_location(
                location_name="Texas", base_url="https://example.com", scraper=self.scraper,
                driver=None, events_data=self.events, failed_data=self.failed, output_columns=OUTPUT_COLUMNS,
                json_file=str(self.ledger), failed_events_file=str(self.root / "failed.json"),
                download_dir="", shutdown_check=lambda: False, output_base_folder=str(self.root / "Sheets"),
                scheduler_history_file=str(self.root / "history.json"), pull_options=PullOptions(mode),
            )
        self.events = load_events(self.ledger)
        return extract.call_count

    def rows(self):
        rows = []
        for path in (self.root / "Sheets").rglob("*.xlsx"):
            book = load_workbook(path, read_only=True)
            try:
                rows.extend(row for row in book.active.iter_rows(min_row=3, values_only=True) if row[0])
            finally:
                book.close()
        return rows

    def test_redirects_to_exported_pages_survive_restart_without_false_receipts(self):
        links = {}
        for old, new, event in [(26871, 27676, 174844), (26749, 27682, 174294), (26868, 27679, 174836)]:
            group = "https://www.perfectgame.org/Schedule/GroupedEvents.aspx?gid="
            public = f"https://www.perfectgame.org/Events/Default.aspx?event={event}"
            old_url = group + str(old)
            entry = default_event_entry(url=old_url, location="Maryland", scraper="FakeScraper")
            entry.update(processed=True, export_status="exported", event_data=payload(public))
            self.events["events"][event_identity(self.scraper, old_url)] = entry
            links[group + str(new)] = payload(public, "Changed name")
        self.assertEqual(self.run_location(links), 3)
        self.assertEqual(self.rows(), [])
        for link, data in links.items():
            alias = self.events["events"][event_identity(self.scraper, link)]
            self.assertTrue(alias["processed"])
            self.assertEqual(alias["export_status"], "duplicate")
            self.assertNotIn("excel_delivered_revision", alias)
            owner = self.events["events"][alias["duplicate_of"]]
            self.assertEqual(owner["event_data"]["Website-url"], data["Website-url"])
            self.assertEqual(owner["event_data"]["Tournament-name"], "Tournament")
        self.assertEqual(self.run_location(links), 0)

    def test_changed_slug_or_date_with_published_id(self):
        for base in ["https://playncs.com/baseball/Events/Details/",
                     "https://www.game7baseball.com/baseball/Events/Details/",
                     "https://www.grandslamtournaments.com/baseball/Events/Details/",
                     "https://ripkenaberdeen.leagueapps.com/tournaments/"]:
            sep = "-" if "leagueapps" in base else "/"
            index = BaseballExportIndex(self.scraper, {})
            index.claim("old", payload(base + "1334" + sep + "old"))
            changed = payload(base + "1334" + sep + "new")
            changed["Start-date"] = "01/02/2099"
            self.assertEqual(index.claim("new", changed), "old")
            self.assertIsNone(index.claim("different", payload(base + "1335" + sep + "new")))

    def test_same_batch_and_failed_write_only_replay_one_original_row(self):
        links = {"https://example.com/listing/a": payload("https://EXAMPLE.com/Detail/"),
                 "https://example.com/listing/b": payload("https://example.com/Detail", "Correction")}
        with patch("common.batch_runner.append_rows_to_template", side_effect=PermissionError("locked")):
            self.run_location(links)
        entries = self.events["events"]
        self.assertCountEqual([e["export_status"] for e in entries.values()], ["pending", "duplicate"])
        self.assertTrue(all("excel_delivered_revision" not in e for e in entries.values()))
        self.assertEqual(self.run_location(links), 0)
        self.assertEqual([row[0] for row in self.rows()], ["Tournament"])
        self.assertEqual(self.failed["failed_events"], [])

    def test_scope_and_provider_boundaries(self):
        page = "https://example.com/Public"
        for changes in [dict(sport="softball"), dict(scraper="DifferentScraper"),
                        dict(export_status="filtered"), dict(export_status="expired"),
                        dict(export_status=""), dict(event_data=None)]:
            prior = dict(scraper="FakeScraper", export_status="exported", event_data=payload(page))
            prior.update(changes)
            index = BaseballExportIndex(self.scraper, {"old": prior})
            self.assertIsNone(index.claim("new", payload(page)), changes)

    def test_distinct_pages_seasons_fragments_and_groups(self):
        index = BaseballExportIndex(self.scraper, {})
        for i, url in enumerate(["https://example.com/Case", "https://example.com/case",
                                 "https://example.com/page?q=A", "https://example.com/page?q=a",
                                 "https://example.com/store#event?eventid=1",
                                 "https://example.com/store#event?eventid=2",
                                 "https://www.perfectgame.org/Events/Default.aspx?event=123",
                                 "https://www.perfectgame.org/Schedule/GroupedEvents.aspx?gid=123"]):
            self.assertIsNone(index.claim(str(i), payload(url)))
        other_year = payload("https://example.com/Case")
        other_year.update({"Start-date": "01/01/2100", "End-date": "01/02/2100"})
        self.assertIsNone(index.claim("later", other_year))

    def test_topgun_filter_can_show_two_tournaments(self):
        self.scraper = TopGunScraper()
        self.addCleanup(self.scraper.session.close)
        page = "https://topgunstats.com/tournaments?locations=1"
        self.run_location({page + "#tournament=1": payload(page, "A"),
                           page + "#tournament=2": payload(page, "B")})
        self.assertCountEqual([r[0] for r in self.rows()], ["A", "B"])

    def test_requested_snapshot_still_refreshes_previously_exported_page(self):
        page = "https://example.com/event/1"
        self.run_location({page: payload(page)})
        self.run_location({"https://example.com/alias": payload(page, "Fresh")}, mode="snapshot")
        self.assertEqual([r[0] for r in self.rows()], ["Fresh"])
