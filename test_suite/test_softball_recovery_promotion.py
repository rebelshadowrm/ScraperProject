import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock
from common.delivery import DeliveryStore
from scripts.promote_softball_recovery import prepare,apply,digest,state_digest
from test_suite.test_independent_delivery import entry,response,committed


class RecoveryPromotionTests(unittest.TestCase):
    def test_guarded_promotion_preserves_acknowledgements_and_sequences_without_sending(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);ledger=root/'events.json';candidate=root/'candidate.json';state=root/'website.sqlite3'
            data={'events':{'FixtureScraper|softball|42':entry('softball')}}
            ledger.write_text(json.dumps(data),encoding='utf-8')
            store=DeliveryStore(state);store.ingest(data)
            session=Mock();session.post.side_effect=lambda *a,**kw:response(committed(**kw))
            store.send('softball_connected','https://example.org/import','synthetic',session=session);store.close()
            fresh=copy.deepcopy(data);fresh['events']['FixtureScraper|softball|42']['event_data']['Tournament-name']='Recovered source title'
            candidate.write_text(json.dumps(fresh),encoding='utf-8')
            before=(digest(ledger),state_digest(state))
            plan=prepare(candidate=candidate,ledger=ledger,state=state)
            self.assertEqual((digest(ledger),state_digest(state)),before)
            with self.assertRaisesRegex(ValueError,'authorization'):apply(plan,evidence_dir=root/'not-authorized')
            self.assertEqual((digest(ledger),state_digest(state)),before)
            result=apply(plan,authorized=True,evidence_dir=root/'accepted')
            self.assertEqual(result['historical_acknowledged'],1);self.assertEqual(result['network_requests'],0)
            self.assertEqual(result['repeat_ingestion']['staged'],0)
            store=DeliveryStore(state)
            self.assertEqual(tuple(store.db.execute('select desired_sequence,delivered_sequence,status from deliveries').fetchone()),(2,1,'pending'))
            self.assertEqual(store.db.execute('select count(*) from delivery_receipts').fetchone()[0],1);store.close()
            with self.assertRaisesRegex(ValueError,'changed'):apply(plan,authorized=True,evidence_dir=root/'stale')

    def test_promotion_rejects_missing_history_and_changed_operator_flags(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);ledger=root/'events.json';candidate=root/'candidate.json';state=root/'website.sqlite3'
            data={'events':{'FixtureScraper|softball|42':entry('softball')}};ledger.write_text(json.dumps(data),encoding='utf-8')
            DeliveryStore(state).close();candidate.write_text('{"events":{}}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'delete historical'):prepare(candidate=candidate,ledger=ledger,state=state)
            data['events']['FixtureScraper|softball|42']['processed']=False;candidate.write_text(json.dumps(data),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'operator/export'):prepare(candidate=candidate,ledger=ledger,state=state)
