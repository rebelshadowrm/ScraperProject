"""Continuation, scope and identity regressions from verified live protocols."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
from us import states
from common.softball_discovery import discover_fasa,discover_topgun,discover_pg,discover_alliance,discover_usssa
from common.softball_national import discover_state
from common.softball_transport import source_transport
from common.storage import _replace
from scrapers.fasa_scraper import FASAScraper
from scrapers.topgun_events_scraper import TopGunEventsScraper
from scrapers.pg_softball_scraper import PGSoftballScraper
from scrapers.alliance_fastpitch_scraper import AllianceFastpitchScraper
from scrapers.usssa_fastpitch_scraper import USSSAFastpitchScraper
from scrapers.usa_softball_scraper import USASoftballScraper
from scripts.acquire_softball_national import acquire


class NationalDiscoveryTests(unittest.TestCase):
    def setUp(self):
        guard=patch('requests.sessions.Session.request',side_effect=AssertionError('Replay cannot request network'))
        guard.start();self.addCleanup(guard.stop)

    def test_fasa_all_date_state_table_has_no_sample_ceiling(self):
        raw='<select name="STARTDATE"><option value="">ALL DATES</option></select><select name="STATE"><option value="">ALL STATES</option></select>'
        raw+=''.join(f'<a href="profile.asp?ID={i}">{i}</a>' for i in range(1,64))
        with patch('common.softball_discovery.fetch_listing',return_value=raw):links=discover_fasa(FASAScraper())
        self.assertEqual(len(links),63);self.assertTrue(links.complete)
        self.assertEqual(links.source_total,63)

    def test_tagup_full_count_includes_camps_and_failed_later_page_retains_links(self):
        def cards(first,count,kind='tournament'):
            return ''.join(f'<div class="tus_efinder_result" data-event_id="{i}" data-event_type="{kind}"></div>' for i in range(first,first+count))
        pagination='<select id="tus_sui_pagination_dropdown" class="tus_efinder_filter_input" data-key="page"><option value="1">1 of 2</option><option value="2">2 of 2</option></select>'
        first='<div class="tus_efinder_wrap"><input class="tus_square_filter_input" name="event_status" value="upcoming"><div class="tus_sui_pagination_count">46 Events</div>'+cards(1,22)+cards(45,2,'hcamp')+pagination+'</div>'
        second='##__wpvr__##'+json.dumps({'status':1,'data':{'list_html':cards(23,22),'pagination_html':pagination,'has_more':0}})+'##__wpvr__##'
        with patch('common.softball_discovery.fetch_listing',side_effect=[first,second]) as fetch:links=discover_topgun(TopGunEventsScraper())
        self.assertEqual(len(links),44);self.assertTrue(links.complete);self.assertEqual(links.pages,2)
        self.assertEqual(len(links.held),2);self.assertTrue(all(h['out_of_scope'] for h in links.held))
        self.assertEqual(fetch.call_args.kwargs['data']['args[page]'],'2')
        with patch('common.softball_discovery.fetch_listing',side_effect=[first,TimeoutError()]):partial=discover_topgun(TopGunEventsScraper())
        self.assertEqual(len(partial),22);self.assertFalse(partial.complete)

    def test_pg_actual_form_action_and_viewstate_drive_pagination(self):
        root='https://www.perfectgame.org/softball/schedule.aspx'
        initial='<form method="post"><input type="hidden" name="__VIEWSTATE" value="initial"></form><a id="ContentTopLevel_ContentPlaceHolder1_lbFilter" href="javascript:__doPostBack(\'load\',\'\')">Load</a>'
        def page(first,next_action):
            return '<form action="./schedule.aspx?ty=MjA%3d&amp;st=Wlo%3d"><input type="hidden" name="__VIEWSTATE" value="page-state"></form>'+''.join(f'<a href="/Events/Default.aspx?event={i}">Event</a>' for i in range(first,first+2))+f'<div class="rgPager">4 items in 2 pages<button title="Next Page" onclick="{next_action}"></button></div>'
        first=page(1,"javascript:__doPostBack('next','')");last=page(3,'return false;')
        with patch('common.softball_discovery.fetch_listing',side_effect=[initial,first,last]) as fetch:links=discover_pg(PGSoftballScraper())
        self.assertEqual(len(links),4);self.assertTrue(links.complete);self.assertEqual(links.source_total,4)
        self.assertEqual(fetch.call_args.args[0],root+'?ty=MjA%3d&st=Wlo%3d')
        self.assertEqual(fetch.call_args.kwargs['data']['__VIEWSTATE'],'page-state')
        with patch('common.softball_discovery.fetch_listing',side_effect=[initial,first,TimeoutError()]):partial=discover_pg(PGSoftballScraper())
        self.assertEqual(len(partial),2);self.assertFalse(partial.complete)

    def test_alliance_pages_keep_zero_ids_held_and_use_actual_nonzero_listing_facts(self):
        listing='<div class="wsr-season-context" data-season="2027"></div>'
        rows=[{'Event ID':i,'event_name':f'Published event {i}','dates':'Nov 14 - Nov 15, 2027','city':'Chicago','state':'IL','age_divisions':'12u, 14u'} for i in range(1,27)]
        rows[0]['Event ID']=0
        def page(chunk):return json.dumps({'success':True,'data':{'stale':False,'totalRecords':26,'events':chunk}})
        scraper=AllianceFastpitchScraper()
        with patch('common.softball_discovery.fetch_listing',side_effect=[listing,page(rows[:25]),page(rows[25:])]):links=discover_alliance(scraper)
        self.assertEqual(len(links),25);self.assertEqual(links.pages,2);self.assertFalse(links.complete)
        self.assertEqual(len(links.held),1)
        row=scraper.extract_event_details(links[0]);self.assertEqual(row['Age-groups.1'],'12u');self.assertEqual(row['Entry-fee.1'],'')
        self.assertEqual(scraper.get_event_identity(links[0]),'2')

    def test_usssa_state_directory_pages_ignore_navigation_and_preserve_texas_ids(self):
        roots=[f'https://{code.lower()}fastpitch.usssa.com' for code in [s.abbr for s in states.STATES]+['DC']]
        directory=''.join(f'<a href="{root}">State</a>' for root in roots)
        def read(url,**kwargs):
            if url=='https://www.usssa.com/fastpitch_events':return directory
            host=urlsplit(url).hostname
            if host not in ('txfastpitch.usssa.com','nyfastpitch.usssa.com'):return '<div class="events-list">No Events Found</div>'
            if '/page/2/' in url:return f'<div class="events-item-wrapper"><a href="https://{host}/event/second/">Second</a></div>'
            return f'<nav><a href="https://{host}/event/footer/">Navigation</a></nav><div class="events-item-wrapper"><a href="https://{host}/event/shared/">First</a></div><div class="pagination"><a class="next" href="/events/?paged=2">Next</a></div>'
        scraper=USSSAFastpitchScraper()
        with patch('common.softball_discovery.fetch_listing',side_effect=read):links=discover_usssa(scraper)
        self.assertEqual(len(links),4);self.assertTrue(links.complete);self.assertEqual(len(links.scopes),51)
        self.assertEqual(scraper.get_event_identity('https://txfastpitch.usssa.com/event/shared/'),'shared')
        self.assertEqual(scraper.get_event_identity('https://nyfastpitch.usssa.com/event/shared/'),'ny|shared')
        self.assertFalse(any('footer' in link for link in links))

    def test_published_metros_cross_border_locations_and_bounded_scope_cannot_certify_national(self):
        vocabulary=json.loads((Path(__file__).parent/'fixtures/softball_quality/usa_published_scopes.json').read_text())
        scraper=USASoftballScraper();known={row['key'] for row in vocabulary['states']}
        self.assertTrue(set(scraper.SEARCH_STATE_ALIASES).issubset(known))
        self.assertEqual(scraper.scope_states('KSC'),('KS','MO'))
        row={'_key':'1234','sport':'FP','starts':'2099-11-14','ends':'2099-11-15','location':'Kansas City, MO','name':'Public tournament'}
        with patch('common.softball_national.fetch_listing',return_value=json.dumps([row])):links=discover_state(scraper,'KSC')
        self.assertEqual(len(links),1)
        with tempfile.TemporaryDirectory() as temporary,patch('common.softball_national.fetch_listing',return_value='[]'):
            root=Path(temporary);report=acquire(run_dir=root/'run',ledger=root/'events.json',registry={'usa_softball':USASoftballScraper},state_codes=['TX'])
            self.assertFalse(report['coverage_complete']);self.assertTrue(report['providers']['usa_softball']['requested_scope_complete'])

    def test_offline_transport_and_windows_replace_retry_are_bounded(self):
        from common.softball_scaffold import fetch_listing
        with source_transport(offline=True):
            with self.assertRaisesRegex(RuntimeError,'Offline'):fetch_listing('https://example.test/')
        transient=PermissionError('Sharing violation');transient.winerror=32
        with patch('common.storage.os.replace',side_effect=[transient,None]) as replace,patch('common.storage.time.sleep') as sleep:
            _replace('staged','destination');self.assertEqual(replace.call_count,2);sleep.assert_called_once()
        with patch('common.storage.os.replace',side_effect=PermissionError('Permanent')) as replace:
            with self.assertRaises(PermissionError):_replace('staged','destination')
            self.assertEqual(replace.call_count,1)


if __name__=='__main__':unittest.main()
