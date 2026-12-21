---
name: scraper-daily-run
description: Prepare, test and operate ScraperProject Windows scheduled softball acquisition and independent website delivery, retaining partial national coverage and per-output receipts.
---

Read [the unattended runbook](references/windows.md) for commands and task setup,
[delivery state](references/delivery.md) before touching outboxes, and
[national coverage](references/coverage.md) before enabling a provider.
Use [controlled recovery](references/recovery-release.md) for backlog repair and
correlated small-batch receiver verification.

Use `scripts/daily_acquisition.py --dry-run --sport softball` first. Omitting
`--sport` selects the legacy all-sports snapshot. The explicit softball
path targets all US states and DC for the three RegisterPlay search
protocols and traverses PGF TournamentConnect pages. Additional national strategies
use source-published directories, forms and continuation controls; inspect the
catalog and manifests for failed scopes, unsupported identities and detail holds.
An implemented national strategy does not certify complete coverage;
the aggregate run must remain partial. Bounded site-test bundles cannot prove
national coverage. The older `--sport all` path retains its legacy CLI behavior.

Keep persistent acquisition and outbox state separate from per-run reports.
Source failure must not suppress retrying previously acquired events. Never clear
processed flags, delete outboxes or substitute local acceptance receipts for a
hosted target. Reconcile existing receiver identities/sequences before changing
the scheduled store. A Task Scheduler process exit of 1 means partial, not complete.

Task creation, activation and hosted ingestion authorization are distinct. Use the
task preparation script to produce a concrete definition before installing it.
Default to a disabled task while source verification or persistent hosted delivery
configuration is unresolved; record the exact missing conditions. Do not reuse
bounded-review credentials to enable recurring hosted sends.

Run `python -m unittest discover -s test_suite -p test_daily_acquisition.py`,
`test_softball_national.py`, and `test_independent_delivery.py` separately after
changes. The national suite must exercise more than 25 records, a changed source,
state failure, checkpoints and acknowledgement independence. Live checks use one
captured state response and bounded independent details; no coverage claim from
that sample. Keep capture/run evidence under ignored Tests or Delivery.
