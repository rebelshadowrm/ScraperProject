# Organizer observations v1 and v2

For frozen source/receiver evidence prepared for legacy reconciliation, use the
[offline integration manifest](integration-manifest.md). It separates
investigation, qualification, publication eligibility and retained human records;
it creates no organization, delivery job or Excel export.

Source fetching stays in the independent Windows process. Organizer profiles use
their own SQLite queue, page cache, source observations, increasing sequences,
outbox and target-bound receipts. Event/Excel ledgers are never opened. One queue
can contain multiple configured sports; each plan binds destination, sport,
organizer and source. Shared page reads require explicit mapping and permission
for each sport. Serial fetching provides per-domain concurrency one.

The companion receiver route is `POST /api/acquisition/organizers`, distinct from
events and batch ingestion. It requires independent activation, a dedicated
environment-held bearer and sport authorization. The companion includes assigned
additive migration 0042; its installation/integration and canonical owner controls
remain under the website integration owner's sequencing. Do not apply test
fixture SQL or a migration to shared data from these source commands.

Envelope keys: `schema_version=1`, `kind=organizer_observation`, `destination`,
`source_id`, `organizer_id`, `sport_key`, `observation_id`, `observed_at`, `sequence`,
`revision`, `idempotency_key`, and `field_candidates`. Each candidate has
`field_key`, `value`, `source_url`, `recipe_id`, `content_digest`, `evidence_ref`.
The seven scalar fields are description, canonicalWebsiteUrl, contactEmail,
contactPhone, primaryRegion, city and state. Named contacts, social lists, logos,
identity and consent are outside v1; retain them for review without delivering.
General contacts do not assert a director role. No source removals are supported.

V2 additionally permits the existing `profileDetails` transport group. Select it
explicitly with plan `observation_version:2` and delivery configuration
`protocol:"organizer_observation.v2"`; that configuration also handles retained
v1 observations. A v1 configuration will leave v2 deliveries disabled. Its key is
`organizer-v2:<observation_id>`, with the same canonical digest/receipt rules.
Never reset sequences when changing versions. The public v2 and social-catalog
fixtures are verified against the actual TypeScript receiver/catalog.

`profileDetails` contains nonempty source-backed `contacts`, `socialLinks` and/or
`sourceLinks` arrays. Entries are deduplicated and sorted by canonical JSON SHA256.
Each incoming subgroup has at most 20 entries; the normalized group is bounded to
128 KB. Contacts carry explicit role, optional name/email/phone and sourceUrl.
Unknown roles remain general business contacts. Social labels/hosts reuse the
website's official account catalog, excluding sharing links/posts/groups. Source
links in this version are actual mapped-host contact destinations labelled Contact.
There is no guessed contact path or organization-name update in this transport.

The receiver preserves omitted entries and uses independent controls for each
contact and link within existing fieldSources JSON. Stable named-contact keys
derive from normalized names; unnamed office entries use explicit business roles;
links use their normalized label and canonical destination. Duplicate/ambiguous
identities require review. A changed entry becomes manual, and an accepted removal
persists a suppression tombstone. Source observations cannot restore it. An
authorized snapshot-guarded manual re-add restores it as manual; reenabling then
requires a fresh observation. A whole-group action never erases tombstones.
Legacy manual group defaults remain conservative for entries not explicitly
reenabled. Seven scalar fields retain independent modes. Array order grants no
authority. Malformed legacy data is held rather than silently normalized away.
The receiver also rejects a removed contact method proposed as an organization
email/phone scalar. Public projections must apply the same suppression rule to
inherited/legacy fallbacks, with authority metadata kept internal. A separate
retained contact explicitly sharing an office method remains independent.

One narrow legacy exception is receiver-owned: complementary unnamed
`Organization contact` email-only/phone-only fragments from the same page may
become one office entry when the complete group still has exact automatic
provenance, neither fragment has an entry control, and both scalar methods are
independently admitted from the same newer source check. A v2 links proposal in
that observation keeps this change within the mapped profileDetails write.
Different pages, conflicting methods, named people, unknown/manual values and
removals remain protected. Collectors cannot request consolidation or assign
authority. See the receiver's office-fragment transaction/public-projection tests.

Ordinary explicit official business contacts use the source's public-contact
setting; default false profile consent alone does not block them. Durable explicit
owner opt-outs and unresolved historical human opt-out markers remain protected.
Contact destinations and social links do not inherit contact publication holds.
Failed contact recipes omit that subgroup while successful links/social/scalars
continue. Source permission switches are never changed by this workflow.

