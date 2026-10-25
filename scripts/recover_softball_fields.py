"""Recover saved public fields into a new isolated ledger/outbox; never sends.

PG captures are inspected for event-specific division/contact selectors. Existing
identities, dates, fees and output acknowledgements are retained. Repeat ingestion
must be unchanged. Raw captures and reports belong under ignored Tests/.
"""
import argparse
import base64
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bs4 import BeautifulSoup, SoupStrainer
from common.delivery import DeliveryStore
from common.softball_contacts import pg_contact_facts, pg_division_facts, alliance_external_contact_facts
from common.softball_fields import export_fields
from common.storage import save_json_atomic
from common.validation import parse_event_date, normalize_email, normalize_phone_number
from urllib.parse import urldefrag
from common.softball_tournamentconnect import event_facts


def coverage(events):
    result = {}
    for entry in events.values():
        if entry.get('sport') != 'softball':
            continue
        counts = result.setdefault(entry['scraper'], Counter())
        row, details = entry['event_data'], entry.get('source_details') or {}
        counts['examined'] += 1
        for name, value in {
            'contact_name': row.get('Contact-name'), 'director_name': details.get('directorName'),
            'email': row.get('Email'), 'phone': row.get('Phone-number'),
            'competition_level': any(row.get(f'Competition-level.{i}') for i in range(1, 10)),
            'age': any(row.get(f'Age-groups.{i}') for i in range(1, 14)),
            'fee': any(str(row.get(f'Entry-fee.{i}', '')).strip() for i in range(1, 14)),
            'venue': row.get('Venue'), 'city': row.get('City'),
            'source_event_type': details.get('source_event_type'),
            'competition_class': any(str(v.get('competition_class') or '').strip().casefold() in
                {'a', 'aa', 'aaa', 'b', 'bb', 'c', 'gold', 'platinum', 'open', 'open division', 'a level', 'b level',
                 'd1', 'd2', 'd3', 'rec', 'all-star', 'invite'} for v in details.get('divisions') or []),
            'division_class_label': any(str(v.get('competition_class') or '').strip() not in ('', '-', '.', '..', '*')
                                      for v in details.get('divisions') or []),
        }.items():
            counts[name] += bool(value)
    return result


