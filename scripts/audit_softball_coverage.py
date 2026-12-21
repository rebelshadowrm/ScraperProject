"""Read-only provider reconciliation. No collection, migration or hosted sends.

Unknown source inventory stays null. Run totals are observations, not national
inventory estimates. SQLite is opened in read-only mode, including its WAL.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.softball_registry import softball_catalog


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def audit(*, ledger, outbox, manifests=(), sample_dir=None, hosted_counts=None, transport_reports=()):
    catalog = softball_catalog()
    events = load(ledger).get('events', {})
    providers = {}
    for key, profile in catalog.items():
        name = profile['scraper']
        entries = [entry for entry in events.values() if entry.get('scraper') == name and entry.get('sport') == 'softball']
        providers[key] = {'scraper':name, 'national_strategy':profile['national_strategy'],
            'source_inventory':None, 'discovery_blocker':profile['blocker'],
            'stored':len(entries), 'delivery':{}, 'runs':[]}
        providers[key].update(last_successful_acquisition=max((entry.get('acquisition_refreshed_at','') for entry in entries),default='') or None,
            last_successful_delivery=None,hosted_visible=None,
            last_run_accepted=None,latest_source_inventory=None,alerts=[])
        providers[key]['source_review_required']=sum(entry.get('source_review_required') is True for entry in entries)
        if sample_dir and (Path(sample_dir)/(key+'.json')).exists():
            sample = load(Path(sample_dir)/(key+'.json'))
            providers[key]['sample'] = {field:sample.get(field) for field in
                ('status','discovered','source_total','counts','requests','error','observed_on')}
    by_name = {value['scraper']:value for value in providers.values()}
    db = sqlite3.connect(Path(outbox).resolve().as_uri()+'?mode=ro',uri=True)
    try:
        for row in db.execute("SELECT e.event_id,d.status,d.desired_sequence,d.delivered_sequence FROM events e JOIN deliveries d USING(event_id) WHERE e.sport='softball' AND d.destination='softball_connected'"):
            provider = by_name.get(row[0].split('|',1)[0])
            if provider:
                counts = provider['delivery']
                counts[row[1]] = counts.get(row[1],0)+1
                if row[3] is not None:
                    counts['ever_acknowledged'] = counts.get('ever_acknowledged',0)+1
        for event_id,when in db.execute("SELECT event_id,acknowledged_at FROM deliveries WHERE destination='softball_connected' AND acknowledged_at IS NOT NULL"):
            provider=by_name.get(event_id.split('|',1)[0])
            if isinstance(when,(float,int)):when=datetime.fromtimestamp(when,timezone.utc).isoformat()
            if provider and when>str(provider['last_successful_delivery'] or ''):provider['last_successful_delivery']=when
        columns={row[1] for row in db.execute('pragma table_info(attempts)')}
        status_column='http_status' if 'http_status' in columns else 'NULL'
        for event_id,outcome,http_status in db.execute(f"SELECT event_id,result,{status_column} FROM attempts WHERE destination='softball_connected'"):
            provider=by_name.get(event_id.split('|',1)[0])
            if not provider:continue
            counts=provider['delivery'];counts['sent_attempts']=counts.get('sent_attempts',0)+1
            key='attempt_'+str(outcome);counts[key]=counts.get(key,0)+1
            if http_status is not None:
                statuses=provider.setdefault('delivery_http_statuses',{});statuses[str(http_status)]=statuses.get(str(http_status),0)+1
    finally:
        db.close()
    for path in manifests:
        report = load(path)
        for key, outcome in report.get('providers',{}).items():
            if key not in providers:
                continue
            scopes = outcome.get('states',{})
            held = [item for scope in scopes.values() for item in scope.get('held',[])]
            counts = {'manifest':str(path), 'status':outcome['status'],
                'started_at':outcome.get('started_at',report.get('started_at')),'finished_at':outcome.get('finished_at',report.get('finished_at')),
                'coverage_complete':outcome.get('coverage_complete',False),
                'discovered':sum(scope.get('discovered',0) or 0 for scope in scopes.values()),
                'accepted':sum(scope.get('accepted',0) for scope in scopes.values()),
                'unchanged':sum(scope.get('unchanged',0) for scope in scopes.values()),
                'detail_attempted':sum(scope.get('detail_attempted',0) for scope in scopes.values()),
                'lifecycle_updates':sum(scope.get('lifecycle_updates',0) for scope in scopes.values()),
                'filtered':sum(bool(item.get('out_of_scope')) for item in held),
                'held':sum(not item.get('out_of_scope') for item in held),
                'examined_scopes':{state:scope.get('examined_scopes') or [state] for state,scope in scopes.items()},
                'source_totals':{state:scope.get('source_total') for state,scope in scopes.items()},
                'listing_pages':sum(scope.get('listing_pages',0) for scope in scopes.values()),
                'transport':outcome.get('transport') or (report.get('transport') if len(report.get('providers',{}))==1 else None),
                'held_reasons':dict(Counter(item['reason'] for item in held)),
                'failed_scopes':[state for state,scope in scopes.items() if scope['status']=='failed']}
            if not scopes:
                for field in ('discovered','accepted','unchanged'):
                    counts[field] = None
            elif all(scope.get('status')=='failed' and 'collection_complete' not in scope for scope in scopes.values()):
                counts['discovered']=None
            # Older manifests did not retain prefilter counts. Saved state
            # responses supply the observation without another source request.
            capture_dir = Path(path).parent/key
            raw = []
            captures = list(capture_dir.glob('*.json'))
            for capture in captures:
                payload = load(capture)
                if isinstance(payload,list):
                    raw.extend(payload)
            counts['source_response_records'] = len(raw) if captures else None
            counts['source_unique_ids'] = len({str(item['_key']) for item in raw if '_key' in item}) if captures else None
            counts['prefilter_counts'] = dict(sum((Counter(scope.get('filter_counts',{})) for scope in scopes.values()),Counter()))
            providers[key]['runs'].append(counts)
            provider=providers[key]
            provider['last_run_accepted']=counts['accepted']
            provider['latest_source_inventory']={'source_totals':counts['source_totals'],'national_complete':counts['coverage_complete'],
                'scopes':counts['examined_scopes'],'observed_at':counts['finished_at'] or counts['started_at']}
            # A later failed or queued run supersedes an earlier observation.
            provider['source_inventory'] = (counts['source_totals'].get('US')
                                            if set(counts['source_totals']) == {'US'} else None)
            if counts['failed_scopes']:provider['alerts'].append('Source scopes failed; inventory unknown in those scopes')
            if outcome.get('transport',{}).get('failures'):provider['alerts'].append('Live source transport failures')
            if not counts['coverage_complete']:provider['alerts'].append('National coverage remains partial')
            previous=provider['runs'][-2] if len(provider['runs'])>1 else None
            # Compare like-for-like scope sets only; a bounded test is not a
            # nationwide volume collapse. Preserve unknown inventories as null.
            if (previous and previous['discovered'] and counts['discovered'] is not None
                    and previous['examined_scopes']==counts['examined_scopes']
                    and counts['discovered']<previous['discovered']*.5):
                provider['alerts'].append('Discovered volume fell by more than 50% in matching scopes')
    # Supplemental finite detail workers do real source work outside the main
    # collector. Keep separate evidence instead of silently losing their requests
    # or adding cache reads to the live HTTP count.
    for path in dict.fromkeys(Path(path).resolve() for path in transport_reports):
        evidence=load(path);provider=providers.get(evidence.get('provider'))
        if provider is None:raise ValueError('Unknown provider in supplemental transport evidence')
        provider.setdefault('supplemental_transport',[]).append({'evidence':str(path),**{
            key:evidence.get(key) for key in ('phase','started_at','finished_at','discovered','network_requests','request_failures')}})
    hosted = load(hosted_counts) if hosted_counts else None
    if hosted and 'tournaments' in hosted:
        for provider in providers.values():
            key = 'acquisition-'+provider['scraper'].lower()
            provider['hosted_tournaments'] = [row for row in hosted['tournaments'] if row['provider_key']==key]
            provider['hosted_ingestion'] = [row for row in hosted['ingestion'] if row['provider']==key]
            provider['hosted_receipts'] = [row for row in hosted['receipts'] if row['provider']==provider['scraper']]
            provider['hosted_visible']=sum(row['upcoming'] for row in provider['hosted_tournaments']
                if row.get('status')=='published' and row.get('event_status') not in ('cancelled','withdrawn')) if all('upcoming' in row for row in provider['hosted_tournaments']) else None
    for provider in providers.values():
        provider['alerts']=list(dict.fromkeys(provider['alerts']))
        pending=sum(provider['delivery'].get(key,0) for key in ('pending','failed','unknown'))
        if pending:provider['alerts'].append(f'{pending} desired revisions await acknowledged delivery')
    return {'observed_at':datetime.now(timezone.utc).isoformat(), 'providers':providers,
        'totals':{'stored':sum(value['stored'] for value in providers.values()),
                  'delivery':dict(sum((Counter(value['delivery']) for value in providers.values()),Counter()))},
        'hosted_observed_at':hosted.get('observed_at') if hosted else None,
        'scope':'Existing manifests, bounded samples and durable state; unknown inventory is not zero'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger',required=True,type=Path)
    parser.add_argument('--outbox',required=True,type=Path)
    parser.add_argument('--manifest',action='append',default=[],type=Path)
    parser.add_argument('--sample-dir',type=Path)
    parser.add_argument('--hosted-counts',type=Path)
    parser.add_argument('--transport-report',action='append',default=[],type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args = parser.parse_args()
    # Generated evidence must not overwrite an input ledger or public docs.
    if not args.output.resolve().is_relative_to((ROOT/'Tests').resolve()):
        parser.error('Audit output must stay under ignored Tests/')
    if args.output.resolve() in {args.ledger.resolve(),args.outbox.resolve(),*(path.resolve() for path in args.manifest)}:
        parser.error('Audit output cannot overwrite an input')
    report = audit(ledger=args.ledger,outbox=args.outbox,manifests=args.manifest,
                   sample_dir=args.sample_dir,hosted_counts=args.hosted_counts,transport_reports=args.transport_report)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report['totals']))


if __name__=='__main__':
    main()
