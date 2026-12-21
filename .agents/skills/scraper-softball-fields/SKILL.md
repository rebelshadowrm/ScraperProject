---
name: scraper-softball-fields
description: Repair ScraperProject softball extraction from captured API/HTML/browser evidence, preserving eligibility, paired fees, venues, source dates and identity while distinguishing missing data from non-target events.
---

Start from the failing provider's cycle JSON and saved response. Freeze the current
adapter before editing. Reproduce the exact failure offline, add a source-shaped
fixture and explicit expected fields, then replay the repaired parser without
refreshing the source. Existing baseball provider/golden outputs remain unchanged.

Use [description and registration contracts](references/description-registration.md)
for safe rich descriptions, division metadata and receiver compatibility checks.

Use the existing 56 output columns and `source_details`; do not extend the baseball
dropdown schema to force softball B/C, Open qualifiers, HS or invitation labels into
unrelated levels. Preserve the original eligibility and registration restrictions.
Only emit U ages from explicit labelled ages or a verified numeric provider field;
never convert graduation years. Unknown eligibility stays source-incomplete.

RegisterPlay's active/weekend feeds can mix sports and event types. Verify the
tenant and `_key` in independent header/info responses. NSA's observed SP records
are excluded explicitly; unknown sports fail. Youth/team/individual/league flags
govern target eligibility. HPP individual identifiers are not team tournaments.
`divisionFee` and card-inclusive `fee` are different observed amounts: preserve
both, including zero, rather than interpreting a range as one entry fee.

USSSA state pages can publish baseball-labelled schema registration URLs even on
fastpitch events, and the division table may be loaded by a read-only WordPress
POST. Compare the page's actual event/nonce fields, division rows and visible
browser results; never use a cross-sport template URL to select the event or sport.
Keep any disagreement visible instead of choosing a convenient ID/price.

PGF's regional HTML can be historical; decode the observed regEventId reversibly,
retain explicit dates and use physical venue state where listing state conflicts.
Its current tournaments link leads to TournamentConnect. The observed public
read uses Base64 JSON, Event/read, explicit `?e=1` and matching request headers.
Listing reads have limit/offset; single-event reads work without prior collection.
Do not copy access codes, participant arrays or whole embedded-media payloads into
published fixtures. Keep the TournamentConnect ID namespace separate from SAM IDs;
the generated `#tc-event` reference is not a source-supported modal deep link.
For NCS, follow the [season and integration settings](references/ncs-topgun-operation.md).
Record `date_resolution`, prefer source years and do not roll expired events into
next year.

Pure numeric amounts may populate fee cells; ranges and qualified labels remain
verbatim in notes/source details until an age-specific mapping is established.
Keep all venues and paired division/fee labels. An absent published contact or venue
must be reported as a data gap rather than invented from an unrelated home page.
Cancelled/individual/league events are source out-of-scope, not parser failures.

Preserve class suffixes such as 12uA/12uB when extracting their numeric U ages.
An age range does not prove which individual divisions are offered. Game-guarantee
price packages are not age-specific entry fees. Tagup's current public detail route
has both prose fee partitions and labelled Event Fee/Divisions blocks; use the
observed layout, and reconcile prose venue names against address blocks.
Unknown eligibility flags are source-incomplete, distinct from explicit non-target
flags. TourneyMachine platform support contact is not the tournament organizer.

Validate required fields, source/output dates, paired fees, metadata and strictly
future eligibility separately. Keep sampling/coverage partial until verified.
If a stable identity, current listing, required date/state or foreign provider's
detail contract is still unresolved, report its exact URL/question and continue
independent providers. Do not publish a placeholder or reset production state.
