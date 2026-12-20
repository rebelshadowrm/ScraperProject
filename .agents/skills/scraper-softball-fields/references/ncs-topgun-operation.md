# NCS Fastpitch and Top Gun Sports operation

Both providers have national runner strategies. Top Gun Sports (`topgun_sports`,
TopGunFastpitchScraper) is separate from Tagup/Top Gun Events (`topgun_events`,
TopGunEventsScraper). The application has only an integration enable/disable
switch; it does not manage provider grants or business approvals.

## Integration settings

Copy `provider-access.example.json` to ignored `provider-access.local.json` in the
repository root, or set `SCRAPER_PROVIDER_CONFIG` to its absolute path in the task
account environment. The historical filename is retained for compatibility.
Each provider has a single boolean setting:

```json
{
  "version": 1,
  "providers": {
    "ncs_fastpitch": {"enabled": true},
    "topgun_sports": {"enabled": false}
  }
}
```

Missing entries default to disabled. The distributed example disables both.
There are no authorization declarations, grant references, permission files,
temporary approvals or prompts. The old `SCRAPER_NCS_FASTPITCH_PERMISSION_FILE`
and `SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE` variables are ignored. Existing
authorization objects in older JSON files are ignored as well. Configuration is
read during operation, so integrations can be disabled without clearing state.
Enabling collection expresses configuration only, not a conclusion about policy.

Run `.venv/Scripts/python.exe scripts/check_softball_access.py` to inspect settings
without network calls. Local outcomes are `locally_disabled` and
`configuration_invalid`; enabled providers report `operator_enabled` without a
live-access claim. Actual HTTP 401/403 failures remain separately reported. No
login/API credential is introduced. Source failure never acknowledges delivery.

## Provider policy issues for the project owner

These concerns affect live acquisition and republication of source data. They
are documented issues for the project owner, not an application approval flow.

- NCS [robots.txt](https://playncs.com/robots.txt) generally disallows `/admin`,
  rather than the event routes. Its [terms](https://playncs.com/terms-of-use),
  Copyright and Licenses / License sections, restrict copying, redistribution
  and commercial use without written consent. This is site-wide and also affects
  the existing baseball collection; no softball-only restriction was established.
- Top Gun Sports [robots.txt](https://topgunstats.com/robots.txt) has
  `User-agent: *` / `Disallow: /`, with named Google crawler exceptions. This covers
  both sports and their identical shared API paths. It is a crawling directive,
  not evidence of an HTTP 403, authentication failure or separate softball API.

The policy audit fetched all three documents successfully on 2026-10-25. Policies
and any applicable existing agreements must be considered by the project owner.
Keep affected integrations disabled where access is restricted. Do not bypass
HTTP denials, impersonate an allowed crawler or weaken response validation.
Continue independent offline extraction, date and export development using saved
responses. A successful fixture does not establish current source availability.

## NCS season dates

For missing years, infer the October-September season from the pinned collection
date. October-December use the season start year; January-September use start+1.
December-January ranges cross years. Explicit source years win; explicit provider
season metadata wins over an operator season and the collection date. Verified
`provider_season` metadata and optional explicit `data-season-start-year` /
`meta[name=ncs-season]` fields are supported; the latter selectors are covered by
fixtures and have not been verified on live NCS pages. Title years are not seasons.

Historical runs may use `SCRAPER_NCS_FASTPITCH_SEASON_YEAR` (`2026` or `2026-2027`).
Remove the deprecated `SCRAPER_NCS_FASTPITCH_ASSUMED_YEAR` setting for ordinary
automatic collection; it remains a calendar-year compatibility override. Date
resolution metadata records inference and basis. Expired events are not rolled
forward to make them eligible.

## Bounded collection and verification

When live access is appropriate, use isolated state for a bounded check:

```powershell
.venv/Scripts/python.exe scripts/acquire_softball_national.py --providers ncs_fastpitch topgun_sports --states TX --run-dir Tests/access-check/source --ledger Tests/access-check/events.json --max-requests 8 --browser-navigation-limit 20 --max-listing-pages 2 --browser-seconds 120
```

Retries use a new run directory and the same ledger. Successful checkpoints skip
unchanged fresh details; changed sources and failed attempts refresh independently
of output receipts. State/provider failures remain independent. NCS has bounded
browser navigation, page-load timeouts, pagination and captures. Top Gun uses a
shared feed cache, bounded reads and response byte/time limits without hidden
HTTP retries. Neither configuration nor acquisition activates scheduled delivery.

The 56-column Excel contract and baseball adapters remain unchanged. Source
classes, fee pairs (including zero), contacts, venues and page registration actions
are retained without invented URLs. Diamond's contact-name director fallback and
structured metadata contracts apply.

NCS's published League / Camps and Clinics event types are excluded before the
remaining detail reads. Top Gun softball excludes explicit umpire training and
umpire-specific types; merely mentioning umpires in a team tournament title does
not exclude it. The inherited baseball title filter retains its previous behavior.

```powershell
.venv/Scripts/python.exe -m unittest test_suite.test_ncs_season test_suite.test_existing_softball_national test_suite.test_softball_acquisition
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_daily_acquisition.py
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_softball_national.py
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_independent_delivery.py
python scripts/check_public_docs.py
```
