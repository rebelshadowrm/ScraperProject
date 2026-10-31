"""Deterministic organizer profile proposals with source evidence.

No network, source discovery crawl, authority changes or receiver envelope here.
Contact rules must explicitly target public organization business-contact cards.
Array order has no meaning; the receiver owns field and entry authority.
"""
import json
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from common.organizer_contract import digest, public_url, timestamp, validate_plan, validate_value
from common.organizer_profile_contract import source_social_label, office_unit_contact
from common.organizer_source import source_html

KINDS = {'organization_name', 'contact_url', 'social_links', 'contacts'}


def _contact_field_sets(rule):
    if ('fields' in rule) == ('field_sets' in rule):
        raise ValueError('Use one contact field map or explicit flat-section field sets')
    field_sets = [rule['fields']] if 'fields' in rule else rule['field_sets']
    if not isinstance(field_sets, list) or not 1 <= len(field_sets) <= 20:
        raise ValueError('Business-contact field sets must be bounded')
    for fields in field_sets:
        if not isinstance(fields, dict) or not fields or not set(fields) <= {'name', 'role', 'email', 'phone'}:
            raise ValueError('Unsupported business-contact card fields')
        for field, spec in fields.items():
            if not isinstance(spec, dict) or not set(spec) <= {'selector', 'attribute', 'strip_prefix', 'strip_suffix', 'direct_text', 'text_line', 'split_text'}:
                raise ValueError('Invalid contact field recipe')
            if not isinstance(spec.get('selector'), str) or not 1 <= len(spec['selector']) <= 300:
                raise ValueError('Contact fields need bounded selectors within each card')
            if spec.get('attribute') not in (None, 'href'):
                raise ValueError('Unsupported business-contact attribute')
            if spec.get('strip_prefix') not in (None, 'mailto:', 'tel:') and not (
                    field == 'phone' and spec.get('strip_prefix') == 'Phone:' and not spec.get('attribute')):
                raise ValueError('Unsupported business-contact prefix')
            if 'direct_text' in spec and (type(spec['direct_text']) is not bool or field not in ('name','role') or spec.get('attribute')):
                raise ValueError('Direct text is only supported for explicit contact names/roles')
            if 'strip_suffix' in spec and (field != 'name' or spec['strip_suffix'] != ':' or spec.get('attribute')):
                raise ValueError('Only an explicit contact-name colon suffix is supported')
            if 'text_line' in spec and (type(spec['text_line']) is not int or not 0<=spec['text_line']<=5 or spec.get('attribute') or spec.get('direct_text')):
                raise ValueError('Contact text lines need a bounded explicit text selector')
            if 'split_text' in spec:
                split = spec['split_text']
                if (field not in ('name', 'role') or spec.get('attribute') or not isinstance(split, dict)
                        or set(split) != {'separator', 'index'} or not isinstance(split['separator'], str)
                        or not 1 <= len(split['separator']) <= 20 or not split['separator'].strip()
                        or any(ord(char) < 32 for char in split['separator'])
                        or type(split['index']) is not int or split['index'] not in (0, 1)):
                    raise ValueError('Only explicit name/role text may use one bounded literal separator')
    return field_sets


def validate_review_rules(rules):
    if not isinstance(rules, dict) or not set(rules) <= KINDS:
        raise ValueError('Unsupported profile review kind')
    for kind, rule in rules.items():
        if not isinstance(rule, dict) or not isinstance(rule.get('selector'), str) or not 1 <= len(rule['selector']) <= 300:
            raise ValueError('Review rules need bounded deterministic selectors')
        allowed = {'selector', 'required_text'}
        if kind in ('contact_url', 'social_links'):
            if kind == 'social_links' and 'json_ld' in rule:
                allowed.add('json_ld')
                identity = rule['json_ld']
                if (not isinstance(identity, dict) or set(identity) != {'name', 'url'}
                        or not isinstance(identity['name'], str) or not identity['name'].strip()
                        or len(identity['name']) > 200):
                    raise ValueError('Structured social rules require an exact declared organization identity')
                public_url(identity['url'])
            else:
                allowed.add('attribute')
                if rule.get('attribute') != 'href':
                    raise ValueError('Review links require actual href evidence')
        if kind == 'contacts':
            allowed |= {'purpose', 'fields', 'field_sets', 'organization_office_units'}
            if rule.get('purpose') != 'organization_business_contacts':
                raise ValueError('Only explicit public organization business-contact recipes are supported')
            field_sets = _contact_field_sets(rule)
            if 'organization_office_units' in rule and (rule['organization_office_units'] is not True or any(not {'name','role'} <= fields.keys() for fields in field_sets)):
                raise ValueError('Office identity needs explicit source unit name and role')
        terms = rule.get('required_text', [])
        if not isinstance(terms, list) or len(terms) > 8 or any(not isinstance(term, str) or not term.strip() or len(term) > 120 for term in terms):
            raise ValueError('Review context must use bounded literal terms')
        if set(rule) - allowed:
            raise ValueError('Unsupported review recipe property')


