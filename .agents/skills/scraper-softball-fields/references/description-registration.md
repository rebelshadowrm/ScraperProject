# Description and registration contract

Keep the 56 legacy fields and schema-version-1 acquisition envelope unchanged.
For supported softball adapters, `source_details.description` is an additive
object with `version: 1`, `format: "safe_html"`, `html`, and `text`. The plain
fallback also starts the legacy additional-information field. Do not apply
single-line whitespace cleanup to that field. JSON escaped newlines and SQLite /
PostgreSQL text and JSONB preserve these strings; display them with whitespace
preservation. The listing overview uses escaped text with `white-space: pre-wrap`.

The HTML allowlist is p, br, strong, em, u, h2-h4, ul, ol, li, blockquote, a and
hr. No source CSS, classes, scripts, forms, embedded documents, inline images,
data URLs or event handlers survive. Bold/italic editor spans become semantic
elements. Links accept public HTTP(S), mailto and tel; relative links resolve
against the event. Capture raw responses separately under ignored Tests. An
image-only flyer is still a source text gap, not evidence of a blank event.
Consumers must validate and sanitize again before rendering HTML. A versioned
description is not permission to render arbitrary `source_details` HTML.

RegisterPlay divisions retain their original name, source key, numeric age,
divisionType and observed fees. Additive fields:

- `age_groups`: numeric U ages from explicit labels or the verified age field.
- `competition_class`: Open/A/B/C/Gold/Rec or an explicit combined class; keep
  unsupported classes out of baseball dropdowns. `14/18 C/Rec` offers 14u and
  18u, with that same published eligibility restriction.
- `pricing`: base_fee from divisionFee, advertised_fee from fee, source
  credit_card_fee_extra flag, observed_range. additional_card_fee is the decimal
  difference only when the source flag explicitly supports that explanation.
  Preserve zero and missing separately; no percentage/formula is inferred.
- `registration`: deadline_label, optional deadline_iso, message, status,
  action_available, source_show_enter, spots_remaining, waitlist. Status uses
  explicit messages or the nested action flag. Yearless labels stay yearless;
  zero spots never means cancelled. Keep per-division facts separate.

USA Softball's verified director dialog is represented by its official event
page plus action label, with direct_url null. Never manufacture an email or a
standalone form endpoint. Its directions URL is derived from the observed
provider UI template and labelled `verified_provider_ui_template`; retain the
original facility address and division associations. Organization site code,
source event URL, season and provider identity remain in source details.

Diamond Connected's additive metadata-version-1 receiver validates these fields,
sanitizes description HTML again, persists source_metadata JSONB, includes it in
normalized checksums/revisions, preserves reviewed corrections, and exposes a
whitelisted public DTO. Deployment and migration 0025 are required before hosted
use; raw JSONB retention alone does not enable display. Keep the plain fallback.
Map an event-level ISO deadline only when source
division deadlines are explicit and consistent. Do not turn a yearless date
into a reminder or choose one division's status for the whole tournament.

Qualified fee labels and explicit waitlist actions remain separate from numeric
fees and closed registration. Source group IDs retain associations among Perfect
Game division records without changing their stable identities. Explicit source
cancellation updates an existing last-good event; zero spots and closed entry do
not cancel it. Malformed optional source ZIPs remain in raw venue evidence and
are omitted from the normalized website location; never truncate six digits into
a plausible five-digit ZIP.

Reprocess saved responses into isolated state first. Changed content must create
a new desired delivery sequence while prior receipts remain immutable. A
registration closure is an update, not a deletion. A failed or partial source
listing cannot withdraw historical events. Reimport only through the existing
receiver target/outbox and review policy, after separately authorized delivery.

Reproduce:

```powershell
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_softball_quality.py
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_softball_national.py
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_softball_coverage_audit.py
```

Fixtures under `test_suite/fixtures/softball_quality/` include provenance, actual
USA multiline descriptions, an open-to-closed response pair, an HPP identifier,
a full Texas state response and a metro-only event. PGF eligibility bounds may
differ while the row explicitly names one U division. Accept the label only
with a matching source bound; never enumerate every age in the range.
