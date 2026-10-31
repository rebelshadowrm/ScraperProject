"""Bounded one-time official-page discovery using the existing source transport.

Produces source-backed candidates/recipes, never publication or authority grants.
Routine refresh executes reviewed recipes, not this discovery pass.
"""
import json
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup
from common.organizer_contract import GATED_SOURCE_DOMAINS, digest, public_url, utcnow, validate_value
from common.organizer_inventory import meaningful_about
from common.organizer_profile_contract import source_social_label, office_unit_contact
from common.organizer_source import SourceFailure


def profile_discovery_url(url):
    # Company staff/About pages are useful; player directories and editorial or
    # event content are outside organizer-profile discovery, even when their
    # link text happens to contain "staff", "team" or "about".
    return not re.search(r'/(?:news|players?|rosters?|rankings|teams|events?|tournaments?|my-account|account|login|logout|sign-in|sign-up|dashboard)(?:/|$)',urlsplit(url).path,re.I)


def css_path(node):
    pieces = []
    while node and node.name and node.name != '[document]':
        if node.get('id') and re.fullmatch(r'[A-Za-z][\w-]*', node['id']):
            pieces.insert(0, '#' + node['id'])
            break
        siblings = node.parent.find_all(node.name, recursive=False) if node.parent else [node]
        index = next(i for i, sibling in enumerate(siblings, 1) if sibling is node)
        pieces.insert(0, f'{node.name}:nth-of-type({index})')
        node = node.parent
    return ' > '.join(pieces)