Candidates are sorted by canonical field key. `content_digest` is SHA-256 of the
normalized value's canonical UTF-8 JSON; `evidence_ref` is `sha256:<digest>` tied
to retained source URL/recipe and local raw-page cache. `revision` hashes the
candidate array. `observation_id` hashes the envelope before observation ID and
idempotency key; the key is `organizer-v1:<observation_id>`. JSON object keys sort
recursively, separators have no spaces, Unicode is not ASCII-escaped. The public
fixture `test_suite/fixtures/organizer_observation_v1.json` is shared with website
tests. Do not change this material without a new contract version.

Only a correlated `status=committed` receipt accounts for delivery. Receipt
identity includes destination, sport_key, organizer_id, source_id, sequence,
revision, observation_id and idempotency_key. `fields` accounts for every
candidate using `applied`, `unchanged`, `protected`, `invalid`, `review_required`
or `stale`, each with a reason. Received is not applied. Invalid/malformed or
missing receipts stay retryable using the exact same envelope and key.
Delivery also rechecks the current source plan, provider gates, planned evidence
pages, reviewed recipe and source contact permission. Revoked payloads enter a
durable policy_hold with no receipt/acknowledgement. Permitted later observations
can continue independently. Retry reevaluates a bounded number of holds after a
five-minute cooldown and preserves the exact original envelope/key if released;
the receiver still rejects stale or manually protected fields. An explicit
`permission.fetch:false` inventory update is retained as an opt-out, never fetched.

The receiver locks the organization and checks existing `fieldSources` at commit.
Human modes, including blanks, win. Nonempty unknown legacy provenance,
value/provenance mismatch and source contact restrictions require review. Empty
legacy fields without a human marker can populate automatically. Source mappings and
allowed fields/hosts are server-managed, never collector authority. Latest
candidates remain in observation receipts separately from effective values.
Returning a field to automatic mode must preserve its current value, set a
server epoch and queue a fresh fetch. The companion owner API implements the
epoch. The canonical owner and T0 controls expose current values, retained source
candidates, explicit manual keeps and fresh-check requests. Local compiled browser
acceptance must cover both sports; backend flags alone do not prove these controls.
Shared schema installation and hosted rollout remain with the integration owner.
`--force-observation` can generate a new sequence after a fresh permitted read
despite an unchanged digest and prior protected receipts. It is not an overwrite
permission and the receiver still checks freshness, authority and source time.
The envelope retains actual page-cache check time, using the earliest contributing
check for a multi-page observation. Reusing a shared in-run page must not give it
a later extraction/assembly timestamp after an owner reenables automation. Such
an older read leaves the fresh-fetch request pending for a subsequent check.

Dedicated authenticated GET `/api/acquisition/organizers` exposes only outstanding
mapped field keys/server epochs, with keyset pagination. `poll` stores per-target
cursors/backoff and field requests, waking only existing source plans with a
recipe for that field. Unknown IDs/missing recipes are review items. A pending
entry request additionally requires that mapping's actual contacts, social_links
or contact_url recipe. A links-only About mapping cannot acknowledge a named
contact refresh. Mixed requests retain only locally supported entry kinds; the
other mappings/receiver markers remain independent. Unsupported mappings are
reported with review_missing_recipe rather than fetched or falsely acknowledged.
An existing unique unnamed Organization contact can request a fresh check from
a v2 page recipe that supplies both scalar business email and phone plus a
supported profile group. This capability applies only to
`contacts:role:organization%20contact`, requires public-contact permission, and
does not make scalar recipes capable of updating named staff. The receiver
validates the mapping and same-page facts, then applies its existing entry
authority/epochs; failed or incomplete extraction keeps the request pending.
Legacy whole-field requests without entry keys keep their existing behavior. A pending
request forces a new observation after a successful source check even if content
is unchanged. The receiver clears only fresh eligible applied/unchanged markers
inside its receipt transaction. Old exact receipts cannot clear newer requests;
failed/protected/stale/review fields remain outstanding. Local requests clear
only for matching applied/unchanged receipts observed after their epoch. A field
epoch forces one fresh observation; its attempted sequence survives restarts.
Protected/review requests remain pending without sending unchanged content on
every later check. A new epoch or source-content change can produce another
observation; `--force-observation` also retries after a fresh permitted read.

