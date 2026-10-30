"""Offline synthetic queue measurement. Makes zero live source/receiver requests."""
import argparse
import json
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.organizer_refresh import refresh
from common.organizer_source import Fetcher
from common.organizer_store import OrganizerStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=10000)
    parser.add_argument('--batch', type=int, default=200)
    parser.add_argument('--profile-details', action='store_true', help='Include synthetic v2 business-contact and social group extraction')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.count <= 100000 or not 1 <= args.batch <= 200:
        raise ValueError('Synthetic bounds exceeded')
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='organizer-queue-benchmark-') as temp:
        store = OrganizerStore(Path(temp) / 'organizers.sqlite3')
        try:
            plans = []
            for i in range(args.count):
                sport = ('baseball', 'softball', 'test-extension')[i % 3]
                plans.append(dict(organizer_id=str(uuid.UUID(int=i + 1)), sport=sport, destination=sport + '_connected',
                    source_id='synthetic-official', identity_evidence='Synthetic measurement only',
                    official_hosts=['official.example.test'], recipe_version='fixture-1', recipe_status='verified',
                    permission=dict(fetch=True, evidence='No network; injected fixture transport'), current={}, authority={'description': 'automatic'},
                    pages=[dict(url='https://official.example.test/about', purpose='Synthetic common official page', sport_scope=[sport],
                                rules={'description': {'selector': 'main p'}})]))
                if args.profile_details:
                    plans[-1]['observation_version'] = 2
                    plans[-1]['permission']['public_contacts'] = True
                    plans[-1]['authority']['profileDetails'] = 'automatic'
                    plans[-1]['pages'][0]['review_rules'] = dict(
                        contacts=dict(selector='article.business', purpose='organization_business_contacts', fields={
                            'name': {'selector': 'b'}, 'role': {'selector': 'span'},
                            'email': {'selector': 'a', 'attribute': 'href', 'strip_prefix': 'mailto:'}}),
                        social_links=dict(selector='footer a', attribute='href'))
            store.register(plans)
            registered = time.monotonic()
            def request(url, headers, timeout):
                if url.endswith('/robots.txt'):
                    return 200, {}, b'User-agent: *\nAllow: /'
                return 200, {'content-type': 'text/html'}, b'<html><main><p>Synthetic organization summary</p><article class="business"><b>Fixture Office</b><span>Office coordinator</span><a href="mailto:fixture@example.test">Email</a></article><footer><a href="https://x.com/synthetic-fixture">X</a></footer></main></html>'
            fetcher = Fetcher(store, request=request)
            fetcher.domain_delay = 0
            report = refresh(store, dry_run=False, limit=args.batch, fetcher=fetcher)
            queried = time.monotonic()
            selected = store.due(sport='softball', limit=args.batch)
            result = dict(kind='synthetic_offline_only', inventory=args.count, batch=args.batch,
                profile_details=args.profile_details,
                live_requests=0, register_seconds=round(registered - started, 3),
                refresh_seconds=round(queried - registered, 3),
                filtered_due_seconds=round(time.monotonic() - queried, 3), filtered_due_count=len(selected),
                fixture_requests=report['requests'], shared_cache_hits=report['cache_hits'],
                extractions=report['extractions'], extraction_cache_hits=report['extraction_cache_hits'],
                profile_extractions=report['profile_extractions'], profile_extraction_cache_hits=report['profile_extraction_cache_hits'],
                checked=report['checked'], observations=store.diagnostics()['observations'])
        finally:
            store.close()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
