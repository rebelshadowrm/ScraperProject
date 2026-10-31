"""Replay concise approved-page excerpts; never request a live provider."""
import json
import unittest
from pathlib import Path

from common.organizer_contract import validate_plan
from common.organizer_source import extract_page, SourceFailure
from test_organizer_refresh import plan


class AboutRecipeTests(unittest.TestCase):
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