GET uses `organizer_refresh_requests.v2` when requests include bounded
`entry_requests:[{entry_key,requested_at}]`; v1 remains supported for scalar/legacy
requests. Keys are opaque receiver-derived identities. SQLite retains entry
epochs across restarts, including several entries sharing one field epoch.
Receipts may include per-entry outcomes under `fields.profileDetails.entries`.
An applied sibling does not acknowledge a protected, stale or unresolved entry.
Missing entry proof for pending work stays retryable. Deploy compatible collector
and receiver checkpoints together; no shared activation is implied here.

# Source plans

An inventory has `version:1`, `sports:{key:{destination:...}}`, `organizers:[]`.
Each plan has `organizer_id`, `sport`, `destination`, `source_id`,
`identity_evidence`, `official_hosts`, `recipe_version`, `recipe_status`,
`permission`, `current`, `authority`, and one to four `pages`. The `sport` value
is a registry key, never an assumed numeric ID. Page entries have an exact HTTPS
URL, purpose, explicit `sport_scope` list and field `rules`. A rule has a CSS
selector, optional attribute (`content` or `href`) and optional `strip_prefix`.
An optional `required_text` list holds up to eight bounded literal context terms;
all must still be present after whitespace normalization. Use it to reject a
repurposed paragraph even if its old CSS selector survives a redesign.
Unambiguous identical matches are deduplicated; distinct or missing matches
hold the organizer for recipe review. No absent fact clears a value. `current`
and `authority` are preview snapshots, never receiver authorization.

`permission.fetch=true` requires evidence; explicit local/provider opt-outs still
apply. Set `provider_gate` for an existing gated integration; do not change its
switch in this workflow. `permission.public_contacts` defaults to blocked.
`recipe_status=review` keeps candidate previews without creating observations;
only reviewed `verified` rules can queue them. Description metadata can describe
an event or marketing campaign; inspect context before using it as an About
summary. Do not mechanically promote a pilot recipe to production.

Reads use public HTTPS with pinned DNS addresses, certificate validation, no
cookies/proxies, explicit redirect targets, robots rules, time/byte/request caps,
conditional headers and per-domain delays. Robots errors fail closed except
404. Canonical www/apex robots redirects follow at most three bounded HTTPS
reads with validated public destinations, shared pacing and the normal request/
byte/timeout budgets. Foreign hosts, loops, HTML policy responses and final
Disallow rules stop collection. Ordinary page redirects still require planned
targets; robots redirects do not grant arbitrary page access.
Failures use durable backoff and
Retry-After domain cooldown. Discovery is separate recipe-authoring work; a
failed selector is held rather than triggering an unbounded link crawl.
Successful extraction is cached by source URL, normalized body digest, complete
rules, recipe version and extractor version. HTTP/source revalidation and access
checks precede reuse. Content or rule changes miss the cache; failed extraction
never becomes a successful cached empty result. Source hostnames must use their
canonical ASCII/Punycode form without a trailing DNS dot, preserving source gates.

A page may set `byte_limit` from1 byte to8MB, within the run's total byte,
request and timeout bounds. Prefer smaller official About/Contact pages. The
1MB default is an application bound, not a BeautifulSoup limit. Actual challenge
pages remain blocked; a normal site's CAPTCHA asset URL alone is not a challenge.
Description rules may select one to three source `text_sentences`; missing source
context still holds the field. This is deterministic extraction, not a daily LLM.

# Commands

