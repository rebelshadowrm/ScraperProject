"""Organizer v2 group contract; no authority or implicit source removals."""
import re
from urllib.parse import urlsplit
from common.organizer_contract import canonical, digest, public_url, validate_value

SOCIAL_HOSTS = {'facebook.com': 'Facebook', 'm.facebook.com': 'Facebook', 'instagram.com': 'Instagram', 'twitter.com': 'X',
                'x.com': 'X', 'youtube.com': 'YouTube', 'linkedin.com': 'LinkedIn', 'tiktok.com': 'TikTok'}

HOSTING_VENDOR_SOCIALS = {
    ('facebook.com', '/wix'), ('twitter.com', '/wix'), ('x.com', '/wix'),
    ('instagram.com', '/wix'), ('youtube.com', '/user/wix'),
    ('facebook.com', '/squarespace'), ('twitter.com', '/squarespace'),
    ('x.com', '/squarespace'), ('instagram.com', '/squarespace'),
    ('facebook.com', '/pages/ehost/396677323864645'),
}


def hosting_vendor_social(value):
    parsed = urlsplit(value)
    host = (parsed.hostname or '').removeprefix('www.')
    if host == 'm.facebook.com':
        host = 'facebook.com'
    return (host, parsed.path.rstrip('/').casefold()) in HOSTING_VENDOR_SOCIALS


def official_social_label(value):
    parsed = public_url(value)
    host = parsed.hostname.removeprefix('www.')
    # Executable shared fixtures verify parity with the website's existing
    # shared/organizations/official-profile.ts officialSocialLabel catalog.
    if (parsed.path not in ('', '/') and not re.search(
            r'shar(?:e|er)|intent|login|/groups/|/posts/|/videos/|/reel/|/p/|/status/|/embed/|/plugins/|/watch|permalink\.php|photo\.php', value, re.I)):
        return SOCIAL_HOSTS.get(host)


def source_social_label(value):
    """Automatic source facts exclude known template publishers, not human links."""
    label = official_social_label(value)
    return label if label and not hosting_vendor_social(value) else None


def office_unit_contact(value):
    """A source-labeled office unit, not a person's office-related job title."""
    return all(re.search(r'\boffice$', value.get(field, ''), re.I) for field in ('name', 'role'))


def normalize_profile_group(value):
    if not isinstance(value, dict) or not value or not set(value) <= {'contacts', 'socialLinks', 'sourceLinks'}:
        raise ValueError('Unsupported profileDetails group')
    if len(canonical(value).encode('utf-8')) > 128000:
        raise ValueError('Profile group exceeds its byte budget')
    result = {}
    for kind, entries in value.items():
        if not isinstance(entries, list) or not 1 <= len(entries) <= 20:
            raise ValueError('Profile groups require one to twenty nonempty source facts')
        for item in entries:
            if not isinstance(item, dict):
                raise ValueError('Invalid profile group entry')
            if kind == 'contacts':
                if (set(item) - {'name', 'role', 'email', 'phone', 'sourceUrl'} or not {'role', 'sourceUrl'} <= set(item)
                        or not any(item.get(field) for field in ('name', 'email', 'phone'))):
                    raise ValueError('Business contact requires explicit facts, role and source')
                for field, limit in (('name', 200), ('role', 160)):
                    if field in item and (not isinstance(item[field], str) or not 1 <= len(item[field]) <= limit or ' '.join(item[field].split()) != item[field]):
                        raise ValueError('Contact text is not bounded and normalized')
                for field, scalar in (('email', 'contactEmail'), ('phone', 'contactPhone')):
                    if field in item and validate_value(scalar, item[field]) != item[field]:
                        raise ValueError('Contact method is not normalized')
                if not isinstance(item['sourceUrl'], str) or not 1 <= len(item['sourceUrl']) <= 2000:
                    raise ValueError('Contact source URL must be bounded text')
                public_url(item['sourceUrl'])
            else:
                if set(item) != {'label', 'url'} or not isinstance(item['label'], str):
                    raise ValueError('Invalid source-backed link')
                if not isinstance(item['url'], str) or not 1 <= len(item['url']) <= 2000:
                    raise ValueError('Link URL must be bounded text')
                public_url(item['url'])
                if kind == 'socialLinks' and official_social_label(item['url']) != item['label'] or kind == 'sourceLinks' and item['label'] != 'Contact':
                    raise ValueError('Unsupported social account or contact link')
        result[kind] = sorted({digest(item): item for item in entries}.values(), key=digest)
        if kind == 'contacts':
            for index, item in enumerate(result[kind]):
                for prior in result[kind][:index]:
                    if (item.get('name') and item['name'].lower() == prior.get('name', '').lower() and item['sourceUrl'] == prior['sourceUrl']
                            and (not item.get('email') or not prior.get('email') or item['email'] == prior['email'])
                            and (not item.get('phone') or not prior.get('phone') or re.sub(r'\D', '', item['phone']) == re.sub(r'\D', '', prior['phone']))):
                        raise ValueError('Compatible duplicate contact cards need recipe review before transport')
    return result


def group_from_proposals(proposals, public_contacts=False):
    group = {}
    for item in proposals:
        kind = item['kind']
        if kind == 'social_links':
            group.setdefault('socialLinks', []).extend(item['value'])
        elif kind == 'contacts' and public_contacts:
            group.setdefault('contacts', []).extend(item['value'])
        elif kind == 'contact_url':
            group.setdefault('sourceLinks', []).append(dict(label='Contact', url=item['value']))
    return normalize_profile_group(group) if group else None
