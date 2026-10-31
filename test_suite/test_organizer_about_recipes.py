"""Replay concise approved-page excerpts; never request a live provider."""
import json
import unittest
from pathlib import Path

from common.organizer_contract import validate_plan
from common.organizer_source import extract_page, SourceFailure
from test_organizer_refresh import plan


class AboutRecipeTests(unittest.TestCase):
    def test_bounded_mission_section_preserves_source_and_holds_changed_markers(self):
        configured=plan();page=configured['pages'][0]
        page['rules']={'description':dict(selector='main',text_between=dict(start='Fixture Organization was built',end='Personal biography continues.'),required_text=['Fixture Organization','fair competition'])}
        validate_plan(configured)
        html='<html><main>Founder biography. Fixture Organization was built for fair competition and clear tournament policies. Personal biography continues.</main></html>'
        self.assertEqual(extract_page(page,html,'section-1')['description']['value'],'Fixture Organization was built for fair competition and clear tournament policies.')
        for broken in (html.replace('was built','is different'),html.replace('Personal biography continues.',''),html.replace('Founder biography.','Fixture Organization was built again.')):
            with self.assertRaises(SourceFailure):extract_page(page,broken,'section-1')
        page['rules']={'city':dict(selector='main',text_between=dict(start='A',end='B'))}
        with self.assertRaises(ValueError):validate_plan(configured)

    def test_public_json_fragment_is_data_only_and_scoped_to_organization_about(self):
        configured=plan()
        page=configured['pages'][0]
        page['json_html']=dict(assignment="PagesStructures['about']",path=['structures',0,'formattedText'])
        page['rules']={'description':dict(selector='#source-fragment p',text_sentences=2,required_text=['Fixture Organization'])}
        validate_plan(configured)
        data={'structures':[{'formattedText':'<p>Fixture Organization serves regional softball. We operate tournaments. An unnecessary third sentence.</p>'},
                            {'formattedText':'<p>Player names outside the selected About node must not enter the profile.</p>'}]}
        body="PagesStructures['about'] = "+json.dumps(data)+';'
        fact=extract_page(page,body,'public-json-1')['description']
        self.assertEqual(fact['value'],'Fixture Organization serves regional softball. We operate tournaments.')
        self.assertEqual(fact['source_url'],page['url'])
        for malformed in (body.replace("['about']","['other']"),body+'alert(1);',body.replace('"formattedText"','"removed"'),
                          "PagesStructures['about'] = "+json.dumps({'structures':[{'formattedText':'x'*50001}]})):
            with self.assertRaises(SourceFailure):extract_page(page,malformed,'public-json-1')
        for invalid in (dict(assignment='eval()',path=['x']),dict(assignment='Pages',path=[True]),dict(assignment='Pages',path=['x']*13)):
            page['json_html']=invalid
            with self.assertRaises(ValueError):validate_plan(configured)

    def test_public_json_link_is_exact_and_uses_existing_social_validation(self):
        from common.organizer_proposals import extract_profile_proposals
        configured=plan()
        page=configured['pages'][0]
        page['json_html']=dict(assignment='Footer',path=['facebook'],format='link')
        page['rules']={}
        page['review_rules']={'social_links':dict(selector='#source-fragment a',attribute='href')}
        configured['observation_version']=2
        body='Footer = '+json.dumps({'facebook':'https://www.facebook.com/fixtureorganization/','twitter':'https://twitter.com/unrelatedEmployee'})+';'
        result=extract_profile_proposals(configured,page,body,'2026-10-31T00:00:00+00:00')
        self.assertEqual(result['proposals'][0]['value'],[dict(label='Facebook',url='https://www.facebook.com/fixtureorganization/')])
        self.assertEqual(result['holds'],[])
        with self.assertRaises(SourceFailure):
            extract_page(page,'Footer = '+json.dumps({'facebook':'file:///local'}),'public-json-1')

    def test_official_organization_summary_excerpts_avoid_event_metadata(self):
        fixtures = json.loads((Path(__file__).parent / 'fixtures/organizer_about_replay.json').read_text(encoding='utf-8'))
        self.assertEqual(len(fixtures), 2)
        for fixture in fixtures:
            page = dict(url=fixture['source_url'], rules={'description': dict(selector=fixture['selector'], required_text=fixture['required_text'])})
            fact = extract_page(page, fixture['html'], fixture['recipe'])['description']
            self.assertEqual(fact['digest'], fixture['expected_digest'])
            self.assertEqual(fact['source_url'], fixture['source_url'])
            self.assertLessEqual(len(fact['value'].split()), 25)
            # A retained CSS route alone cannot certify a redesigned/repurposed
            # paragraph. Literal organization context must still be present.
            for term in fixture['required_text']:
                broken = fixture['html'].replace(term, 'REPLACED')
                with self.assertRaises(SourceFailure):
                    extract_page(page, broken, fixture['recipe'])

    def test_context_guard_is_literal_bounded_configuration(self):
        configured = plan()
        rule = configured['pages'][0]['rules']['description']
        for invalid in ('organization', [''], ['x' * 121], ['term'] * 9, [None]):
            rule['required_text'] = invalid
            with self.assertRaises(ValueError):
                validate_plan(configured)
        rule['required_text'] = ['Program', 'summary']
        validate_plan(configured)
        fact = extract_page(configured['pages'][0], '<html><main><p>Program summary</p><a class="phone" href="tel:555-555-0100">Call</a></main></html>', 'context-1')
        self.assertEqual(fact['description']['value'], 'Program summary')

    def test_geography_literal_must_remain_in_source_and_supported_field(self):
        configured=plan()
        configured['pages'][0]['rules']={'primaryRegion':dict(selector='title',extract_literal='Texas')}
        validate_plan(configured)
        page=configured['pages'][0]
        self.assertEqual(extract_page(page,'<html><title>Our Texas organization</title></html>','region-1')['primaryRegion']['value'],'Texas')
        for title in ('Our New Mexico organization','Our Texastown organization'):
            with self.assertRaises(SourceFailure): extract_page(page,'<html><title>'+title+'</title></html>','region-1')
        configured['pages'][0]['rules']={'description':dict(selector='p',extract_literal='Invented About')}
        with self.assertRaises(ValueError): validate_plan(configured)


if __name__ == '__main__':
    unittest.main()
