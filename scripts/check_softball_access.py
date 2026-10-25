"""Report effective NCS/Top Gun operator configuration without any source calls."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.softball_access import PROVIDERS, require_access, ProviderAccessError
from common.softball_national import NATIONAL_STRATEGIES


def status():
    providers = {}
    for provider in PROVIDERS:
        item = {'national_strategy': NATIONAL_STRATEGIES[provider], 'source_requests': 0,
                'live_verified': False}
        try:
            require_access(provider)
            item.update(status='operator_enabled', reason='Integration enabled in provider configuration; remote access not tested')
        except ProviderAccessError as exc:
            item.update(status=exc.kind, reason=str(exc))
        providers[provider] = item
    return {'providers': providers, 'network_requests': 0}


if __name__ == '__main__':
    print(json.dumps(status(), indent=2))
