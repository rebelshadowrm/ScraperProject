"""Prepare a guarded source-state promotion; never send events or change tasks.

Apply is a separate operator-authorized local state change. It uses the existing
outbox rather than replacing it with a candidate or loopback acceptance database.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.delivery import DeliveryStore
from common.storage import ledger_lock,save_json_atomic


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def state_digest(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
    try:
        # Includes committed WAL contents; a main-file hash alone can miss them.
        return hashlib.sha256('\n'.join(db.iterdump()).encode()).hexdigest()
    finally:db.close()


def prepare(*,candidate,ledger,state):
    candidate,ledger,state=map(lambda p:Path(p).resolve(),(candidate,ledger,state))
    if candidate==ledger:raise ValueError('Candidate and persistent ledger must differ')
    before=json.loads(ledger.read_text(encoding='utf-8'));after=json.loads(candidate.read_text(encoding='utf-8'))
    if not set(before['events']).issubset(after['events']):raise ValueError('Candidate cannot delete historical identities')
    for key,entry in after['events'].items():
        if entry.get('sport')!='softball':raise ValueError('Use an isolated softball candidate')
        old=before['events'].get(key)
        if old and (any(old.get(field)!=entry.get(field) for field in ('scraper','sport','source_event_id','url','processed','export_status','reviewed_notes'))
                    or old.get('is_deleted',False)!=entry.get('is_deleted',False)):
            raise ValueError('Candidate changed identity or operator/export state')
    material={'version':1,'candidate':str(candidate),'ledger':str(ledger),'state':str(state),
              'candidate_sha256':digest(candidate),'ledger_sha256':digest(ledger),'state_logical_sha256':state_digest(state),
              'before':len(before['events']),'after':len(after['events']),
              'source_review_held':sum(e.get('source_review_required') is True for e in after['events'].values())}
    return {**material,'plan_id':hashlib.sha256(json.dumps(material,sort_keys=True).encode()).hexdigest()}


def apply(plan,*,authorized=False,evidence_dir):
    if not authorized:raise ValueError('Explicit state promotion authorization is required')
    material={key:value for key,value in plan.items() if key!='plan_id'}
    if hashlib.sha256(json.dumps(material,sort_keys=True).encode()).hexdigest()!=plan.get('plan_id'):raise ValueError('Promotion plan changed')
    root=Path(evidence_dir).resolve()
    if root.exists():raise ValueError('Use a new promotion evidence directory')
    ledger,state=Path(plan['ledger']),Path(plan['state'])
    with ledger_lock(state),ledger_lock(ledger):
        current=prepare(candidate=plan['candidate'],ledger=ledger,state=state)
        if current!=plan:raise ValueError('Candidate or persistent state changed; reconcile and prepare again')
        root.mkdir(parents=True)
        (root/'events-before.json').write_bytes(ledger.read_bytes())
        source=sqlite3.connect(state)
        backup=sqlite3.connect(root/'website-before.sqlite3')
        try:
            source.backup(backup)
            acknowledged=source.execute('select destination,event_id,delivered_revision,delivered_sequence,acknowledged_at from deliveries where delivered_sequence is not null order by destination,event_id').fetchall()
            attempts=source.execute('select count(*) from attempts').fetchone()[0]
        finally:backup.close();source.close()
        save_json_atomic({'status':'promotion_started','plan_id':plan['plan_id'],
            'recovery':'If interrupted after ledger replacement, rerun independent sync with delivery disabled; preserve the existing outbox and backup.'},root/'started.json')
        candidate = Path(plan['candidate']).read_bytes()
        if hashlib.sha256(candidate).hexdigest() != plan['candidate_sha256']:
            raise ValueError('Candidate changed during promotion')
        data=json.loads(candidate)
        save_json_atomic(data,ledger)
        store=DeliveryStore(state)
        try:
            ingestion=store.ingest(data)
            retained=store.db.execute('select destination,event_id,delivered_revision,delivered_sequence,acknowledged_at from deliveries where delivered_sequence is not null order by destination,event_id').fetchall()
            if [tuple(row) for row in retained] != acknowledged:
                raise RuntimeError('Historical acknowledgements changed')
            if store.db.execute('select count(*) from attempts').fetchone()[0] != attempts:
                raise RuntimeError('Promotion cannot send events')
            repeat=store.ingest(data)
            if repeat['staged']:
                raise RuntimeError('Repeated promotion must not add sequences')
            result={'status':'promoted_local_state','plan_id':plan['plan_id'],'ingestion':ingestion,
                    'repeat_ingestion':repeat,'delivery':store.summary(),'historical_acknowledged':len(acknowledged),
                    'network_requests':0,'tasks_modified':False}
            save_json_atomic(result,root/'result.json');return result
        finally:store.close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','apply']);parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--candidate',type=Path);parser.add_argument('--ledger',type=Path,default=ROOT/'Delivery/softball/events.json')
    parser.add_argument('--state',type=Path,default=ROOT/'Delivery/softball/website.sqlite3')
    parser.add_argument('--authorize-state-promotion',action='store_true')
    args=parser.parse_args(argv)
    plan_path=args.plan.resolve()
    if not any(plan_path.is_relative_to((ROOT/name).resolve()) for name in ('Tests','Delivery')):parser.error('Plan must stay under Tests or Delivery')
    if args.action=='prepare':
        if not args.candidate:parser.error('Prepare requires a candidate ledger')
        if plan_path in {args.candidate.resolve(),args.ledger.resolve(),args.state.resolve()}:parser.error('Plan cannot overwrite input state')
        if plan_path.exists():parser.error('Do not overwrite an existing reviewed plan')
        result=prepare(candidate=args.candidate,ledger=args.ledger,state=args.state)
        save_json_atomic(result,plan_path)
        print(json.dumps({'status':'prepared_state_promotion_gated',**{key:result[key] for key in ('plan_id','before','after','source_review_held')}}))
    else:
        result=apply(json.loads(plan_path.read_text(encoding='utf-8')),authorized=args.authorize_state_promotion,evidence_dir=plan_path.parent/'promotion-result')
        print(json.dumps({key:result[key] for key in ('status','plan_id','historical_acknowledged','network_requests')}))


if __name__=='__main__':main()
