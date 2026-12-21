import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from common.delivery import DeliveryStore
from scripts.audit_softball_coverage import audit
from test_suite.test_independent_delivery import entry


class CoverageAuditTests(unittest.TestCase):
    def test_counts_pending_separately_without_mutating_source_or_outbox(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            event = entry('softball')
            event.update(scraper='USASoftballScraper',source_event_id='42')
            ledger = root/'events.json'
            ledger.write_text(json.dumps({'events':{'USASoftballScraper|softball|42':event}}),encoding='utf-8')
            store = DeliveryStore(root/'website.sqlite3')
            store.ingest(json.loads(ledger.read_text(encoding='utf-8')))
            store.close()
            paths = [ledger,root/'website.sqlite3']
            before = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
            evidence=root/'worker.json'
            evidence.write_text(json.dumps({'provider':'usa_softball','phase':'isolated_detail_prefetch','network_requests':692}),encoding='utf-8')
            report = audit(ledger=ledger,outbox=paths[1],transport_reports=[evidence,evidence])
            self.assertEqual(report['totals']['stored'],1)
            self.assertEqual(report['providers']['usa_softball']['delivery'],{'pending':1})
            self.assertIsNone(report['providers']['ncs_fastpitch']['source_inventory'])
            self.assertEqual(len(report['providers']['usa_softball']['supplemental_transport']),1)
            self.assertEqual(report['providers']['usa_softball']['supplemental_transport'][0]['network_requests'],692)
            self.assertEqual([hashlib.sha256(path.read_bytes()).hexdigest() for path in paths],before)

    def test_queued_inventory_is_unknown_and_a_captured_empty_state_is_zero(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'ledger.json').write_text('{"events":{}}',encoding='utf-8')
            store = DeliveryStore(root/'website.sqlite3')
            store.close()
            manifest = {'providers':{'ncs_fastpitch':{'status':'queued'},'usa_softball':{
                'status':'complete','states':{'TX':{'status':'complete','discovered':0,'accepted':0}}}}}
            (root/'usa_softball').mkdir()
            (root/'usa_softball/TX.json').write_text('[]',encoding='utf-8')
            (root/'acquisition.json').write_text(json.dumps(manifest),encoding='utf-8')
            previous = {'providers':{'ncs_fastpitch':{'status':'complete','states':{
                'US':{'status':'complete','source_total':12,'discovered':12}}}}}
            (root/'previous.json').write_text(json.dumps(previous),encoding='utf-8')
            report = audit(ledger=root/'ledger.json',outbox=root/'website.sqlite3',
                           manifests=[root/'previous.json',root/'acquisition.json'])
            self.assertIsNone(report['providers']['ncs_fastpitch']['source_inventory'])
            self.assertIsNone(report['providers']['ncs_fastpitch']['runs'][-1]['discovered'])
            self.assertIsNone(report['providers']['ncs_fastpitch']['runs'][-1]['source_response_records'])
            self.assertEqual(report['providers']['usa_softball']['runs'][0]['source_response_records'],0)


if __name__=='__main__':
    unittest.main()
