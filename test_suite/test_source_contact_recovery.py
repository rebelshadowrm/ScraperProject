import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from common.softball_contacts import fasa_director_facts, usssa_event_contact_facts, cloudflare_email, pg_contact_facts, pg_division_facts, usssa_contact_facts, connect_event_contact_facts, alliance_external_contact_facts


class SourceContactRecoveryTests(unittest.TestCase):
    def test_alliance_external_contacts_use_event_blocks_and_matching_dates(self):
        email = 'event@example.test'
        encoded = bytes([37] + [byte ^ 37 for byte in email.encode()]).hex()
        soup = BeautifulSoup(f'''<meta itemprop="startDate" content="2026-10-24T04:00:00">
            <h2>Contact</h2><div itemprop="performer"><div itemprop="name">Synthetic Contact</div>
            <div itemprop="telephone">818-555-0100</div><span data-cfemail="{encoded}"></span></div>
            <footer>Unrelated contact</footer>''', 'html.parser')
        args = dict(expected_title='Synthetic event', start_date='2026-10-24')
        url = 'https://softball.exposureevents.com/42/synthetic-event'
        self.assertEqual(alliance_external_contact_facts(soup, url, **args), {
            'tournamentContactName': 'Synthetic Contact', 'contactEmail': email, 'contactPhone': '818-555-0100'})
        self.assertEqual(alliance_external_contact_facts(soup, url, **{**args, 'start_date': '2027-10-24'}), {})
        tc = BeautifulSoup('''<div class="text-row"><div class="item-title">Dates:</div><div>October 23-25, 2026</div></div>
            <div class="text-row"><div class="item-title">Contact:</div><a href="mailto:event@example.test">Contact</a></div>
            <footer><a href="mailto:unrelated@example.test">Other</a></footer>''', 'html.parser')
        self.assertEqual(alliance_external_contact_facts(tc, 'https://www.triplecrownfastpitch.com/events/ronald-mcdonald-session-2',
            expected_title='Ronald McDonald Session 2', start_date='2026-10-23'), {'contactEmail': email})
    def test_fasa_explicit_paragraph_role_only(self):
        soup = BeautifulSoup('<p>TOURNAMENT DIRECTOR</p><p>Synthetic Director</p><p>281-555-0100</p>', 'html.parser')
        self.assertEqual(fasa_director_facts(soup), {'directorName': 'Synthetic Director'})
        self.assertEqual(fasa_director_facts(BeautifulSoup('<p>Contact Synthetic Director</p>', 'html.parser')), {})

    def test_usssa_general_contact_does_not_become_a_director(self):
        soup = BeautifulSoup('<div class="_winfo"><div class="_text">For this event, please contact:</div><h3>Synthetic Contact</h3></div>', 'html.parser')
        self.assertEqual(usssa_contact_facts(soup), {'tournamentContactName': 'Synthetic Contact'})
        soup.select_one('._text').string = 'Tournament Director'
        self.assertEqual(usssa_contact_facts(soup)['directorName'], 'Synthetic Contact')

    def test_usssa_explicit_event_role_is_distinct_from_division_and_host(self):
        payload = {'eventID': 42, 'info': {'eventName': 'Synthetic Cup', 'startDate': 'Nov 01, 2026',
            'eventDirectorName': 'Event Director', 'eventDirectorEmail': 'event@example.test', 'hostName': 'General Host'},
            'divisionDirectors': [{'division_id': 1, 'name': 'Division Director', 'DirType': 'Division'}]}
        args = dict(event_id=42, expected_title='Synthetic Cup', start_date='2026-11-01')
        facts = usssa_event_contact_facts(payload, **args)
        self.assertEqual(facts['directorName'], 'Event Director')
        self.assertEqual(facts['usssa_event_contact']['divisionDirectors'][0]['name'], 'Division Director')
        payload['info']['eventDirectorName'] = ''
        self.assertNotIn('directorName', usssa_event_contact_facts(payload, **args))
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            usssa_event_contact_facts(payload, **{**args, 'event_id': 43})
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            usssa_event_contact_facts(payload, **{**args, 'start_date': '2027-11-01'})

    def test_connect_contact_requires_matching_event_and_source_date(self):
        soup = BeautifulSoup('''<div class="section-heading"><h1>2026 Scenic City Fall Softball Tournament</h1></div>
            <h5>DATES</h5><p>Friday, November 6 to Sunday, November 8, 2026</p>
            <h5>Tournament Directors</h5><p><a href="mailto:event@example.test">Synthetic Director</a></p>''', 'html.parser')
        url = 'https://www.connectsportsevents.com/scenic-city-fall-2026/'
        expected = dict(expected_title='2026 Scenic City Fall', start_date='2026-11-06')
        self.assertEqual(connect_event_contact_facts(soup, url, **expected), {'directorName': 'Synthetic Director', 'contactEmail': 'event@example.test'})
        self.assertEqual(connect_event_contact_facts(soup, url, **{**expected, 'expected_title': 'Other Tournament'}), {})
        self.assertEqual(connect_event_contact_facts(soup, url, **{**expected, 'start_date': '2027-11-06'}), {})
        ray = str(soup).replace('2026 Scenic City Fall Softball Tournament', '2026 Ray Seymour Invitational').replace('Tournament Directors', 'Tournament Director(s)')
        self.assertEqual(connect_event_contact_facts(BeautifulSoup(ray, 'html.parser'),
            'https://www.connectsportsevents.com/ray-seymour-invitational-2026/',
            expected_title='2026 Ray Seymour Invitational', start_date='2026-11-06')['directorName'], 'Synthetic Director')
        from scrapers.alliance_fastpitch_scraper import AllianceFastpitchScraper
        scraper = AllianceFastpitchScraper()
        source = url + '#alliance-event=42'
        scraper._listing_rows = {source: {'event_name': '<a>2026 Scenic City Fall</a>',
            'dates': 'Nov 6 - Nov 8, 2026', 'age_divisions': '14u', 'state': 'TN', 'city': 'Chattanooga', 'event_type': 'Qualifier'}}
        with patch('scrapers.alliance_fastpitch_scraper.fetch_listing', return_value=str(soup)) as fetch:
            row = scraper.extract_event_details(source)
        self.assertEqual(row['Email'], 'event@example.test')
        self.assertEqual(scraper.source_details[source]['directorName'], 'Synthetic Director')
        self.assertEqual(scraper.source_details[source]['source_event_type'], 'Qualifier')
        fetch.assert_called_once_with(url)
    def test_public_cloudflare_rendering_is_decoded_without_guessing(self):
        email = 'director@example.test'
        encoded = bytes([37] + [byte ^ 37 for byte in email.encode()]).hex()
        soup = BeautifulSoup(f'<span data-cfemail="{encoded}">[email protected]</span>', 'html.parser')
        self.assertEqual(cloudflare_email(soup.span), email)
        self.assertEqual(cloudflare_email(None), '')
        soup.span['data-cfemail'] = 'malformed'
        self.assertEqual(cloudflare_email(soup.span), '')

    def test_pg_role_and_destination_are_independent_from_organization_and_title(self):
        soup = BeautifulSoup('''<h1>Invitational HS mystery</h1>
            <span id="prefix_fvEventContact_lblDirectorName">Synthetic Director</span>
            <a id="prefix_EventHeader1_hlSideMenuContact" href="Contact.aspx?event=42">Contact us</a>
            <a id="prefix_rptDivisions_hlDivisions_0" href="/Events/Default.aspx?event=43">12U (A)</a>
            <a id="prefix_rptDivisions_hlDivisions_1" href="/Events/Default.aspx?event=42">18U (B)</a>''', 'html.parser')
        url = 'https://www.perfectgame.org/Events/Default.aspx?event=42'
        self.assertEqual(pg_contact_facts(soup, url), {
            'directorName': 'Synthetic Director', 'organizer_contact': {'form': {
                'page_url': 'https://www.perfectgame.org/Events/Contact.aspx?event=42',
                'action_label': 'Contact event director'}}})
        self.assertEqual(pg_division_facts(soup, url), {
            'age_groups': ['18u'], 'competition_class': 'B', 'classification_source_label': '18U (B)'})
        self.assertEqual(pg_division_facts(soup, url.replace('42', '44')), {})
        soup.select_one('[id$="hlSideMenuContact"]')['href'] = 'javascript:bad()'
        self.assertNotIn('organizer_contact', pg_contact_facts(soup, url))


if __name__ == '__main__':
    unittest.main()
