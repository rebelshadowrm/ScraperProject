# Repository guidance

Keep UI, source acquisition, durable event data and output adapters independent.
Sport and output channel are separate dimensions. Preserve existing baseball IDs
and the 56-column legacy Excel contract. A source refresh cannot acknowledge an
output; Excel exports cannot acknowledge website delivery. Retain sequences and
durable receipts across retries, updates and content restoration.

Use `.agents/skills/scraper-daily-run/SKILL.md` for scheduled acquisition, state
reconciliation and independent delivery. National softball coverage is incomplete:
consult the machine-readable provider catalog and actual run manifests. Never
enable a sample collector by flipping its readiness flag or report queued sources
as successfully empty. Preserve provider permission checks.

Keep internal plans, architecture investigations, handoffs and run evidence under
ignored `docs/internal/`, `Tests/` or `Delivery/`. Do not publish them as root
Markdown. Public README and AGENTS, contributor policies, test instructions and
`.agents/skills/**` are intentional exceptions: another contributor must be able
to reproduce checks without private historical notes. Put reusable contracts and
procedures in skill references, with no credentials or operator identities.
Run `python scripts/check_public_docs.py` when preparing repository changes.
Ignore rules do not remove previously committed files or erase Git history.

Preserve unrelated working-tree changes. Do not enable recurring hosted review
ingestion using a credential authorized only for a bounded test. Validate in
isolated state before starting scheduled network work. Keep task arguments and
logs free of credentials; configure credentials in the task account environment.
