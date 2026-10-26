"""Reuse TopGun's structured parser behind the provider enable switch."""
import re
import json
from urllib.parse import urlencode
from urllib.parse import parse_qs, urlsplit

from scrapers.topgun_scraper import TopGunScraper, _safe_json_loads
from common.collection import CollectedLinks,validated_records


class TopGunFastpitchScraper(TopGunScraper):
    SCRAPER_NAME = "TopGunFastpitch"
    SPORT = "softball"
    ENABLED_BY_DEFAULT = False
    BLOCKER = 'Disabled by default; national shared-feed strategy available, live coverage unverified; see provider policy notes'
    COVERAGE_LIMITATIONS = ['Top Gun Sports shared feed and state coverage require live validation']

    def __init__(self):
        super().__init__()
        # The common softball transport has its own explicit request budget;
        # avoid hidden adapter retries affecting that count. Next run retries
        # failed reads through the existing acquisition recovery path.
        self.session.close()
        import requests
        self.session = requests.Session()
        self.source_details = {}
        self.discovery_revisions = {}
        self.request_count = 0

    @staticmethod
    def require_permission():
        """Compatibility hook: checks only the integration enable switch."""
        from common.softball_access import require_access
        return require_access('topgun_sports')

    def get_discovery_revision(self, url):
        return self.discovery_revisions.get(url)

    def _is_umpire_event(self, type_id, type_name, tourney_name):
        # A team tournament mentioning umpires is not an umpire training event.
        return type_id in self._banned_type_ids or bool(re.search(
            r'\bumpires?\s+(?:spring\s+)?(?:training|clinic|school|certification)\b',
            type_name + ' ' + tourney_name, re.I))

    def _get(self, url, params=None):
        self.require_permission()
        if self.request_count >= 8:
            raise RuntimeError('Top Gun Sports eight-request provider budget exhausted')
        self.request_count += 1
        # Preserve the existing published client protocol, using the common
        # bounded/captured read transport. No new credential is introduced.
        from common.softball_scaffold import fetch_listing
        return json.loads(fetch_listing(url + '?' + urlencode(dict(params or {}, api_key=self.api_key)),
            content_type='json', session=self.session, headers={'Accept': 'application/json'}))

    def get_dynamic_locations(self):
        self.require_permission()
        return {name.replace("(TopGun)", "(TopGunFastpitch)"): url.replace("sport=1", "sport=2")
                for name, url in super().get_dynamic_locations().items()}

    def collect_event_links(self, driver, base_url, **kwargs):
        self.require_permission()
        if parse_qs(urlsplit(base_url).query).get("sport") != ["2"]:
            raise ValueError("TopGun fastpitch requires the observed SportID=2 filter")
        links = super().collect_event_links(driver, base_url, **kwargs)
        from common.sport import payload_revision
        for url in links:
            self.get_event_identity(url)
            self.discovery_revisions[url] = payload_revision(self.tournaments_by_url[url])
        return links

    def collect_discovery_sample(self,driver,base_url,*,max_events=2):
        if not 1<=max_events<=3:raise ValueError('TopGun sample is limited to 1..3 events')
        links=self.collect_event_links(driver,base_url)
        for url in links:self.get_event_identity(url)
        return CollectedLinks(links[:max_events],complete=False,pages=1,error='State-scoped shared-feed sample; no detail sweep')

    def get_event_identity(self,url):
        parsed=urlsplit(url)
        if (parsed.scheme!='https' or parsed.netloc!='topgunstats.com' or parsed.path!='/tournaments'
                or parse_qs(parsed.query).get('sport')!=['2'] or not re.fullmatch(r'tournament=[1-9]\d*',parsed.fragment)):
            raise ValueError('TopGun fastpitch needs a published numeric TournamentID and sport=2; fallback hashes are not accepted')
        return parsed.fragment

    def extract_event_details(self, url, driver=None, **kwargs):
        self.require_permission()
        identity=self.get_event_identity(url)
        record = self.tournaments_by_url.get(url)
        if record is None:
            # The only verified independent read is the existing feed. Do not
            # invent a targeted endpoint or bind extraction to prior discovery.
            self._load_filter_data()
            feed=self._tournaments_cache
            if feed is None:feed=self._get(self.TOURNAMENT_DATA_URL)
            if isinstance(feed,dict):
                field=next((name for name in ('Tournaments','tournaments','data') if name in feed),None)
                if field is None:raise ValueError('TopGun independent feed has no tournament list')
                feed=feed[field]
            records=validated_records(feed,source='TopGun independent details')
            matches=[item for item in records if str(item.get('TournamentID'))==identity.split('=',1)[1] and str(item.get('SportID'))=='2']
            if len(matches)!=1:raise ValueError('TopGun numeric fastpitch ID is missing or ambiguous in the feed')
            record=matches[0]
            self._tournaments_cache=records
            self.tournaments_by_url[url]=record
        if not record or str(record.get("SportID")) != "2":
            raise ValueError("TopGun fastpitch source record has the wrong sport")
        raw_divisions = _safe_json_loads(record.get('TFeeObj')) or []
        divisions = []
        from common.age_groups import age_tokens
        for item in raw_divisions:
            for label in item.get('AgeGroups') or []:
                match = re.fullmatch(r'\d{1,2}U\s*(Open|A|AA|AAA|B|C|Rec|Gold)', str(label), re.I)
                divisions.append(dict(label=str(label), age_groups=age_tokens(str(label)),
                    competition_class=match[1] if match else '',
                    entry_fee=item.get('Fee'), fee_label=str(item.get('Fee') if item.get('Fee') is not None else '')))
        type_name = self._type_id_to_name.get(int(record.get('TournamentTypeID') or 0)) or record.get('Name') or ''
        self.source_details[url] = {'divisions': divisions, 'locations': _safe_json_loads(record.get('TComplexArr')) or [],
            'source_event_type': type_name, 'source_url': url}
        self.source_details[url]['extra_fees'] = [{key: item.get(key) for key in ('description', 'amount', 'sequence')}
            for item in (_safe_json_loads(record.get('TExtraFeesArr')) or [])]
        from common.softball_description import public_url, description
        self.source_details[url]['source_links'] = [dict(label=str(item.get('text') or ''), url=public_url(item.get('url'), url))
            for item in (_safe_json_loads(record.get('TLinkArr')) or []) if public_url(item.get('url'), url)]
        # A storefront slug/payment link is not a verified registration endpoint.
        if record.get('StoreFrontPage'):
            self.source_details[url]['storefront_page'] = record['StoreFrontPage']
        if public_url(record.get('PaymentLinkURL'), url):
            self.source_details[url]['payment_link'] = public_url(record['PaymentLinkURL'], url)
        if record.get('TournamentDescription'):
            self.source_details[url]['description'] = description(record['TournamentDescription'], base_url=url)
        row = super().extract_event_details(url, driver, **kwargs)
        # Retain all normalized facility addresses for the website adapter.
        from scrapers.topgun_scraper import _parse_complex_location
        self.source_details[url]['locations'] = [dict(place, **_parse_complex_location(place.get('location') or ''))
            for place in self.source_details[url]['locations']]
        row['Tournament-type'] = 'Team'
        # The shared baseball parser treats numeric zero as empty. Preserve the
        # actual softball fee pairs without modifying baseball behavior.
        slot = 1
        for division in divisions:
            for age in division['age_groups']:
                if slot > 13:
                    break
                row[f'Age-groups.{slot}'] = age
                from common.softball_rows import source_amount
                row[f'Entry-fee.{slot}'] = source_amount(division['entry_fee'])
                slot += 1
        from common.softball_fields import export_fields
        row, self.source_details[url] = export_fields(row, self.source_details[url])
        return row