def page_candidates(url, body, *, organization_name=None):
    if not profile_discovery_url(url):
        return [], []
    soup = BeautifulSoup(body, 'html.parser')
    for node in soup(['script','style','noscript','template']):
        node.decompose()
    facts, links = [], []
    about_page = bool(re.search(r'about|mission|who-we-are', url, re.I))
    paragraphs = soup.select('main p, article p, [role="main"] p, section p, [id*="about" i] p, [class*="about" i] p, footer p')
    if about_page:
        paragraphs = [node for node in soup.select('p, td, div, section') if not node.find(['p','div','td','section'])
                      and not node.find_parent(['nav','header','footer'])]
        # Older About pages split a mission sentence across nested DIVs. Keep
        # the nearest bounded enclosing paragraph, not a whole page/nav block.
        for text_node in soup.find_all(string=re.compile(r'\bmission\b',re.I)):
            node=text_node.parent
            while node and node.name in ('span','strong','b','div','p','section'):
                text=' '.join(node.get_text(' ',strip=True).split())
                if 60 <= len(text) <= 1200 and not node.find_parent(['nav','header','footer']):
                    paragraphs.append(node)
                    break
                if len(text)>1200: break
                node=node.parent
    for node in paragraphs:
        text = ' '.join(node.get_text(' ', strip=True).split())
        transform = {}
        if about_page and len(text) > 1200:
            text = ' '.join(re.split(r'(?<=[.!?])\s+', text)[:2])
            transform = {'text_sentences':2}
        if not 60 <= len(text) <= 1200 or not meaningful_about(text):
            continue
        named_intro=bool(organization_name and re.search(r'(?<!\w)'+re.escape(organization_name)+r'(?!\w)',text,re.I)
                         and re.search(r'\b(is|was|division|provides|organizes|operates|runs|champions)\b',text,re.I))
        if not named_intro and not re.search(r'\b(we|our|mission|founded|organization|dedicated|since|committed|serving|host of|provides)\b', text, re.I):
            continue
        if re.search(r'cookie|privacy policy|all rights reserved|subscribe|sign up|password|javascript', text, re.I):
            continue
        facts.append(dict(field='description', value=text, source_url=url, selector=css_path(node),
                          kind='source_paragraph', evidence=text, recipe_id='official-discovery-1', **transform))
    for node in soup.select('a[href]'):
        raw = node.get('href', '').strip()
        label = ' '.join(node.get_text(' ', strip=True).split())
        if not raw or raw.startswith('#'):
            continue  # Menu toggles/in-page anchors do not establish a destination.
        if raw.startswith(('mailto:', 'tel:')):
            business_context = bool(re.search(r'contact|staff|leadership', url, re.I) or node.find_parent(['footer', 'address'])
                                    or node.find_parent(class_=re.compile(r'contact', re.I)))
            context = node.parent.get_text(' ', strip=True)
            if not business_context or re.search(r'roster|player|athlete|registrant', context, re.I):
                continue
            value = raw.split(':',1)[1].split('?')[0].strip()
            if value:
                facts.append(dict(field='contactEmail' if raw.startswith('mailto:') else 'contactPhone', value=value,
                                  source_url=url, selector=css_path(node), attribute='href', strip_prefix=raw.split(':')[0]+':',
                                  evidence=label or raw, kind='explicit_business_method_candidate', recipe_id='official-discovery-1'))
            continue
        target = urljoin(url, raw)
        gateway=bool(re.search(r'\b(enter site|visit (?:our )?website)\b',label,re.I))
        try:
            public_url(target)
        except (ValueError, TypeError):
            if gateway and urlsplit(target).scheme=='http':
                try:public_url('https:'+target[5:])
                except (ValueError,TypeError):continue
                links.append(dict(url=target,label=label,source_url=url,selector=css_path(node),disposition='review_legacy_http_gateway'))
            continue
        social = source_social_label(target)
        if social:
            facts.append(dict(field='socialLinks', value={'label':social, 'url':target}, source_url=url,
                              selector=css_path(node), attribute='href', evidence=label or target,
                              kind='official_account_link', recipe_id='official-discovery-1'))
        if (gateway or re.search(r'\b(about|mission|contact|staff|directors?|leadership|who we are|our team|our story|history)\b', label, re.I)) and not social and profile_discovery_url(target):
            links.append(dict(url=target, label=label, source_url=url, selector=css_path(node)))
            if re.search(r'\bcontact\b',label,re.I) and urlsplit(target).hostname.removeprefix('www.') == urlsplit(url).hostname.removeprefix('www.'):
                facts.append(dict(field='sourceLinks',value={'label':'Contact','url':target},source_url=url,
                                  selector='a[href='+json.dumps(raw)+']',attribute='href',evidence=label,
                                  kind='actual_contact_link',recipe_id='official-discovery-1'))
    # Reviewed USSSA official state staff template: explicit role/name and an
    # ordinary visible phone link. Protected/obfuscated email is not decoded.
    # This does not apply to event registrants or a generic person-name match.
    host = urlsplit(url).hostname or ''
    # Official state portals place their jurisdiction/program introduction in a
    # DIV rather than a paragraph, and describe USSSA in third person. Limit this
    # template to the explicitly mapped state Fastpitch homepage and its hero;
    # never summarize event cards or infer a person/role from tournament listings.
    if re.fullmatch(r'[a-z]{2}fastpitch\.usssa\.com',host) and urlsplit(url).path in ('','/'):
        for node in soup.select('#module-1 div'):
            text=' '.join(node.get_text(' ',strip=True).split())
            if not re.fullmatch(r'Browse upcoming youth Fast Pitch tournaments in ([A-Z][A-Za-z ]{1,40})\. USSSA \1 tournaments are [^.]{10,180}\.',text):
                continue
            facts.append(dict(field='description',value=text,source_url=url,selector=css_path(node),
                              kind='official_state_program_intro',evidence=text,recipe_id='usssa-state-intro-1'))
            break
    if host.endswith('.usssa.com') and re.search(r'/contact',url,re.I):
        phone_selector = 'a[href^="tel:"]:not([href*=";"])'
        selector = 'li.swiper-slide:has('+phone_selector+')'
        for card in soup.select(selector)[:20]:
            name_node,role_node = card.select_one('.name'),card.select_one('.description')
            phone_node=card.select_one(phone_selector)
            if not name_node or not role_node or not phone_node:
                continue
            name=' '.join(name_node.get_text(' ',strip=True).split())
            role=' '.join(role_node.get_text(' ',strip=True).split())
            phone=phone_node['href'][4:].strip()
            if not name or not role:
                continue
            try:validate_value('contactPhone',phone)
            except ValueError:continue
            entry=dict(name=name,role=role,phone=phone,sourceUrl=url)
            facts.append(dict(field='contacts',value=entry,source_url=url,selector=css_path(card),
                              evidence=' | '.join((role,name,phone)),kind='explicit_official_staff_card',recipe_id='usssa-state-staff-1',
                              review_rule=dict(selector=selector,purpose='organization_business_contacts',fields={
                                  'name':dict(selector='.name'),'role':dict(selector='.description'),
                                  'phone':dict(selector=phone_selector,attribute='href',strip_prefix='tel:')})))
        cards=[fact for fact in facts if fact['field']=='contacts']
        offices=[fact for fact in cards if office_unit_contact(fact['value'])]
        if len(offices)==1:
            for fact in cards:fact['review_rule']['organization_office_units']=True
            office=offices[0]['value']
            offices[0]['value']={key:value for key,value in office.items() if key!='name'}
            offices[0]['value']['role']='Organization contact'
    # Other staff templates need separately reviewed bounded card recipes.
    # Bare mailto links never assert a named person or director.
    unique = {digest((fact['field'],fact['value'])):fact for fact in facts}
    return list(unique.values()), list({entry['url']:entry for entry in links}.values())


