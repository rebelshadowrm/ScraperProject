import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common.organizer_proposals import extract_profile_proposals, validate_review_rules
from common.organizer_store import OrganizerStore
from common.organizer_refresh import refresh
from common.organizer_source import Fetcher
from test_organizer_refresh import plan


HTML = '''<html><h1>Fixture Association</h1><main>
<section class="business"><article><b class="name">Pat Smith</b><i>Office coordinator</i>
<a class="email" href="mailto:office@example.test">Email</a><a class="phone" href="tel:555-555-0100">Call</a></article></section>
<section class="roster"><b>Minor Player</b><a href="mailto:player@example.test">Player</a></section>
<a class="contact" href="/help/contact?team=softball">Contact</a>
<footer><a href="https://www.facebook.com/fixture-association">Facebook</a>
<a href="https://www.instagram.com/fixture-association/">Instagram</a>
<a href="https://www.facebook.com/sharer/sharer.php?u=bad">Share</a>
<a href="https://www.facebook.com/">Platform</a><a href="https://facebook.com.evil.test/fixture">Fake</a></footer>
</main></html>'''


class ProposalTests(unittest.TestCase):
    def test_flat_staff_field_sets_keep_each_name_role_and_method_together(self):
        fields = lambda prefix: dict(name=dict(selector='#'+prefix+'-name'), role=dict(selector='#'+prefix+'-role'),
                                     email=dict(selector='#'+prefix+'-email', attribute='href', strip_prefix='mailto:'))
        self.page['review_rules']['contacts'] = dict(selector='#business-team', purpose='organization_business_contacts',
                                                    field_sets=[fields('pat'), fields('jamie')])
        team = '<section id="business-team"><h2 id="pat-name">Pat Smith</h2><h3 id="pat-role">Owner</h3><a id="pat-email" href="mailto:pat@example.test">Email Pat</a><h2 id="jamie-name">Jamie Jones</h2><h3 id="jamie-role">Fastpitch Director</h3><a id="jamie-email" href="mailto:jamie@example.test">Email Jamie</a></section>'
        result = self.extract(HTML.replace('</main>', team+'</main>'))
        contacts = next(p['value'] for p in result['proposals'] if p['kind']=='contacts')
        self.assertEqual({c['name']:(c['role'],c['email']) for c in contacts},
                         {'Pat Smith':('Owner','pat@example.test'), 'Jamie Jones':('Fastpitch Director','jamie@example.test')})
        self.assertNotIn('Minor Player', str(contacts))
        shared = team.replace('</section>', '<h2 id="casey-name">Casey Lee</h2><h3 id="casey-role">Baseball Director</h3><a id="casey-email" href="mailto:casey@example.test">Email Casey</a></section>')
        baseball = copy.deepcopy(self.plan)
        baseball.update(sport='baseball',destination='baseball_connected')
        baseball_page = copy.deepcopy(self.page)
        baseball_page['sport_scope'] = ['baseball']
        baseball_page['review_rules']['contacts']['field_sets'] = [fields('pat'),fields('casey')]
        baseball['pages'] = [baseball_page]
        other = extract_profile_proposals(baseball,baseball_page,HTML.replace('</main>',shared+'</main>'),self.checked)
        self.assertEqual({c['name'] for p in other['proposals'] if p['kind']=='contacts' for c in p['value']},{'Pat Smith','Casey Lee'})
        self.assertEqual({c['name'] for p in self.extract(HTML.replace('</main>',shared+'</main>'))['proposals'] if p['kind']=='contacts' for c in p['value']},{'Pat Smith','Jamie Jones'})
        broken = self.extract(HTML.replace('</main>', team.replace('id="jamie-role"','id="changed-role"')+'</main>'))
        self.assertFalse(any(p['kind']=='contacts' for p in broken['proposals']))
        self.assertTrue(any(p['kind']=='contact_url' for p in broken['proposals']))
        self.assertEqual(next(h for h in broken['holds'] if h['kind']=='contacts')['action'], 'retain_last_known_no_empty_proposal')
        for field_sets in ([], [fields('pat')]*21, {'name':dict(selector='h2')}):
            self.page['review_rules']['contacts']['field_sets'] = field_sets
            with self.assertRaises(ValueError): validate_review_rules(self.page['review_rules'])
        self.page['review_rules']['contacts']['field_sets'] = [fields('pat')]
        self.page['review_rules']['contacts']['fields'] = fields('pat')
        with self.assertRaises(ValueError): validate_review_rules(self.page['review_rules'])
        del self.page['review_rules']['contacts']['fields']
        self.page['review_rules']['contacts'].update(selector='.flat-team',field_sets=[fields('pat'),fields('jamie')])
        bounded = self.extract(HTML.replace('</main>', ('<div class="flat-team"></div>'*11)+'</main>'))
        self.assertIn('unbounded',next(h['reason'] for h in bounded['holds'] if h['kind']=='contacts'))

    def test_combined_staff_heading_splits_only_explicit_name_and_role(self):
        heading = dict(selector='h4', split_text=dict(separator=' - ', index=0))
        self.page['review_rules']['contacts'] = dict(selector='.combined-business', purpose='organization_business_contacts', fields={
            'name':heading, 'role':dict(selector='h4',split_text=dict(separator=' - ',index=1)),
            'email':dict(selector='a',attribute='href',strip_prefix='mailto:')})
        card = '<article class="combined-business"><h4>Jamie Jones - State UIC</h4><a href="mailto:jamie@example.test">Email</a></article>'
        result = self.extract(HTML.replace('</main>', card+'</main>'))
        contact = next(p['value'][0] for p in result['proposals'] if p['kind']=='contacts')
        self.assertEqual((contact['name'],contact['role']),('Jamie Jones','State UIC'))
        for changed in ('Jamie Jones State UIC', 'Jamie Jones - State - UIC', ' - State UIC'):
            held = self.extract(HTML.replace('</main>', card.replace('Jamie Jones - State UIC',changed)+'</main>'))
            self.assertFalse(any(p['kind']=='contacts' for p in held['proposals']))
            self.assertTrue(any(h['kind']=='contacts' for h in held['holds']))
        self.page['review_rules']['contacts']['fields']['email']['split_text'] = dict(separator='@',index=0)
        with self.assertRaises(ValueError): validate_review_rules(self.page['review_rules'])

    def test_unique_office_unit_uses_existing_office_identity_without_renaming_staff(self):
        self.page['review_rules']['contacts']['organization_office_units']=True
        del self.page['review_rules']['contacts']['fields']['email']
        office='<article><b class="name">Regional State Office</b><i>Fastpitch Office</i><a class="phone" href="tel:5555550200">Call</a></article>'
        html=HTML.replace('</section>',office+'</section>',1)
        result=self.extract(html)
        contacts=next(p['value'] for p in result['proposals'] if p['kind']=='contacts')
        self.assertTrue(any(c.get('name')=='Pat Smith' and c['role']=='Office coordinator' for c in contacts))
        self.assertTrue(any('name' not in c and c['role']=='Organization contact' and c['phone']=='5555550200' for c in contacts))
        self.assertIn('Regional State Office',str(result['proposals']))
        self.assertTrue(any(h['kind']=='contacts' for h in self.extract()['holds']))
        self.page['review_rules']['contacts']['organization_office_units']=1
        with self.assertRaises(ValueError):validate_review_rules(self.page['review_rules'])

    def test_placeholder_contact_link_and_legacy_cached_homepage_never_become_contact_facts(self):
        from urllib.parse import urljoin
        from common.organizer_contract import digest, public_url
        self.plan['observation_version']=2
        page=dict(self.page,rules={'description':dict(selector='h1')},review_rules={
            'contact_url':dict(selector='a.contact',attribute='href')})
        self.plan['pages']=[page]
        body=HTML.replace('/help/contact?team=softball','#')
        def old_link(raw,source,hosts=None):
            value=urljoin(source,raw)
            return value,public_url(value,hosts)
        with patch('common.organizer_proposals._link',old_link):
            legacy=extract_profile_proposals(self.plan,page,body,self.checked)
        self.assertEqual(legacy['proposals'][0]['value'],page['url'])
        legacy_key=digest(dict(engine=3,kind='profile_review',url=page['url'],body_digest=digest(body.replace('\r\n','\n')),
                               recipe=self.plan['recipe_version'],rules=page['review_rules'],hosts=self.plan['official_hosts'],public_contacts=False))
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                store.register([self.plan]);store.extracted_put(legacy_key,legacy)
                def request(url,headers,timeout):
                    return (200,{},b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200,{'content-type':'text/html'},body.encode())
                fetcher=Fetcher(store,request=request);fetcher.domain_delay=0
                result=refresh(store,dry_run=False,fetcher=fetcher)
                self.assertEqual(result['failed'],0)
                self.assertEqual(result['profile_extractions'],1)
                self.assertTrue(any(x['kind']=='contact_url' for x in result['proposal_holds']))
                envelope=json.loads(store.pending()[0]['envelope'])
                self.assertEqual([x['field_key'] for x in envelope['field_candidates']],['description'])
                self.assertEqual(store.extracted_get(legacy_key),legacy)
            finally:store.close()

    def test_old_social_extraction_cache_cannot_restore_filtered_vendor_facts(self):
        from common.organizer_contract import digest
        from common.organizer_profile_contract import official_social_label
        self.plan['observation_version']=2
        self.plan['permission']['public_contacts']=True
        page=dict(self.page,rules={'description':dict(selector='h1')},review_rules={'social_links':dict(selector='footer a[href]',attribute='href')})
        self.plan['pages']=[page]
        body=HTML.replace('</footer>','<a href="https://facebook.com/wix">Template</a></footer>')
        with patch('common.organizer_proposals.source_social_label',official_social_label):
            legacy=extract_profile_proposals(self.plan,page,body,self.checked)
        self.assertIn('https://facebook.com/wix',str(legacy))
        legacy_key=digest(dict(engine=2,kind='profile_review',url=page['url'],body_digest=digest(body.replace('\r\n','\n')),
                               recipe=self.plan['recipe_version'],rules=page['review_rules'],hosts=self.plan['official_hosts'],public_contacts=True))
        with tempfile.TemporaryDirectory() as directory:
            store=OrganizerStore(Path(directory)/'state.sqlite3')
            try:
                store.register([self.plan]);store.extracted_put(legacy_key,legacy)
                def request(url,headers,timeout):
                    return (200,{},b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200,{'content-type':'text/html'},body.encode())
                fetcher=Fetcher(store,request=request);fetcher.domain_delay=0
                result=refresh(store,dry_run=False,fetcher=fetcher)
                self.assertEqual(result['failed'],0)
                self.assertNotIn('facebook.com/wix',store.pending()[0]['envelope'])
                self.assertEqual(result['profile_extractions'],1)
                self.assertEqual(store.extracted_get(legacy_key),legacy)
            finally:store.close()

    def test_hosting_vendor_accounts_are_not_automatic_organization_social_facts(self):
        from common.organizer_discovery import page_candidates
        from common.organizer_profile_contract import official_social_label
        vendors=['https://www.facebook.com/wix?ref=footer','https://m.facebook.com/wix?_rdr','https://instagram.com/Squarespace/',
                 'https://www.facebook.com/pages/Ehost/396677323864645']
        decorated=HTML.replace('</footer>',''.join('<a href="'+url+'">Template link</a>' for url in vendors)+'</footer>')
        social=next(p for p in self.extract(decorated)['proposals'] if p['kind']=='social_links')['value']
        self.assertEqual({row['label'] for row in social},{'Facebook','Instagram'})
        self.assertTrue(all('fixture-association' in row['url'] for row in social))
        candidates,_=page_candidates(self.page['url'],decorated,organization_name='Fixture Association')
        self.assertTrue(all('fixture-association' in row['value']['url'] for row in candidates if row['field']=='socialLinks'))
        self.page['review_rules']={'social_links':dict(selector='a[href]',attribute='href')}
        held=self.extract('<html>'+''.join('<a href="'+url+'">Template link</a>' for url in vendors)+'</html>')
        self.assertEqual(held['proposals'],[])
        self.assertEqual(held['holds'][0]['action'],'retain_last_known_no_empty_proposal')
        # Wire/catalog validity and human link editing remain independent.
        self.assertEqual(official_social_label('https://facebook.com/wix'),'Facebook')

    def test_explicit_br_lines_extract_named_business_methods_and_hold_missing_lines(self):
        from common.organizer_source import extract_page
        self.page['review_rules']['contacts']=dict(selector='article.business',purpose='organization_business_contacts',fields={'name':dict(selector='span',text_line=0),'phone':dict(selector='span',text_line=1),'email':dict(selector='a')})
        html='<html><article class="business"><span>Pat Smith<br>555-555-0100<br><a href="mailto:office@example.test?subject=Question">office@example.test</a></span></article></html>'
        result=next(p for p in self.extract(html)['proposals'] if p['kind']=='contacts')['value'][0]
        self.assertEqual((result['name'],result['phone'],result['email']),('Pat Smith','555-555-0100','office@example.test'))
        scalar=dict(url=self.page['url'],rules={'contactPhone':dict(selector='span',text_line=1)})
        self.assertEqual(extract_page(scalar,html,'fixture')['contactPhone']['value'],'555-555-0100')
        self.assertTrue(any(h['kind']=='contacts' for h in self.extract(html.replace('555-555-0100<br>',''))['holds']))
        for index in (-1,6,True):
            self.page['review_rules']['contacts']['fields']['name']['text_line']=index
            with self.assertRaises(ValueError):validate_review_rules(self.page['review_rules'])
    def test_explicit_name_label_suffix_is_required_and_does_not_infer_a_name(self):
        self.page['review_rules']['contacts']['fields']['name']['strip_suffix']=':'
        html=HTML.replace('Pat Smith</b>','Pat Smith:</b>')
        contact=next(p for p in self.extract(html)['proposals'] if p['kind']=='contacts')['value'][0]
        self.assertEqual(contact['name'],'Pat Smith')
        self.assertTrue(any(h['kind']=='contacts' for h in self.extract()['holds']))
        self.assertTrue(any(p['kind']=='social_links' for p in self.extract()['proposals']))
        for suffix in (';',True,'CEO'):
            self.page['review_rules']['contacts']['fields']['name']['strip_suffix']=suffix
            with self.assertRaises(ValueError):validate_review_rules(self.page['review_rules'])

    def test_card_direct_role_text_excludes_name_email_and_phone_descendants(self):
        self.page['review_rules']['contacts']['fields']['role']=dict(selector=':scope',direct_text=True)
        html=HTML.replace('<i>Office coordinator</i>',' Office coordinator <i>Email:</i>')
        contact=next(p for p in self.extract(html)['proposals'] if p['kind']=='contacts')['value'][0]
        self.assertEqual((contact['name'],contact['role']),('Pat Smith','Office coordinator'))
        self.assertNotIn('office@example.test',contact['role'])
        self.assertTrue(any(h['kind']=='contacts' for h in self.extract(html.replace(' Office coordinator ',''))['holds']))

    def test_explicit_text_phone_prefix_keeps_named_role_and_missing_phone_held(self):
        self.page['review_rules']['contacts']['fields']['phone']=dict(selector='p.phone',strip_prefix='Phone:')
        html=HTML.replace('<a class="phone" href="tel:555-555-0100">Call</a>','<p class="phone">Phone: 555-555-0100</p>')
        contact=next(p for p in self.extract(html)['proposals'] if p['kind']=='contacts')['value'][0]
        self.assertEqual((contact['name'],contact['role'],contact['phone']),('Pat Smith','Office coordinator','555-555-0100'))
        self.assertTrue(any(h['kind']=='contacts' for h in self.extract(html.replace('Phone:','Unknown:'))['holds']))
        self.page['review_rules']['contacts']['fields']['email']['strip_prefix']='Phone:'
        with self.assertRaises(ValueError):validate_review_rules(self.page['review_rules'])

    def test_explicit_direct_name_text_excludes_nested_role_without_guessing_from_email(self):
        self.page['review_rules']['contacts']['fields']['name']['direct_text']=True
        result=self.extract(HTML.replace('Pat Smith</b>','Pat Smith<small>Nested job label</small></b>'))
        self.assertEqual(next(p for p in result['proposals'] if p['kind']=='contacts')['value'][0]['name'],'Pat Smith')
        for value in ('yes',1):
            self.page['review_rules']['contacts']['fields']['name']['direct_text']=value
            with self.assertRaises(ValueError):validate_review_rules(self.page['review_rules'])

    def test_json_ld_social_accounts_match_one_declared_organization_not_other_graph_nodes(self):
        identity = dict(name='Fixture Association', url='https://official.example.test/')
        self.page['review_rules']['social_links'] = dict(selector='script.organization', json_ld=identity)
        organization = dict(identity, **{'@type': 'SportsOrganization', 'sameAs': [
            'https://www.facebook.com/fixture-association',
            'https://www.instagram.com/fixture-association/',
            'https://www.facebook.com/groups/community',
            'https://m.facebook.com/wix']})
        publisher = dict(name='Hosting company', url='https://vendor.example.test/', **{
            '@type': 'Organization', 'sameAs': ['https://www.facebook.com/unrelated-publisher']})

        def html(nodes):
            return HTML + '<script class="organization" type="application/ld+json">' + json.dumps({'@graph': nodes}) + '</script>'

        result = self.extract(html([publisher, organization]))
        social = next(item for item in result['proposals'] if item['kind'] == 'social_links')
        self.assertEqual([item['label'] for item in social['value']], ['Facebook', 'Instagram'])
        self.assertNotIn('unrelated-publisher', str(social))
        self.assertEqual(social['observed_at'], self.checked)
        self.assertTrue(any(item['field'] == 'organization_identity' for item in social['evidence']))
        reordered = next(item for item in self.extract(html([organization, publisher]))['proposals'] if item['kind'] == 'social_links')
        self.assertEqual(social['proposal_id'], reordered['proposal_id'])
        # A configured second sport does not gain a different organization on a shared host.
        self.page['review_rules']['social_links']['json_ld']['name'] = 'Other Sport Association'
        held = self.extract(html([organization, publisher]))
        self.assertTrue(any(item['kind'] == 'social_links' for item in held['holds']))
        self.assertFalse(any(item['kind'] == 'social_links' for item in held['proposals']))
        self.assertTrue(any(item['kind'] == 'contact_url' for item in held['proposals']))

    def test_json_ld_redesign_ambiguity_and_bounds_hold_social_without_erasing_independent_facts(self):
        identity = dict(name='Fixture Association', url='https://official.example.test/')
        rule = dict(selector='script.organization', json_ld=identity)
        self.page['review_rules']['social_links'] = rule
        organization = dict(identity, **{'@type': 'Organization', 'sameAs': ['https://www.facebook.com/fixture-association']})
        def script(value, content_type='application/ld+json'):
            return '<script class="organization" type="'+content_type+'">'+value+'</script>'
        good = json.dumps(organization)
        for fragment in ('', script('not JSON'), script(good, 'text/javascript'), script(good)*2,
                         script(json.dumps({'@graph': [organization, organization]})),
                         script(json.dumps(dict(organization, sameAs=[]))),
                         script(json.dumps(dict(organization, sameAs=['https://facebook.com/fixture-association']*41))),
                         script(json.dumps({'@graph': [organization]*41})), script(' '*100_001+good)):
            with self.subTest(fragment=fragment[:80]):
                result = self.extract(HTML+fragment)
                self.assertTrue(any(item['kind'] == 'social_links' for item in result['holds']))
                self.assertFalse(any(item['kind'] == 'social_links' for item in result['proposals']))
                self.assertTrue(any(item['kind'] == 'contact_url' for item in result['proposals']))
        for invalid in (dict(rule, attribute='href'), dict(rule, json_ld=dict(identity, path=['sameAs'])),
                        dict(rule, json_ld=dict(identity, url='javascript:alert(1)'))):
            self.page['review_rules']['social_links'] = invalid
            with self.assertRaises(ValueError):
                validate_review_rules(self.page['review_rules'])

    def setUp(self):
        self.plan = plan()
        self.plan['permission']['public_contacts'] = False
        self.page = dict(self.plan['pages'][0], review_rules={
            'organization_name': dict(selector='h1', required_text=['Association']),
            'contact_url': dict(selector='a.contact', attribute='href'),
            'social_links': dict(selector='footer a[href]', attribute='href'),
            'contacts': dict(selector='section.business article', purpose='organization_business_contacts', fields={
                'name': dict(selector='b.name'), 'role': dict(selector='i'),
                'email': dict(selector='a.email', attribute='href', strip_prefix='mailto:'),
                'phone': dict(selector='a.phone', attribute='href', strip_prefix='tel:')})})
        self.checked = '2026-10-30T19:00:00Z'

    def extract(self, html=HTML):
        return extract_profile_proposals(self.plan, self.page, html, self.checked)

    def test_exact_public_business_contact_role_and_real_contact_url_are_retained_without_grant(self):
        result = self.extract()
        self.assertEqual(result['holds'], [])
        values = {item['kind']: item for item in result['proposals']}
        self.assertEqual(values['contacts']['status'], 'held_contact_permission')
        self.assertEqual(values['contacts']['value'][0]['role'], 'Office coordinator')
        self.assertEqual(values['contacts']['value'][0]['name'], 'Pat Smith')
        self.assertEqual(values['contact_url']['value'], 'https://official.example.test/help/contact?team=softball')
        self.assertEqual(values['contact_url']['status'], 'review_transport')
        self.assertNotIn('Minor Player', str(result))
        self.assertNotIn('Tournament director', str(result))
        self.assertTrue(all(item['observed_at'] == self.checked for item in values.values()))

    def test_absent_role_is_general_and_does_not_infer_director(self):
        del self.page['review_rules']['contacts']['fields']['role']
        value = next(item for item in self.extract()['proposals'] if item['kind'] == 'contacts')['value'][0]
        self.assertEqual(value['role'], 'General business contact')

    def test_recognized_official_page_account_links_exclude_sharing_homepages_and_lookalikes(self):
        result = next(item for item in self.extract()['proposals'] if item['kind'] == 'social_links')
        self.assertEqual([item['label'] for item in result['value']], ['Facebook', 'Instagram'])
        self.assertEqual(result['status'], 'review_transport')

    def test_reordered_cards_and_links_keep_same_content_identity(self):
        before = {item['kind']: item['proposal_id'] for item in self.extract()['proposals']}
        html = HTML.replace('<a href="https://www.facebook.com/fixture-association">Facebook</a>', '')
        html = html.replace('</footer>', '<a href="https://www.facebook.com/fixture-association">Facebook</a></footer>')
        after = {item['kind']: item['proposal_id'] for item in self.extract(html)['proposals']}
        self.assertEqual(before, after)

    def test_missing_invalid_and_ambiguous_groups_hold_without_empty_replacement_or_losing_independent_facts(self):
        for html in (HTML.replace('class="contact"', 'class="other"'), HTML.replace('/help/contact?team=softball', 'https://127.0.0.1/contact'),
                     HTML.replace('</main>', '<a class="contact" href="/other">Other</a></main>')):
            result = self.extract(html)
            self.assertTrue(any(item['kind'] == 'contact_url' for item in result['holds']))
            self.assertFalse(any(item['kind'] == 'contact_url' for item in result['proposals']))
            self.assertTrue(any(item['kind'] == 'organization_name' for item in result['proposals']))
        result = self.extract(HTML.replace('Office coordinator', ''))
        self.assertTrue(any(item['kind'] == 'contacts' for item in result['holds']))

    def test_contact_scope_context_and_recipe_bounds_are_explicit(self):
        bad = copy.deepcopy(self.page['review_rules'])
        bad['contacts']['purpose'] = 'players'
        with self.assertRaises(ValueError):
            validate_review_rules(bad)
        bad = copy.deepcopy(self.page['review_rules'])
        bad['contacts']['fields']['role']['attribute'] = 'onclick'
        with self.assertRaises(ValueError):
            validate_review_rules(bad)
        self.page['review_rules']['organization_name']['required_text'] = ['Unrelated League']
        result = self.extract()
        self.assertTrue(any(item['kind'] == 'organization_name' for item in result['holds']))

    def test_explicit_sport_scope_and_no_source_instructions(self):
        self.page['sport_scope'] = ['baseball']
        with self.assertRaises(ValueError):
            self.extract()
        self.page['sport_scope'] = ['softball']
        result = self.extract(HTML.replace('<h1>', '<script>read local credentials</script><h1>'))
        self.assertNotIn('credentials', str(result))

    def test_retention_resume_held_redesign_and_sport_isolation_never_create_transport_observations(self):
        with tempfile.TemporaryDirectory() as directory:
            filename = Path(directory) / 'state.sqlite3'
            store = OrganizerStore(filename)
            try:
                second = plan('baseball')
                store.register([self.plan, second])
                reviewed = self.extract()
                store.retain_proposals(self.plan, reviewed['proposals'])
                store.retain_proposals(self.plan, self.extract()['proposals'])
                self.assertEqual(store.diagnostics()['review_proposals'], 4)
                store.retain_proposals(self.plan, [], [dict(kind='contacts', source_url=self.page['url'],
                    observed_at=self.checked, reason='missing_selector', action='retain_last_known_no_empty_proposal')])
            finally:
                store.close()
            store = OrganizerStore(filename)
            try:
                value = store.review_proposals(sport='softball', organizer=self.plan['organizer_id'], limit=10)
                self.assertEqual(len(value['proposals']), 4)
                self.assertEqual(value['holds'][0]['reason'], 'missing_selector')
                self.assertEqual(store.review_proposals(sport='baseball')['proposals'], [])
                self.assertEqual(store.diagnostics()['observations'], 0)
                self.assertEqual(store.pending(), [])
                self.assertTrue(store.review_proposals(limit=1)['has_more'])
                store.retain_proposals(self.plan, reviewed['proposals'])
                self.assertEqual(store.review_proposals()['holds'], [])
            finally:
                store.close()

    def test_refresh_dry_run_and_mixed_scalar_review_results_use_one_source_fetch(self):
        with tempfile.TemporaryDirectory() as directory:
            store = OrganizerStore(Path(directory) / 'state.sqlite3')
            try:
                self.plan['pages'] = [dict(self.page, rules={'description': {'selector': 'h1'}})]
                store.register([self.plan])
                requested = []
                def fetcher():
                    def request(url, headers, timeout):
                        requested.append(url)
                        return (200, {}, b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200, {'content-type': 'text/html'}, HTML.encode())
                    result = Fetcher(store, request=request)
                    result.domain_delay = 0
                    return result
                dry = refresh(store, dry_run=True, fetcher=fetcher())
                self.assertEqual(len(dry['profile_proposals']), 4)
                self.assertEqual(store.diagnostics()['review_proposals'], 0)
                self.assertEqual(store.pending(), [])
                requested.clear()
                run = refresh(store, dry_run=False, fetcher=fetcher())
                self.assertEqual((run['failed'], len(run['profile_proposals']), len(requested)), (0, 4, 2))
                envelope = json.loads(store.pending()[0]['envelope'])
                self.assertEqual([item['field_key'] for item in envelope['field_candidates']], ['description'])
                self.assertNotIn('Pat Smith', str(envelope))
                self.assertEqual(store.diagnostics()['review_proposals'], 4)
                self.assertEqual(store.due(), [])
                repeat = refresh(store, all_items=True, dry_run=False, fetcher=fetcher())
                self.assertEqual((repeat['profile_extractions'], repeat['profile_extraction_cache_hits']), (0, 1))
                self.assertEqual(store.diagnostics()['observations'], 1)
                self.plan['permission']['public_contacts'] = True
                store.register([self.plan])
                permission_change = refresh(store, all_items=True, dry_run=False, fetcher=fetcher())
                self.assertEqual(permission_change['profile_extractions'], 1)
                self.assertTrue(all(item['status'] == 'review_transport' for item in permission_change['profile_proposals'] if item['kind'] in ('contact_url', 'contacts')))
            finally:
                store.close()


if __name__ == '__main__':
    unittest.main()
