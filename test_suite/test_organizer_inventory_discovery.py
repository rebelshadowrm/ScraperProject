"""Qualification preserves real records; bounded discovery never implies delivery."""
import copy
import unittest
from unittest.mock import patch
from common.organizer_inventory import audit_inventory
from common.organizer_discovery import page_candidates, discover_organization
from common.organizer_source import Fetcher, SourceFailure, blocked_html
from common.organizer_store import OrganizerStore
from test_suite.test_organizer_refresh import plan
from common.organizer_contract import validate_plan


class InventoryDiscoveryTests(unittest.TestCase):
    def test_contact_menu_placeholders_are_not_destinations_or_discovery_pages(self):
        html='<html><nav><a href="#">Contact</a><a href="">Contact</a><a href="#staff">Staff</a><a href="/office">Contact us</a></nav></html>'
        facts,links=page_candidates('https://official.example.test/',html)
        self.assertEqual([x['value'] for x in facts if x['field']=='sourceLinks'],[
            dict(label='Contact',url='https://official.example.test/office')])
        self.assertEqual([x['url'] for x in links],['https://official.example.test/office'])

    def test_published_gateway_links_are_retained_for_review_without_cross_domain_fetch(self):
        home='https://official.example.test/'
        html='<html><a href="http://events.example.test/">Enter Site</a><a href="https://training.example.test/">Visit our website</a><a href="/about">About</a><a href="file:///local">Enter Site</a></html>'
        calls=[]
        class Transport:
            def page(self,url,*args,**kwargs):
                calls.append(url)
                return url,html if url==home else '<html></html>'
        report=discover_organization(dict(organizer_id='existing',sport='softball',name='Known organization',canonical_url=home),Transport(),page_limit=3)
        self.assertEqual(calls,[home,home+'about'])
        links={r['url']:r for r in report['discovered_links']}
        self.assertEqual(links['http://events.example.test/']['disposition'],'review_legacy_http_gateway')
        self.assertEqual(links['https://training.example.test/']['disposition'],'review_external_identity_link')
        self.assertNotIn('file:///local',links)
    def test_state_intro_div_is_a_profile_fact_without_importing_event_contact_names(self):
        text='Browse upcoming youth Fast Pitch tournaments in Michigan. USSSA Michigan tournaments are fun, competitive events at family-friendly parks.'
        html='<main><div id="module-1"><div><div>'+text+'</div></div></div><section class="events">Events <b>Unverified Event Director</b></section></main>'
        facts,_=page_candidates('https://mifastpitch.usssa.com/',html)
        self.assertEqual([f['value'] for f in facts if f['field']=='description'],[text])
        self.assertFalse(any(f['field']=='contacts' for f in facts))
        for url in ['https://unrelated.example.test/','https://mifastpitch.usssa.com/contact-us/','https://mifastpitch.usssa.com/event/example']:
            self.assertFalse(any(f['field']=='description' for f in page_candidates(url,html)[0]))

    def test_semantic_section_founder_paragraph_needs_no_main_or_about_class(self):
        text='MID TN Softball was founded by two former college athletes and coaches from Middle Tennessee who know firsthand how challenging it can be to find quality softball exposure opportunities.'
        facts,_=page_candidates('https://official.example.test/','<section><div><p>'+text+'</p></div></section>')
        self.assertEqual([f['value'] for f in facts if f['field']=='description'],[text])

    def test_director_login_is_not_an_official_staff_discovery_page(self):
        facts,links=page_candidates('https://mifastpitch.usssa.com/','<a href="/my-account">Directors Login</a><a href="/contact-us/">Contact Us</a>')
        self.assertEqual([link['url'] for link in links],['https://mifastpitch.usssa.com/contact-us/'])

    def test_third_person_intro_requires_the_mapped_organization_name(self):
        text='Premier Sports Tournaments (PST), a division of EL1 Sports, champions the transformative power of sports by providing expert instruction and administrative solutions nationwide.'
        html='<div id="About"><p>'+text+'</p></div><a href="/our-story">Our Story</a>'
        self.assertFalse(any(f['field']=='description' for f in page_candidates('https://official.example.test/',html)[0]))
        facts,links=page_candidates('https://official.example.test/',html,organization_name='Premier Sports Tournaments')
        self.assertEqual([f['value'] for f in facts if f['field']=='description'],[text])
        self.assertFalse(any(f['field']=='description' for f in page_candidates('https://official.example.test/',html,organization_name='Different Organization')[0]))
        self.assertEqual(links[0]['url'],'https://official.example.test/our-story')

    def test_visible_challenge_is_blocked_but_ordinary_captcha_asset_is_not(self):
        self.assertTrue(blocked_html('<html><title>Just a moment</title><body>Verify you are human</body></html>'))
        self.assertTrue(blocked_html('<html><script src="/cf-chl-challenge"></script></html>'))
        self.assertFalse(blocked_html('<html><script src="recaptcha.js"></script><body><main>Official program information</main></body></html>'))

    def test_official_state_staff_card_requires_explicit_name_role_and_visible_method(self):
        html='<html><li class="swiper-slide"><span class="description">State Director</span><span class="name">Pat Example</span><a href="tel:5555550100">Call</a></li><li class="swiper-slide"><span class="name">Unnamed role</span><a href="tel:5555550200">Call</a></li></html>'
        facts,_=page_candidates('https://lafastpitch.usssa.com/contact-us/',html)
        contacts=[fact['value'] for fact in facts if fact['field']=='contacts']
        self.assertEqual(contacts,[dict(name='Pat Example',role='State Director',phone='5555550100',sourceUrl='https://lafastpitch.usssa.com/contact-us/')])
        other,_=page_candidates('https://unrelated.example.test/contact-us/',html)
        self.assertFalse(any(fact['field']=='contacts' for fact in other))

    def test_phone_menu_routing_does_not_hold_an_independent_office_card(self):
        from common.organizer_proposals import extract_profile_proposals
        from test_organizer_refresh import plan
        url='https://state.usssa.com/contact-us/'
        html='<html><li class="swiper-slide"><span class="description">Fastpitch Office</span><span class="name">State Office</span><a href="tel:5555550100">Office</a></li><li class="swiper-slide"><span class="description">Office Manager</span><span class="name">Pat Example</span><a href="tel:5555550100;Option1">Option 1</a></li></html>'
        facts,_=page_candidates(url,html)
        cards=[fact for fact in facts if fact['field']=='contacts']
        self.assertEqual([fact['value']['role'] for fact in cards],['Organization contact'])
        self.assertNotIn('name',cards[0]['value'])
        self.assertTrue(any(fact['value']=='5555550100;Option1' for fact in facts if fact['field']=='contactPhone'))
        configured=plan();configured['official_hosts']=['state.usssa.com'];configured['pages'][0].update(url=url,rules={},review_rules={'contacts':cards[0]['review_rule']})
        result=extract_profile_proposals(configured,configured['pages'][0],html,'2026-10-31T00:00:00Z')
        self.assertEqual(result['holds'],[])
        self.assertEqual(result['proposals'][0]['value'][0]['phone'],'5555550100')
    def snapshot(self):
        row = dict(id='00000000-0000-4000-8000-000000000001', name='Real operator', sport='softball',
                   canonical_website_url='https://official.example.test/', description='', primary_region='IL',
                   city='', state='', contact_email=None, contact_phone=None, profile_details={}, field_sources={},
                   merged_into_organization_id=None, record_kind='organization', managers=0, creation_source='scraper')
        return dict(captured_at='2026-10-30T12:00:00Z', scope='offline fixture', sports={'softball':dict(
            organizations=[row],aliases=[],domains=[],provider_associations=[],sources=[],mappings=[])})

    def test_managed_incomplete_profile_is_preserved_and_not_claimed_qualified(self):
        value=self.snapshot(); value['sports']['softball']['organizations'][0]['managers']=1
        report=audit_inventory(value)
        self.assertEqual(report['organizations'][0]['classification'],'already_legitimate_managed')
        self.assertEqual(report['summary']['softball']['qualified_independent'],0)

    def test_merged_and_provider_records_do_not_inflate_candidate_denominator(self):
        value=self.snapshot(); rows=value['sports']['softball']['organizations']
        rows.extend([{**rows[0],'id':'prior','merged_into_organization_id':rows[0]['id']},
                     {**rows[0],'id':'provider','record_kind':'import_provider'}])
        report=audit_inventory(value)
        self.assertEqual(report['summary']['softball']['all_records'],3)
        self.assertEqual(report['summary']['softball']['inventory_candidates'],1)

    def test_qualification_requires_more_than_a_url_and_generic_description(self):
        value=self.snapshot(); row=value['sports']['softball']['organizations'][0]
        row['profile_details']={'socialLinks':[{'label':'Instagram','url':'https://instagram.com/official-fixture'}]}
        for text in ['Real operator publishes information about softball on its official website.',
                     "Real operator's official website provides information about softball and showcases.",
                     'We are excited to announce the launch of our new and improved website and registration.',
                     'Better look Easier registration A host of amazing features & MUCH MORE']:
            row['description']=text
            self.assertFalse(audit_inventory(value)['organizations'][0]['qualification_complete'])
        row['description']='Our nonprofit organization has provided year-round softball instruction and community programs since 1984.'
        self.assertTrue(audit_inventory(value)['organizations'][0]['qualification_complete'])

    def test_second_pass_does_not_guess_a_homepage_from_domain_or_name(self):
        value=self.snapshot(); row=value['sports']['softball']['organizations'][0]; row['canonical_website_url']=None
        value['sports']['softball']['domains']=[dict(organization_id=row['id'],domain='official.example.test')]
        self.assertIsNone(audit_inventory(value,second_pass=True)['organizations'][0]['canonical_url'])

    def test_discovery_keeps_actual_contact_link_and_no_inferred_director_or_roster(self):
        facts,links=page_candidates('https://official.example.test/', '<html><main><p>Our organization has provided softball instruction and community programs since 1984.</p><div>Player roster <a href="mailto:minor@example.test">Pat</a></div><a href="/office">Contact us</a></main><footer><a href="mailto:office@example.test">Business office</a><a href="https://instagram.com/official-fixture">Instagram</a></footer></html>')
        self.assertIn('office@example.test',[fact['value'] for fact in facts if fact['field']=='contactEmail'])
        self.assertNotIn('minor@example.test',[fact['value'] for fact in facts])
        self.assertFalse(any(fact['field']=='contacts' for fact in facts))
        self.assertEqual(links[0]['url'],'https://official.example.test/office')
        self.assertEqual([fact['value'] for fact in facts if fact['field']=='sourceLinks'],[dict(label='Contact',url='https://official.example.test/office')])

    def test_contact_destination_requires_an_actual_official_link(self):
        facts,_=page_candidates('https://official.example.test/', '<a href="https://outsider.example.test/form">Contact</a><p>Contact our office</p><a href="https://www.official.example.test/office">Contact us</a>')
        self.assertEqual([fact['value'] for fact in facts if fact['field']=='sourceLinks'],[dict(label='Contact',url='https://www.official.example.test/office')])

    def test_company_discovery_does_not_follow_editorial_or_player_staff_matches(self):
        html='<html><a href="/news/staff-report">Staff report</a><a href="/players/example">About</a><a href="/rosters/team">Our team</a><a href="/our-team">Our team</a><a href="/contact">Contact</a></html>'
        _,links=page_candidates('https://official.example.test/',html)
        self.assertEqual([link['url'] for link in links],['https://official.example.test/our-team','https://official.example.test/contact'])
        self.assertEqual(page_candidates('https://official.example.test/news/staff-report',html),([],[]))
        report=discover_organization(dict(organizer_id='existing',sport='baseball',name='Known organization',canonical_url='https://official.example.test/players/example'),None)
        self.assertEqual(report['pages'],[])
        self.assertTrue(report['holds'])

    def test_provider_switch_is_checked_before_discovery_network(self):
        row=dict(organizer_id='existing',sport='baseball',name='Restricted',canonical_url='https://playncs.com/')
        with patch('common.softball_access.require_access',side_effect=RuntimeError('locally disabled')):
            report=discover_organization(row,None)
        self.assertEqual(report['pages'],[])
        self.assertIn('locally disabled',report['holds'][0])

    def test_unsupported_existing_url_is_a_hold_without_aborting_other_organizers(self):
        row=dict(organizer_id='existing',sport='softball',name='Legacy site',canonical_url='http://official.example.test/legacy.asp')
        report=discover_organization(row,None)
        self.assertEqual(report['pages'],[])
        self.assertIn('not supported public HTTPS',report['holds'][0])

    def test_recipe_page_budget_is_bounded_and_injected_transport_cannot_escape(self):
        value=copy.deepcopy(plan()); value['pages'][0]['byte_limit']=3_000_000
        validate_plan(value)
        value['pages'][0]['byte_limit']=8_000_001
        with self.assertRaises(ValueError): validate_plan(value)
        with OrganizerStoreForTest() as store:
            fetch=Fetcher(store,domain_delay=1,request=lambda *_:(200,{'content-type':'text/html'},b'x'*50))
            with self.assertRaises(SourceFailure): fetch.read('https://official.example.test/',byte_limit=49)
            self.assertEqual(fetch.metrics['bytes'],50)


class OrganizerStoreForTest:
    def __enter__(self):
        import tempfile
        from pathlib import Path
        self.temp=tempfile.TemporaryDirectory()
        self.store=OrganizerStore(Path(self.temp.name)/'organizers.sqlite3')
        return self.store
    def __exit__(self,*args):
        self.store.close(); self.temp.cleanup()


if __name__=='__main__': unittest.main()
