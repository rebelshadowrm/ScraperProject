# Contact search and field recovery

Diamond's Tournament Director search uses the published tournament contact name
when an explicit director name is absent. Do not require a source role label or
manual role verification. Keep `Contact-name`, `Email` and `Phone-number` in the
56-column Excel contract. Softball website envelopes additionally fill
`source_details.directorName` from `fields['Contact-name']`; a nonempty explicit
`source_details.directorName` wins. Do not overwrite the original contact name.

At the receiver, normalize the search value as the first nonempty trimmed value
of `source_details.directorName`, `Contact-name` and canonical `contactName`.
Retain independent email and phone mappings. Include the director search value
in normalized checksums, revisions and the search index. Backfill existing
normalized `contactName` / database `contact_name` values without acquisition.
Preserve reviewed corrections and source identities. Raw JSONB retention alone
does not make a field searchable.

Project exact supported division classes to empty `Competition-level.1` through
`.9` cells, deduplicated. Keep the legacy dropdown vocabulary unchanged. Retain
all source classes, including B/C/Gold/Invite and provider-specific labels, in
`source_details.divisions[].competition_class`. Do not infer a classification
from a tournament title, or turn a technical entry label into a competition
level. PG division facts must come from the division link for the same event ID.

PGF's additive `source_details.event` retains published type/subtype, qualifier
code, deadlines, hotel links, registration flags and fee facts. A numeric qualifier
code has no inferred display label. Missing event subtype stays missing; generic
`Tournament` and legacy `Team` are separate source facts. Receivers must map any
additional dedicated fields explicitly and include them in revisions.

Use `scripts/recover_softball_fields.py --ledger <ledger> --outbox <outbox>
--output Tests/<new-directory> --capture-dir <saved-captures>` to clone durable
state and recover existing fields offline. Repeat `--capture-dir` in chronological
order; optionally supply checkpointed `--refresh-results` files from
`scripts/softball_target_refresh.py`. It preserves dates, fees, identities and
receipts, fills missing cells, exports JSON envelopes and verifies repeat ingestion
creates no new revisions. Counts describe the local snapshot, not hosted coverage.

Validate with:

```powershell
.venv/Scripts/python.exe -m unittest test_suite.test_softball_field_exports test_suite.test_softball_tournamentconnect test_suite.test_independent_delivery
python scripts/check_public_docs.py
```

Recovery output is isolated; promotion and hosted import use the existing delivery
release procedure with reconciled sequences and receiver receipts. No reset or
sequence-1 replacement store is needed. NCS and Top Gun Sports retain their
separate provider access gates and are not enabled by this mapping.
