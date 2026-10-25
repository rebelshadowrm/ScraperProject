"""National entrypoints for the permission-controlled existing softball adapters."""
import time
from urllib.parse import urlsplit, urljoin

from bs4 import BeautifulSoup
from common.collection import CollectedLinks
from common.sport import payload_revision
from common.softball_transport import operations, STAGE, PROVIDER, ACTIVE


class BrowserBudget:
    """Bound navigation, capture evidence, and count browser work independently."""
    def __init__(self, driver, capture_dir, *, limit=5000, seconds=1800):
        self.driver = driver
        self.capture_dir = capture_dir
        self.limit = limit
        self.calls = 0
        self.deadline = time.monotonic() + seconds

    def __getattr__(self, name):
        return getattr(self.driver, name)

    def get(self, url):
        if self.calls >= self.limit or time.monotonic() >= self.deadline:
            raise RuntimeError('NCS browser navigation/time budget exhausted')
        self.calls += 1
        operation = dict(provider=PROVIDER.get(), stage=STAGE.get(), endpoint=urlsplit(url).netloc + urlsplit(url).path,
                         network_attempts=0, browser_navigations=1)
        try:
            self.driver.get(url)
            if self.capture_dir:
                from common.storage import save_json_atomic
                import hashlib
                key = hashlib.sha256(url.encode()).hexdigest()
                (self.capture_dir / (key + '.html')).write_text(self.driver.page_source, encoding='utf-8')
                save_json_atomic({'url': url, 'navigation': self.calls}, self.capture_dir / (key + '.json'))
            operation['status'] = 'success'
        except Exception as exc:
            operation.update(status='failed', error=type(exc).__name__)
            raise
        finally:
            operations().append(operation)


def open_browser(capture_dir, factory=None, *, limit=5000, seconds=1800):
    if factory is None:
        if ACTIVE.get() and ACTIVE.get().get('offline'):
            raise RuntimeError('Offline NCS run requires an injected fixture browser')
        from common.driver_manager import initialize_driver
        factory = lambda: initialize_driver(download_dir=str(capture_dir / 'downloads'),
            headless=True, page_load_timeout_sec=20)
    return BrowserBudget(factory(), capture_dir, limit=limit, seconds=seconds)


def discover_existing(provider, scraper, state, driver=None, *, max_pages=100):
    scraper.require_permission()
    if provider == 'topgun_sports':
        links = scraper.collect_event_links(None, f'https://topgunstats.com/tournaments?state={state}&sport=2')
        links = links if isinstance(links, CollectedLinks) else CollectedLinks(links)
        links.held = []
        links.scopes = [state]
        return links
    url = f'https://www.playncs.com/fastpitch/Events?countryState=US-{state}'
    links = CollectedLinks()
    links.held, links.scopes = [], [state]
    seen, identities = set(), set()
    for page in range(max_pages):
        if url in seen:
            links.complete, links.error = False, 'NCS repeated pagination URL'
            break
        seen.add(url)
        soup = scraper._get_soup(driver, url, wait_time=12, wait_css='.media-body .h4 a, .alert')
        links.pages = page + 1
        anchors = soup.select('.media-body .h4 a[href]')
        if not anchors:
            if not scraper._page_has_no_events(str(soup)):
                raise ValueError('NCS listing has no event links or verified empty marker; inventory unknown')
            break
        added = 0
        for anchor in anchors:
            event_url = scraper._force_details_url(urljoin(url, anchor['href']))
            identity = scraper.get_event_identity(event_url)
            if identity in identities:
                continue
            identities.add(identity)
            links.append(event_url)
            scraper.discovery_revisions[event_url] = payload_revision(str(anchor.find_parent(class_='media-body') or anchor))
            added += 1
        if not added:
            links.complete, links.error = False, 'NCS repeated listing content'
            break
        next_node = soup.select_one('ul.pagination li.next:not(.disabled) a[href]')
        if not next_node:
            break
        url = scraper._preserve_base_query_params(urljoin(url, next_node['href']), url)
    else:
        links.complete, links.error = False, 'NCS listing page budget exhausted'
    return links
