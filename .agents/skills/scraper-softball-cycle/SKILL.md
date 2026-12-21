---
name: scraper-softball-cycle
description: Run finite isolated ScraperProject softball provider checks, switch work while jobs process, replay saved responses, and report field/extraction blockers across the known provider set. Not a production sweep or publication workflow.
---

Use `scripts/softball_cycle_queue.py` for a finite provider list and
`scripts/softball_provider_cycle.py` for one provider or an explicit observed event URL.
Keep reports/captures under ignored `Tests/`; neither command uses production
ledgers, workbooks or delivery outboxes. Classifier and provider order live in
`common/softball_registry.py`, with API work before HTML and browser work.

Start bounded provider processes and do independent implementation/fixture work
while they process. Check the previous process at a meaningful work boundary or
completion notification. A process-status check is not another source request.
Do not restart or refresh a provider just to see whether its data changed. Queue
completion and source completeness are separate: sample lists remain partial.

The cycle captures successful source reads once. On a parser repair, rerun with
the same capture directory and `--replay`; missing replay captures fail before
network. A new source request is justified by a missing required endpoint, a
demonstrated stale response/nonce, or an explicitly chosen new sample. Preserve
the prior report separately when it is needed for comparison. Failed/denied pages
are not valid empty feeds. Deadlines terminate only owned child process trees.

For example, from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts/softball_cycle_queue.py --providers usa_fastpitch usa_softball nsa_fastpitch --run-dir Tests/softball-cycle/api --workers 1 --timeout 90
.\.venv\Scripts\python.exe scripts/softball_cycle_queue.py --providers usa_fastpitch nsa_fastpitch --run-dir Tests/softball-cycle/api --replay
```

Use at most the supported two independent HTTP workers; keep RegisterPlay tenants
serial unless measured limits justify otherwise. Never share an adapter, session,
cache or browser between workers. Check the [NCS and Top Gun integration
settings](../scraper-softball-fields/references/ncs-topgun-operation.md)
and verify that the provider supports the planned collection mode.

Report every target: observed IDs, request/cache counts, validated/expired/out-of-
scope/incomplete/failed rows, data gaps, and exact next action. An expired archive
can prove parsing without supplying future coverage. HTTP 200 and a required-field
valid row do not establish complete fields, nationwide coverage or delivery.

Use the separate softball field-repair skill for schema/eligibility/fee issues;
use provider-parity for frozen comparisons before modifying an existing adapter.

For an all-provider site-test plan and separate preparation/preflight/delivery,
use `scripts/softball_site_run.py` and the softball-site-test skill. Keep local
acceptance outboxes separate from the pending official test outbox.
