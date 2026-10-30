"""Disposable companion acceptance client. Never use against shared databases."""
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

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--endpoint', required=True)
parser.add_argument('--organizer', required=True)
args = parser.parse_args()
if not args.endpoint.startswith('http://127.0.0.1:'):
    raise ValueError('This test client only accepts a literal loopback fixture')
with tempfile.TemporaryDirectory(prefix='organizer-http-fixture-') as temp:
    store = OrganizerStore(Path(temp) / 'organizer.sqlite3')
    try:
        plan = dict(organizer_id=args.organizer, sport='softball', destination='softball_connected', source_id='http-fixture',
                    identity_evidence='Disposable receiver test only', official_hosts=['official.example.test'],
                    recipe_version='http-fixture-1', recipe_status='verified', permission=dict(fetch=True, evidence='No source requests made'),
                    current={}, authority={'description': 'automatic'}, pages=[dict(url='https://official.example.test/about',
                    purpose='Synthetic saved page', sport_scope=['softball'], rules={'description': {'selector': 'p'}})])
        store.register([plan])
        config = dict(protocol='organizer_observation.v1', destinations={'softball_connected': dict(enabled=True,
                      sport_key='softball', endpoint=args.endpoint, token_env='ORGANIZER_FIXTURE_TOKEN')})
        requests = poll_refresh_requests(store, config, dry_run=False, allow_loopback=True)
        if requests['failed'] or requests['queued'] != 1:
            raise ValueError('Expected one mapped fresh-fetch request from actual receiver')
        value = 'Python outbound organizer observation reaches the real transaction'
        def retrieve(url, headers, timeout):
            if url.endswith('/robots.txt'):
                return 200, {}, b'User-agent: *\nAllow: /'
            return 200, {'content-type': 'text/html'}, f'<html><main><p>{value}</p></main></html>'.encode()
        fetcher = Fetcher(store, request=retrieve)
        fetcher.domain_delay = 0
        source_report = refresh(store, dry_run=False, fetcher=fetcher)
        if source_report['failed']:
            raise ValueError('Synthetic source recipe failed')
        report = deliver(store, config, dry_run=False, allow_loopback=True)
        report['source_fixture_requests'] = source_report['requests']
        report['refresh_requests_remaining'] = store.diagnostics()['refresh_requests']
        print(json.dumps(report))
        if report['received'] != 1 or report['applied'] != 1 or report['refresh_requests_remaining']:
            raise SystemExit(1)
    finally:
        store.close()
