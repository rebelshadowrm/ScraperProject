# National softball discovery

The target is all available US future team softball tournaments. A successful
bounded sample is independent of national discovery readiness.

The national runner enumerates all US states plus DC for USA Fastpitch, USA
Softball and NSA using their existing verified RegisterPlay search POST shape.
USA Softball also includes its published US affiliate/metro and USA search scopes:
their events are not necessarily returned by the corresponding state. The source
configuration vocabulary is captured in the quality fixtures. Retain affiliate
attribution while mapping explicitly state-specific tokens to physical states.
Kansas City accepts source locations in KS or MO; USA accepts explicit US states.
Neither scope supplies a physical location by itself. Do not apply
USA tenant scope aliases to other RegisterPlay tenants.
It reads the entire returned state array, preserves provider-scoped identities,
checks explicit fastpitch/location/date evidence and applies no 3/5/25-event
sample ceiling. State failures, unknown location/date evidence and detail failures
remain visible. Changed discovery revisions trigger extraction independently of
the 24-hour detail refresh period and every output acknowledgement.

Bounded live checks passed for representative states of all three APIs; full-run
state outcomes remain the coverage evidence. Scheduled activation still requires
operator-account and recurring receiver acceptance. Territories
are not part of the current verified state vocabulary; they remain a coverage gap.
This does not establish that a provider exposes its entire inventory publicly.

Additional strategies follow FASA's unfiltered all-date/state table, USSSA's
published state directory and WordPress canonical pages, Triple Crown's embedded
fastpitch schedule, Tagup's published page controls/read-only callback, Alliance's
source season and all-league proxy pages, Perfect Game's actual load form and
server paging, and USFA's published state links. Keep exact scopes and totals in
manifests. Do not count navigation/footer event links as listing rows. Tagup's
count includes camps, which are explicitly excluded. Alliance zero IDs, USFA EO
callbacks/blocked states and unverified external Triple Crown layouts remain
holds. Perfect Game schedule group IDs are retained alongside division identities;
do not silently merge or rename the published division IDs. A default source date
window remains a limitation, even when its pages reconcile exactly.
Top Gun Sports and NCS use provider enable settings without permission files.
NCS requires explicit source dates/year policy. Inspect
`common/softball_registry.py` and per-run provider outcomes for current blockers.

Promote each source only after fixtures and bounded captured live evidence prove
its filters, pagination, stable identities, empty-state behavior and detail fields.
Add a national strategy to the runner rather than turning a development sample
into an allegedly complete collector. Missing/partial discovery never withdraws
previous records. Unsupported sources and scopes keep the overall run partial.

Use `scripts/softball_recovery_run.py --providers ... --output Tests/<new-run>`
for isolated collection with saved responses, request budgets and stage/provider
metrics. `--capture-dir` and `--replay` reuse exact captures with no network
fallback. A bounded `--states` run cannot certify national coverage. Compare
browser success and unattended HTTP failures separately; never promote transport
readiness from a browser-only observation. Use `scripts/audit_softball_coverage.py`
to reconcile manifests, durable state, attempts and explicitly dated hosted counts.

PGF national discovery follows its verified public TournamentConnect limit/offset
protocol until an exhausted page. A repeated ID, failed page or 200-page budget
leaves coverage partial while retaining earlier identities. Its generated fragment
reference remains distinct from a source-supported modal deep link.
