"""Captured official pages -> normal organizer refresh/outbox -> owned receiver.

This acceptance fixture never makes a source request or accesses a website DB.
Generated receiver credentials are environment-only; literal loopback is required.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.organizer_contract import validate_plan
from common.organizer_delivery import deliver,receiver_url
from common.organizer_refresh import refresh
from common.organizer_source import SourceFailure
from common.organizer_store import OrganizerStore

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--plans',type=Path,required=True)
parser.add_argument('--cache',type=Path,required=True)
parser.add_argument('--state',type=Path,required=True)
parser.add_argument('--report',type=Path,required=True)
args=parser.parse_args()
if os.environ.get('ORGANIZER_DISPOSABLE_ACCEPTANCE')!='true':
    raise ValueError('Only the owned disposable acceptance runner may invoke this fixture')
plans=json.loads(args.plans.read_text(encoding='utf-8'))['organizers']
if not 1<=len(plans)<=80 or len({(plan['sport'],plan['organizer_id']) for plan in plans})>20:
    raise ValueError('Acceptance requires at most twenty mapped real organizers')
config=dict(protocol='organizer_observation.v2',destinations={})
for plan in plans:
    validate_plan(plan)
    variable='ORGANIZER_SEED_'+plan['sport'].upper()
    endpoint=os.environ.get(variable+'_ENDPOINT','')
    receiver_url(endpoint,allow_loopback=True)
    if not endpoint.startswith('http://127.0.0.1:'): raise ValueError('Literal loopback only')
    config['destinations'][plan['destination']]=dict(enabled=True,sport_key=plan['sport'],endpoint=endpoint,token_env=variable+'_TOKEN')
with closing(sqlite3.connect(args.cache.resolve().as_uri()+'?mode=ro',uri=True)) as original:
    captures={row[0]:row for row in original.execute('SELECT url,body,etag,modified,checked_at FROM organizer_cache')}
for plan in plans:
    if len(plan['pages'])!=1 or plan['pages'][0]['url'] not in captures: raise ValueError('A reviewed captured page is required for every recipe')

class SavedPages:
    cooldown={}
    def __init__(self):
        self.deadline=time.monotonic()+120
        self.metrics=dict(requests=0,pages=0,robots=0,not_modified=0,bytes=0,cache_hits=0)
    def page(self,url,allowed_urls,*,byte_limit=1_000_000,json_html=False):
        if url not in allowed_urls or url not in captures: raise SourceFailure('Uncaptured page; no new network fetch')
        body=captures[url][1]
        if len(body.encode('utf-8'))>byte_limit: raise SourceFailure('Captured page exceeds reviewed recipe budget')
        self.metrics['cache_hits']+=1
        return url,body

args.state.parent.mkdir(parents=True,exist_ok=True)
store=OrganizerStore(args.state)
try:
    before=store.diagnostics()
    store.register(plans)
    with store.db:
        for page in {plan['pages'][0]['url'] for plan in plans}:
            store.db.execute('INSERT OR REPLACE INTO organizer_cache VALUES (?,?,?,?,?)',captures[page])
    reports=[]
    # Preserve source chronology across page-specific mappings of one profile.
    for plan in sorted(plans,key=lambda plan:captures[plan['pages'][0]['url']][4]):
        checked_at=captures[plan['pages'][0]['url']][4]
        with patch('common.organizer_store.utcnow',return_value=checked_at):
            reports.append(refresh(store,limit=1,sport=plan['sport'],source=plan['source_id'],organizer=plan['organizer_id'],
                                   all_items=True,dry_run=False,fetcher=SavedPages()))
    batches=[]
    for _ in range(8):
        if not store.pending(): break
        batch=deliver(store,config,limit=10,dry_run=False,allow_loopback=True)
        batches.append(batch)
        if batch['failed'] or batch['policy_held'] or not batch['attempted']: break
    report=dict(kind='captured_official_sources_to_disposable_receiver',source_requests=0,source_bytes=0,
                organizers=len({(plan['sport'],plan['organizer_id']) for plan in plans}),recipes=len(plans),
                source_checks=sum(row['checked'] for row in reports),extraction_failures=[error for row in reports for error in row['errors']],
                subgroup_holds=[hold for row in reports for hold in row['proposal_holds']],
                delivery_batches=batches,before=before,after=store.diagnostics(),state=str(args.state.resolve()))
    args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({key:value for key,value in report.items() if key not in ('extraction_failures','subgroup_holds','delivery_batches','before','state')}))
    if report['extraction_failures'] or any(batch['failed'] for batch in batches): raise SystemExit(1)
finally: store.close()
