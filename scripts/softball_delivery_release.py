"""Prepare or execute an exact small-batch release against the existing outbox."""
import argparse
import json
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.delivery_release import prepare,send,environment,observe
from common.storage import save_json_atomic


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['prepare','send','status'])
    parser.add_argument('--state',type=Path,default=ROOT/'Delivery/softball/website.sqlite3')
    parser.add_argument('--plan',required=True,type=Path)
    parser.add_argument('--endpoint')
    parser.add_argument('--expected-commit')
    parser.add_argument('--count',type=int,default=5)
    parser.add_argument('--metadata-version',type=int,choices=[0,1],default=0)
    parser.add_argument('--token-env',default='SOFTBALL_CONNECTED_TOKEN')
    parser.add_argument('--authorize-hosted',action='store_true')
    parser.add_argument('--allow-loopback',action='store_true')
    args=parser.parse_args(argv)
    try:
        output=args.plan.resolve()
        if not any(output.is_relative_to((ROOT/name).resolve()) for name in ('Tests','Delivery')) or output==args.state.resolve():
            raise ValueError('Release plans must be separate evidence files under Tests or Delivery')
        if args.action=='prepare':
            if not args.endpoint or not args.expected_commit:raise ValueError('Prepare requires endpoint and exact receiver commit')
            receiver=environment(args.endpoint,expected_commit=args.expected_commit,allow_loopback=args.allow_loopback)
            result=prepare(args.state,endpoint=args.endpoint,expected_commit=args.expected_commit,
                count=args.count,receiver=receiver,metadata_version=args.metadata_version)
            save_json_atomic(result,args.plan)
        elif args.action=='status':
            result=observe(json.loads(args.plan.read_text(encoding='utf-8')),token=os.environ.get(args.token_env,''),allow_loopback=args.allow_loopback)
            save_json_atomic(result,args.plan.parent/'status-result.json')
        else:
            plan=json.loads(args.plan.read_text(encoding='utf-8'))
            result=send(plan,token=os.environ.get(args.token_env,''),authorize_hosted=args.authorize_hosted,
                allow_loopback=args.allow_loopback,evidence_dir=args.plan.parent/'send-result')
        print(json.dumps({key:result.get(key) for key in ('status','plan_id','selected','release_gates')},indent=2))
        return 0 if result['status'] in ('verified','prepared_release_gated') else 1
    except Exception as exc:
        print(json.dumps({'status':'blocked','error':type(exc).__name__,
            'reason':str(exc) if isinstance(exc,ValueError) else 'Private transport diagnostics suppressed'}))
        return 2


if __name__=='__main__':raise SystemExit(main())
