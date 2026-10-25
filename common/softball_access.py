"""Persistent operator access declarations; never evidence of remote HTTP status."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEGACY = {'ncs_fastpitch': 'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE',
          'topgun_sports': 'SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE'}


class ProviderAccessError(RuntimeError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def require_access(provider):
    """Read each call so scheduled runs respect persistent operator changes.

    A declaration references actual authorization; enabled alone grants nothing.
    Legacy written records remain supported without migration or repeated prompts.
    """
    path = Path(os.environ.get('SCRAPER_PROVIDER_CONFIG') or ROOT / 'provider-access.local.json')
    try:
        config = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
        if not isinstance(config, dict) or config.get('version', 1) != 1 or not isinstance(config.get('providers', {}), dict):
            raise ValueError('Expected version 1 and providers object')
        settings = config.get('providers', {}).get(provider)
        if settings is not None:
            if not isinstance(settings, dict) or type(settings.get('enabled')) is not bool:
                raise ValueError('Provider enabled must be boolean')
            if not settings['enabled']:
                raise ProviderAccessError('locally_disabled', f'{provider}: disabled in operator provider configuration; no HTTP attempted')
            authorization = settings.get('authorization') or {}
            if (not isinstance(authorization, dict) or authorization.get('acquisition') is not True
                    or authorization.get('redistribution') is not True
                    or not isinstance(authorization.get('reference'), str) or not authorization['reference'].strip()):
                raise ProviderAccessError('authorization_required', f'{provider}: enabled locally but acquisition and redistribution authorization is not recorded; '
                    'supply authorization.acquisition=true, redistribution=true and a reference to the actual provider grant; enabled is not permission')
            return settings
        legacy = os.environ.get(LEGACY[provider])
        if legacy and Path(legacy).is_file() and Path(legacy).read_text(encoding='utf-8-sig').strip():
            return {'enabled': True, 'authorization_basis': 'legacy_written_record'}
    except ProviderAccessError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise ProviderAccessError('configuration_invalid', f'{provider}: invalid provider access configuration ({type(exc).__name__}); no HTTP attempted') from exc
    raise ProviderAccessError('authorization_required', f'{provider}: local written acquisition/redistribution authorization gate; no HTTP attempted. '
        f'Configure {path.name} (or SCRAPER_PROVIDER_CONFIG) with enabled and an actual authorization reference, '
        f'or retain {LEGACY[provider]} pointing to the existing written grant. No remote 403 or authentication failure was observed.')
