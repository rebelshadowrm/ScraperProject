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
    if parts.hostname != 'www.connectsportsevents.com' or not re.fullmatch(r'/(?:scenic-city-fall|ray-seymour-invitational)-20\d{2}/', parts.path):
        return {}
    title = soup.select_one('.section-heading h1')
    words = lambda value: set(re.findall(r'[a-z0-9]+', value.lower()))
    if not title or not words(expected_title).issubset(words(title.get_text(' ', strip=True))):
        return {}
    dates_heading = next((h for h in soup.select('h5') if ''.join(h.find_all(string=True, recursive=False)).strip() == 'DATES'), None)
    dates = (dates_heading.find('p', recursive=False) or dates_heading.find_next_sibling('p')) if dates_heading else None
    start = date.fromisoformat(start_date[:10])
    label = dates.get_text(' ', strip=True) if dates else ''
    if not re.search(rf'\b{start:%B}\s+{start.day}\b', label) or str(start.year) not in label:
        return {}
    heading = next((h for h in soup.select('h5') if h.get_text(strip=True) in ('Tournament Directors', 'Tournament Director(s)')), None)
    block = heading.find_next_sibling('p') if heading else None
    links = block.select('a[href^="mailto:"]') if block else []
    if not links:
        return {}
    return {'directorName': '; '.join(a.get_text(' ', strip=True) for a in links),
            'contactEmail': links[0]['href'][7:]}


def alliance_external_contact_facts(soup, url, *, expected_title, start_date):
    """Only observed event contact blocks with matching explicit source dates."""
    facts = connect_event_contact_facts(soup, url, expected_title=expected_title, start_date=start_date)
    if facts:
        return facts
    parts = urlsplit(url)
    if parts.hostname == 'softball.exposureevents.com' and re.match(r'^/[1-9]\d*/', parts.path):
        dates = soup.select_one('[itemprop="startDate"][content]')
        if not dates or dates['content'][:10] != start_date[:10]:
            return {}
        heading = next((h for h in soup.select('h2') if h.get_text(strip=True) == 'Contact'), None)
        person = heading.find_next_sibling(attrs={'itemprop': 'performer'}) if heading else None
        if not person:
            return {}
        name, phone = person.select_one('[itemprop="name"]'), person.select_one('[itemprop="telephone"]')
        email = cloudflare_email(person.select_one('[data-cfemail]'))
        return {key: value for key, value in dict(tournamentContactName=name.get_text(' ', strip=True) if name else '',
            contactEmail=email, contactPhone=phone.get_text(' ', strip=True) if phone else '').items() if value}
    if parts.hostname == 'www.triplecrownfastpitch.com' and parts.path == '/events/ronald-mcdonald-session-2':
        from scrapers.triplecrown_scraper import _parse_month_day_range
        from datetime import datetime
        rows = {n.get_text(strip=True): n.parent for n in soup.select('.text-row > .item-title')}
        dates = rows.get('Dates:')
        if not dates:
            return {}
        start, _ = _parse_month_day_range(dates.get_text(' ', strip=True).removeprefix('Dates:').strip())
        if not start or datetime.strptime(start, '%m/%d/%Y').date().isoformat() != start_date[:10]:
            return {}
        contact = rows.get('Contact:')
        link = contact.select_one('a[href^="mailto:"]') if contact else None
        if not link:
            return {}
        return {'contactEmail': link['href'][7:]}
    return {}


def usssa_event_contact_facts(payload, *, event_id, expected_title, start_date):
    """Observed eventDashboard role contract. Never promote host/division contacts."""
    from datetime import datetime
    info = payload.get('info') or {}
    if (str(payload.get('eventID')) != str(event_id)
            or info.get('eventName', '').strip().casefold() != expected_title.strip().casefold()
            or datetime.strptime(info.get('startDate', ''), '%b %d, %Y').date().isoformat() != start_date[:10]):
        raise ValueError('USSSA contact response identity/title/date mismatch')
    fields = ('eventDirectorID', 'eventDirectorName', 'eventDirectorEmail', 'eventDirectorPhone',
              'secondDirectorID', 'secondDirectorName', 'secondDirectorEmail', 'secondDirectorPhone',
              'hostName', 'hostEmail', 'hostPhone')
    contact = {key: info.get(key) for key in fields}
    contact['eventId'] = str(event_id)
    contact['divisionDirectors'] = [{key: row.get(key) for key in
        ('division_id', 'event_id', 'name', 'email1', 'workPhone', 'DirType')}
        for row in payload.get('divisionDirectors', [])]
    facts = {'usssa_event_contact': contact}
    name = str(info.get('eventDirectorName') or '').strip()
    if name and name.lower() not in ('name?', 'n/a', 'na', 'unknown'):
        facts['directorName'] = name
    return facts


def fasa_director_facts(soup):
    """Explicit standalone paragraph role label; unrelated prose is not a role."""
    for label in soup.select('p'):
        if label.get_text(' ', strip=True).casefold().rstrip(':') != 'tournament director':
            continue
        name = label.find_next_sibling('p')
        value = name.get_text(' ', strip=True) if name else ''
        if 2 <= len(value) <= 160 and re.fullmatch(r"[^\W\d_][^\d@<>\n]{1,159}", value, re.UNICODE):
            return {'directorName': value}
    return {}
