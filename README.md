# ScraperProject

ScraperProject collects baseball and softball events. Baseball exports use a
56-column Excel template. Each website destination tracks delivery separately.
National softball coverage is partial.

Use Python with the dependencies in `requirements.txt`. Browser-backed providers
require Firefox. Set `SCRAPER_FIREFOX_BINARY` for a nonstandard installation.
Run the following commands from the project root.

```powershell
py -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe main.py
```

## Daily acquisition

The daily command defaults to an all-sports snapshot. Select `--sport softball`
for the dedicated national softball workflow. Inspect the plan without network
requests or state writes.

```powershell
.venv/Scripts/python.exe scripts/daily_acquisition.py --sport softball --dry-run
```

Check the [provider catalog](common/softball_registry.py), [NCS and Top Gun
settings](.agents/skills/scraper-softball-fields/references/ncs-topgun-operation.md)
and per-run manifests for actual coverage. The softball workflow saves source
data in `Delivery/softball/` and retries only the softball website delivery,
even after partial source failure. The [daily run skill](.agents/skills/scraper-daily-run/SKILL.md)
describes scheduling, coverage limits, receipts and recovery.

Copy `delivery.example.json` to ignored `delivery.local.json` for receiver
configuration. Both example destinations are disabled. Keep credentials in the
task account environment. Task preparation does not enable recurring work or
hosted ingestion.

To retry website delivery independently of collection and Excel, use the same
ledger and outbox that created the pending entries. The following example uses
the dedicated softball store.

```powershell
.venv/Scripts/python.exe scripts/sync_destinations.py --config delivery.local.json --destination softball_connected --ledger Delivery/softball/events.json --state Delivery/softball/website.sqlite3
```

## Baseball

The full-pull menu defaults to a snapshot. Only events starting after today are
eligible. Optional date bounds include both endpoints. Incremental exports
check the resolved event page and known provider IDs for repeats. Refresh mode
updates rediscovered events in the usual dated sheets.

```powershell
.venv/Scripts/python.exe main.py --all --sport baseball --mode snapshot
.venv/Scripts/python.exe main.py --all --sport baseball --mode incremental
```

Baseball workbooks contain one 56-column import sheet. Start and end dates
use Excel date cells displayed as `mm/dd/yyyy`. Fees are numeric whole dollars,
rounded to the nearest dollar with half dollars rounded up. Source values stay
in the ledger. Send only the `.xlsx` files. Keep each local `.excel-state`
directory beside its workbooks for replay, audits and snapshot comparisons.
Older workbooks migrate their hidden index on the next write.

Snapshots use separate run folders under `Sheets/Snapshots` and manifests under
`Sheets/PullRuns`. A pending workbook replays to its original destination.
Full sweeps defer Play365 manual fallback unless you pass `--interactive-fallback`.
Partial and interrupted unattended sweeps return a nonzero exit code.

For monitored Windows runs use `& scripts/run_full_pull.ps1`. After the process
finishes, retry incomplete locations on the same day with
`& scripts/run_full_pull.ps1 -RepairSnapshot Sheets/PullRuns/<run-id>.json`.
Repair preserves successful locations, date settings and the destination, and
archives the previous manifest. Start a new snapshot on a new calendar day.

Audit the snapshot and compare repaired data against the initial and most
recent stable same-day backups. Review changed fields and removals against
the source. The comparison reports additions separately.

```powershell
.venv/Scripts/python.exe scripts/audit_snapshot.py Sheets/PullRuns/<run-id>.json --report Tests/full_pull_monitor/<run-id>_audit.json
.venv/Scripts/python.exe scripts/compare_snapshot_fields.py <backup-root> <snapshot-root> Tests/full_pull_monitor/field_parity.json
```

## Tests and documentation

Run offline tests and the documentation publication check:

```powershell
.venv/Scripts/python.exe -m unittest discover -s test_suite -v
.venv/Scripts/python.exe scripts/check_public_docs.py
```

Tests use isolated state, source-shaped fixtures and failure injection. Commands
with --test may still contact providers; only explicit dry-run/replay commands
promise no source network. Bounded live tests require source access and do not
establish nationwide coverage. [Project skills](.agents/skills) document reusable
provider cycles, field repair, parity checks, recovery and site acceptance.

Internal creation notes and operational evidence are ignored under docs/internal,
Tests, Logs or Delivery. README, contributor instructions, reproducible testing
procedures and agent skills remain public. See [repository guidance](AGENTS.md)
and the [documentation policy skill](.agents/skills/repo-docs-policy/SKILL.md).

## Organizer profiles

Organizer profile refresh uses an independent queue and source plans. See the
[organizer contract and operations](.agents/skills/organizer-refresh/references/operations.md)
for bounded backfill, dry-run, refresh, retry, diagnostics and disabled Windows
task preparation. Organizer observations require the companion organizer receiver;
event receipts and Excel exports cannot acknowledge them. Server-side per-field
human authority and separate profile-contact permissions remain authoritative.
