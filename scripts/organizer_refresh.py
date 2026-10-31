"""Explicit organizer backfill/refresh diagnostics. Live delivery remains gated."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.organizer_refresh import refresh
from common.organizer_store import OrganizerStore
from common.organizer_delivery import deliver, poll_refresh_requests


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['plan', 'backfill', 'refresh', 'poll', 'retry', 'diagnostics', 'proposals'])
    parser.add_argument('--inventory', type=Path)
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--delivery-config', type=Path)
    parser.add_argument('--sport')
    parser.add_argument('--source')
    parser.add_argument('--organizer')
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--request-budget', type=int, default=12)
    parser.add_argument('--byte-budget', type=int, default=4_000_000)
    parser.add_argument('--seconds', type=int, default=90)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--force-observation', action='store_true', help='Fresh retained values get a new sequence after owner reenables automation')
    parser.add_argument('--force-check', action='store_true', help='Bounded manual/pre-season check even when the source is not due; preserves source restrictions')
    args = parser.parse_args(argv)
    store = OrganizerStore(args.state)
    try:
        if args.inventory:
            inventory = json.loads(args.inventory.read_text(encoding='utf-8-sig'))
            if inventory.get('version') != 1 or not isinstance(inventory.get('sports'), dict):
                raise ValueError('Version 1 inventory and sport registry required')
            for plan in inventory['organizers']:
                if inventory['sports'].get(plan['sport'], {}).get('destination') != plan['destination']:
                    raise ValueError('Destination is not registered for this sport')
            with store.lease():
                store.register(inventory['organizers'])
        if args.command in ('poll', 'retry'):
            if not args.delivery_config:
                raise ValueError('Explicit organizer delivery configuration required')
            operation = deliver if args.command == 'retry' else poll_refresh_requests
            result = operation(store, json.loads(args.delivery_config.read_text(encoding='utf-8-sig')),
                             limit=args.limit, dry_run=args.dry_run)
        elif args.command in ('plan', 'diagnostics'):
            result = store.diagnostics()
        elif args.command == 'proposals':
            result = store.review_proposals(sport=args.sport, source=args.source, organizer=args.organizer, limit=args.limit)
        else:
            result = refresh(store, limit=args.limit, sport=args.sport, source=args.source,
                             organizer=args.organizer, dry_run=args.dry_run,
                             all_items=args.force_check,
                             force_observation=args.force_observation,
                             # Backfill resumes due work. It never resets successful rows.
                             request_budget=args.request_budget, byte_budget=args.byte_budget, seconds=args.seconds)
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
        hidden = ('preview', 'errors', 'profile_proposals', 'proposal_holds')
        if args.command != 'proposals':
            hidden += ('proposals',)
        print(json.dumps({k: v for k, v in result.items() if k not in hidden}))
        return 1 if any(result.get(field) for field in ('failed', 'disabled', 'deferred', 'review_fields', 'policy_held', 'proposal_holds', 'profile_proposal_reviews', 'review_unknown_plan', 'review_missing_recipe')) else 0
    finally:
        store.close()


if __name__ == '__main__':
    raise SystemExit(main())
