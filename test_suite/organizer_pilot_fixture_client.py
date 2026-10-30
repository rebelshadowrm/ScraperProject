"""Replay an authorized captured pilot only into a disposable loopback receiver."""
import argparse
import json
import sqlite3
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.organizer_delivery import deliver
from common.organizer_refresh import refresh
from common.organizer_source import SourceFailure
from common.organizer_store import OrganizerStore

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--endpoint', required=True)
parser.add_argument('--pilot-root', type=Path, required=True)
args = parser.parse_args()
if not args.endpoint.startswith('http://127.0.0.1:'):
    raise ValueError('Only a literal loopback disposable receiver is supported')
inventory = json.loads((args.pilot_root / 'v2-inventory.json').read_text(encoding='utf-8'))
if not 1 <= len(inventory['organizers']) <= 10:
    raise ValueError('Bounded approved pilot inventory required')
with closing(sqlite3.connect(args.pilot_root / 'state.sqlite3')) as original:
    captures = {row[0]: row for row in original.execute('SELECT url,body,etag,modified,checked_at FROM organizer_cache')}

class SavedPages:
    cooldown = {}
    def __init__(self):
        self.deadline = time.monotonic() + 90
        self.metrics = dict(requests=0, pages=0, robots=0, not_modified=0, bytes=0, cache_hits=0)
    def page(self, url, allowed_urls):
        if url not in captures:
            raise SourceFailure('Original pilot page-cap hold; no new fetch or retry')
        self.metrics['cache_hits'] += 1
        return url, captures[url][1]

with tempfile.TemporaryDirectory(prefix='organizer-real-pilot-fixture-') as temporary:
    store = OrganizerStore(Path(temporary) / 'state.sqlite3')
    try:
        store.register(inventory['organizers'])
        with store.db:
            for row in captures.values():
                store.db.execute('INSERT OR REPLACE INTO organizer_cache VALUES (?,?,?,?,?)', row)
        failures = 0
        for plan in inventory['organizers']:
            checked = captures.get(plan['pages'][0]['url'])
            if checked:
                # Preserve the actual live source time through normal queue
                # construction. An offline replay is not a fresh observation.
                with patch('common.organizer_store.utcnow', return_value=checked[4]):
                    report = refresh(store, limit=1, organizer=plan['organizer_id'], all_items=True, dry_run=False, fetcher=SavedPages())
            else:
                report = refresh(store, limit=1, organizer=plan['organizer_id'], all_items=True, dry_run=False, fetcher=SavedPages())
            failures += report['failed']
        config = dict(protocol='organizer_observation.v2', destinations={destination: dict(enabled=True,
            sport_key=sport, endpoint=args.endpoint, token_env='ORGANIZER_FIXTURE_TOKEN')
            for sport, registration in inventory['sports'].items() for destination in [registration['destination']]})
        report = deliver(store, config, dry_run=False, allow_loopback=True)
        times = [json.loads(row['envelope'])['observed_at'] for row in store.db.execute('SELECT envelope FROM organizer_observations ORDER BY identity')]
        report.update(mode='real_source_capture_to_disposable_receiver_only', source_requests=0, source_bytes=0,
                      prior_source_holds=failures, original_observed_at=times)
        print(json.dumps(report))
        if report['received'] != 2 or report['applied'] != 2 or failures != 1:
            raise SystemExit(1)
    finally:
        store.close()
