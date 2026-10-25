# NCS Fastpitch and Top Gun Sports operation

Both providers have national runner strategies. Their default source access is
locally blocked pending actual acquisition and redistribution authorization.
Top Gun Sports (`topgun_sports`, TopGunFastpitchScraper) is independent of
Tagup/Top Gun Events (`topgun_events`, TopGunEventsScraper).

## Persistent access configuration

Copy `provider-access.example.json` to ignored `provider-access.local.json` in the
repository root, or set `SCRAPER_PROVIDER_CONFIG` to an absolute JSON path in the
scheduled task account environment. The file is read without interactive prompts.
Record a real provider grant before enabling a provider. For example, the shape
of an enabled entry is:

```json
{
  "version": 1,
  "providers": {
    "ncs_fastpitch": {
      "enabled": true,
      "authorization": {
        "acquisition": true,
        "redistribution": true,
        "reference": "REPLACE with the actual existing grant reference"
      }
    },
    "topgun_sports": {"enabled": false}
  }
}
```

The reference identifies actual authorization retained by the operator; this
example is not a grant. An enabled flag alone is rejected. Do not store credentials
in this file or invent permission documents. Explicit disabled entries override
legacy settings. Existing `SCRAPER_NCS_FASTPITCH_PERMISSION_FILE` and
`SCRAPER_TOPGUN_FASTPITCH_PERMISSION_FILE` remain supported for providers without a
JSON entry and must reference an existing nonempty written grant readable by the
task account. No recurring confirmation, expiry timer or interactive approval is
introduced. References are not emitted into run logs or website payloads.

Run `.venv/Scripts/python.exe scripts/check_softball_access.py` to inspect effective
settings with zero network requests. Local outcomes are `locally_disabled`,
`authorization_required` and `configuration_invalid`. A remote HTTP 401/403 is
reported separately with its actual status. Browser layout/challenge/timeout
failures do not establish an HTTP status. Neither provider needs a new login/API
credential. Top Gun retains its existing published client request parameter.

The initial source evidence recorded an all-other-bots robots disallow for Top
Gun Sports and NCS terms restricting copying/redistribution without written
consent. These are separate restrictions from local code and HTTP authentication.
Authorization must cover automated acquisition and the intended redistribution,
including an applicable robots exception for Top Gun. No current access success
is implied by an enabled configuration or a successful fixture replay.

## NCS season dates

For missing years, infer the October–September season from the pinned collection
date. October–December use the season start year; January–September use start+1.
December–January ranges cross calendar years. Explicit source years always win;
explicit provider season metadata wins over an operator season and collection
date. The adapter accepts verified `provider_season` metadata, or explicit
`data-season-start-year` / `meta[name=ncs-season]` source fields if published.
Those optional metadata selectors are fixture-supported, not certified live NCS
layouts. Freeform tournament title years are not season metadata.

For historical work, optionally set `SCRAPER_NCS_FASTPITCH_SEASON_YEAR` to the season
start year or consecutive pair (`2026` or `2026-2027`). The deprecated
`SCRAPER_NCS_FASTPITCH_ASSUMED_YEAR` remains an explicit calendar-year compatibility
override; remove it for ordinary automatic collection. Source season metadata and
the new season override take precedence over that legacy setting. Date resolution
metadata retains basis, collection date, season and inferred endpoint years.
Expired dates are not rolled forward to make events eligible.

## Bounded collection and recovery

After authorization and offline checks, run an isolated bounded check:

```powershell
.venv/Scripts/python.exe scripts/acquire_softball_national.py --providers ncs_fastpitch topgun_sports --states TX --run-dir Tests/access-check/source --ledger Tests/access-check/events.json --max-requests 8 --browser-navigation-limit 20 --max-listing-pages 2 --browser-seconds 120
```

Use a new run directory on retries with the same ledger and captures retained.
Successful event checkpoints skip fresh unchanged details; changed discovery facts
and failed attempts refresh independently of output receipts. Each state/provider
has an independent outcome. NCS owns/closes one browser with a 20-second page load
timeout, a navigation/deadline budget and bounded pagination. Top Gun reuses one
filter/feed cache per instance, with at most eight reads and no hidden HTTP retries;
common HTTP transport enforces response byte/time limits. Next runs retry failures.
The daily process also has its existing outer owned-process deadline. Source
manifest counts distinguish HTTP reads, browser navigations and accepted/held rows.
Both strategies retain explicit coverage limitations until authorized live
acceptance. Permission configuration does not activate scheduled tasks or delivery.

NCS retains published divisions, fees, venues, contact, classification and page
registration actions; it does not manufacture a direct URL for a JavaScript action.
Top Gun retains SportID=2 and numeric TournamentID, original type labels, fees
(including numeric zero), contact and venue data. Unsupported competition classes
remain in JSON. The 56-column Excel contract and baseball adapters are unchanged.
Diamond's existing contact-name director fallback and structured class ingestion
apply; no new provider-specific ingestion format is required.

Reproduce offline checks:

```powershell
.venv/Scripts/python.exe -m unittest test_suite.test_ncs_season test_suite.test_existing_softball_national test_suite.test_softball_acquisition
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_daily_acquisition.py
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_softball_national.py
.venv/Scripts/python.exe -m unittest discover -s test_suite -p test_independent_delivery.py
python scripts/check_public_docs.py
```
