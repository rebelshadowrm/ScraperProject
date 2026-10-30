# Organizer observations v1 and v2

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

V2 additionally permits the existing `profileDetails` authority group. Select it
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

The receiver adds compatible facts while preserving omitted subgroups and every
old entry. Conflicting phone/email/account/contact replacements require review;
no implicit removal or conflicting merge occurs. Contact-bearing incoming or
existing groups require both source permission and profile publication consent.
The existing `profileDetails` mode protects this entire group, including a human
clear. Seven scalar fields retain independent modes. Array order does not grant
overwrite authority. Malformed legacy group data is held before normalization
can drop it. Group controls must explain this boundary rather than promise
independent ownership for each array position.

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
Human modes, including blanks, win. Unknown provenance, value/provenance mismatch
and missing profile-contact permission require review. Source mappings and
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

Dedicated authenticated GET `/api/acquisition/organizers` exposes only outstanding
mapped field keys/server epochs, with keyset pagination. `poll` stores per-target
cursors/backoff and field requests, waking only existing source plans with a
recipe for that field. Unknown IDs/missing recipes are review items. A pending
request forces a new observation after a successful source check even if content
is unchanged. The receiver clears only fresh eligible applied/unchanged markers
inside its receipt transaction. Old exact receipts cannot clear newer requests;
failed/protected/stale/review fields remain outstanding. Local requests clear
only for matching applied/unchanged receipts observed after their epoch. A field
epoch forces one fresh observation; its attempted sequence survives restarts.
Protected/review requests remain pending without sending unchanged content on
every later check. A new epoch or source-content change can produce another
observation; `--force-observation` also retries after a fresh permitted read.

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
404. There are no inline network retries: failures use durable backoff and
Retry-After domain cooldown. Discovery is separate recipe-authoring work; a
failed selector is held rather than triggering an unbounded link crawl.
Successful extraction is cached by source URL, normalized body digest, complete
rules, recipe version and extractor version. HTTP/source revalidation and access
checks precede reuse. Content or rule changes miss the cache; failed extraction
never becomes a successful cached empty result. Source hostnames must use their
canonical ASCII/Punycode form without a trailing DNS dot, preserving source gates.

# Commands

Optional page `review_rules` run after the same permitted source check. Supported
kinds are organization_name, contact_url, social_links and contacts. Name rules
use a unique CSS text selector and optional required_text context. Contact/social
rules require an actual href attribute. Business-contact rules require
`purpose:organization_business_contacts`, a bounded card selector and explicit
within-card field selectors; they never scan player rosters. See
`test_suite/test_organizer_profile_proposals.py` for an executable recipe.
V1 retains these only as review proposals. V2 converts reviewed contact/social
proposals into its group, subject to contact permission; organization names stay
identity-review items. Use separate source plans for different group evidence
pages. A failed planned group recipe holds the group while scalar work continues.
Proposals and holds persist separately from actionable observations/receipts;
source failure never erases the last valid proposal. Dry-run previews do not
persist proposals. `proposals` reads retained evidence without fetching/sending;
use sport/source/organizer filters and the bounded limit, and inspect has_more.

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
```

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

# Disabled Windows Task Scheduler definition

`powershell -NoProfile -File scripts/prepare_organizer_task.ps1 -Inventory <absolute-inventory>`
exports a disabled daily 03:30 local-time acquisition-only task with absolute
paths, working directory, IgnoreNew and a three-minute outer limit. It neither
registers nor enables it. Keep the host in Central Standard Time with DST.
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
