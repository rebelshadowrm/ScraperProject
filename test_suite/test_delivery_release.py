import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from common.delivery import DeliveryStore
from common.delivery_release import prepare, send, observe
from test_suite.test_independent_delivery import entry, response, committed


class DeliveryReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.state=self.root/'outbox.sqlite3'
        self.endpoint='https://review.example.test/api/acquisition/events'
        self.store=DeliveryStore(self.state);self.addCleanup(self.store.close)
        ledger={'events':{f'FixtureScraper|softball|{i}':entry('softball') for i in range(6)}}
        self.store.ingest(ledger);self.store.bind_target('softball_connected',self.endpoint)
        self.receiver={'commit':'a'*40,'sport':'softball','site':'softball-connected','environment':'staging',
            'indexingAllowed':False,'acquisition':{'contractVersion':1,'enabled':True,'metadataVersion':1,'statusQueries':True}}

    def plan(self):
        return prepare(self.state,endpoint=self.endpoint,expected_commit='a'*40,count=2,receiver=self.receiver)

    def test_preparation_is_read_only_and_authorization_gate_precedes_network(self):
        before=self.store.summary();attempts=self.store.db.execute('select count(*) from attempts').fetchone()[0]
        plan=self.plan()
        self.assertEqual(plan['selected'],2);self.assertEqual(plan['eligible_unselected'],4)
        self.assertEqual(self.store.summary(),before)
        self.assertEqual(self.store.db.execute('select count(*) from attempts').fetchone()[0],attempts)
        with patch('requests.sessions.Session.request',side_effect=AssertionError('No hosted request authorized')):
            with self.assertRaisesRegex(ValueError,'owner release gate'):
                send(plan,token='fixture',evidence_dir=self.root/'evidence')

    def test_exact_selection_and_immutable_receipts_survive_updates(self):
        plan=self.plan();ids={body['event_id'] for body in plan['events']};session=Mock()
        session.post.side_effect=lambda *a,**kw:response(committed(**kw))
        self.store.send('softball_connected',self.endpoint,'fixture',event_ids=ids,session=session)
        self.assertEqual(session.post.call_count,2)
        self.assertEqual(self.store.summary()['softball_connected']['pending'],4)
        rows=self.store.db.execute('select sequence,receipt from delivery_receipts').fetchall()
        self.assertEqual(len(rows),2);self.assertTrue(all(row['sequence']==1 for row in rows))
        key=next(iter(ids));ledger={'events':{key:entry('softball',name='Updated source title')}}
        self.store.ingest(ledger)
        self.assertEqual(self.store.db.execute('select count(*) from delivery_receipts').fetchone()[0],2)
        self.assertEqual(self.store.db.execute('select desired_sequence,delivered_sequence from deliveries where event_id=?',(key,)).fetchone()['desired_sequence'],2)

    def test_credential_failure_stops_after_one_event_and_is_observable(self):
        session=Mock();session.post.return_value=response({},401)
        self.store.send('softball_connected',self.endpoint,'fixture',session=session)
        self.assertEqual(session.post.call_count,1)
        attempt=self.store.db.execute('select http_status,failure_kind from attempts').fetchone()
        self.assertEqual(dict(attempt),{'http_status':401,'failure_kind':'authorization'})
        self.assertEqual(self.store.summary()['softball_connected']['pending'],5)

    def test_changed_selection_is_rejected_before_any_post(self):
        plan=self.plan();key=plan['events'][0]['event_id']
        self.store.ingest({'events':{key:entry('softball',name='Changed while awaiting release')}})
        with patch('common.delivery_release.environment',return_value=self.receiver),patch('requests.post',side_effect=AssertionError('Changed release cannot send')):
            with self.assertRaisesRegex(ValueError,'changed'):
                send(plan,token='fixture',authorize_hosted=True,evidence_dir=self.root/'evidence')

    def test_empty_selection_never_sends_whole_backlog(self):
        session=Mock()
        self.store.send('softball_connected',self.endpoint,'fixture',event_ids=set(),session=session)
        session.post.assert_not_called()

    def test_status_failure_retains_committed_receipts_and_partial_report(self):
        import requests
        plan=self.plan();session=Mock()
        session.post.side_effect=lambda *a,**kw:response(committed(**kw))
        session.get.side_effect=requests.Timeout('fixture read failure')
        with patch('common.delivery_release.environment',return_value=self.receiver):
            report=send(plan,token='fixture',authorize_hosted=True,session=session,evidence_dir=self.root/'evidence')
        self.assertEqual(report['status'],'partial');self.assertIsNotNone(report['verification_error'])
        self.assertTrue((self.root/'evidence/result.json').exists())
        self.assertEqual(self.store.db.execute('select count(*) from delivery_receipts').fetchone()[0],2)
        self.assertEqual(self.store.summary()['softball_connected']['delivered'],2)

    def test_status_only_accepts_missing_receipts_as_unknown_and_never_writes_outbox(self):
        plan=self.plan();session=Mock();body={'events':[{'event_id':item['event_id'],'receipt':None,'visible':False} for item in plan['events']]}
        answer=Mock(status_code=200,content=json.dumps(body).encode());answer.json.return_value=body;session.get.return_value=answer
        before=self.store.db.total_changes
        with patch('common.delivery_release.environment',return_value=self.receiver) as health:
            result=observe(plan,token='fixture',session=session)
        self.assertEqual(result['status'],'partial');self.assertEqual(result['published'],0)
        self.assertEqual(self.store.db.total_changes,before);session.post.assert_not_called()
        self.assertFalse(health.call_args.kwargs['require_ingestion'])
        body['events']=[{'event_id':item['event_id'],'receipt':dict(item,status='committed'),'visible':True} for item in plan['events']]
        with patch('common.delivery_release.environment',return_value=self.receiver):result=observe(plan,token='fixture',session=session)
        self.assertEqual(result['status'],'verified');self.assertEqual(result['published'],2)

    def test_explicit_source_review_preserves_history_and_can_restore_same_revision(self):
        key='FixtureScraper|softball|0';session=Mock()
        session.post.side_effect=lambda *a,**kw:response(committed(**kw))
        self.store.send('softball_connected',self.endpoint,'fixture',event_ids={key},session=session)
        before=dict(self.store.db.execute('select * from events where event_id=?',(key,)).fetchone())
        self.store.ingest({'events':{key:entry('softball',source_review_required=True)}})
        self.assertEqual(self.store.db.execute('select status from deliveries where event_id=?',(key,)).fetchone()[0],'quarantined')
        self.assertEqual(dict(self.store.db.execute('select * from events where event_id=?',(key,)).fetchone()),before)
        self.assertEqual(self.store.db.execute('select count(*) from delivery_receipts where event_id=?',(key,)).fetchone()[0],1)
        self.store.ingest({'events':{key:entry('softball')}})
        self.assertEqual(self.store.db.execute('select status from deliveries where event_id=?',(key,)).fetchone()[0],'delivered')


if __name__=='__main__':unittest.main()
