"""Disposable two-language v2 acceptance; only a literal loopback receiver."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.organizer_delivery import deliver, poll_refresh_requests
from common.organizer_store import OrganizerStore
from common.organizer_source import Fetcher
from common.organizer_refresh import refresh
from test_organizer_profile_proposals import HTML, ProposalTests

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--endpoint', required=True)
parser.add_argument('--organizer', required=True)
parser.add_argument('--sport', choices=('baseball', 'softball'), required=True)
args = parser.parse_args()
if not args.endpoint.startswith('http://127.0.0.1:'):
    raise ValueError('Only a literal loopback disposable receiver is supported')
recipe = ProposalTests(); recipe.setUp()
plan = dict(recipe.plan, organizer_id=args.organizer, sport=args.sport, destination=args.sport + '_connected',
            source_id='http-v2-fixture', observation_version=2)
plan['permission']['public_contacts'] = True
plan['pages'] = [dict(recipe.page, sport_scope=[args.sport], rules={'description': {'selector': 'h1'}})]
with tempfile.TemporaryDirectory(prefix='organizer-v2-http-fixture-') as temporary:
    store = OrganizerStore(Path(temporary) / 'state.sqlite3')
    try:
        store.register([plan])
        config = dict(protocol='organizer_observation.v2', destinations={plan['destination']: dict(enabled=True,
            sport_key=args.sport, endpoint=args.endpoint, token_env='ORGANIZER_FIXTURE_TOKEN')})
        requested = poll_refresh_requests(store, config, dry_run=False, allow_loopback=True)
        if requested['failed'] or requested['queued'] != 1:
            raise ValueError('Expected one server-authored profileDetails refresh epoch')
        def request(url, headers, timeout):
            return (200, {}, b'User-agent: *\nAllow: /') if url.endswith('/robots.txt') else (200, {'content-type': 'text/html'}, HTML.encode())
        fetcher = Fetcher(store, request=request); fetcher.domain_delay = 0
        source = refresh(store, dry_run=False, fetcher=fetcher)
        if source['failed']:
            raise ValueError('V2 deterministic source fixture failed')
        report = deliver(store, config, dry_run=False, allow_loopback=True)
        report.update(source_version=2, source_fixture_requests=source['requests'], refresh_requests_remaining=store.diagnostics()['refresh_requests'])
        print(json.dumps(report))
        if report['received'] != 1 or report['applied'] != 2 or report['refresh_requests_remaining']:
            raise SystemExit(1)
    finally:
        store.close()
