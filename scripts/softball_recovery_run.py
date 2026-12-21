"""Finite isolated live collection or exact capture replay; never delivers events."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common.softball_registry import softball_registry
from common.softball_transport import source_transport
from common.storage import save_json_atomic
from scripts.acquire_softball_national import acquire
from scripts.softball_provider_cycle import CaptureFetcher


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--providers',nargs='+',required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--ledger',type=Path)
    parser.add_argument('--states',nargs='+')
    parser.add_argument('--max-requests',type=int,default=500)
    parser.add_argument('--capture-dir',type=Path)
    parser.add_argument('--replay',action='store_true')
    args=parser.parse_args(argv)
    root=args.output.resolve()
    if not root.is_relative_to((ROOT/'Tests').resolve()) or root.exists():raise ValueError('Use a new isolated Tests directory')
    root.mkdir(parents=True)
    registry=softball_registry()
    if any(key not in registry for key in args.providers):raise ValueError('Unknown provider')
    ledger=root/'events.json'
    if args.ledger:shutil.copy2(args.ledger,ledger)
    fetcher=CaptureFetcher(args.capture_dir or root/'captures',replay=args.replay,max_requests=args.max_requests)
    with source_transport(fetcher) as transport:
        report=acquire(run_dir=root/'source',ledger=ledger,
            registry={key:registry[key] for key in dict.fromkeys(args.providers)},state_codes=args.states)
    operations=transport['operations']
    report['transport']={'network_requests':fetcher.requests,'cache_hits':fetcher.cache_hits,
        'by_stage':{stage:dict(Counter(operation['status'] for operation in operations if operation['stage']==stage))
            for stage in ('discovery','detail')},'failures':[operation for operation in operations if operation['status']=='failed']}
    report['delivery_network_requests']=0
    save_json_atomic(report,root/'result.json')
    print(json.dumps({key:report[key] for key in ('status','accepted','unchanged','transport','delivery_network_requests')}))
    return 0 if report['coverage_complete'] else 1


if __name__=='__main__':raise SystemExit(main())