def _text(node, spec):
    raw = node.get(spec['attribute'], '') if spec.get('attribute') else ' '.join(node.find_all(string=True,recursive=False)) if spec.get('direct_text') else node.get_text('\n' if 'text_line' in spec else ' ', strip=True)
    if 'text_line' in spec:
        lines=[line.strip() for line in raw.splitlines() if line.strip()]
        raw=lines[spec['text_line']] if len(lines)>spec['text_line'] else ''
    prefix = spec.get('strip_prefix')
    if not isinstance(raw, str) or prefix and not raw.startswith(prefix):
        raise ValueError('Source field does not match its recipe')
    if prefix:
        raw = raw[len(prefix):]
    result = ' '.join(raw.split())
    if 'split_text' in spec:
        split = spec['split_text']
        if result.count(split['separator']) != 1:
            raise ValueError('Missing or ambiguous source name/role separator')
        result = result.split(split['separator'])[split['index']].strip()
    suffix = spec.get('strip_suffix')
    if suffix:
        if not result.endswith(suffix):
            raise ValueError('Source field does not match its recipe')
        result = result[:-len(suffix)].rstrip()
    if not result:
        raise ValueError('Source field is empty')
    return result


def _single(root, spec):
    nodes = [root] if spec['selector'] == ':scope' else root.select(spec['selector'])
    if not nodes or len(nodes) > 20:
        raise ValueError('Missing or unbounded source selector')
    values = sorted({_text(node, spec) for node in nodes})
    if len(values) != 1:
        raise ValueError('Ambiguous source values')
    return values[0]


def _link(raw, source, hosts=None):
    if not raw.strip() or raw.startswith('#'):
        raise ValueError('A menu placeholder is not an explicit link destination')
    value = urljoin(source, raw)
    parsed = public_url(value, hosts)
    # Bare social homepages/sharing widgets do not identify an official account.
    return value, parsed


def _json_ld_social(nodes, identity):
    """Read only sameAs on one explicitly mapped organization; never execute JS."""
    if len(nodes) != 1 or nodes[0][:2] != ('script', 'application/ld+json'):
        raise ValueError('Missing or ambiguous organization structured-data script')
    encoded = nodes[0][2]
    if len(encoded.encode('utf-8')) > 100_000:
        raise ValueError('Organization structured-data script exceeds its bound')
    document = json.loads(encoded)
    items = document.get('@graph', [document]) if isinstance(document, dict) else document
    if not isinstance(items, list) or not 1 <= len(items) <= 40:
        raise ValueError('Organization structured-data graph is missing or unbounded')
    matches = []
    for item in items:
        if not isinstance(item, dict):
            continue
        types = item.get('@type', [])
        types = [types] if isinstance(types, str) else types
        if (isinstance(types, list) and any(t in ('Organization', 'SportsOrganization', 'LocalBusiness') for t in types)
                and all(item.get(field) == value for field, value in identity.items())):
            matches.append(item)
    if len(matches) != 1:
        raise ValueError('Exact organization structured-data identity is missing or ambiguous')
    links = matches[0].get('sameAs')
    if not isinstance(links, list) or not 1 <= len(links) <= 40 or any(not isinstance(link, str) for link in links):
        raise ValueError('Organization sameAs accounts are missing or unbounded')
    return links


