import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from common.delivery import DeliveryStore
from common.softball_fields import export_fields
from common.config import OUTPUT_COLUMNS
from test_suite.test_independent_delivery import entry


class SoftballFieldExportTests(unittest.TestCase):
    def test_contact_fallback_and_explicit_precedence_without_mutation(self):
        row = {'Contact-name': 'Published Contact', 'Email': 'event@example.test', 'Phone-number': '5125550100'}
        original = deepcopy(row)
        mapped, details = export_fields(row, {})
        self.assertEqual(details['directorName'], 'Published Contact')
        self.assertEqual(mapped, row)
        self.assertEqual(row, original)
        self.assertEqual(export_fields(row, {'directorName': 'Explicit Director'})[1]['directorName'], 'Explicit Director')
        self.assertNotIn('directorName', export_fields({}, {})[1])

    def test_only_exact_legacy_classes_are_projected_and_existing_values_survive(self):
        metadata = {'divisions': [{'competition_class': v} for v in ('B', 'A', 'Gold', 'Open', 'Open', 'Tournament Entry', '-', 'D3')]}
        row, details = export_fields({'Competition-level.1': 'AA'}, metadata)
        self.assertEqual([row[f'Competition-level.{i}'] for i in range(1, 5)], ['AA', 'A', 'Open', 'D3'])
        self.assertEqual(metadata, details)
        self.assertEqual(export_fields(row, details), (row, details))

    def test_delivery_backfill_keeps_schema_identity_and_receipts(self):
        from contextlib import closing
        with tempfile.TemporaryDirectory() as temp, closing(DeliveryStore(Path(temp) / 'outbox.sqlite3')) as store:
            key = 'FixtureScraper|softball|42'
            softball = entry('softball')
            softball['event_data'].update({'Contact-name': 'Published Contact', 'Email': 'event@example.test', 'Phone-number': '5125550100'})
            softball['source_details'] = {'divisions': [{'competition_class': 'A'}, {'competition_class': 'B'}]}
            before = deepcopy(softball)
            result = store.ingest({'events': {key: softball, 'FixtureScraper|42': entry()}})
            self.assertEqual(result['staged'], 2)
            body = store.envelope(store.pending('softball_connected')[0])
            self.assertEqual(body['source_details']['directorName'], 'Published Contact')
            self.assertEqual(body['fields']['Competition-level.1'], 'A')
            self.assertEqual(set(body['fields']), set(OUTPUT_COLUMNS))
            self.assertEqual(len(body['fields']), 56)
            self.assertEqual(softball, before)
            self.assertEqual(store.ingest({'events': {key: softball}})['staged'], 0)
            baseball = json.loads(store.pending('baseball_connected')[0]['payload'])
            self.assertEqual(baseball['source_details'], {})
            self.assertEqual(len(store.history(key)), 1)

    def test_saved_field_recovery_preserves_dates_fees_and_acknowledgements(self):
        from contextlib import closing
        from unittest.mock import Mock
        from scripts.recover_softball_fields import ROOT, recover
        from test_suite.test_independent_delivery import response, committed
        (ROOT / 'Tests').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT / 'Tests') as temp:
            root = Path(temp)
            key = 'PGSoftballScraper|softball|42'
            event = entry('softball', provider='PGSoftballScraper')
            url = 'https://www.perfectgame.org/Events/Default.aspx?event=42'
            event['url'] = url
            event['event_data'].update({'Contact-name': 'Published Contact', 'Email': 'event@example.test'})
            event['source_details'] = {'divisions': [{'label': '12U', 'entry_fee': '450'}]}
            ledger = {'events': {key: event}}
            path = root / 'events.json'
            path.write_text(json.dumps(ledger))
            original = path.read_bytes()
            with closing(DeliveryStore(root / 'website.sqlite3')) as store:
                store.ingest(ledger)
                session = Mock()
                session.post.side_effect = lambda *a, **kw: response(committed(**kw))
                store.send('softball_connected', 'https://example.org/import', 'test-token', session=session)
            captures = root / 'captures'
            captures.mkdir()
            (captures / 'event.json').write_text(json.dumps({'url': url}))
            (captures / 'event.txt').write_text('''<span id="x_fvEventContact_lblDirectorName">Explicit Director</span>
                <a id="x_rptDivisions_hlDivisions_0" href="/Events/Default.aspx?event=42">12U (A)</a>''')
            result = recover(ledger=path, outbox=root / 'website.sqlite3', output=root / 'recovered', capture_dirs=[captures])
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(result['inventory_after'], 1)
            self.assertEqual(result['repeat_ingestion']['staged'], 0)
            self.assertEqual(result['receipts_preserved'], 1)
            self.assertEqual(result['acknowledged_preserved'], 1)
            recovered = json.loads((root / 'recovered/events.json').read_text())['events'][key]
            self.assertEqual(recovered['event_data']['Start-date'], event['event_data']['Start-date'])
            self.assertEqual(recovered['event_data']['Entry-fee.1'], '$450')
            self.assertEqual(recovered['event_data']['Contact-name'], 'Published Contact')
            self.assertEqual(recovered['source_details']['directorName'], 'Explicit Director')
            self.assertEqual(recovered['event_data']['Competition-level.1'], 'A')


if __name__ == '__main__':
    unittest.main()
