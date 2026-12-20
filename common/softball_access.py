"""Require both operator enablement and the provider-specific permission record."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERMISSION_FILES = {
    'ncs_fastpitch': 'SCRAPER_NCS_FASTPITCH_PERMISSION_FILE',
    'topgun_sports': 'SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE',
}
PROVIDERS = tuple(PERMISSION_FILES)


class ProviderAccessError(RuntimeError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def require_access(provider):
    """Fail closed before network access. Never expose the record in logs."""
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
            variable = PERMISSION_FILES.get(provider)
            record = os.environ.get(variable) if variable else None
            try:
                present = record and Path(record).is_file() and Path(record).read_text(encoding="utf-8-sig").strip()
            except (OSError, ValueError):
                present = False
            if not present:
                raise ProviderAccessError('permission_required',
                    f'{provider}: written acquisition and redistribution permission record required '
                    f'via {variable}. No HTTP attempted.')
            return {'enabled': True}
    except ProviderAccessError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise ProviderAccessError('configuration_invalid', f'{provider}: invalid provider access configuration ({type(exc).__name__}); no HTTP attempted') from exc
    raise ProviderAccessError('locally_disabled', f'{provider}: integration disabled by default; no HTTP attempted. '
        f'Set providers.{provider}.enabled in {path.name} (or SCRAPER_PROVIDER_CONFIG).')
