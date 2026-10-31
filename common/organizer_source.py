"""Bounded public HTTPS reads and deterministic, page-specific extraction.

Connections pin a validated public DNS address while TLS checks the original
hostname. Redirects require explicit planned URLs; cookies/proxies are unused.
"""
import http.client
from html import escape
import ipaddress
import json
import re
import socket
import ssl
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
from common.organizer_contract import digest, public_url, validate_value

AGENT = 'ScraperProject-Organizer/1.0'


class SourceFailure(RuntimeError):
    def __init__(self, reason, retry_after=0):
        super().__init__(reason)
        self.retry_after = retry_after


def blocked_html(body):
    """Challenge text is distinct from an ordinary site's CAPTCHA asset URLs.

    No challenge is solved, form submitted or protected page bypassed.
    """
    soup = BeautifulSoup(body[:20000], 'html.parser')
    for node in soup(['script', 'style', 'noscript']):
        node.decompose()
    visible = ' '.join(soup.get_text(' ', strip=True).lower().split())
    return any(marker in visible for marker in ('verify you are human', 'verify that you are human',
               'just a moment', 'complete the captcha', 'please solve the captcha')) or 'cf-chl-' in body[:10000].lower()


def retry_after(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        try:
            return max(0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0


def public_addresses(host):
    addresses = sorted({r[4][0] for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise SourceFailure('Private/reserved source address rejected')
    return addresses


class Fetcher:
    def __init__(self, store, *, request_budget=12, byte_budget=4_000_000, seconds=90,
                 domain_delay=1.0, request=None):
        self.store = store
        self.request_budget, self.byte_budget = request_budget, byte_budget
        self.deadline = time.monotonic() + seconds
        self.domain_delay = max(1.0, domain_delay)
        self.request = request or self._request
        self.metrics = dict(requests=0, pages=0, robots=0, not_modified=0, bytes=0, cache_hits=0)
        self.last_domain = {}
        self.robots = {}
        self.checked = {}
        self.cooldown = {}
        self._read_limit = 1_000_000

    def _request(self, url, headers, timeout):
        parsed = public_url(url)
        addresses = public_addresses(parsed.hostname)
        connection = http.client.HTTPSConnection(parsed.hostname, timeout=timeout, context=ssl.create_default_context())
        # HTTPSConnection uses the original hostname for TLS SNI and certificate
        # verification; only its socket connection is pinned to the checked IP.
        connection._create_connection = lambda _address, timeout, source_address=None: socket.create_connection(
            (addresses[0], 443), timeout, source_address)
        try:
            path = parsed.path or '/'
            if parsed.query:
                path += '?' + parsed.query
            connection.request('GET', path, headers=headers)
            response = connection.getresponse()
            body = bytearray()
            while True:
                if time.monotonic() >= self.deadline:
                    raise SourceFailure('Run time budget exhausted')
                chunk = response.read(16384)
                self.metrics['bytes'] += len(chunk)
                if len(body) + len(chunk) > self._read_limit or self.metrics['bytes'] > self.byte_budget:
                    raise SourceFailure('Source byte budget exhausted')
                if not chunk:
                    break
                body.extend(chunk)
            return response.status, dict((k.lower(), v) for k, v in response.getheaders()), bytes(body)
        finally:
            connection.close()

    def read(self, url, headers=None, *, byte_limit=1_000_000):
        if type(byte_limit) is not int or not 1 <= byte_limit <= 8_000_000:
            raise ValueError('Page byte limit must be between one byte and 8 MB')
        host = public_url(url).hostname
        if time.time() < self.cooldown.get(host, 0):
            raise SourceFailure('Domain Retry-After cooldown', self.cooldown[host] - time.time())
        if self.metrics['requests'] >= self.request_budget:
            raise SourceFailure('Request budget exhausted')
        wait = self.last_domain.get(host, 0) + self.domain_delay - time.monotonic()
        if time.monotonic() + max(0, wait) >= self.deadline:
            raise SourceFailure('Run time budget exhausted')
        if wait > 0:
            time.sleep(wait)
        self.metrics['requests'] += 1
        self.last_domain[host] = time.monotonic()
        self._read_limit = byte_limit
        bytes_before = self.metrics['bytes']
        try:
            status, response_headers, body = self.request(url, {'User-Agent': AGENT,
                'Accept': 'text/html,text/plain', 'Accept-Encoding': 'identity', **(headers or {})},
                min(10, max(0.1, self.deadline - time.monotonic())))
        except (OSError, http.client.HTTPException) as exc:
            raise SourceFailure('Source transport failure: ' + type(exc).__name__) from exc
        if self.metrics['bytes'] == bytes_before:
            self.metrics['bytes'] += len(body)
        if len(body) > byte_limit or self.metrics['bytes'] > self.byte_budget:
            raise SourceFailure('Source byte budget exhausted')
        if status in (429, 503) or status>=500 and response_headers.get('retry-after'):
            delay = max(60, retry_after(response_headers.get('retry-after')))
            self.cooldown[host] = time.time() + delay
            raise SourceFailure('Source throttled: ' + str(status), delay)
        return status, response_headers, body

    def allowed(self, url):
        parsed = public_url(url)
        origin = 'https://' + parsed.hostname
        if origin not in self.robots:
            robots_url=origin+'/robots.txt'
            hosts={parsed.hostname,parsed.hostname.removeprefix('www.'),'www.'+parsed.hostname.removeprefix('www.')}
            for attempt in range(3):
                before=self.metrics['requests']
                try:status,headers,data=self.read(robots_url,byte_limit=500_000)
                finally:self.metrics['robots']+=self.metrics['requests']-before
                if status not in (301,302,303,307,308):break
                target=urljoin(robots_url,headers.get('location',''))
                public_url(target,hosts)
                # Canonical www/apex redirects share the same pacing budget.
                next_host=urlsplit(target).hostname
                self.last_domain[next_host]=max(self.last_domain.get(next_host,0),self.last_domain.get(urlsplit(robots_url).hostname,0))
                robots_url=target
            else:raise SourceFailure('Robots redirect budget exhausted')
            if status == 404:
                self.robots[origin] = None
            elif status == 200:
                if re.search(br'<(?:!doctype|html|head|body)\b',data[:1024],re.I):
                    raise SourceFailure('Robots policy returned HTML; no source fetch permitted')
                policy = RobotFileParser()
                policy.parse(data.decode('utf-8', errors='replace').splitlines())
                self.robots[origin] = policy
                self.domain_delay = max(self.domain_delay, policy.crawl_delay(AGENT) or 0,
                                        policy.crawl_delay('*') or 0)
                rate = policy.request_rate(AGENT) or policy.request_rate('*')
                if rate:
                    self.domain_delay = max(self.domain_delay, rate.seconds / rate.requests)
            else:
                raise SourceFailure('Robots policy unavailable: ' + str(status))
        policy = self.robots[origin]
        if policy and not policy.can_fetch(AGENT, url):
            raise SourceFailure('Robots disallows planned page')

    def page(self, url, allowed_urls, *, byte_limit=1_000_000, redirect_hosts=None, json_html=False):
        if type(byte_limit) is not int or not 1 <= byte_limit <= 8_000_000:
            raise ValueError('Page byte limit must be between one byte and 8 MB')
        if url in self.checked:
            if len(self.checked[url][1].encode('utf-8')) > byte_limit:
                raise SourceFailure('Cached source exceeds recipe page byte limit')
            self.metrics['cache_hits'] += 1
            return self.checked[url]
        original = url
        conditional_retry=False
        for _ in range(3):
            if url not in allowed_urls:
                if not redirect_hosts:
                    raise SourceFailure('Redirect requires an explicitly planned public page')
                public_url(url, redirect_hosts)
            self.allowed(url)
            cached = self.store.cache_get(url)
            headers = {}
            if cached:
                if cached['etag']:
                    headers['If-None-Match'] = cached['etag']
                if cached['modified']:
                    headers['If-Modified-Since'] = cached['modified']
            self.metrics['pages'] += 1
            status, response_headers, data = self.read(url, headers, byte_limit=byte_limit)
            if (headers and status in (500,502,504) and not conditional_retry
                    and not response_headers.get('retry-after')):
                # Some otherwise ordinary sites fail only conditional requests.
                # One actual full read uses the same URL, access checks, domain
                # pacing and budgets. Never retry a denial or Retry-After here.
                conditional_retry=True
                self.metrics['conditional_retries']=self.metrics.get('conditional_retries',0)+1
                self.metrics['pages']+=1
                status,response_headers,data=self.read(url,{},byte_limit=byte_limit)
            if status in (301, 302, 303, 307, 308):
                url = urljoin(url, response_headers.get('location', ''))
                public_url(url)
                continue
            if status == 304 and cached:
                self.metrics['not_modified'] += 1
                body = cached['body']
                self.store.cache_put(url, body, cached['etag'], cached['modified'])
            elif status == 200:
                content_type=response_headers.get('content-type', '').split(';',1)[0].strip().lower()
                expected = content_type in {'application/json','application/javascript','text/javascript'} if json_html else 'html' in content_type
                if (not expected
                        or response_headers.get('content-encoding', 'identity') != 'identity'):
                    raise SourceFailure('Expected uncompressed source '+('JSON data' if json_html else 'HTML'))
                body = data.decode('utf-8', errors='replace')
                if (not json_html and '<' not in body) or blocked_html(body):
                    raise SourceFailure('Source blocked or malformed; no bypass attempted')
                self.store.cache_put(url, body, response_headers.get('etag'), response_headers.get('last-modified'))
            else:
                raise SourceFailure('Source unavailable: ' + str(status))
            if len(body.encode('utf-8')) > byte_limit:
                raise SourceFailure('Cached source exceeds recipe page byte limit')
            self.checked[original] = self.checked[url] = (url, body)
            return url, body
        raise SourceFailure('Redirect budget exhausted')


def source_html(page, body):
    """Read one declared HTML/link string from public JSON; never execute code."""
    document=page.get('json_html')
    if not document:
        return body
    try:
        if len(body.encode('utf-8'))>500_000:
            raise ValueError('JSON document exceeds extraction limit')
        assignment,separator,encoded=body.partition('=')
        if not separator or assignment.strip()!=document['assignment']:
            raise ValueError('JSON assignment changed')
        value=json.loads(encoded.strip().removesuffix(';'))
        for part in document['path']:
            if not (isinstance(value,dict) and isinstance(part,str) or isinstance(value,list) and type(part) is int):
                raise ValueError('JSON data path changed')
            value=value[part]
        if not isinstance(value,str) or not value.strip() or len(value.encode('utf-8'))>50_000:
            raise ValueError('JSON HTML fragment is empty or exceeds extraction limit')
        if document.get('format')=='link':
            public_url(value)
            if len(value)>2000:
                raise ValueError('JSON link exceeds URL limit')
            value='<a href="'+escape(value,quote=True)+'">Official account</a>'
        return '<html><main id="source-fragment">'+value+'</main></html>'
    except (ValueError,KeyError,IndexError,TypeError,RecursionError) as exc:
        raise SourceFailure('JSON source recipe requires review; no value removed') from exc


def extract_page(page, body, recipe):
    soup = BeautifulSoup(source_html(page,body), 'html.parser')
    for node in soup(['script', 'style', 'noscript', 'template']):
        node.decompose()
    facts, missing = {}, []
    if not soup.find(['html', 'body', 'main']):
        raise SourceFailure('Malformed source document')
    for field, rule in page['rules'].items():
        nodes = soup.select(rule['selector'])
        if not nodes:
            missing.append(field)
            continue
        values = []
        for node in nodes:
            raw = node.get(rule['attribute'], '') if rule.get('attribute') else node.get_text('\n' if 'text_line' in rule else ' ', strip=True)
            if 'text_line' in rule:
                lines=[line.strip() for line in raw.splitlines() if line.strip()]
                raw=lines[rule['text_line']] if len(lines)>rule['text_line'] else ''
            prefix = rule.get('strip_prefix', '')
            if prefix:
                if not raw.startswith(prefix):
                    continue
                raw = raw[len(prefix):]
            value = ' '.join(raw.split())
            if 'text_between' in rule:
                start,end=rule['text_between']['start'],rule['text_between']['end']
                if value.count(start)!=1:
                    continue
                value=value[value.index(start):]
                if value.count(end)!=1:
                    continue
                value=value[:value.index(end)].strip()
            if rule.get('text_sentences'):
                value = ' '.join(re.split(r'(?<=[.!?])\s+', value)[:rule['text_sentences']])
            if value and value not in values:
                values.append(value)
        if len(values) != 1:
            missing.append(field)
            continue
        if any(term.casefold() not in values[0].casefold() for term in rule.get('required_text', [])):
            missing.append(field)
            continue
        try:
            value = values[0]
            if 'extract_literal' in rule:
                literal=rule['extract_literal']
                if not re.search(r'(?<!\w)'+re.escape(literal)+r'(?!\w)',value,flags=0 if len(literal)<=2 else re.I):
                    missing.append(field)
                    continue
                value=literal
            value = validate_value(field, value)
        except ValueError:
            missing.append(field)
            continue
        facts[field] = dict(value=value, source_url=page['url'], recipe=recipe,
                           digest=digest(value), evidence=value[:400], role='organization_general')
    if missing:
        # Do not deliver partial "success" when a maintained selector disappears.
        raise SourceFailure('Recipe requires review; missing/ambiguous/invalid: ' + ','.join(missing))
    return facts
