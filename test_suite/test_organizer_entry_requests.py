"""Entry epochs survive restarts; mixed receipts never acknowledge protected work."""
import copy
import json
import tempfile
import unittest
import time
from pathlib import Path
from common.organizer_contract import digest
from common.organizer_store import OrganizerStore
from test_suite.test_organizer_refresh import plan


class EntryRequestTests(unittest.TestCase):
    def test_office_scalar_recipe_wakes_only_existing_office_entry_request(self):
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                source=plan();source['observation_version']=2;source['permission']['public_contacts']=True
                source['pages'][0]['review_rules']={'contact_url':{'selector':'a.contact','attribute':'href'}}
                source['pages'][0]['rules'].update(contactEmail={'selector':'.email'},contactPhone={'selector':'.phone'})
                store.register([source])
                entries=[dict(entry_key=key,requested_at='2026-10-31T04:00:00Z') for key in ['contacts:role:organization%20contact','contacts:name:official%20staff']]
                request=dict(organizer_id=source['organizer_id'],source_id=source['source_id'],field_key='profileDetails',requested_at='2026-10-31T04:00:00Z',entry_requests=entries)
                self.assertEqual(store.request_refresh(source['destination'],source['sport'],request),'queued')
                self.assertEqual(json.loads(store.db.execute('SELECT entry_requests FROM organizer_refresh_requests').fetchone()[0]),entries[:1])
                self.assertEqual(request['entry_requests'],entries)
            finally:store.close()

    def test_office_refresh_requires_both_methods_and_public_contact_permission(self):
        for allowed in (True,False):
            with tempfile.TemporaryDirectory() as directory:
                store=OrganizerStore(Path(directory)/'state.sqlite3')
                try:
                    source=plan();source['observation_version']=2;source['permission']['public_contacts']=allowed
                    source['pages'][0]['review_rules']={'contact_url':{'selector':'a.contact','attribute':'href'}}
                    source['pages'][0]['rules']['contactEmail']={'selector':'.email'}
                    source['pages'][0]['rules'].pop('contactPhone',None)
                    if not allowed:source['pages'][0]['rules']['contactPhone']={'selector':'.phone'}
                    store.register([source])
                    request=dict(organizer_id=source['organizer_id'],source_id=source['source_id'],field_key='profileDetails',requested_at='2026-10-31T04:00:00Z',entry_requests=[dict(entry_key='contacts:role:organization%20contact',requested_at='2026-10-31T04:00:00Z')])
                    self.assertEqual(store.request_refresh(source['destination'],source['sport'],request),'review_missing_recipe')
                    self.assertEqual(store.diagnostics()['refresh_requests'],0)
                finally:store.close()

    def test_contact_refresh_does_not_wake_a_social_only_source_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                source=plan();source['observation_version']=2
                source['pages'][0]['review_rules']={'social_links':{'selector':'a.social','attribute':'href'}}
                store.register([source])
                request=dict(organizer_id=source['organizer_id'],source_id=source['source_id'],field_key='profileDetails',requested_at='2026-10-31T04:00:00Z',
                    entry_requests=[dict(entry_key='contacts:name:official%20staff',requested_at='2026-10-31T04:00:00Z')])
                self.assertEqual(store.request_refresh(source['destination'],source['sport'],request),'review_missing_recipe')
                self.assertEqual(store.diagnostics()['refresh_requests'],0)
            finally:store.close()

    def test_mixed_entry_request_retains_only_entries_the_page_recipe_can_extract(self):
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                source=plan();source['observation_version']=2
                source['pages'][0]['review_rules']={'social_links':{'selector':'a.social','attribute':'href'}}
                store.register([source])
                entries=[dict(entry_key=key,requested_at='2026-10-31T04:00:00Z') for key in ['contacts:name:official%20staff','socialLinks:instagram:official-fixture']]
                request=dict(organizer_id=source['organizer_id'],source_id=source['source_id'],field_key='profileDetails',requested_at='2026-10-31T04:00:00Z',entry_requests=entries)
                self.assertEqual(store.request_refresh(source['destination'],source['sport'],request),'queued')
                saved=json.loads(store.db.execute('SELECT entry_requests FROM organizer_refresh_requests').fetchone()[0])
                self.assertEqual(saved,[entries[1]])
                self.assertEqual(request['entry_requests'],entries)
            finally:store.close()

    def test_captured_source_time_is_preserved_and_default_refresh_is_annual(self):
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                source=plan(); store.register([source])
                observed='2026-10-30T12:00:00+00:00'
                store.observed(source,{'description':dict(value='An actual captured source paragraph',source_url=source['pages'][0]['url'],recipe='captured-1',digest=digest('An actual captured source paragraph'))},observed_at=observed)
                self.assertEqual(json.loads(store.pending()[0]['envelope'])['observed_at'],observed)
                self.assertGreater(store.db.execute('SELECT next_check FROM organizer_work').fetchone()[0],time.time()+364*86400)
                store.checked_without_delivery(source)
                self.assertGreater(store.db.execute('SELECT next_check FROM organizer_work').fetchone()[0],time.time()+364*86400)
            finally: store.close()

    def prepare(self, directory):
        store=OrganizerStore(Path(directory)/'state.sqlite3')
        source=plan(); source['observation_version']=2
        source['pages'][0]['review_rules']={'social_links':{'selector':'a.social','attribute':'href'}}
        store.register([source])
        value={'socialLinks':[{'label':'Instagram','url':'https://instagram.com/official-fixture'}]}
        store.observed(source,{'profileDetails':dict(value=value,source_url=source['pages'][0]['url'],recipe=source['recipe_version'],digest=digest(value))})
        row=store.pending()[0]; item=json.loads(row['envelope'])
        request=dict(organizer_id=source['organizer_id'],source_id=source['source_id'],field_key='profileDetails',requested_at=item['observed_at'],
                     entry_requests=[dict(entry_key=key,requested_at=item['observed_at']) for key in ('socialLinks:instagram:left','socialLinks:instagram:right')])
        store.request_refresh(source['destination'],source['sport'],request)
        receipt={key:item[key] for key in ('destination','sport_key','organizer_id','source_id','sequence','revision','observation_id','idempotency_key')}
        receipt.update(status='committed',fields={'profileDetails':dict(outcome='applied',reason='Partial automatic application',entries={
            'socialLinks:instagram:left':dict(outcome='applied',reason='Fresh eligible observation'),
            'socialLinks:instagram:right':dict(outcome='protected',reason='Owner disabled automation')})})
        return store,row,item,receipt,source,request

    def test_restart_retains_entry_epochs_and_partial_receipt_only_acknowledges_eligible_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            store,row,item,receipt,source,request=self.prepare(directory)
            store.close(); store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                self.assertEqual(len(json.loads(store.db.execute('SELECT entry_requests FROM organizer_refresh_requests').fetchone()[0])),2)
                store.receipt(row,receipt)
                remaining=json.loads(store.db.execute('SELECT entry_requests FROM organizer_refresh_requests').fetchone()[0])
                self.assertEqual([entry['entry_key'] for entry in remaining],['socialLinks:instagram:right'])
                self.assertEqual(store.db.execute('SELECT status FROM organizer_outbox').fetchone()[0],'received')
            finally: store.close()

    def test_missing_or_invalid_entry_outcomes_stay_retryable_without_acknowledgement(self):
        with tempfile.TemporaryDirectory() as directory:
            store,row,item,receipt,*_=self.prepare(directory)
            try:
                missing=copy.deepcopy(receipt); del missing['fields']['profileDetails']['entries']
                with self.assertRaisesRegex(ValueError,'pending entry outcomes'): store.receipt(row,missing)
                invalid=copy.deepcopy(receipt); invalid['fields']['profileDetails']['entries']['socialLinks:instagram:left']['outcome']='accepted-by-http'
                with self.assertRaises(ValueError): store.receipt(row,invalid)
                self.assertEqual(len(store.pending()),1)
                self.assertEqual(len(json.loads(store.db.execute('SELECT entry_requests FROM organizer_refresh_requests').fetchone()[0])),2)
            finally: store.close()

    def test_same_field_epoch_with_new_independent_entry_wakes_due_work(self):
        with tempfile.TemporaryDirectory() as directory:
            store,row,item,receipt,source,request=self.prepare(directory)
            try:
                store.db.execute('UPDATE organizer_refresh_requests SET attempted_sequence=1'); store.db.commit()
                request['entry_requests'].append(dict(entry_key='socialLinks:instagram:third',requested_at=item['observed_at']))
                self.assertEqual(store.request_refresh(source['destination'],source['sport'],request),'queued')
                saved=store.db.execute('SELECT * FROM organizer_refresh_requests').fetchone()
                self.assertIsNone(saved['attempted_sequence'])
                self.assertEqual(len(json.loads(saved['entry_requests'])),3)
            finally: store.close()

    def test_page_mappings_deliver_by_capture_time_without_skipping_unknown_results(self):
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                older=plan(); older['source_id']='z-contact-page'
                newer=copy.deepcopy(older); newer['source_id']='a-about-page'
                store.register([older,newer])
                text='An explicit official organization summary'
                fact=dict(value=text,digest=digest(text),source_url=older['pages'][0]['url'],recipe=older['recipe_version'])
                store.observed(newer,{'description':fact},observed_at='2026-10-30T06:00:00-05:00')
                store.observed(older,{'description':fact},observed_at='2026-10-30T10:00:00Z')
                queued=store.pending()
                self.assertEqual([json.loads(row['envelope'])['source_id'] for row in queued],['z-contact-page','a-about-page'])
                store.delivery_failed(queued[0],'Unknown outcome',delay=3600)
                changed='A changed explicit official summary'
                store.observed(older,{'description':dict(fact,value=changed,digest=digest(changed))},observed_at='2026-10-30T12:00:00Z')
                self.assertEqual([json.loads(row['envelope'])['source_id'] for row in store.pending()],['a-about-page'])
            finally: store.close()


if __name__=='__main__': unittest.main()
