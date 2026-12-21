"""Noninteractive daily coordinator. Does not register a Windows scheduled task."""
import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common.process_budget import run_bounded
from common.storage import ledger_lock, save_json_atomic
from common.delivery import DESTINATIONS


def plan(*, sport, mode, config=None, repair=None, ledger=None, state=None, run_dir=None):
    acquisition = [sys.executable, "-u", str(ROOT / "scripts/acquire_unattended.py")]
    if repair:
        acquisition += ["--repair-snapshot", str(repair)]
    else:
        acquisition += ["--all", "--mode", mode, "--sport", sport]
    if sport == "softball":
        acquisition = [sys.executable, "-u", str(ROOT / "scripts/acquire_softball_national.py"),
            "--run-dir", str(run_dir), "--ledger", str(ledger)]
    delivery = [sys.executable, "-u", str(ROOT / "scripts/sync_destinations.py")]
    if config:
        delivery += ["--config", str(config)]
    if ledger:
        delivery += ["--ledger", str(ledger)]
    if sport == 'softball':
        delivery += ['--limit','1000']
    if state:
        delivery += ["--state", str(state)]
    return acquisition, delivery


def interrupted_manifests(owner):
    """Only coordinator-tagged manifests are eligible; caller holds ledger lock."""
    paths = []
    for path in (ROOT / "Sheets/PullRuns").glob("*.json"):
        if ".before_repair_" in path.name:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("coordinator_id") != owner:
            continue
        if data.get("status") == "running":
            data.update(status="interrupted", finished_at=datetime.now(timezone.utc).isoformat(),
                        coordinator_error="Owned acquisition process terminated before final acknowledgement")
            save_json_atomic(data, path)
        paths.append(str(path))
    return paths


