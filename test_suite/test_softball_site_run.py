import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

from common.identity import event_identity
from common.softball_registry import PROVIDERS,softball_registry
from common.softball_rows import make_row
from common.source_exclusions import SourceEventIncomplete
from common.softball_scaffold import fetch_listing
from scripts.softball_provider_cycle import CaptureFetcher
from scripts.softball_site_run import ROOT,collect,prepare,read_plan,send,site_locations
from common.storage import save_json_atomic

FIXTURES=Path(__file__).parent/'fixtures'


class SoftballSiteRunTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=ROOT/'Tests')
        self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)
        save_json_atomic(dict(version=1,providers={key:{} for key in PROVIDERS}),self.root/'plan.json')
        for key in PROVIDERS:save_json_atomic(dict(provider=key,status='blocked',error='Fixture source gate',events=[]),self.root/(key+'.json'))

    def valid_report(self):
        scraper=softball_registry()['fasa']()
        url='https://www.playfasa.com/profile.asp?ID=42'
        row={'Tournament-name':'Isolated source fixture','Start-date':'06/12/2099','End-date':'06/13/2099',
             'City':'Austin','State-FullName':'Texas','Website-url':url,'Age-groups.1':'12u','Entry-fee.1':'0'}
        save_json_atomic(dict(provider='fasa',status='partial',events=[dict(event_id=event_identity(scraper,url),url=url,
            status='validated',row=row,source_details=dict(locations=[dict(venue='Park',address='1 Main St',city='Austin',state='TX',zip='78701')]))]),self.root/'fasa.json')

    def test_plan_requires_complete_scope_and_bounded_parameters(self):
        self.assertEqual(len(read_plan(self.root/'plan.json')['providers']),13)
        plan=json.loads((self.root/'plan.json').read_text());plan['providers'].pop('fasa')
        save_json_atomic(plan,self.root/'bad.json')
        with self.assertRaises(ValueError):read_plan(self.root/'bad.json')

    def test_prepare_preserves_rich_locations_zero_fees_and_never_acknowledges(self):
        self.valid_report()
        with patch('requests.sessions.Session.request',side_effect=AssertionError('Prepare must stay offline')):
            report=prepare(self.root)
        self.assertEqual(report['status'],'prepared')
        self.assertEqual(report['accepted'],1)
        self.assertEqual(report['delivery']['softball_connected']['pending'],1)
        self.assertEqual(report['delivery']['baseball_connected']['pending'],0)
        envelope=json.loads((self.root/'envelopes.json').read_text())['events'][0]
        self.assertEqual(envelope['fields']['Entry-fee.1'],'0')
        self.assertEqual(envelope['source_details']['site_locations'][0]['state'],'TX')
        self.assertEqual(envelope['source_id'],'42')
        data=json.loads((self.root/'acquisition.json').read_text())['events']
        self.assertTrue(all(v['export_status']=='not_applicable' and not v['processed'] for v in data.values()))
        again=prepare(self.root)
        self.assertEqual(again['ingestion']['unchanged'],1)

    def test_pending_or_missing_provider_report_blocks_official_bundle(self):
        self.valid_report();(self.root/'pgf.json').unlink()
        self.assertEqual(prepare(self.root)['status'],'blocked')

    def test_site_quality_and_size_failures_are_held_before_any_delivery(self):
        for mutation in ['placeholder_city','oversized_payload']:
            self.valid_report()
            report=json.loads((self.root/'fasa.json').read_text())
            if mutation=='placeholder_city':report['events'][0]['row']['City']='Varies'
            else:report['events'][0]['source_details']['inline_media']='x'*(256*1024)
            save_json_atomic(report,self.root/'fasa.json')
            result=prepare(self.root)
            self.assertEqual(result['accepted'],0)
            self.assertEqual(result['status'],'blocked')
            self.assertTrue(result['held'])

    def test_process_deadline_keeps_completed_records_and_never_restarts_source(self):
        self.valid_report()
        def finish(command,**kwargs):
            provider=command[command.index('--provider')+1]
            return dict(exit_code=124 if provider=='fasa' else 2,timed_out=provider=='fasa')
        with patch('scripts.softball_site_run.run_bounded',side_effect=finish) as run:
            results=collect(self.root/'plan.json',self.root,workers=1,timeout=5)
        self.assertEqual(len(results),13)
        self.assertEqual(run.call_count,13)
        record=json.loads((self.root/'fasa.json').read_text())
        self.assertEqual(record['status'],'blocked')
        self.assertEqual(record['events'][0]['status'],'validated')
        self.assertEqual(prepare(self.root)['accepted'],1)

    def test_remote_production_or_wrong_sport_cannot_receive_test_data(self):
        self.valid_report();prepare(self.root)
        health=Mock(status_code=200,content=b'{}')
        health.json.return_value=dict(sport='softball',site='softball-connected',environment='production')
        with patch('scripts.softball_site_run.requests.get',return_value=health),patch('common.delivery.DeliveryStore.send') as post,patch.dict('os.environ',{'SOFTBALL_CONNECTED_TEST_TOKEN':'fixture'}):
            with self.assertRaisesRegex(ValueError,'staging'):send(self.root,'https://example.test/api/acquisition/events')
            post.assert_not_called()
        self.assertFalse((self.root/'site-target.json').exists())

    def test_source_edits_after_preparation_are_not_sent(self):
        self.valid_report();prepare(self.root)
        with (self.root/'acquisition.json').open('a') as file:file.write(' ')
        with patch('scripts.softball_site_run.requests.get') as network:
            with self.assertRaisesRegex(ValueError,'changed'):send(self.root,'https://example.test/api/acquisition/events')
            network.assert_not_called()

    def test_preflight_checks_receiver_capability_without_consuming_official_outbox(self):
        self.valid_report();prepare(self.root)
        before=(self.root/'website.sqlite3').read_bytes()
        health=Mock(status_code=200,content=b'{}')
        health.json.return_value=dict(sport='softball',site='softball-connected',environment='development',acquisition=dict(contractVersion=1,enabled=True,reviewOnly=True))
        with patch('scripts.softball_site_run.requests.get',return_value=health),patch('common.delivery.DeliveryStore.send') as post,patch.dict('os.environ',{'SOFTBALL_CONNECTED_TEST_TOKEN':'fixture'}):
            result=send(self.root,'http://127.0.0.1/api/acquisition/events',allow_loopback=True,preflight=True)
            self.assertEqual(result['status'],'verified')
            self.assertEqual(result['post_requests'],0)
            self.assertFalse((self.root/'site-target.json').exists())
            self.assertEqual((self.root/'website.sqlite3').read_bytes(),before)
            health.json.return_value['acquisition'].update(reviewOnly=False,automaticPublication=True)
            result=send(self.root,'http://127.0.0.1/api/acquisition/events',allow_loopback=True,preflight=True)
            self.assertEqual(result['status'],'verified')
            self.assertEqual((self.root/'website.sqlite3').read_bytes(),before)
            health.json.return_value['acquisition']['automaticPublication']=False
            with self.assertRaisesRegex(ValueError,'not enabled/deployed'):send(self.root,'http://127.0.0.1/api/acquisition/events',allow_loopback=True,preflight=True)
            health.json.return_value['acquisition']['enabled']=False
            with self.assertRaisesRegex(ValueError,'not enabled/deployed'):send(self.root,'http://127.0.0.1/api/acquisition/events',allow_loopback=True,preflight=True)
            post.assert_not_called()

    def test_local_target_receipts_cannot_suppress_a_different_site(self):
        self.valid_report();prepare(self.root)
        save_json_atomic(dict(endpoint='http://127.0.0.1:1234/api/acquisition/events',destination='softball_connected'),self.root/'site-target.json')
        health=Mock(status_code=200,content=b'{}')
        health.json.return_value=dict(sport='softball',site='softball-connected',environment='development',acquisition=dict(contractVersion=1,enabled=True,reviewOnly=True))
        with patch('scripts.softball_site_run.requests.get',return_value=health),patch.dict('os.environ',{'SOFTBALL_CONNECTED_TEST_TOKEN':'fixture'}):
            with self.assertRaisesRegex(ValueError,'another target'):send(self.root,'http://127.0.0.1:4321/api/acquisition/events',allow_loopback=True,preflight=True)

    def test_json_search_null_description_and_combined_eligibility(self):
        payload=json.loads((FIXTURES/'softball_registerplay_details.json').read_text())
        payload['info']['eventInfo']['info']=None
        payload['info']['divisions'][0]['name']='16/18O'
        scraper=softball_registry()['usa_fastpitch']()
        report=scraper.inspect_detail_payloads('https://usafastpitch.org/pages/event/detail/7630151141',**payload)
        with patch.object(scraper,'inspect_event',return_value=report):row=scraper.extract_event_details(report['source_url'])
        self.assertEqual([row['Age-groups.1'],row['Age-groups.2']],['16u','18u'])
        self.assertEqual([row['Entry-fee.1'],row['Entry-fee.2']],['795','795'])
        scraper.configure_search(state='CO',period='d|3|2027')
        with patch('common.softball_api.fetch_listing',return_value=(FIXTURES/'softball_active.json').read_text()) as fetch:
            links=scraper.collect_event_links(None,scraper.DISCOVERY_URL,max_events=2)
        self.assertEqual(links.source_total,2)
        self.assertEqual(fetch.call_args.kwargs['json_body']['sportID'],'FP')
        with self.assertRaises(ValueError):scraper.configure_search(state='invalid',period='d|3|2027')

    def test_source_locations_do_not_invent_city_or_state(self):
        self.assertEqual(site_locations(dict(locations=[dict(venue='Named park only')])),[])
        locations=site_locations(dict(facilities=[dict(name='Public park',location='Austin, TX',address='1 Main St',zip='78701')]))
        self.assertEqual(locations[0]['city'],'Austin')
        with self.assertRaises(ValueError):site_locations(dict(locations=[dict(venue=str(i),city='Austin',state='TX') for i in range(11)]))

    def test_one_unknown_division_cannot_hide_behind_another_valid_division(self):
        with self.assertRaisesRegex(SourceEventIncomplete,'unresolved eligibility'):
            make_row(title='Isolated fixture',start='2099-06-12',end='2099-06-13',url='https://example.test/event',state='TX',city='Austin',
                     divisions=[dict(label='12u',entry_fee=400),dict(label='Unmapped graduation group',entry_fee=500)])

    def test_capture_json_post_is_distinct_from_form_and_replay_has_no_network(self):
        capture=CaptureFetcher(self.root/'captures')
        with patch('scripts.softball_provider_cycle.fetch_listing',side_effect=['json-result','form-result']) as fetch:
            self.assertEqual(capture('https://example.test',content_type='json',method='POST',json_body={'state':'IN'}),'json-result')
            self.assertEqual(capture('https://example.test',content_type='json',method='POST',data={'state':'IN'}),'form-result')
            self.assertEqual(fetch.call_count,2)
        replay=CaptureFetcher(self.root/'captures',replay=True)
        self.assertEqual(replay('https://example.test',content_type='json',method='POST',json_body={'state':'IN'}),'json-result')


if __name__=='__main__':unittest.main()
