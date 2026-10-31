"""Build or validate a frozen organizer handoff without source/network/DB writes."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.organizer_integration import build_manifest, read_json, validate_manifest, validate_schema, verify_evidence, write_batches


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--completeness', type=Path)
    parser.add_argument('--snapshot', type=Path)
    parser.add_argument('--plans', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--validate-only', type=Path)
    parser.add_argument('--schema', type=Path, default=ROOT/'schemas/organizer-integration.v1.schema.json')
    parser.add_argument('--batch-directory', type=Path)
    parser.add_argument('--verify-evidence', action='store_true', help='Rebuild from read-only originals and check their SHA256 digests')
    args = parser.parse_args(argv)
    if args.validate_only:
        if any((args.completeness, args.snapshot, args.plans, args.output, args.batch_directory)):
            parser.error('--validate-only does not build or write a package')
        result = read_json(args.validate_only)
    else:
        if not all((args.completeness, args.snapshot, args.plans, args.output)):
            parser.error('Build requires --completeness, --snapshot, --plans and --output')
        if args.output.resolve() in {path.resolve() for path in (args.completeness, args.snapshot, args.plans)}:
            parser.error('Output must not replace original evidence')
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        result = build_manifest(args.completeness, args.snapshot, args.plans, builder_commit=commit)
    validate_schema(result, read_json(args.schema))
    validate_manifest(result)
    if args.verify_evidence:
        verify_evidence(result)
    if not args.validate_only:
        protected = {Path(reference['path']).resolve() for reference in result['inputs']} | {args.schema.resolve()}
        if args.output.resolve() in protected or args.output.suffix.lower() != '.json':
            parser.error('JSON output must not replace original evidence or the schema')
        if args.batch_directory and args.output.resolve().is_relative_to(args.batch_directory.resolve()):
            parser.error('Manifest must be outside its generated batch directory')
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if args.batch_directory:
            write_batches(result, args.batch_directory)
    print(json.dumps(dict(status='PASS', candidates=len(result['candidates']), summary=result['summary'],
                          source_requests=0, shared_writes=0, scheduler_enabled=False)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
