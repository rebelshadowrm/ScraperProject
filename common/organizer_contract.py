"""Organizer observations v1/v2. No event, publication, or ownership mutations.

Both versions are agreed with the companion receiver; deployment is independent.
Field ownership is deliberately absent: only the receiver may decide authority.
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

FIELD_LIMITS = {
    'description': 1200, 'canonicalWebsiteUrl': 2000,
    'contactEmail': 320, 'contactPhone': 40, 'city': 120, 'state': 2,
    'primaryRegion': 160,
}
CONTACT_FIELDS = {'contactEmail', 'contactPhone'}
OUTCOMES = {'applied', 'unchanged', 'protected', 'invalid', 'review_required', 'stale'}
ORGANIZER_ID = re.compile(r'[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}', re.I)
# Existing source switches also cover organizer reads on these official hosts;
# omitting an optional provider label must never bypass a gated source.
GATED_SOURCE_DOMAINS = {'playncs.com': 'ncs_fastpitch', 'topgunstats.com': 'topgun_sports'}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Observation time requires timezone')
    return parsed.astimezone(timezone.utc)


def public_url(value, hosts=None):
    if not isinstance(value, str) or not 1 <= len(value) <= 2000:
        raise ValueError('Source URL must be bounded text')
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or not parsed.hostname.isascii() or parsed.hostname.endswith('.')
            or parsed.port not in (None, 443) or parsed.fragment
            or (hosts is not None and parsed.hostname.lower() not in hosts)):
        raise ValueError('Expected an allowlisted public HTTPS URL')
    if any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError('Invalid URL characters')
    return parsed


def validate_value(field, value):
    if field == 'profileDetails':
        from common.organizer_profile_contract import normalize_profile_group
        return normalize_profile_group(value)
    if field not in FIELD_LIMITS or not isinstance(value, str):
        raise ValueError('Unsupported field or value')
    value = ' '.join(value.split())
    if not value or len(value) > FIELD_LIMITS[field]:
        raise ValueError('Absent/oversize facts cannot erase or truncate a profile')
    if field == 'contactEmail' and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        raise ValueError('Invalid public business email')
    if field == 'contactPhone' and (not re.fullmatch(r'[+()\d .xXext-]{7,40}', value) or len(re.sub(r'\D', '', value)) < 7):
        raise ValueError('Invalid public business phone')
    if field == 'canonicalWebsiteUrl':
        public_url(value)
    if field == 'state' and not re.fullmatch(r'[A-Z]{2}', value):
        raise ValueError('State requires explicit two-letter source value')
    return value


def validate_plan(plan, *, allow_disabled=False):
    required = {'organizer_id', 'sport', 'destination', 'source_id', 'identity_evidence',
                'official_hosts', 'pages', 'recipe_version', 'recipe_status', 'permission', 'current', 'authority'}
    if not required <= plan.keys() or not all(plan[k] for k in required - {'current', 'authority'}):
        raise ValueError('Incomplete organizer source plan')
    if not isinstance(plan['organizer_id'], str) or not ORGANIZER_ID.fullmatch(plan['organizer_id']):
        raise ValueError('Invalid organizer identity')
    if not isinstance(plan['source_id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', plan['source_id']):
        raise ValueError('Invalid source identity')
    if type(plan.get('observation_version', 1)) is not int or plan.get('observation_version', 1) not in (1, 2):
        raise ValueError('Unsupported observation version')
    if plan.get('observation_version') == 2 and sum(bool(set(page.get('review_rules', {})) - {'organization_name'}) for page in plan['pages']) > 1:
        raise ValueError('One evidence page per profileDetails source mapping; use distinct source plans for additional pages')
    if not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', plan['sport']):
        raise ValueError('Sport must be a configured registry key')
    if (plan['permission'].get('fetch') is not True and not (allow_disabled and plan['permission'].get('fetch') is False)) or not plan['permission'].get('evidence'):
        raise ValueError('Source access unresolved; no fetch permitted')
    if plan['recipe_status'] not in ('review', 'verified'):
        raise ValueError('Recipe needs an inspectable review/verified state')
    if not 1 <= len(plan['pages']) <= 4:
        raise ValueError('Plan requires one to four verified pages')
    seen = set()
    for page in plan['pages']:
        public_url(page['url'], plan['official_hosts'])
        if type(page.get('byte_limit', 1_000_000)) is not int or not 1 <= page.get('byte_limit', 1_000_000) <= 8_000_000:
            raise ValueError('Recipe page byte limit must be between one byte and 8 MB')
        if 'json_html' in page:
            document = page['json_html']
            if (not isinstance(document, dict) or not {'assignment','path'} <= set(document)
                    or set(document) - {'assignment','path','format'} or document.get('format','html') not in ('html','link')
                    or not isinstance(document['assignment'], str)
                    or not re.fullmatch(r"[A-Za-z_$][\w$]*(?:\['[A-Za-z0-9_-]{1,80}'\])?", document['assignment'])
                    or not isinstance(document['path'], list) or not 1 <= len(document['path']) <= 12
                    or any(not (type(part) is int and 0 <= part <= 100
                                or isinstance(part, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}', part))
                           for part in document['path'])):
                raise ValueError('JSON HTML requires an exact assignment and bounded explicit data path')
        if 'review_rules' in page:
            from common.organizer_proposals import validate_review_rules
            validate_review_rules(page['review_rules'])
        if page['url'] in seen or not page.get('purpose') or not page.get('sport_scope'):
            raise ValueError('Page needs unique URL, purpose and explicit sport scope')
        seen.add(page['url'])
        if plan['sport'] not in page['sport_scope']:
            raise ValueError('Page is not mapped to this sport')
        for field, rule in page['rules'].items():
            if field not in FIELD_LIMITS or not rule.get('selector'):
                raise ValueError('Unsupported field or missing deterministic selector')
            if rule.get('attribute') not in (None, 'content', 'href'):
                raise ValueError('Unsupported extraction attribute')
            if 'text_sentences' in rule and (field != 'description' or rule.get('attribute') is not None
                    or type(rule['text_sentences']) is not int or not 1 <= rule['text_sentences'] <= 3):
                raise ValueError('Only one to three source description sentences may be selected')
            if 'text_between' in rule:
                markers=rule['text_between']
                if (field!='description' or rule.get('attribute') is not None or not isinstance(markers,dict)
                        or set(markers)!={'start','end'} or any(not isinstance(v,str) or not 1<=len(v)<=120
                            or ' '.join(v.split())!=v for v in markers.values()) or markers['start']==markers['end']):
                    raise ValueError('Description markers need two distinct bounded source literals')
            if 'text_line' in rule and (field not in CONTACT_FIELDS or rule.get('attribute') is not None
                    or type(rule['text_line']) is not int or not 0 <= rule['text_line'] <= 5):
                raise ValueError('Only a bounded explicit business-contact text line may be selected')
            if 'extract_literal' in rule and (field not in ('primaryRegion','city','state') or not isinstance(rule['extract_literal'],str)
                    or not rule['extract_literal'].strip() or len(rule['extract_literal'])>FIELD_LIMITS[field]):
                raise ValueError('Literal location extraction needs a supported bounded source value')
            required_text = rule.get('required_text', [])
            if (not isinstance(required_text, list) or len(required_text) > 8
                    or any(not isinstance(term, str) or not term.strip() or len(term) > 120 for term in required_text)):
                raise ValueError('Required source context must be a bounded list of literal terms')
    if plan['permission'].get('fetch') is False:
        return plan
    gates = {plan['provider_gate']} if plan.get('provider_gate') else set()
    for page in plan['pages']:
        host = public_url(page['url']).hostname
        gates.update(gate for domain, gate in GATED_SOURCE_DOMAINS.items()
                     if host == domain or host.endswith('.' + domain))
    if gates:
        from common.softball_access import require_access
        for gate in gates:
            require_access(gate)
    return plan


def key(plan):
    return canonical([plan['destination'], plan['sport'], plan['organizer_id'], plan['source_id']])


def envelope(plan, fields, sequence, observed_at):
    candidates = [dict(field_key=field, value=fact['value'], source_url=fact['source_url'],
                       recipe_id=fact['recipe'], content_digest=fact['digest'],
                       evidence_ref='sha256:' + fact['digest']) for field, fact in sorted(fields.items())]
    version = plan.get('observation_version', plan.get('schema_version', 1))
    result = dict(schema_version=version, kind='organizer_observation', destination=plan['destination'],
                  sport_key=plan.get('sport_key', plan.get('sport')), organizer_id=plan['organizer_id'], source_id=plan['source_id'],
                  observed_at=observed_at, sequence=sequence, field_candidates=candidates)
    result['revision'] = digest(candidates)
    result['observation_id'] = digest(result)
    result['idempotency_key'] = f'organizer-v{version}:' + result['observation_id']
    return result


def validate_envelope(item):
    required = {'schema_version', 'kind', 'destination', 'sport_key', 'organizer_id', 'source_id',
                'observed_at', 'sequence', 'field_candidates', 'revision', 'observation_id', 'idempotency_key'}
    if set(item) != required or type(item['schema_version']) is not int or item['schema_version'] not in (1, 2) or item['kind'] != 'organizer_observation':
        raise ValueError('Invalid organizer envelope version or properties')
    if type(item['sequence']) is not int or not 1 <= item['sequence'] <= 2147483647:
        raise ValueError('Invalid sequence')
    if not isinstance(item['organizer_id'], str) or not ORGANIZER_ID.fullmatch(item['organizer_id']):
        raise ValueError('Invalid organizer identity')
    if not isinstance(item['source_id'], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', item['source_id']):
        raise ValueError('Invalid source identity')
    timestamp(item['observed_at'])
    candidates = item['field_candidates']
    if not isinstance(candidates, list) or not candidates or len(candidates) > len(FIELD_LIMITS) + (item['schema_version'] == 2):
        raise ValueError('Observation requires supported facts')
    internal, seen = {}, set()
    for fact in candidates:
        if set(fact) != {'field_key', 'value', 'source_url', 'recipe_id', 'content_digest', 'evidence_ref'}:
            raise ValueError('Fact requires bounded evidence and no authority claims')
        field = fact['field_key']
        if not isinstance(field, str):
            raise ValueError('Invalid organizer fact field')
        if field == 'profileDetails' and item['schema_version'] != 2:
            raise ValueError('Profile group requires explicit observation v2')
        if field in seen:
            raise ValueError('Duplicate field identity')
        seen.add(field)
        if validate_value(field, fact['value']) != fact['value']:
            raise ValueError('Fact is not normalized')
        public_url(fact['source_url'])
        if not isinstance(fact['recipe_id'], str) or not 1 <= len(fact['recipe_id']) <= 120 or fact['content_digest'] != digest(fact['value']):
            raise ValueError('Invalid evidence digest/recipe')
        if fact['evidence_ref'] != 'sha256:' + fact['content_digest']:
            raise ValueError('Invalid content-addressed evidence reference')
        internal[field] = dict(value=fact['value'], source_url=fact['source_url'], recipe=fact['recipe_id'], digest=fact['content_digest'])
    rebuilt = envelope(item, internal, item['sequence'], item['observed_at'])
    if any(item[k] != rebuilt[k] for k in ('revision', 'observation_id', 'idempotency_key')):
        raise ValueError('Envelope checksum mismatch')
    return item


def validate_receipt(item, receipt):
    if receipt.get('status') != 'committed':
        raise ValueError('Unknown delivery outcome')
    for field in ('destination', 'sport_key', 'organizer_id', 'source_id', 'sequence',
                  'revision', 'observation_id', 'idempotency_key'):
        if type(receipt.get(field)) is not type(item[field]) or receipt[field] != item[field]:
            raise ValueError('Receipt identity mismatch')
    results = receipt.get('fields', {})
    if set(results) != {f['field_key'] for f in item['field_candidates']}:
        raise ValueError('Receipt must account for every proposed field')
    if any(v.get('outcome') not in OUTCOMES or not v.get('reason') for v in results.values()):
        raise ValueError('Receipt requires supported outcomes and reasons')
    for result in results.values():
        entries=result.get('entries',{})
        if not isinstance(entries,dict) or len(entries)>500 or any(not isinstance(k,str) or not 1<=len(k)<=7000
                or not isinstance(v,dict) or v.get('outcome') not in OUTCOMES or not isinstance(v.get('reason'),str) or not v['reason'] for k,v in entries.items()):
            raise ValueError('Receipt entry outcomes require bounded identities, supported outcomes and reasons')
    return receipt
