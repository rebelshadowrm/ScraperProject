"""NCS fastpitch using the existing browser adapter and provider enable switch."""
import os
import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit,urljoin

from us import states

from common.normalize import normalize_age_group
from scrapers.ncs_scraper import NCSScraper
from common.collection import CollectedLinks
from common.source_exclusions import SourceEventIncomplete, SourceEventOutOfScope


class NCSFastpitchScraper(NCSScraper):
    SCRAPER_NAME = "NCSFastpitch"
    SPORT = "softball"
    ENABLED_BY_DEFAULT = False
    LOCATIONS_SOURCE = "dynamic"
    DYNAMIC_LOCATIONS = True
    BATCH_DELAY_SECONDS = 5
    BLOCKER = 'Disabled by default; national browser strategy available, live coverage unverified; see provider policy notes'
    COVERAGE_LIMITATIONS = ['NCS browser pagination and date metadata require live validation']

    def __init__(self, *, assumed_year=None, season_year=None, collected_on=None):
        self._source_pages = {}
        self.source_details = {}
        self.collected_on = collected_on or datetime.now().date()
        self.season_year = season_year if season_year is not None else os.environ.get('SCRAPER_NCS_FASTPITCH_SEASON_YEAR') or None
        if self.season_year is not None:
            from common.ncs_season import season_start
            self.season_year = season_start(self.season_year)
        self.discovery_revisions = {}
        # Legacy explicit calendar-year override is retained for existing jobs.
        setting=assumed_year if assumed_year is not None else os.environ.get('SCRAPER_NCS_FASTPITCH_ASSUMED_YEAR','')
        self._assumed_year_basis='operator_supplied_year'
        if setting=='current':
            setting=self.collected_on.year
            self._assumed_year_basis='operator_current_calendar_year'
        if setting in ('',None):
            self.assumed_year=None
        elif isinstance(setting,bool) or not re.fullmatch(r'[1-9]\d{3}',str(setting)):
            raise ValueError('NCS assumed year must be current or a four-digit year')
        else:
            self.assumed_year=int(setting)
        self._date_resolution={}

    @staticmethod
    def require_permission():
        """Compatibility hook: checks only the integration enable switch."""
        from common.softball_access import require_access
        return require_access('ncs_fastpitch')

    def get_discovery_revision(self, url):
        return self.discovery_revisions.get(url)

    def get_dynamic_locations(self):
        self.require_permission()
        return {f"{state.name} (NCSFastpitch)":
                f"https://www.playncs.com/fastpitch/Events?countryState=US-{state.abbr}"
                for state in states.STATES}

    def _canonicalize_event_url(self, url):
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname not in {"playncs.com", "www.playncs.com"}
                or parsed.username or parsed.password or not parsed.path.lower().startswith("/fastpitch/events")):
            raise ValueError("NCS fastpitch URL has an unexpected host or sport route")
        url = re.sub(r"/fastpitch/events", "/fastpitch/Events", url, flags=re.I)
        return super()._canonicalize_event_url(url)

    def get_event_identity(self, url):
        match = re.search(r"/Events/(?:Details|Divisions|Locations|Contacts)/(\d+)(?:/|$)",
                          self._canonicalize_event_url(url))
        if not match:
            raise ValueError("NCS fastpitch event has no published numeric ID")
        return match.group(1)

    def _preserve_base_query_params(self, next_url, base_url):
        url = super()._preserve_base_query_params(next_url, base_url)
        self._canonicalize_event_url(url)
        if parse_qs(urlsplit(url).query).get("countryState") != parse_qs(urlsplit(base_url).query).get("countryState"):
            raise ValueError("NCS pagination changed the selected state")
        return url

    def collect_event_links(self, driver, base_url, **kwargs):
        self.require_permission()
        self._canonicalize_event_url(base_url)
        country_state = parse_qs(urlsplit(base_url).query).get("countryState", [])
        if len(country_state) != 1 or not re.fullmatch(r"US-[A-Z]{2}", country_state[0]):
            raise ValueError("NCS fastpitch discovery requires the observed countryState filter")
        links = super().collect_event_links(driver, base_url, **kwargs)
        current = getattr(driver, "current_url", "")
        if current:
            self._canonicalize_event_url(current)
        return links

    def collect_discovery_sample(self,driver,base_url,*,max_events=2):
        self.require_permission()
        self._canonicalize_event_url(base_url)
        if not 1<=max_events<=3:raise ValueError('NCS sample is limited to 1..3 events')
        state=parse_qs(urlsplit(base_url).query).get('countryState',[])
        if len(state)!=1 or not re.fullmatch(r'US-[A-Z]{2}',state[0]):raise ValueError('NCS sample requires an explicit state')
        soup=self._get_soup(driver,base_url,wait_time=12,wait_css='.media-body .h4 a')
        links=[]
        for anchor in soup.select('.media-body .h4 a[href]'):
            url=self._force_details_url(urljoin(base_url,anchor['href']))
            self.get_event_identity(url)
            if url not in links:links.append(url)
            if len(links)>=max_events:break
        if not links:raise SourceEventIncomplete('No NCS source identities in bounded listing page')
        return CollectedLinks(links,complete=False,pages=1,error='One state/browser page only; pagination deliberately not followed')

    def _parse_details_page(self, soup):
        date_tags = soup.select("hgroup > h3.inline-block.m0")
        raw = date_tags[-1].get_text(" ", strip=True) if date_tags else ""
        from common.ncs_season import resolve_dates
        # Only an explicitly labelled source season is evidence; title years are
        # not necessarily seasons. The runner may also supply verified metadata.
        season = soup.select_one('[data-season-start-year], meta[name="ncs-season"]')
        provider_season = (season.get('data-season-start-year') or season.get('content')) if season else getattr(self, 'provider_season', None)
        start, end, self._date_resolution = resolve_dates(raw, collected_on=self.collected_on,
            provider_season=provider_season, override=self.season_year, calendar_year=self.assumed_year)
        if self.assumed_year is not None and self._date_resolution['assumed'] and not provider_season and self.season_year is None:
            self._date_resolution['basis'] = self._assumed_year_basis
        # Keep the existing explicitly dated parser's formatting for compatibility.
        if re.search(r'\b\d{4}\b', raw):
            from common.validation import parse_event_date
            old = super()._parse_details_page(soup)
            if parse_event_date(old[1]) == start and parse_event_date(old[2]) == end:
                return old
            return old[0], start.strftime('%m/%d/%Y'), end.strftime('%m/%d/%Y')
        title = soup.select_one('h1.mv-sm strong, h1.mv-sm')
        return title.get_text(strip=True) if title else '', start.strftime('%b %d %Y'), end.strftime('%b %d %Y')

    def _get_soup(self, driver, page_url, **kwargs):
        if page_url in self._source_pages:
            return self._source_pages[page_url]
        # Do not certify missing fee/contact/venue pages from best-effort HTML.
        kwargs["soft_timeout"] = False
        soup = super()._get_soup(driver, page_url, **kwargs)
        if getattr(driver, "current_url", ""):
            self._canonicalize_event_url(driver.current_url)
        self._source_pages[page_url] = soup
        return soup

    def extract_event_details(self, url, driver, **kwargs):
        self.require_permission()
        self._source_pages.clear()
        self._date_resolution={}
        details_url = self._force_details_url(url)
        header = self._get_soup(driver, details_url, wait_time=15, wait_css='h1.mv-sm')
        kind = header.select_one('hgroup h4.stature')
        if kind and re.search(r'\bleague\b|\bcamps?\b|\bclinics?\b', kind.get_text(' ', strip=True), re.I):
            self.source_details[url] = {'source_event_type': kind.get_text(' ', strip=True), 'source_url': details_url}
            raise SourceEventOutOfScope('NCS published event type is not a team tournament: ' + kind.get_text(' ', strip=True))
        row = super().extract_event_details(url, driver, **kwargs)
        if not row:
            return row
        details_url = self._force_details_url(url)
        divisions = self._source_pages[details_url.replace("/Details/", "/Divisions/")]
        locations = self._source_pages[details_url.replace("/Details/", "/Locations/")]
        source_divisions = []
        for panel in divisions.select("#divisionsContainer .panel"):
            label = panel.select_one(".division")
            if label is None:
                continue
            label = label.get_text(" ", strip=True)
            amount = panel.select_one(".amount")
            fee = amount.get_text(" ", strip=True) if amount else ""
            from common.age_groups import age_tokens
            source_divisions.append({"label": label, "age_groups": age_tokens(label), "entry_fee": fee,
                "competition_class": (re.search(r'\b(?:\d{1,2})U\s*(Open|A|AA|AAA|B|C|Rec|Gold)\b', label, re.I).group(1)
                    if re.search(r'\b(?:\d{1,2})U\s*(Open|A|AA|AAA|B|C|Rec|Gold)\b', label, re.I) else ''),
                "restrictions": panel.select_one(".locations").get_text(" ", strip=True)
                if panel.select_one(".locations") else ""})
        source_locations = [{key: site.get("data-" + attr, "") for key, attr in
                             (("venue", "title"), ("address", "line1"), ("city_state_zip", "line2"), ("state", "state"))}
                            for site in locations.select("ul.list-sites li[data-title]")]
        for place in source_locations:
            match = re.fullmatch(r'(.+),\s*([A-Z]{2})\s+(\d{5}(?:-\d{4})?)', place['city_state_zip'])
            if match:
                place.update(city=match[1], state=match[2], zip=match[3])
        for index in range(1, 14):
            row[f"Age-groups.{index}"] = ""
            row[f"Entry-fee.{index}"] = ""
        for index, division in enumerate(source_divisions[:13], 1):
            row[f"Age-groups.{index}"] = normalize_age_group(division["label"])
            row[f"Entry-fee.{index}"] = division["entry_fee"]
        # Preserve B/C/Rec labels, unknown eligibility and every venue in rich
        # canonical metadata, without extending the baseball dropdown contract.
        self.source_details[url] = {"divisions": source_divisions, "locations": source_locations,
                                    "date_resolution":dict(self._date_resolution), 'source_url': details_url}
        source = self._source_pages[details_url]
        guarantee = re.search(r'\b([1-9])\s*(?:GG\b|Games? Guarantee\b)', row.get('Tournament-name', ''), re.I)
        if guarantee:
            row['Guaranteed-games'] = guarantee[1]
            self.source_details[url]['game_guarantee_source_label'] = guarantee[0]
        for selector, field in [('hgroup h4.stature', 'source_event_type'), ('hgroup h4.mv-sm', 'source_event_classification')]:
            label = source.select_one(selector)
            if label:
                self.source_details[url][field] = label.get_text(' ', strip=True)
        registration = next((a for a in source.select('a') if a.get_text(' ', strip=True) == 'Register Now'), None)
        if registration:
            # The captured source uses a page action, not a public direct URL.
            self.source_details[url]['registration'] = dict(page_url=details_url, action_label='Register Now',
                direct_url=None, action_available=not registration.has_attr('disabled'))
        row["More-information-and-additional-tournament-locations"] = " | ".join(
            [f"{item['label']}: {item['entry_fee']} {item['restrictions']}" for item in source_divisions]
            + ["; ".join(item[key] for key in ('venue', 'address', 'city_state_zip', 'state')) for item in source_locations])
        from common.softball_fields import export_fields
        row, self.source_details[url] = export_fields(row, self.source_details[url])
        return row