Optional page `review_rules` run after the same permitted source check. Supported
kinds are organization_name, contact_url, social_links and contacts. Name rules
use a unique CSS text selector and optional required_text context. Contact/social
rules require an actual href attribute. Business-contact rules require
`purpose:organization_business_contacts`, a bounded card selector and explicit
within-card field selectors; they never scan player rosters. See
`test_suite/test_organizer_profile_proposals.py` for an executable recipe.
Explicit name/role selectors may use `direct_text:true` when a nested element
contains a separate job label. A phone text selector may strip the literal
`Phone:` prefix; missing/mismatched labels still hold that contact subgroup.
For a card's own role text, `selector:':scope'` with `direct_text:true` excludes
nested name/email/phone labels. A name text rule may use `strip_suffix:':'` for
an explicitly labelled name; the exact suffix is required, never inferred.
Explicit business-contact text separated by BR/newlines may use `text_line:0`
through `text_line:5`. Contact scalar rules support the same bounded line index;
methods still pass email/phone validation, and missing lines never clear values.
For a printed combined name/role heading, name and role selectors may use
`split_text:{separator:' - ',index:0}` and index1 respectively. The source must
contain that exact separator once; missing, repeated or empty parts hold the
contact subgroup. Email/phone fields cannot use this transformation.
Flat staff sections may declare `field_sets:[{name:...,role:...,email:...},...]`
instead of `fields`. Each map explicitly pairs published selectors within the
same selected section. At most twenty contacts across selected sections/maps
are processed. Retain sport/role context; a shared staff page does not authorize
Baseball-specific staff on a Softball profile. This changes source recipes only,
not receiver entry identities, authority or publication permissions.
For official social accounts published only in JSON-LD, `social_links` may use
`selector:'script[type="application/ld+json"]'` and
`json_ld:{name:'Exact source organization name',url:'https://official.example/'}`
instead of `attribute:'href'`. The selector must match one JSON-LD script and
the root object, root list or `@graph` must contain one matching Organization,
SportsOrganization or LocalBusiness. Only that object's literal `sameAs` URLs
are read; existing account/vendor filters still apply. The script is bounded to
100 KB, the graph and source URL list to forty entries, and accepted accounts to
twenty. Missing/duplicate identity or malformed data holds social links without
clearing values or blocking independent contacts. Review the exact identity and
sport mapping; a publisher or another graph organization is not the target.
For one explicitly labeled office unit, a reviewed contact rule may set
`organization_office_units:true`. Both its unit name and role must end in Office;
exact source labels stay in evidence while the wire entry uses the existing
unnamed `Organization contact` identity. Named staff remain independent. Missing
or multiple office units require review. This preserves existing office controls
instead of introducing a staff identity from a department label.
For a published public JSON assignment, a page may declare `json_html` with an
exact `assignment` identifier and a `path` of at most twelve object keys/array
indexes. The reader parses JSON data only, rejects changed paths/trailing code,
and selects one HTML string before running the existing CSS rules. Optional
`format:'link'` selects one literal HTTPS URL for existing social/link validation.
The document/fragment limits are 500 KB/50 KB. Include the document rule in
extraction-cache identity. Use only asset URLs actually published by the mapped
official page, retain that association and source time, and preserve the normal
HTTPS/robots/request budgets. Do not follow roster pages or extract player nodes.
V1 retains these only as review proposals. V2 converts reviewed contact/social
proposals into its group, subject to contact permission; organization names stay
identity-review items. Use separate source plans for different group evidence
pages. A failed subgroup recipe holds that subgroup while other successful
subgroups and scalar work continue without clearing omitted values.
Empty hrefs and fragment-only menu toggles such as `href="#"` are not Contact
destinations. Select the actual published sport-specific Contact link instead;
never turn a menu toggle into the current homepage. Profile cache engine 4
re-extracts older cached groups under this check while preserving receipt/cache
history. Omission still does not authorize removal of a pre-existing link.
Proposals and holds persist separately from actionable observations/receipts;
source failure never erases the last valid proposal. Dry-run previews do not
persist proposals. `proposals` reads retained evidence without fetching/sending;
use sport/source/organizer filters and the bounded limit, and inspect has_more.
Refresh/backfill reports retain all `profile_proposals` as evidence. Only
`profile_proposal_reviews` counts proposals still outside accepted v2 transport
(identity review, v1/unverified recipes or restricted contacts). Successfully
emitted verified v2 contact/link proposals do not cause a failing CLI exit.
Actual holds, failed/deferred checks and unresolved authority still exit nonzero.

Use the project virtual environment. Keep inventory and configuration under
ignored Delivery. Default refresh bounds are ten organizers, twelve requests,
4 MB total, 1 MB per page and 90 seconds. Count robots and redirects as requests.
Dry-run may update page/extraction caches, cooldowns and temporary leases; it never
adds organizer observations, advances successful work checkpoints or sends data.

