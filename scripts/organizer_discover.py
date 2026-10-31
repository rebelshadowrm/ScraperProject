"""Explicit bounded initial discovery; no receiver delivery or event state access."""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from common.organizer_discovery import discover_organization
from common.organizer_source import Fetcher
from common.organizer_store import OrganizerStore

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory',type=Path,required=True)
    parser.add_argument('--state',type=Path,required=True)
    parser.add_argument('--report',type=Path,required=True)
    selection=parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--organizer',action='append')
    selection.add_argument('--selection',type=Path,help='Nonempty JSON array of existing organizer IDs or cohort rows')
    selection.add_argument('--all',action='store_true',help='Explicitly select a bounded slice of the known inventory')
    parser.add_argument('--sport')
    parser.add_argument('--limit',type=int,default=12)
    parser.add_argument('--request-budget',type=int,default=72)
    parser.add_argument('--byte-budget',type=int,default=48_000_000)
    parser.add_argument('--page-byte-limit',type=int,default=3_000_000)
    parser.add_argument('--seconds',type=int,default=300)
    parser.add_argument('--pages-per-organizer',type=int,default=3)
    args=parser.parse_args()
    if not 1 <= args.limit <= 25 or not 1 <= args.pages_per_organizer <= 4:
        parser.error('Use bounded cohorts of up to25 organizers and4 pages each')
    inventory=json.loads(args.inventory.read_text(encoding='utf-8-sig'))
    if args.selection:
        values=json.loads(args.selection.read_text(encoding='utf-8-sig'))
        if not isinstance(values,list) or not values:
            parser.error('Selection must be a nonempty list; an empty selection never expands to all inventory')
        args.organizer=[item.get('organizer_id') if isinstance(item,dict) else item for item in values]
        known={row['organizer_id'] for row in inventory['organizations']}
        if any(not isinstance(item,str) or item not in known for item in args.organizer):
            parser.error('Selection includes an unknown organizer identity')
    selected=[row for row in inventory['organizations'] if row['eligible_inventory'] and row.get('eligible_seed',True)
              and (not args.sport or row['sport']==args.sport)
              and (not args.organizer or row['organizer_id'] in args.organizer)][:args.limit]
    store=OrganizerStore(args.state)
    start=time.monotonic()
    report=dict(kind='read_only_official_source_discovery',inventory_captured_at=inventory['captured_at'],
                budget=dict(organizers=args.limit,requests=args.request_budget,bytes=args.byte_budget,page_bytes=args.page_byte_limit,seconds=args.seconds),organizations=[])
    if args.report.exists():
        report=json.loads(args.report.read_text(encoding='utf-8'))
        if report['inventory_captured_at'] != inventory['captured_at'] or report['budget'] != dict(organizers=args.limit,requests=args.request_budget,bytes=args.byte_budget,page_bytes=args.page_byte_limit,seconds=args.seconds):
            parser.error('Resume requires the same inventory snapshot and bounds; use a separate report for a new pass')
    prior_metrics=report.get('metrics', {})
    prior_elapsed=report.get('elapsed_seconds', 0)
    completed={(item['sport'],item['organizer_id']) for item in report['organizations']}
    try:
        with store.lease(seconds=args.seconds+30):
            fetcher=Fetcher(store,request_budget=args.request_budget-prior_metrics.get('requests',0),byte_budget=args.byte_budget-prior_metrics.get('bytes',0),seconds=max(0,args.seconds-prior_elapsed))
            for row in selected:
                if (row['sport'],row['organizer_id']) in completed:
                    continue
                report['organizations'].append(discover_organization(row,fetcher,page_limit=args.pages_per_organizer,byte_limit=args.page_byte_limit))
                report.update(metrics={key:value+prior_metrics.get(key,0) for key,value in fetcher.metrics.items()},elapsed_seconds=round(prior_elapsed+time.monotonic()-start,3))
                args.report.parent.mkdir(parents=True,exist_ok=True)
                args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
                print(json.dumps(dict(sport=row['sport'],organizer_id=row['organizer_id'],profile_pages=len(report['organizations'][-1]['pages']),
                                     facts=len(report['organizations'][-1]['candidates']),holds=len(report['organizations'][-1]['holds']),**report['metrics'])),flush=True)
    finally:
        store.close()

if __name__=='__main__':
    main()
