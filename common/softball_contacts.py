"""Public source contact facts; publication permission remains a receiver policy."""
import re
from urllib.parse import urljoin, urlsplit, parse_qs


def cloudflare_email(node):
    """Decode the provider's public email rendering, rejecting malformed bytes."""
    value = node.get('data-cfemail', '') if node else ''
    if not re.fullmatch(r'(?:[0-9a-fA-F]{2}){4,321}', value):
        return ''
    raw = bytes.fromhex(value)
    try:
        email = bytes(byte ^ raw[0] for byte in raw[1:]).decode('utf-8')
    except UnicodeDecodeError:
        return ''
    return email if re.fullmatch(r'[^\s@?&#]+@[^\s@?&#]+\.[^\s@?&#]+', email) else ''


def pg_contact_facts(soup, url):
    """PG identifies its director and contact destination through stable field IDs."""
    director = soup.select_one('[id$="fvEventContact_lblDirectorName"]')
    contact = soup.select_one('[id$="EventHeader1_hlSideMenuContact"][href]')
    facts = {}
    if director:
        facts['directorName'] = director.get_text(' ', strip=True)
    if contact:
        destination = urljoin(url, contact['href'])
        if destination.startswith('https://www.perfectgame.org/Events/Contact.aspx?event='):
            facts['organizer_contact'] = {'form': {'page_url': destination, 'action_label': 'Contact event director'}}
    return facts


def pg_division_facts(soup, url):
    """Only this event's labelled division link, never the event's freeform name."""
    event_id = parse_qs(urlsplit(url).query).get('event')
    for link in soup.select('[id*="rptDivisions_hlDivisions"][href]'):
        if parse_qs(urlsplit(urljoin(url, link['href'])).query).get('event') != event_id:
            continue
        label = link.get_text(' ', strip=True)
        match = re.fullmatch(r'(\d{1,2}(?:/\d{1,2})*U|HS|High School)\s*(?:\((Open|Invite|A|AA|B|BB|C|Rec|All-Star|Gold)\))?', label, re.I)
        if match:
            from common.age_groups import age_tokens
            return dict(age_groups=age_tokens(match[1]), competition_class=match[2] or '', classification_source_label=label)
    return {}


def usssa_contact_facts(soup):
    """The ordinary 'please contact' block does not establish a director role."""
    block = soup.select_one('div._winfo')
    if not block:
        return {}
    name = block.select_one('h3')
    facts = {'tournamentContactName': name.get_text(' ', strip=True)} if name else {}
    label = block.select_one('._text')
    if name and label and re.search(r'\b(?:tournament|event) director\b', label.get_text(' ', strip=True), re.I):
        facts['directorName'] = name.get_text(' ', strip=True)
    return facts


def connect_event_contact_facts(soup, url, *, expected_title, start_date):
    """Verify the observed Scenic City event header/dates before using its block."""
    from datetime import date
    parts = urlsplit(url)
    if parts.hostname != 'www.connectsportsevents.com' or not re.fullmatch(r'/scenic-city-fall-20\d{2}/', parts.path):
        return {}
    title = soup.select_one('.section-heading h1')
    words = lambda value: set(re.findall(r'[a-z0-9]+', value.lower()))
    if not title or not words(expected_title).issubset(words(title.get_text(' ', strip=True))):
        return {}
    dates = next((h.find_next_sibling('p') for h in soup.select('h5') if h.get_text(strip=True) == 'DATES'), None)
    start = date.fromisoformat(start_date[:10])
    label = dates.get_text(' ', strip=True) if dates else ''
    if not re.search(rf'\b{start:%B}\s+{start.day}\b', label) or str(start.year) not in label:
        return {}
    heading = next((h for h in soup.select('h5') if h.get_text(strip=True) == 'Tournament Directors'), None)
    block = heading.find_next_sibling('p') if heading else None
    links = block.select('a[href^="mailto:"]') if block else []
    if not links:
        return {}
    return {'directorName': '; '.join(a.get_text(' ', strip=True) for a in links),
            'contactEmail': links[0]['href'][7:]}