def extract_profile_proposals(plan, page, body, observed_at):
    """Return individually inspectable candidates and extraction holds.

    No missing subgroup or failed recipe becomes an empty replacement. Contact
    extraction still requires the explicit source permission; owner opt-outs and
    entry authority are checked transactionally by the receiving server.
    observed_at must be the source check time, not offline replay time.
    """
    rules = page.get('review_rules', {})
    validate_plan(plan)
    validate_review_rules(rules)
    timestamp(observed_at)
    public_url(page['url'], plan['official_hosts'])
    if plan['sport'] not in page.get('sport_scope', []):
        raise ValueError('Review page is not mapped to this sport')
    soup = BeautifulSoup(source_html(page,body), 'html.parser')
    social_rule = rules.get('social_links', {})
    structured_nodes = [(node.name, node.get('type'), node.get_text())
                        for node in soup.select(social_rule['selector'], limit=2)] if 'json_ld' in social_rule else []
    for node in soup(['script', 'style', 'noscript', 'template']):
        node.decompose()
    proposals, holds = [], []
    for kind, rule in rules.items():
        try:
            evidence = []
            if kind == 'organization_name':
                value = _single(soup, rule)
                if len(value) > 200:
                    raise ValueError('Organization name exceeds its bound')
                evidence = [dict(field='name', value=value, selector=rule['selector'])]
            elif kind == 'contact_url':
                raw = _single(soup, rule)
                value, _ = _link(raw, page['url'], plan['official_hosts'])
                evidence = [dict(field='contactUrl', value=raw, selector=rule['selector'])]
            elif kind == 'social_links':
                if 'json_ld' in rule:
                    raw_links = _json_ld_social(structured_nodes, rule['json_ld'])
                    evidence.append(dict(field='organization_identity', value=json.dumps(rule['json_ld'], sort_keys=True), selector=rule['selector']))
                else:
                    nodes = soup.select(rule['selector'])
                    if len(nodes) > 40:
                        raise ValueError('Social selector exceeds its bound')
                    raw_links = [_text(node, rule) for node in nodes]
                links = {}
                for raw in raw_links:
                    value_url, parsed = _link(raw, page['url'])
                    label = source_social_label(value_url)
                    if not label:
                        continue
                    links[value_url] = dict(label=label, url=value_url)
                    evidence.append(dict(field='socialLinks', value=raw, selector=rule['selector']))
                value = sorted(links.values(), key=lambda item: (item['label'], item['url']))
                if not value or len(value) > 20:
                    raise ValueError('No bounded recognized account links')
            else:
                cards = soup.select(rule['selector'])
                field_sets = _contact_field_sets(rule)
                if not cards or len(cards) * len(field_sets) > 20:
                    raise ValueError('Missing or unbounded business-contact cards')
                contacts = {}
                for card, fields in ((card, fields) for card in cards for fields in field_sets):
                    entry = dict(role='General business contact', sourceUrl=page['url'])
                    for field, spec in fields.items():
                        raw = _single(card, spec)
                        if field in ('email', 'phone'):
                            raw = validate_value('contactEmail' if field == 'email' else 'contactPhone', raw)
                        elif len(raw) > (200 if field == 'name' else 160):
                            raise ValueError('Business contact exceeds its bound')
                        entry[field] = raw
                        evidence.append(dict(field=field, value=raw, selector=rule['selector'] + ' :: ' + spec['selector']))
                    if not any(entry.get(field) for field in ('name', 'email', 'phone')):
                        raise ValueError('Contact requires an explicitly listed fact')
                    contacts[digest(entry)] = entry
                if rule.get('organization_office_units'):
                    offices=[entry for entry in contacts.values() if office_unit_contact(entry)]
                    if len(offices)!=1:
                        raise ValueError('Unique source office identity requires review')
                    office=offices[0]
                    del contacts[digest(office)]
                    office={field:value for field,value in office.items() if field!='name'}
                    office['role']='Organization contact'
                    contacts[digest(office)]=office
                value = sorted(contacts.values(), key=digest)
            context = ' '.join(item['value'] for item in evidence).casefold()
            if any(term.casefold() not in context for term in rule.get('required_text', [])):
                raise ValueError('Required source context is missing')
            status = 'review_identity' if kind == 'organization_name' else 'review_transport'
            if kind == 'contacts' and plan['permission'].get('public_contacts') is not True:
                status = 'held_contact_permission'
            evidence = sorted({digest(item): item for item in evidence}.values(), key=digest)
            material = dict(kind=kind, value=value, source_url=page['url'], recipe_id=plan['recipe_version'],
                content_digest=digest(value), evidence=evidence)
            proposals.append(dict(material, proposal_id=digest(material), observed_at=observed_at, status=status,
                authority_boundary='profileDetails_entries' if kind != 'organization_name' else 'canonical_identity_review'))
        except (ValueError, TypeError, SyntaxError, RecursionError) as exc:
            holds.append(dict(kind=kind, source_url=page['url'], recipe_id=plan['recipe_version'],
                observed_at=observed_at, reason=str(exc), action='retain_last_known_no_empty_proposal'))
    return dict(proposals=proposals, holds=holds)
