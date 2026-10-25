import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from common.softball_contacts import cloudflare_email, pg_contact_facts, pg_division_facts, usssa_contact_facts, connect_event_contact_facts


class SourceContactRecoveryTests(unittest.TestCase):
    def test_usssa_general_contact_does_not_become_a_director(self):
        soup = BeautifulSoup('<div class="_winfo"><div class="_text">For this event, please contact:</div><h3>Synthetic Contact</h3></div>', 'html.parser')
        self.assertEqual(usssa_contact_facts(soup), {'tournamentContactName': 'Synthetic Contact'})
        soup.select_one('._text').string = 'Tournament Director'
        self.assertEqual(usssa_contact_facts(soup)['directorName'], 'Synthetic Contact')

    def test_connect_contact_requires_matching_event_and_source_date(self):
        soup = BeautifulSoup('''<div class="section-heading"><h1>2026 Scenic City Fall Softball Tournament</h1></div>
            <h5>DATES</h5><p>Friday, November 6 to Sunday, November 8, 2026</p>
            <h5>Tournament Directors</h5><p><a href="mailto:event@example.test">Synthetic Director</a></p>''', 'html.parser')
        url = 'https://www.connectsportsevents.com/scenic-city-fall-2026/'
        expected = dict(expected_title='2026 Scenic City Fall', start_date='2026-11-06')
        self.assertEqual(connect_event_contact_facts(soup, url, **expected), {'directorName': 'Synthetic Director', 'contactEmail': 'event@example.test'})
        self.assertEqual(connect_event_contact_facts(soup, url, **{**expected, 'expected_title': 'Other Tournament'}), {})
        self.assertEqual(connect_event_contact_facts(soup, url, **{**expected, 'start_date': '2027-11-06'}), {})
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