```powershell
python scripts/organizer_refresh.py plan --inventory Delivery/organizers/inventory.json --state Delivery/organizers/organizers.sqlite3
python scripts/organizer_refresh.py backfill --state Delivery/organizers/organizers.sqlite3 --limit 10 --dry-run --report Delivery/organizers/preview.json
python scripts/organizer_refresh.py backfill --state Delivery/organizers/organizers.sqlite3 --limit 10 --report Delivery/organizers/backfill.json
python scripts/organizer_refresh.py refresh --state Delivery/organizers/organizers.sqlite3 --sport softball --source official-profile --limit 10 --dry-run
python scripts/organizer_refresh.py poll --state Delivery/organizers/organizers.sqlite3 --delivery-config Delivery/organizers/delivery.json --limit 10 --dry-run
python scripts/organizer_refresh.py retry --state Delivery/organizers/organizers.sqlite3 --delivery-config Delivery/organizers/delivery.json --limit 10 --dry-run
python scripts/organizer_refresh.py diagnostics --state Delivery/organizers/organizers.sqlite3
python scripts/organizer_refresh.py proposals --state Delivery/organizers/organizers.sqlite3 --sport softball --organizer <stable-uuid> --limit 20 --report Delivery/organizers/proposals.json
python scripts/organizer_inventory.py --snapshot Delivery/organizers/current-inventory.json --report Delivery/organizers/inventory-audit.json --second-pass
python scripts/organizer_discover.py --inventory Delivery/organizers/inventory-audit.json --selection Delivery/organizers/cohort.json --state Delivery/organizers/discovery.sqlite3 --report Delivery/organizers/discovery-report.json --limit 12 --request-budget 72 --byte-budget 48000000 --seconds 300
python scripts/organizer_refresh.py refresh --state Delivery/organizers/organizers.sqlite3 --sport baseball --limit 10 --force-check --dry-run
```

Qualification requires a meaningful organization description, identifiable
official social presence and geography or a usable contact path in addition to
the established official URL. Review extracted values before seeding: website
launch/registration copy is not an organization description, platform social
accounts are not the organizer's accounts, and baseball-specific parent copy is
not a softball observation. Company About pages can be linked from an established
portal, with the exact retained branded anchor/digest as identity evidence; a
similar name or shared host alone grants no identity or sport mapping. Short
source-authored metadata and bounded sentence excerpts can use existing scalar
recipe rules. Keep these private reviewed plans and per-field previews with the
actual original source-check timestamps.
For a mission section inside one larger text block, description rules may use
`text_between:{start:'exact source opening',end:'exact next-section opening'}`.
The opening remains in the excerpt and the end marker is excluded. Both markers
must occur once in the selected section; missing/ambiguous markers retain the
last known value for recipe review. This selects source prose, without generating
replacement text or copying an unrelated biography.
Report linked community/event groups separately from supported organization
accounts. Automatic discovery/extraction excludes exact known hosting-vendor
accounts, including Wix/Squarespace template links. This does not delete old
values or change human link editing; retain existing vendor entries as explicit
data-quality holds rather than counting them as usable organization socials.
Keep corporate/base locations distinct from tournament venues and operating
regions. Retain the exact address/role context with reviewed field recipes.
For acceptance, capture the public API before and after delivery as well as raw
database values. Ambiguous stored contacts may be withheld publicly. Count unique
profile gains, observation receipts and field outcomes separately; compare a
later cohort against its previous selected proof before claiming new progress.
Discovery retains declared Enter Site/Visit Website destinations, including
legacy HTTP links, as identity-review evidence. It does not automatically fetch
external domains or HTTP targets. Verify the published link, HTTPS access and
company relationship before adding a source plan. Gateway/template footer
contacts and hosting-platform social accounts are not company facts.

An already established, independently verified destination may receive useful
partial facts while About/social qualification evidence is still missing. This
does not qualify a new organization or authorize an empty-shell creation. Keep
full qualification, source extraction and applied-value counts separate. A
shared parent site or director name alone cannot establish that mapping.

Inventory reporting must enumerate every current organization and preserve
historical/non-organization exclusions. Count unique organizations separately
from source pages, mappings, observations, field outcomes and contact/link entry
outcomes. A receipt can contain several fields; HTTP success and unchanged
proposals are not new profile information. Reconcile normalized before/after
database/API values, excluding provenance-only changes, and retain explicit
per-organization source/identity holds. Report original value presence separately
from source-confirmed completeness; imported boilerplate or template contacts
must not inflate usable data. Source completeness does not require an owner
visual review; shared UI/release acceptance remains with its integration owner.

Conditional GET remains preferred. A conditional500/502/504 response without
Retry-After permits one full GET of the same validated page, within the same
domain pacing, byte/request/time budgets and access rules. Both reads are counted;
conditional_retries records this fallback. Denials, challenges,429/503 and any
server Retry-After are not bypassed. A failed fallback retains the last good cache
and values; only a genuine200/304 check supplies a new observation timestamp.

