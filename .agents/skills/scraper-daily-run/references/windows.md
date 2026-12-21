# Windows nightly operation

Use the project virtual environment and host timezone Central Standard Time
(America/Chicago with DST). Task Scheduler runs at local wall-clock 03:00.

```powershell
.venv/Scripts/python.exe scripts/daily_acquisition.py --sport softball --dry-run
powershell.exe -NoProfile -File scripts/prepare_daily_task.ps1
```

The preparation script exports a disabled task definition under ignored Delivery.
It uses absolute interpreter/script/config paths, a working directory, current
operator identity, StartWhenAvailable, IgnoreNew and an outer eight-hour limit.
It never contains credentials. Installation is an explicit `-Register` operation;
enabling is separate after source and delivery acceptance. Do not overwrite an
existing scheduled task silently. An unattended account must have the required
batch-logon and network access; never store its password in scripts or task args.

The softball daily path uses persistent `Delivery/softball/events.json` and
`Delivery/softball/website.sqlite3`, with per-run evidence under Delivery/runs.
Only `softball_connected` is retried. Acquired events survive a source failure,
and delivery still runs after partial or timed-out acquisition. Each child has
an owned process-tree deadline; a daily OS lock prevents overlap. The existing
legacy CLI remains available through explicit baseball/all selection.

Provide an ignored delivery.local.json using delivery.example.json as the schema;
leave destinations disabled while a persistent receiver/credential is unresolved.
Missing/disabled output configuration with pending events must remain partial.
Store bearer credentials only in the scheduled account environment, never in
tracked files or task arguments. A bounded staging-test authorization does not
authorize ongoing remote ingestion. Production activation follows the receiver
repository's deployment procedure.

Exit 0 means all requested acquisition/delivery work completed; 1 means partial;
2 means setup/lock/persistence failure; child timeout is 124. Read daily.json,
per-destination JSON and source manifests instead of treating any process exit as
proof of delivery. National coverage currently remains partial while sources are
queued. Retry output independently with scripts/sync_destinations.py and the same
ledger/state/config; never reacquire or clear acknowledgements to force a resend.
