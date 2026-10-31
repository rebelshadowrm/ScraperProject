"""Audit an explicitly exported read-only inventory; no database or network access."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.organizer_inventory import audit_inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--second-pass', action='store_true')
    args = parser.parse_args()
    report = audit_inventory(json.loads(args.snapshot.read_text(encoding='utf-8-sig')), second_pass=args.second_pass)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(dict(captured_at=report['captured_at'], summary=report['summary']), indent=2))


if __name__ == '__main__':
    main()