def recover(*, ledger, outbox, output, capture_dirs=(), refresh_results=()):
    output = Path(output).resolve()
    if not output.is_relative_to((ROOT / 'Tests').resolve()) or output.exists():
        raise ValueError('Use a new isolated output directory under Tests/')
    source_bytes = Path(ledger).read_bytes()
    data = json.loads(source_bytes)
    before = deepcopy(data)
    events = data['events']
    by_url = {e['url']: e for e in events.values() if e.get('scraper') == 'PGSoftballScraper'}
    captures_read = set()
    alliance_reads = set()
    alliance = {urldefrag(e['url'])[0]: e for e in events.values() if e.get('scraper') == 'AllianceFastpitchScraper'}
    observations = []
    for directory in capture_dirs:
        for meta in sorted(Path(directory).glob('*.json')):
            try:
                request = json.loads(meta.read_text(encoding='utf-8'))
            except (ValueError, UnicodeError):
                continue
            url = request.get('url') if isinstance(request, dict) else None
            if isinstance(url, str) and 'callAPI.php' in url and meta.with_suffix('.txt').exists():
                raw = meta.with_suffix('.txt').read_text(encoding='utf-8')
                try:
                    payload = json.loads(raw)
                except ValueError:
                    try:
                        payload = json.loads(base64.b64decode(raw.strip().strip('"')))
                    except (ValueError, UnicodeError):
                        continue
                rows = payload if isinstance(payload, list) else [payload] if isinstance(payload, dict) and 'event' in payload else list(payload.values()) if isinstance(payload, dict) else []
                for observation in rows:
                    if not isinstance(observation, dict) or not isinstance(observation.get('event'), dict):
                        continue
                    event = observation['event']
                    entry = events.get('PGFScraper|softball|tc-' + str(event.get('eventid')))
                    if entry and event.get('sportid') == 4 and parse_event_date(entry['event_data']['Start-date']).isoformat() == event.get('startdate'):
                        details = entry.setdefault('source_details', {})
                        details.setdefault('event', {}).update(event_facts(event))
                        if event.get('eventtype'):
                            details['source_event_type'] = event['eventtype']
            if isinstance(url, str) and 'action=wsr_get_events_data' in url and meta.with_suffix('.txt').exists():
                payload = json.loads(meta.with_suffix('.txt').read_text(encoding='utf-8'))
                if payload.get('success') is True and payload.get('data', {}).get('stale') is False:
                    for observation in payload['data'].get('events', []):
                        entry = events.get('AllianceFastpitchScraper|softball|' + str(observation.get('Event ID')))
                        if entry and observation.get('dates') == entry.get('source_details', {}).get('source_dates'):
                            entry['source_details']['source_event_type'] = observation.get('event_type')
                            entry['source_details']['source_organization'] = observation.get('event_host')
            if url in alliance and meta.with_suffix('.txt').exists():
                entry = alliance[url]
                soup = BeautifulSoup(meta.with_suffix('.txt').read_text(encoding='utf-8'), 'html.parser')
                facts = alliance_external_contact_facts(soup, url,
                    expected_title=entry['event_data']['Tournament-name'],
                    start_date=parse_event_date(entry['event_data']['Start-date']).isoformat())
                if facts:
                    details = entry.setdefault('source_details', {})
                    details.update({k: v for k, v in facts.items() if k in ('directorName', 'tournamentContactName')})
                    row = entry['event_data']
                    for key, value in [('Contact-name', facts.get('directorName') or facts.get('tournamentContactName')),
                                       ('Email', normalize_email(facts.get('contactEmail'))),
                                       ('Phone-number', normalize_phone_number(facts.get('contactPhone')))]:
                        if value and not row.get(key):
                            row[key] = value
                alliance_reads.add(url)
            if url not in by_url or not meta.with_suffix('.txt').exists():
                continue
            soup = BeautifulSoup(meta.with_suffix('.txt').read_text(encoding='utf-8'), 'html.parser',
                                 parse_only=SoupStrainer(['a', 'span']))
            entry = by_url[url]
            details = entry.setdefault('source_details', {})
            facts = pg_contact_facts(soup, url)
            details.update(facts)
            division = pg_division_facts(soup, url)
            if division and len(details.get('divisions') or []) == 1:
                details['divisions'][0].update(division)
                if not entry['event_data'].get('Age-groups.1') and len(division.get('age_groups', [])) == 1:
                    entry['event_data']['Age-groups.1'] = division['age_groups'][0]
            captures_read.add(url)
    for path in refresh_results:
        for item in json.loads(Path(path).read_text(encoding='utf-8')):
            key = item['target'].get('externalEventId')
            if key is None:
                key = next((key for key, e in events.items() if e.get('url') == item['target']['sourceUrl']), None)
            if item.get('status') != 'parsed' or key not in events:
                observations.append({'target': item['target'], 'status': item['status'], 'error': item.get('error')})
                continue
            entry = events[key]
            # Target manifests must refer to the existing occurrence URL.
            if item['target']['sourceUrl'] != entry['url']:
                raise ValueError('Refresh URL does not match existing identity: ' + key)
            row = entry['event_data']
            for field, value in item['row'].items():
                if field != 'source_details' and value and not row.get(field):
                    row[field] = value
            details = entry.setdefault('source_details', {})
            fresh = item.get('source_details') or {}
            for field in ('directorName', 'tournamentContactName', 'organizer_contact'):
                if fresh.get(field):
                    details[field] = fresh[field]
            # Keep existing paired divisions/fees. Fill the matching division's
            # observed class only, never replace divisions with a subset.
            for old in details.get('divisions') or []:
                for new in fresh.get('divisions') or []:
                    if old.get('label') == new.get('label') and not old.get('competition_class') and new.get('competition_class'):
                        old['competition_class'] = new['competition_class']
    for entry in events.values():
        if entry.get('sport') == 'softball':
            row, details = export_fields(entry['event_data'], entry.get('source_details') or {})
            entry.update(event_data=row, source_details=details)
    output.mkdir(parents=True)
    source = sqlite3.connect(Path(outbox).resolve().as_uri() + '?mode=ro', uri=True)
    target = sqlite3.connect(str(output / 'website.sqlite3'))
    try:
        source.backup(target)
    finally:
        source.close()
        target.close()
    store = DeliveryStore(output / 'website.sqlite3')
    try:
        receipts = store.db.execute('SELECT count(*) FROM delivery_receipts').fetchone()[0]
        acknowledged = store.db.execute('SELECT count(*) FROM deliveries WHERE delivered_sequence IS NOT NULL').fetchone()[0]
        staged = store.ingest(data)
        repeated = store.ingest(data)
        assert repeated['staged'] == 0
        assert receipts == store.db.execute('SELECT count(*) FROM delivery_receipts').fetchone()[0]
        assert acknowledged == store.db.execute('SELECT count(*) FROM deliveries WHERE delivered_sequence IS NOT NULL').fetchone()[0]
        save_json_atomic(data, output / 'events.json')
        store.export('softball_connected', output / 'envelopes.json')
        summary = dict(before=coverage(before['events']), after=coverage(events),
            inventory_before=len(before['events']), inventory_after=len(events),
            changed=sum(e != before['events'][key] for key, e in events.items()),
            pg_source_pages_examined=len(captures_read), alliance_source_pages_examined=len(alliance_reads), refresh_observations=observations,
            ingestion=staged, repeat_ingestion=repeated, receipts_preserved=receipts,
            acknowledged_preserved=acknowledged, source_ledger_sha256=hashlib.sha256(source_bytes).hexdigest(),
            network_requests=0, production_state_modified=False)
        save_json_atomic(summary, output / 'report.json')
        return summary
    finally:
        store.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger', type=Path, required=True)
    parser.add_argument('--outbox', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--capture-dir', type=Path, action='append', default=[])
    parser.add_argument('--refresh-results', type=Path, action='append', default=[])
    args = parser.parse_args()
    result = recover(ledger=args.ledger, outbox=args.outbox, output=args.output,
                     capture_dirs=args.capture_dir, refresh_results=args.refresh_results)
    print(json.dumps({k: result[k] for k in ('changed', 'pg_source_pages_examined', 'ingestion', 'repeat_ingestion', 'receipts_preserved')}))
