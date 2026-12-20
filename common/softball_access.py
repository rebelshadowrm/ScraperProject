"""Provider enable/disable settings, independent of website access and policy."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ('ncs_fastpitch', 'topgun_sports')


class ProviderAccessError(RuntimeError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def require_access(provider):
    """Check the integration switch; do not manage business authorization.

    Keep the existing config path for compatibility. Permission-file environment
    variables and old authorization objects are no longer read or required.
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
            return {'enabled': True}
    except ProviderAccessError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise ProviderAccessError('configuration_invalid', f'{provider}: invalid provider access configuration ({type(exc).__name__}); no HTTP attempted') from exc
    raise ProviderAccessError('locally_disabled', f'{provider}: integration disabled by default; no HTTP attempted. '
        f'Set providers.{provider}.enabled in {path.name} (or SCRAPER_PROVIDER_CONFIG). '
        'Website policy concerns are documented separately; no permission file or authorization declaration is required by this application.')