def discover_organization(row, fetcher, *, page_limit=3, byte_limit=3_000_000):
    url = row.get('canonical_url')
    result = dict(organizer_id=row['organizer_id'], sport=row['sport'], name=row['name'],
                  original_url=url, checked_at=utcnow(), pages=[], candidates=[], discovered_links=[], holds=[])
    if not url:
        result['holds'].append('No established official URL; no name-only guess')
        return result
    if not profile_discovery_url(url):
        result['holds'].append('The established URL is outside organization-profile page categories; retain the candidate without fetching it')
        return result
    try:
        parsed = public_url(url)
    except (ValueError,TypeError):
        result['holds'].append('Established URL is not supported public HTTPS; retain it for review without changing its identity')
        return result
    hosts = {parsed.hostname}
    hosts.add(parsed.hostname[4:] if parsed.hostname.startswith('www.') else 'www.' + parsed.hostname)
    # Respect inherited provider access gates, even during one-time discovery.
    from common.softball_access import require_access
    try:
        for domain, gate in GATED_SOURCE_DOMAINS.items():
            if any(host == domain or host.endswith('.'+domain) for host in hosts):
                require_access(gate)
    except RuntimeError as error:
        result['holds'].append(str(error))
        return result
    queue = [url]
    seen = set()
    while queue and len(seen) < page_limit:
        page = queue.pop(0)
        if page in seen:
            continue
        seen.add(page)
        parts = urlsplit(page)
        targets = {urlunsplit(('https',host,parts.path or '/',parts.query,'')) for host in hosts}
        try:
            resolved, body = fetcher.page(page, targets, byte_limit=byte_limit, redirect_hosts=hosts)
            candidates, links = page_candidates(resolved, body,organization_name=row['name'])
            result['pages'].append(dict(url=resolved, digest=digest(body), checked_at=utcnow(), body_bytes=len(body.encode('utf-8'))))
            result['candidates'].extend(candidates)
            for link in links:
                if urlsplit(link['url']).scheme!='https' or urlsplit(link['url']).hostname not in hosts:
                    result['discovered_links'].append(dict(link,disposition=link.get('disposition','review_external_identity_link')))
                    continue
                result['discovered_links'].append(link)
                if link['url'] not in seen and len(queue) < 8:
                    queue.append(link['url'])
        except (SourceFailure, ValueError) as error:
            result['holds'].append(dict(url=page, reason=str(error)))
    result['candidates'] = list({digest((fact['field'],fact['value'],fact['source_url'])):fact for fact in result['candidates']}.values())
    return result
