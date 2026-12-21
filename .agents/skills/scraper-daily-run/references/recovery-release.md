# Controlled website recovery

Source acquisition, durable inventory, delivery acknowledgement and public
visibility are separate outcomes. Start with the persistent outbox's actual
target, desired sequences, historical receipts and last attempts. Disabled output,
missing account credentials and absent tasks are operational blocks; do not
reacquire data to work around them. Never copy loopback acceptance receipts into
the hosted outbox or rebind an outbox to another receiver.

Prepare candidate changes in ignored Tests with `scripts/reprocess_softball.py`
and a SQLite backup of the existing target-bound outbox. Capture replay is offline
and retains original observation times. `--recover-discovered` may replay known
listing identities rejected by earlier parsers. `source_review_required=true`
retains a record in the ledger but prevents staging a new desired revision until
its eligibility is resolved. Source absence never means withdrawal.

Before a hosted send, release the matching additive receiver contract through
the receiver repository's deployment process. It requires migration 0025,
`metadataVersion: 1` and `statusQueries: true` in environment health. Preserve
the same target, sequences and old receipts when staging candidate changes.
Take a SQLite backup through the backup API before touching a persistent outbox.
Stop concurrent writers while reconciling approved ledger changes; compare input
hashes with the reviewed candidate and reject unexpected changes.

`scripts/promote_softball_recovery.py prepare --candidate Tests/CANDIDATE/events.json
--plan Delivery/releases/state-promotion.json` prepares a read-only promotion
plan against the default persistent ledger/outbox. Its logical SQLite hash includes
committed WAL data. It rejects removed identities or changed operator/export state.
After explicit state-promotion approval and stopping writers, run
`scripts/promote_softball_recovery.py apply --plan Delivery/releases/state-promotion.json
--authorize-state-promotion`. This backs up both stores, atomically replaces the
approved source ledger and stages it through the existing outbox. It sends no
events, changes no tasks and verifies old acknowledgements and repeat-ingestion
sequences. If interrupted after ledger replacement, retain both backups and rerun
independent sync with delivery disabled to finish staging; do not reset the outbox.

Prepare is read-only against the receiver and outbox. It writes only its plan:

```powershell
.venv/Scripts/python.exe scripts/softball_delivery_release.py prepare --state Delivery/softball/website.sqlite3 --endpoint https://APP/api/acquisition/events --expected-commit APPROVED_DEPLOYED_SHA --metadata-version 1 --count 5 --plan Delivery/releases/approved-five.json
```

Review the five frozen identities, provider mix, sequence/revision/key, target,
commit, expiry, plan hash and release gates. A stale plan must be replaced by a
new plan, not edited. Store a dedicated credential in the operator environment;
do not put it in arguments, logs, task XML or tracked configuration.

Only after explicit hosted import authorization:

```powershell
.venv/Scripts/python.exe scripts/softball_delivery_release.py send --plan Delivery/releases/approved-five.json --token-env SOFTBALL_CONNECTED_TOKEN --authorize-hosted
.venv/Scripts/python.exe scripts/softball_delivery_release.py status --plan Delivery/releases/approved-five.json --token-env SOFTBALL_CONNECTED_TOKEN
```

Send backs up SQLite and posts only approved identities. Exact HTTP 200 committed
receipts must correlate destination, identity, revision, integer sequence and key.
The authenticated status endpoint independently verifies the latest receipt,
ingestion/review state and public visibility. A committed receipt can represent a
retained review item; it does not guarantee publication. Review public descriptions,
divisions, fees, registration and attribution against the source. Current staging
may automatically publish permitted imports even with search indexing disabled.
Status is a GET-only recheck and does not acknowledge or mutate the outbox.

Authorize remaining batches separately. Retry with the same outbox; never reset
sequence numbers or delete uncertain attempts. The sender paces softball at 0.6
seconds by default and stops a batch on 401, 403 or 429. Diagnose these responses
before retrying. General sync batches are at most 1000; preserve per-batch reports.

Recurring delivery requires separate target/credential/account approval and a
receiver health policy permitting it. A bounded review credential or successful
five-event send does not authorize a scheduled importer. Prepare a disabled task,
validate isolated state, then separately approve task installation and activation.

Use `scripts/audit_softball_coverage.py` with explicit `--manifest` inputs and
`--transport-report` evidence from supplemental detail workers. Reports retain
scopes, unknown inventories, filter/hold reasons, source HTTP failures, durable
counts, attempts, ever-acknowledged revisions and dated hosted observations.
`daily_acquisition.py` writes provider-operations.json after its independent
acquisition and delivery phases, including partial runs.
