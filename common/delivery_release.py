"""Frozen, bounded delivery releases; preparation never opens a writable outbox."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlencode, urlsplit, urlunsplit

import requests

from common.delivery import DeliveryStore
from common.sport import payload_revision
from common.storage import ledger_lock, save_json_atomic
from common.validation import is_future_event, validate_event_data


DESTINATION='softball_connected'


def _status_items(hosted,selected):
    if not isinstance(hosted,dict) or not isinstance(hosted.get('events'),list) or len(hosted['events'])>len(selected):
        raise ValueError('Invalid reconciliation response')
    indexed={}
    for item in hosted['events']:
        if not isinstance(item,dict) or item.get('event_id') not in selected or item['event_id'] in indexed:
            raise ValueError('Invalid reconciliation identity')
        indexed[item['event_id']]=item
    return indexed


def _matches(item,body):
    receipt=item.get('receipt')
    return (isinstance(receipt,dict) and receipt.get('status')=='committed' and type(receipt.get('sequence')) is int
        and all(receipt.get(field)==body[field] for field in ('destination','event_id','revision','sequence','idempotency_key')))


def environment(endpoint, *, expected_commit, allow_loopback=False, session=None, require_ingestion=True):
    parts=urlsplit(endpoint)
    local=allow_loopback and parts.hostname in ('localhost','127.0.0.1','::1')
    if (parts.scheme not in (('http','https') if local else ('https',)) or not parts.hostname
            or parts.username or parts.password or parts.query or parts.fragment or parts.path!='/api/acquisition/events'):
        raise ValueError('Use a credential-free HTTPS acquisition endpoint')
    if not expected_commit:raise ValueError('An exact receiver commit is required')
    response=(session or requests).get(urlunsplit((parts.scheme,parts.netloc,'/api/health/environment','','')),
        timeout=(5,10),allow_redirects=False)
    try:
        if response.status_code!=200 or len(response.content)>65536:raise ValueError('Receiver health unavailable')
        value=response.json()
    finally:response.close()
    if value.get('commit')!=expected_commit or value.get('sport')!='softball' or value.get('site')!='softball-connected':
        raise ValueError('Receiver commit or sport differs from the release target')
    if not local and (value.get('environment')!='staging' or value.get('indexingAllowed') is not False):
        raise ValueError('This bounded release targets the verified staging receiver only')
    receiver=value.get('acquisition') or {}
    if receiver.get('contractVersion')!=1 or require_ingestion and receiver.get('enabled') is not True:
        raise ValueError('Acquisition receiver is not enabled or supported')
    return value


def observe(plan,*,token,allow_loopback=False,session=None):
    """Independent authenticated GET; never opens or changes an outbox."""
    material={key:value for key,value in plan.items() if key!='plan_id'}
    if payload_revision(material)!=plan.get('plan_id'):raise ValueError('Release plan content changed')
    if not token:raise ValueError('Release credential is absent from the environment')
    current=environment(plan['endpoint'],expected_commit=plan['expected_commit'],allow_loopback=allow_loopback,
        session=session,require_ingestion=False)
    if current.get('acquisition',{}).get('statusQueries') is not True:raise ValueError('Receiver status endpoint is not deployed')
    parts=urlsplit(plan['endpoint']);query=urlencode([('event_id',body['event_id']) for body in plan['events']])
    response=(session or requests).get(urlunsplit((parts.scheme,parts.netloc,'/api/acquisition/status',query,'')),
        headers={'Authorization':'Bearer '+token},timeout=(5,10),allow_redirects=False)
    try:
        if response.status_code!=200 or len(response.content)>1024*1024:raise ValueError('Receiver reconciliation unavailable')
        hosted=response.json()
    finally:response.close()
    indexed=_status_items(hosted,{body['event_id'] for body in plan['events']})
    exact=all(_matches(indexed.get(body['event_id'],{}),body) for body in plan['events'])
    return {'plan_id':plan['plan_id'],'status':'verified' if exact else 'partial','hosted':hosted,
        'selected':len(plan['events']),'published':sum(item.get('visible') is True for item in indexed.values()),
        'outbox_modified':False,'posts':0,'observed_at':datetime.now(timezone.utc).isoformat()}


def prepare(state, *, endpoint, expected_commit, count=5, receiver=None, metadata_version=0):
    if not 1<=count<=25:raise ValueError('A controlled release supports 1..25 events')
    state=Path(state).resolve()
    db=sqlite3.connect(state.as_uri()+'?mode=ro',uri=True)
    db.row_factory=sqlite3.Row
    try:
        target=db.execute('SELECT endpoint FROM receiver_targets WHERE destination=?',(DESTINATION,)).fetchone()
        if not target or target['endpoint']!=endpoint:
            raise ValueError('Reconcile the existing receiver binding before preparing a release')
        rows=db.execute("""SELECT d.*,e.payload FROM deliveries d JOIN events e USING(event_id)
            WHERE destination=? AND status IN ('pending','failed','unknown') ORDER BY event_id""",(DESTINATION,)).fetchall()
        selected=[];held=[];providers={}
        for row in rows:
            body=DeliveryStore.envelope(row)
            fields=body.get('fields',{})
            valid,reason=validate_event_data(dict(fields))
            if not valid or not is_future_event(fields) or body['operation']!='upsert':
                held.append({'event_id':body['event_id'],'reason':reason or 'Not a future upsert'})
                continue
            if len(json.dumps(body,ensure_ascii=False).encode('utf-8'))>256*1024:
                held.append({'event_id':body['event_id'],'reason':'Receiver payload bound exceeded'})
                continue
            providers.setdefault(body['provider'],[]).append(body)
        # Round-robin selection makes a first release representative without
        # changing identities or arbitrarily acknowledging the whole backlog.
        priority=['USASoftballScraper','PGFScraper','USSSAFastpitchScraper','PGSoftballScraper','FASAScraper']
        order=sorted(providers,key=lambda name:(priority.index(name) if name in priority else len(priority),name))
        while len(selected)<count and any(providers.values()):
            for provider in order:
                if providers[provider] and len(selected)<count:selected.append(providers[provider].pop(0))
        if not selected:raise ValueError('No eligible pending future events')
        gates=[]
        if not receiver:gates.append('receiver_not_verified')
        elif receiver.get('acquisition',{}).get('statusQueries') is not True:gates.append('receiver_status_endpoint_not_deployed')
        if metadata_version and (receiver or {}).get('acquisition',{}).get('metadataVersion',0)<metadata_version:
            gates.append('receiver_metadata_contract_not_deployed')
        plan={'version':1,'state':str(state),'destination':DESTINATION,'endpoint':endpoint,
            'expected_commit':expected_commit,'required_metadata_version':metadata_version,
            'created_at':datetime.now(timezone.utc).isoformat(),'events':selected,
            'selected':len(selected),'eligible_unselected':sum(len(items) for items in providers.values()),
            'held':held,'receiver':receiver,'release_gates':gates+['hosted_send_authorization'],
            'status':'prepared_release_gated'}
        plan['plan_id']=payload_revision(plan)
        return plan
    finally:db.close()


def send(plan, *, token, authorize_hosted=False, allow_loopback=False, session=None, evidence_dir):
    material={key:value for key,value in plan.items() if key!='plan_id'}
    if payload_revision(material)!=plan.get('plan_id'):raise ValueError('Release plan content changed')
    local=allow_loopback and urlsplit(plan['endpoint']).hostname in ('localhost','127.0.0.1','::1')
    if not local and not authorize_hosted:raise ValueError('Hosted send remains an explicit owner release gate')
    if not token:raise ValueError('Release credential is absent from the environment')
    current=environment(plan['endpoint'],expected_commit=plan['expected_commit'],allow_loopback=allow_loopback,session=session)
    capability=current.get('acquisition',{})
    if capability.get('statusQueries') is not True or capability.get('metadataVersion',0)<plan['required_metadata_version']:
        raise ValueError('Required receiver verification or metadata support is not deployed')
    output=Path(evidence_dir);output.mkdir(parents=True,exist_ok=True)
    state=Path(plan['state'])
    with ledger_lock(state):
        # Read before construction/migration, then freeze every selected revision.
        read=sqlite3.connect(state.resolve().as_uri()+'?mode=ro',uri=True);read.row_factory=sqlite3.Row
        try:
            for body in plan['events']:
                row=read.execute('SELECT d.*,e.payload FROM deliveries d JOIN events e USING(event_id) WHERE destination=? AND event_id=?',
                    (DESTINATION,body['event_id'])).fetchone()
                if not row or DeliveryStore.envelope(row)!=body:raise ValueError('Selected event changed; prepare a fresh release plan')
                if not is_future_event(body['fields']):raise ValueError('Selected event expired since preparation')
            backup_path=output/'before-send.sqlite3'
            if not backup_path.exists():
                backup=sqlite3.connect(str(backup_path))
                try:read.backup(backup)
                finally:backup.close()
        finally:read.close()
        store=DeliveryStore(state)
        try:
            before=store.summary()
            selected={body['event_id'] for body in plan['events']}
            result=store.send(DESTINATION,plan['endpoint'],token,limit=len(selected),event_ids=selected,
                              allow_loopback=allow_loopback,session=session,min_interval=0.6)
            parts=urlsplit(plan['endpoint'])
            query=urlencode([('event_id',key) for key in sorted(selected)])
            hosted={};verification_error=None;observed={}
            try:
                response=(session or requests).get(urlunsplit((parts.scheme,parts.netloc,'/api/acquisition/status',query,'')),
                    headers={'Authorization':'Bearer '+token},timeout=(5,10),allow_redirects=False)
                try:
                    if response.status_code!=200 or len(response.content)>1024*1024:raise ValueError('Hosted reconciliation unavailable')
                    hosted=response.json()
                    observed=_status_items(hosted,selected)
                finally:response.close()
            except (requests.RequestException,ValueError):
                # Sending may already have committed. Keep its durable receipts
                # and a report even when the independent visibility query fails.
                hosted={};observed={};verification_error='Receiver status could not be verified; retain receipts and retry the read-only reconciliation'
            exact=all(_matches(observed.get(body['event_id'],{}),body) for body in plan['events'])
            report={'plan_id':plan['plan_id'],'status':'verified' if exact else 'partial',
                'before':before,'delivery':result,'hosted':hosted,'receiver':current,
                'selected':len(selected),'published':sum(item.get('visible') is True for item in observed.values()),
                'verification_error':verification_error,
                'finished_at':datetime.now(timezone.utc).isoformat()}
            save_json_atomic(report,output/'result.json')
            return report
        finally:store.close()
