---
name: scraper-softball-site-test
description: Prepare bounded real softball data, verify an isolated test-site target, and test ScraperProject outbox delivery against Diamond Connected correlated receipts without publishing listings.
---

Use `scripts/softball_site_run.py` and `softball.test-plan.example.json`.
The plan accounts for all thirteen providers; unavailable/held records remain in
reports instead of becoming invented rows. Read `../scraper-daily-run/references/delivery.md` for state/receipt invariants and `../scraper-daily-run/references/coverage.md` for source limits. Website deployment prerequisites belong to the receiver repository's maintained procedures; private readiness reports are optional local evidence.

`collect` runs finite owned subprocesses, keeping RegisterPlay tenants serial and
other HTTP work independent. Completed event checkpoints survive a timeout; there
is no automatic source retry. Use `--replay` for parser repairs. Missing captures
do not fall back to network. Source media/HTML that exceeds the site's payload
bound needs a deliberate field/media repair, not silent truncation.

`prepare` creates an acquisition ledger and a separate website outbox under Tests/.
It checks source identities, strictly future dates, usable city/state and payload
size, while keeping raw labels/fees/venues. Website-compatible locations are added
only from explicit source fields. Prepare/export never acknowledges delivery.

`preflight` checks the configured target's sport, environment, exact deployment
commit, receiver capability and configured credential without posting events or
binding/altering the outbox. Remote tests require isolated softball staging; plain
HTTP is an explicit literal-loopback development option. Defaults stay closed.

`send` uses the correlated `/api/acquisition/events` receiver. Native batch 202
responses are a different protocol. Require the exact durable revision/sequence/
idempotency receipt, independent of Excel flags. Keep the same official outbox
for retries/updates to one target; never clear it to force a send or reuse local
acknowledgements for a hosted site. Tokens belong in environment variables.

In the sibling website checkout, `npm run test:acquisition -- --run-dir <prepared
Tests directory>` provisions disposable PostgreSQL and compiled sport-specific
servers. It makes its own acceptance copy/outbox, checks real source fields and
replays, and verifies no public listings or changes to the official outbox.
Use the repository's required Node version. Keep hosted credentials out of tests.

Report local integration proof separately from hosted deployment readiness.
Website migration/release/activation follows that repository's existing workflow;
a local pass does not prove a receiver is deployed or enabled. Provider production
coverage and rollout remain separate from a bounded official test-data run.
