"""Disposable companion acceptance client. Never use against shared databases."""
import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.organizer_contract import digest
from common.organizer_delivery import deliver, poll_refresh_requests
from common.organizer_store import OrganizerStore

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
        store.observed(plan, {'description': dict(value=value, source_url=plan['pages'][0]['url'], recipe=plan['recipe_version'],
                      digest=digest(value), evidence=value, role='organization_general')})
        report = deliver(store, config, dry_run=False, allow_loopback=True)
        report['refresh_requests_remaining'] = store.diagnostics()['refresh_requests']
        print(json.dumps(report))
        if report['received'] != 1 or report['applied'] != 1 or report['refresh_requests_remaining']:
            raise SystemExit(1)
    finally:
        store.close()
