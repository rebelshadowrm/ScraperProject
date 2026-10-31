# Offline integration manifest v1

This is an internal source/receiver evidence package for legacy reconciliation,
not a public directory, receiver request or instruction to create organizations.
It never fetches sources, opens a database, queues observations or sends requests.
Organizer delivery still uses the existing authenticated receiver/outbox.
There is no organizer Excel adapter.

## Reproduce and validate

Use the owner-provided completeness report, original inventory snapshot, reviewed
plans and receipt files from the completed source investigation. Do not rebuild
them with live scraping for this handoff. Public unit fixtures in
`test_suite/test_organizer_integration.py` demonstrate the input shapes.

```powershell
python scripts/organizer_integration_manifest.py --completeness Tests/organizer-seed/organizer-completeness.json --snapshot Tests/organizer-seed/current-inventory.json --plans Tests/organizer-seed/reviewed-seed-plans.json --output Tests/organizer-seed/integration/organizer-integration-manifest.json --batch-directory Tests/organizer-seed/integration/batches --verify-evidence
python scripts/organizer_integration_manifest.py --validate-only Tests/organizer-seed/integration/organizer-integration-manifest.json
python scripts/organizer_integration_manifest.py --validate-only Tests/organizer-seed/integration/organizer-integration-manifest.json --verify-evidence
python -m unittest discover -s test_suite -p test_organizer_integration.py -v
```

Standalone validation needs only the manifest, repository code and
`schemas/organizer-integration.v1.schema.json`. It verifies structure, embedded
checksums, correlated receipts, field provenance and summary decisions without
the website checkout. `--verify-evidence` additionally checks original-file
SHA256 digests and independently rebuilds the manifest. Missing/changed originals
fail. Output cannot replace original inputs, receipts or the schema.

Generation is deterministic for the same inputs and builder commit. Inventory,
observation and source check times remain unchanged. Export time does not make a
capture fresh. `builder_commit` identifies this exporter; `evidence_commits`
identify the original source/receiver acceptance.

## Record and disposition semantics

Each candidate retains its current UUID, sport, original provider references,
separate observation source IDs, status, aliases, source plans, verified recipe
URLs, captured-page metadata and exact restrictions. Source IDs identify mappings,
not import providers or individual contacts.

- Investigation eligibility permits investigation, not publication.
- Successful extraction requires validated receiver evidence, not a fetched page.
  It is separate from isolated_value_gain: an unchanged, already useful profile
  can be successfully extracted and source-ready without a new database value.
- Independent qualification retains the explicit source decision and missing facts.
- Source-ready public auto-seeding requires investigation eligibility, extraction,
  qualification, a verified recipe and no publication hold. Legacy/current identity
  reconciliation and receiver integration still precede any shared mutation.
- Existing member-authored publication does not depend on scraper qualification.
  Preserve status: suspended human records stay suspended. Migration origin does
  not establish human authorship or automatic overwrite authority.

Exclusive dispositions are `source_ready_pending_reconciliation`,
`existing_only_qualification_gap`, `source_publication_held`,
`no_extracted_gain` and `suspended_preserve`. Qualification-gap records may supply
permitted facts to established organizations; they cannot justify new shells.
No-gain and suspended records stay in the audit.

`legacy_reconciliation` remains pending: this exporter has no legacy crosswalk.
Target IDs remain null and `new_creation_ready` false. Reconciliation may reuse
authoritative mappings; this is not a new per-organization consent process.
Never merge on domain or contact name. USSSA state UUIDs remain independent.

## Data and provenance

`observed_fields` uses description, canonicalWebsiteUrl, contactEmail,
contactPhone, primaryRegion, city, state and profileDetails. Each field is a list
of assertions retaining exact values, source URL/ID, recipe, digest, observation/
check times, evidence and receiver field/entry outcomes. Multiple assertions are
not collapsed into a guessed contact identity or arbitrarily selected value.
V2 contacts, socialLinks and sourceLinks retain the explicit source role/context.
A Contact URL is distinct from an official website; no director is inferred.

`retained_profile`, `original_snapshot_profile`, `authority_snapshot` and
`public_profile_readback` preserve effective/legacy data separately. This can
include unverified vendor links or ambiguous Office fragments; do not promote
them as newly validated facts. Retained postal/address values are not invented
receiver-supported observations. primaryRegion is not automatically an office
address. Never import snapshot modes, consent, ownership or membership into a
target. Its transaction-locked receiver/owner controls alone decide authority.

## Delivery and replay

The batch directory contains an index, fixture selections, frozen source-ready
observations and a disabled configuration example. Use only files in `index.json`
and verify its manifest/file digests. Stale selections are preserved but excluded
from the new index. Each fixture batch has at most ten IDs and 24 mappings per
sport, below the unchanged receiver test limit of 30/minute.

The observation archive is a list for inspection. `POST /api/acquisition/organizers`
accepts ONE exact `delivery_evidence[].observation`, not that list or this manifest.
Send its unchanged idempotency_key as `Idempotency-Key`, plus an environment-held
dedicated bearer as Authorization. Production transport is HTTPS and sport-scoped.
The existing receiver updates mapped organizations; it does not create them.

Before authorized shared delivery, the integration owner reconciles identities,
preserves human controls/opt-outs and installs compatible source mappings/contracts.
A different approved target UUID requires a deliberately rebound plan/new envelope
through the established contract, never a string edit of a signed observation.
Do not transplant disposable receipts, advance shared sequences or repoint an
acceptance outbox. Provider permissions and opt-outs require current checks.

Run captured-source acceptance from the paired website checkout using its Node
toolchain and unchanged provider configuration, with a selection from the index:

```powershell
$env:ORGANIZER_SCRAPER_ROOT='<absolute isolated scraper checkout>'
node --import tsx .private/organizer-seed/real-seed-acceptance.ts --selection '<absolute source-ready-NN.selection.json>'
```

The existing runner provisions a disposable database, uses captured pages with
original times, authenticates outbound loopback requests and validates normalized
database/API read-back. It performs no legacy crosswalk or source fetch. Do not
add inspection/browser flags.

For later separately authorized integration, use an existing populated
coordinator-approved target outbox, never a disposable one:

```powershell
python scripts/organizer_refresh.py diagnostics --state '<approved-existing-target-state.sqlite3>'
python scripts/organizer_refresh.py retry --state '<approved-existing-target-state.sqlite3>' --delivery-config '<approved-enabled-HTTPS-config.json>' --limit 10 --dry-run --report '<dry-run.json>'
```

Check that the state file exists first; a new empty SQLite file is not evidence
of readiness. Inspect disabled/policy-held/stale/manual/review outcomes. Do not
enable the supplied disabled example or remove `--dry-run` under this handoff's
authorization. Later authorized delivery uses the same retry command without it.
Unknown outcomes retry the exact envelope/key. Preserve per-source sequence order,
source chronology, bindings, leases, backoff and receipts. Use SQLite backup for
active WAL state, not a file copy. Never regenerate IDs to evade deduplication.

Verify receipt destination/sport/org/source/sequence/revision/observation identity
and every field/entry result. An applied sibling does not prove a protected field
applied. Compare database and authorized API read-back against permitted changes;
verify manual values/blanks/removals, independent fields and opt-outs. Anonymous
read-back must omit evidence/source IDs/controls. Check unchanged replay, no
duplicates and no tournament/Excel mutation. New owner epochs require genuinely
fresh observations: stale captures stay stale.

Receiver migration/deployment, permissions and legacy reconciliation remain
integration-owner responsibilities. Recurring collection stays disabled/unregistered.
