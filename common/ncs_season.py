"""NCS named month/day dates, anchored to an October–September season."""
from datetime import date, datetime
import re


def season_start(value):
    """Accept the first year or an explicit consecutive season pair."""
    if isinstance(value, bool):
        raise ValueError('NCS season must be a start year or consecutive year pair')
    match = re.fullmatch(r'(\d{4})(?:\s*[-/–]\s*(\d{4}))?', str(value).strip())
    if not match or not 1900 <= int(match[1]) <= 9997 or (match[2] and int(match[2]) != int(match[1]) + 1):
        raise ValueError('NCS season must be a start year or consecutive year pair')
    return int(match[1])


def resolve_dates(raw, *, collected_on=None, provider_season=None, override=None, calendar_year=None):
    collected_on = collected_on or date.today()
    basis = 'collection_season'
    start_year = collected_on.year if collected_on.month >= 10 else collected_on.year - 1
    if override is not None:
        start_year, basis = season_start(override), 'operator_season'
    if provider_season is not None:
        start_year, basis = season_start(provider_season), 'provider_season'
    text = re.sub(r'\s+', ' ', raw.replace(',', ' ').strip()).replace('–', '-').replace('—', '-')
    match = re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2})(?:\s+(\d{4}))?'
        r'(?:\s*-\s*(?:([A-Za-z]+)\s+)?(\d{1,2})(?:\s+(\d{4}))?)?', text)
    if not match:
        raise ValueError('NCS event date is missing or has an unsupported layout')
    def month(value):
        for fmt in ('%b', '%B'):
            try:
                return datetime.strptime(value, fmt).month
            except ValueError:
                pass
        raise ValueError('NCS date has an invalid month')
    m1, d1, y1, m2, d2, y2 = match.groups()
    m1, m2 = month(m1), month(m2) if m2 else month(match[1])
    d1, d2 = int(d1), int(d2 or d1)
    explicit = bool(y1 or y2)
    if y1 and y2:
        year1, year2 = int(y1), int(y2)
    elif y1:
        year1 = int(y1)
        year2 = year1 + (m2 < m1)
    elif y2:
        year2 = int(y2)
        year1 = year2 - (m2 < m1)
    elif calendar_year is not None and provider_season is None and override is None:
        year1 = int(calendar_year)
        year2 = year1 + (m2 < m1)
        basis = 'operator_supplied_year'
    else:
        year1 = start_year if m1 >= 10 else start_year + 1
        year2 = year1 + (m2 < m1)
    start, end = date(year1, m1, d1), date(year2, m2, d2)
    if end < start:
        raise ValueError('NCS event end precedes start in the selected season')
    metadata = dict(raw_label=raw, assumed=not explicit, inferred=not explicit,
        basis='source_explicit_year' if explicit else basis,
        season_start_year=(year1 if m1 >= 10 else year1 - 1) if explicit else start_year,
        start_year_inferred=not explicit or (not y1 and m2 < m1),
        end_year_inferred=not explicit or (not y2 and m2 < m1),
        start_year=year1, end_year=year2, year=year1, collected_on=collected_on.isoformat())
    return start, end, metadata