def interrupted_national(path):
    """Reconcile only an owned source manifest after its process has stopped."""
    path = Path(path)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("status") == "running":
        data.update(status="interrupted", coverage_complete=False,
                    finished_at=datetime.now(timezone.utc).isoformat())
        for provider in data.get("providers", {}).values():
            if provider.get("status") == "running":
                provider.update(status="interrupted", coverage_complete=False)
            for scope in provider.get("states", {}).values():
                if scope.get("status") == "running":
                    scope.update(status="interrupted", collection_complete=False)
        save_json_atomic(data, path)
    return [str(path)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sport", choices=("baseball", "softball", "all"), default="all")
    parser.add_argument("--mode", choices=("snapshot", "refresh", "incremental"),
                        help="Softball uses refresh; legacy baseball/all defaults to snapshot")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--ledger", type=Path, help="Persistent acquisition ledger (softball only)")
    parser.add_argument("--state", type=Path, help="Persistent website outbox")
    parser.add_argument("--acquisition-timeout", type=int, default=21600)
    parser.add_argument("--delivery-timeout", type=int, default=1800, help="Whole-process budget per website destination")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    args.mode = args.mode or ("refresh" if args.sport == "softball" else "snapshot")
    if args.sport == "softball" and args.mode != "refresh":
        parser.error("National softball acquisition uses refresh; snapshot/incremental belong to the legacy CLI")
    if args.config:
        args.config = args.config.resolve()
    if args.ledger and args.sport != "softball":
        parser.error("A custom --ledger requires --sport softball; legacy CLI owns its existing ledger")
    if args.sport == "softball":
        args.ledger = (args.ledger or ROOT / "Delivery/softball/events.json").resolve()
        args.state = (args.state or ROOT / "Delivery/softball/website.sqlite3").resolve()
    elif args.state:
        args.state = args.state.resolve()
    if min(args.acquisition_timeout, args.delivery_timeout) <= 0:
        parser.error("Timeouts must be positive seconds")
    destinations = [name for name, sport in DESTINATIONS.items() if args.sport in (sport, "all")]
    planning = dict(sport=args.sport, mode=args.mode, config=args.config,
                    ledger=args.ledger, state=args.state)
    acquisition, delivery = plan(**planning, run_dir=ROOT / "Delivery/runs/<run-id>/sources")
    chicago = datetime.now(ZoneInfo("America/Chicago"))
    if args.dry_run:
        print(json.dumps({"status": "dry_run", "timezone": "America/Chicago", "local_date": str(chicago.date()),
            "acquisition": acquisition, "delivery": delivery, "max_concurrency": 1,
            "destination_commands": {name: delivery + ["--destination", name]
                                     for name in destinations},
            "timeouts": {"acquisition": args.acquisition_timeout, "per_destination": args.delivery_timeout},
            "network_requests": 0}, indent=2))
        return 0
    state = ROOT / "Delivery/daily.json"
    try:
        with ledger_lock(ROOT / "Delivery/daily"):
            previous = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
            run_id = chicago.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
            log_root = ROOT / "Delivery/runs" / run_id
            log_root.mkdir(parents=True)
            report = {"run_id": run_id, "local_date": str(chicago.date()), "timezone": "America/Chicago",
                "started_at": datetime.now(timezone.utc).isoformat(), "status": "running",
                "sport": args.sport, "mode": args.mode, "previous_run_id": previous.get("run_id"),
                "selected_destinations": destinations, "national_softball": args.sport == "softball",
                "log_root": str(log_root), "acquisition_manifests": [], "max_concurrency": 1}
            if args.sport == "softball":
                report["national_manifest"] = str(log_root / "sources/acquisition.json")
            if previous.get("local_date"):
                from datetime import date
                report["missed_days"] = max(0, (chicago.date() - date.fromisoformat(previous["local_date"])).days - 1)
            if previous.get("national_manifest"):
                interrupted_national(previous["national_manifest"])
            elif previous.get("run_id"):
                with ledger_lock(ROOT / "events.json"):
                    interrupted_manifests(previous["run_id"])
            repair = None
            # Same-day snapshot repair reuses the existing CLI recovery path.
            if (args.sport != "softball" and args.mode == "snapshot" and previous.get("mode") == args.mode
                    and previous.get("sport") == args.sport and previous.get("local_date") == report["local_date"]):
                for path in previous.get("acquisition_manifests", []):
                    old = json.loads(Path(path).read_text(encoding="utf-8"))
                    if old.get("status") in ("partial", "interrupted") and old.get("run_date") == datetime.now().strftime("%Y-%m-%d"):
                        repair = path
                        break
            save_json_atomic(report, state)
            save_json_atomic(report, log_root / "manifest.json")
            env = dict(os.environ, SCRAPER_DAILY_RUN_ID=run_id, PYTHONUNBUFFERED="1")
            acquisition, delivery = plan(**planning, repair=repair, run_dir=log_root / "sources")
            phases = [("acquisition", acquisition, args.acquisition_timeout)]
            phases.extend((name, delivery + ["--destination", name, "--report", str(log_root / (name + ".json"))],
                           args.delivery_timeout) for name in destinations)
            for phase, command, budget in phases:
                # A failed acquisition must not suppress destination-only retry.
                try:
                    report[phase] = run_bounded(command, cwd=ROOT, stdout=log_root / (phase + ".stdout.log"),
                        stderr=log_root / (phase + ".stderr.log"), timeout=budget, env=env)
                except Exception as exc:
                    report[phase] = {"exit_code": 2, "error": type(exc).__name__}
                if phase == "acquisition":
                    if args.sport == "softball":
                        report["acquisition_manifests"] = interrupted_national(report["national_manifest"])
                    else:
                        with ledger_lock(ROOT / "events.json"):
                            report["acquisition_manifests"] = interrupted_manifests(run_id)
                    if repair and repair not in report["acquisition_manifests"]:
                        report["acquisition_manifests"].append(repair)
                save_json_atomic(report, state)
                save_json_atomic(report, log_root / "manifest.json")
            report["delivery"] = {"exit_code": 0 if all(report[name]["exit_code"] == 0
                for name in destinations) else 1,
                "destinations": {name: report[name] for name in destinations}}
            report["status"] = "complete" if all(report[p]["exit_code"] == 0 for p in ("acquisition", "delivery")) else "partial"
            if args.sport=='softball':
                try:
                    from scripts.audit_softball_coverage import audit
                    manifests=[path for path in report['acquisition_manifests'] if Path(path).exists()]
                    operational=audit(ledger=args.ledger,outbox=args.state,manifests=manifests)
                    path=log_root/'provider-operations.json'
                    save_json_atomic(operational,path)
                    report['provider_operations']=str(path)
                except Exception as exc:
                    report['provider_operations_error']=type(exc).__name__
                    report['status']='partial'
            report["finished_at"] = datetime.now(timezone.utc).isoformat()
            save_json_atomic(report, state)
            save_json_atomic(report, log_root / "manifest.json")
            print(json.dumps(report, indent=2))
            return 0 if report["status"] == "complete" else 1
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": type(exc).__name__}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
