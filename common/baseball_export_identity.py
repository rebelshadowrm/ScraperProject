"""Secondary identity for incremental baseball Excel exports only."""

import re
from urllib.parse import parse_qs, urlsplit

from common.identity import normalize_url
from common.validation import parse_event_date


def _event_page(url):
    """Use published IDs on known detail routes, otherwise keep the full URL."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower().removeprefix("www.")
    if not host or parts.scheme not in ("http", "https"):
        return None
    if host in {"playncs.com", "grandslamtournaments.com", "game7baseball.com"}:
        match = re.fullmatch(r"/baseball/Events/Details/([1-9]\d*)(?:/[^/]*)?/?", parts.path)
        if match and not parts.query and not parts.fragment:
            return host, "details", match[1]
    if host.endswith(".leagueapps.com"):
        match = re.fullmatch(r"/tournaments/([1-9]\d*)(?:-[^/]*)?/?", parts.path)
        if match and not parts.query and not parts.fragment:
            return host, "tournament", match[1]
    if host == "perfectgame.org" and not parts.fragment:
        field = {"/Events/Default.aspx": "event", "/Schedule/GroupedEvents.aspx": "gid"}.get(parts.path)
        ids = parse_qs(parts.query, keep_blank_values=True).get(field, [])
        if len(ids) == 1 and re.fullmatch(r"[1-9]\d*", ids[0]):
            return host, field, ids[0]
    # Home pages do not identify a tournament. Preserve case, query and
    # fragment elsewhere (PST, for example, puts the event ID in a fragment).
    if parts.path.strip("/") or parts.query or parts.fragment:
        return normalize_url(url)
    return None


def _occurrence(payload):
    if not isinstance(payload, dict):
        return None
    url = payload.get("Website-url")
    start = parse_event_date(payload.get("Start-date"))
    if not start or not isinstance(url, str):
        return None
    try:
        page = _event_page(url.strip())
    except ValueError:  # Malformed historical URL
        return None
    # Annual events can reuse a page. A correction within one season can
    # change the title, venue and even the weekend.
    return (start.year, page) if page else None


class BaseballExportIndex:
    """Map a provider's resolved pages to the original ledger keys, never rekeying them."""

    def __init__(self, scraper, events):
        self.owners = {}
        provider = type(scraper).__name__
        for key, entry in events.items():
            if entry.get("sport", "baseball") != "baseball":
                continue
            source = entry.get("scraper") or key.partition("|")[0]
            if source != provider or entry.get("export_status") not in ("exported", "pending"):
                continue
            self.claim(key, entry.get("event_data"))

    def claim(self, key, payload):
        """Return a prior owner, or reserve this page for the current batch."""
        occurrence = _occurrence(payload)
        if occurrence is None:
            return None
        owner = self.owners.setdefault(occurrence, key)
        return owner if owner != key else None
