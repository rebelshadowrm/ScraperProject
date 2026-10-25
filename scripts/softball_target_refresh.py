"""Restartable finite refresh of explicit event identities; never delivers data.

The manifest contains provider, sourceUrl and stable caller identities. Each item
is checkpointed separately. Restart the same command to skip completed reads;
--replay forbids network. Failed items require a new output directory to retry.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.softball_registry import softball_registry
from common.softball_transport import source_transport
from common.softball_scaffold import SoftballScaffoldScraper, fetch_listing
from common.storage import save_json_atomic
from scripts.softball_provider_cycle import CaptureFetcher


def refresh(manifest, output, *, replay=False, max_requests=100):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / 'Tests').resolve()):
        raise ValueError('Refresh output must stay under isolated Tests/')
    targets = json.loads(Path(manifest).read_text(encoding='utf-8'))
    if not isinstance(targets, list) or not 1 <= len(targets) <= 500:
        raise ValueError('Use 1..500 explicit targets')
    digest = hashlib.sha256(json.dumps(targets, sort_keys=True).encode()).hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / 'manifest.json'
    if manifest_path.exists() and json.loads(manifest_path.read_text(encoding='utf-8')) != targets:
        raise ValueError('Cannot change identities in a checkpointed job')
    save_json_atomic(targets, manifest_path)
    fetcher = CaptureFetcher(output / 'captures', replay=replay, max_requests=max_requests)
    registry = softball_registry()
    results = []
    def status(state):
        save_json_atomic(dict(status=state, manifest_sha256=digest, total=len(targets),
            completed=len(results), network_requests_this_run=fetcher.requests,
            cache_hits_this_run=fetcher.cache_hits, delivery_network_requests=0), output / 'status.json')
    status('running')
    for index, target in enumerate(targets):
        path = output / f'item-{index:04d}.json'
        if path.exists():
            results.append(json.loads(path.read_text(encoding='utf-8')))
            status('running')
            continue
        result = dict(target=target)
        try:
            provider, url = target['provider'], target['sourceUrl']
            scraper = registry[provider]()
            if not isinstance(scraper, SoftballScaffoldScraper) and hasattr(scraper, 'require_permission'):
                scraper.require_permission()
            if not target.get('capture_only'):
                scraper.get_event_identity(url)
            with source_transport(fetcher):
                if target.get('capture_only'):
                    # Foreign Alliance layouts need independent identity/field
                    # verification before any recovered facts may be delivered.
                    fetch_listing(url)
                    result.update(status='captured_requires_verification')
                else:
                    row = scraper.extract_event_details(url, None)
                    result.update(status='parsed', row=row,
                        source_details=getattr(scraper, 'source_details', {}).get(url, {}))
        except Exception as error:
            result.update(status='failed', error=f'{type(error).__name__}: {error}')
        save_json_atomic(result, path)
        results.append(result)
        status('running')
    save_json_atomic(results, output / 'results.json')
    status('complete')
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--max-requests', type=int, default=100)
    parser.add_argument('--replay', action='store_true')
    args = parser.parse_args()
    refresh(args.manifest, args.output, replay=args.replay, max_requests=args.max_requests)