Default successful-check eligibility is annual, independent of per-field
automation authority. `--force-check` performs a bounded manual/pre-season check
even when the selected source is not due; it does not bypass access rules or
send delivery. Explicit plan `refresh_seconds` configures another source interval.
No recurring task is registered or enabled. `observed_at` supplied to the library
for a saved-source replay preserves the original check time, never recipe-authoring
or delivery time.

Backfill uses the same due queue and resumes at durable checkpoints; repeat it
until the initial inventory has been checked. Failures stay due after backoff.
`--organizer` filters a stable organizer ID. Retry sends no source requests.
Poll makes at most three bounded receiver GETs per invocation and persists its
cursor. Remove `--dry-run` to persist requests after receiver integration is
accepted. Poll, source refresh and delivery remain separate operations.
Remove `--dry-run` for separately authorized delivery only after receiver/schema
integration. Copy `organizer-delivery.example.json` to the ignored configuration,
set the approved HTTPS endpoint and account environment variable names, and keep
destinations disabled until acceptance. Never place tokens in args or JSON.

Use SQLite's backup API for durable state including receipts and source history;
never reset sequences against an existing receiver. A database lease prevents
overlap across refresh/delivery, with expiry beyond the bounded run deadline.
After an interrupted run, wait for lease expiry and resume unchanged state.

For an offline queue/cache measurement, run
`python scripts/benchmark_organizer_refresh.py --count 10000 --batch 200 --report Tests/organizer-benchmark.json`.
This uses injected source fixtures, reports extraction/cache work separately and
does not measure live source capacity or production throughput.
Add `--profile-details` to include v2 business-contact/social recipes. Successful
profile extraction is cached by body, recipe, rules, allowed hosts and contact
permission; source access and HTTP checks still precede reuse. Failed group
recipes are not cached as successful empty results.

For an already authorized captured pilot, set the companion test environment
`ORGANIZER_SCRAPER_ROOT` to this checkout and `ORGANIZER_PILOT_ROOT` to its ignored
capture directory. The latter contains v2-inventory.json, current-profile-snapshot.json,
v2-preview.json and the original state.sqlite3 page cache. Run the companion
`tests/integration/organizer-profile-v2.test.ts`; its extra bounded replay test
uses normal Python extraction/queue/delivery against a disposable receiver,
preserves original source check times and makes no new source requests. It must
not load hosted credentials or use a shared database. Ordinary CI does not claim
this private captured-pilot case without those explicit inputs.

For other reviewed capture cohorts, `test_suite/organizer_seed_capture_client.py`
is the bounded receiver fixture client. Its `--plans`, `--cache`, `--state` and
`--report` inputs are explicit local paths; at most twenty existing organizers
and eighty page recipes are accepted. The owned receiver fixture supplies
`ORGANIZER_DISPOSABLE_ACCEPTANCE=true` and generated per-sport
`ORGANIZER_SEED_<SPORT>_ENDPOINT` / `_TOKEN` environment values. Only literal
loopback receivers are allowed. The client reads the original cache read-only,
uses normal refresh/extraction/outbox/delivery, preserves capture timestamps and
persists restart/retry receipts in its separate target-bound state. It makes
zero source requests, never accesses the website database, and cannot turn a
captured page into a fresh check after automation was reenabled. Repeat using
the same state and receiver; do not reset sequences or reuse a received ledger
against a different target.

# Disabled Windows Task Scheduler definition

`powershell -NoProfile -File scripts/prepare_organizer_task.ps1 -Inventory <absolute-inventory>`
exports a disabled on-demand acquisition-only task with no recurring trigger,
absolute paths, working directory, IgnoreNew and a three-minute outer limit.
It neither registers nor enables it. New source plans default to annual
eligibility; use the bounded manual/pre-season command when needed. A later
owner-selected annual calendar is independent from per-field automation.
The definition uses Password logon for unattended network access; Windows asks
for registration credentials later. Do not select S4U/"Do not store password":
[Microsoft documents its network restriction](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/ne-taskschd-task_logon_type).
Keep the task disabled while the owner imports it through Windows Task Scheduler,
configures the intended account and batch-logon/network access, and enters that
account's credential through Windows' secure dialog. No password belongs in XML,
scripts, command arguments or reports. Validate account-scoped dependencies and
environment in isolation before the separately authorized activation.
Review source rules, recipient contract, permissions and receiver acceptance
first. Installation and enablement remain owner-controlled steps; no second
hosted scheduler is created. Delivery remains independent and requires its own
approved receiver configuration/credential lifecycle. Do not reuse a bounded
pilot/review credential to authorize recurring delivery.
