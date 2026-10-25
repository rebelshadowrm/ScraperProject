"""Additive website facts and legacy projections from published softball data."""
from copy import deepcopy

from common.config import VALID_LEVELS


def export_fields(row, details):
    """Fill omissions without replacing valid cells or changing source evidence.

    Contact-name is the receiver's tournament director search fallback. Classes
    outside the legacy dropdown remain verbatim in structured division metadata.
    """
    row = dict(row)
    details = deepcopy(details)
    director = str(details.get('directorName') or '').strip()
    contact = str(row.get('Contact-name') or details.get('tournamentContactName') or '').strip()
    if not director and contact:
        details['directorName'] = contact
    if not row.get('Contact-name') and director:
        row['Contact-name'] = director
    canonical = {value.casefold(): value for value in VALID_LEVELS}
    levels = []
    for division in details.get('divisions') or []:
        level = canonical.get(str(division.get('competition_class') or '').strip().casefold())
        if level and level not in levels:
            levels.append(level)
    existing = {str(row.get(f'Competition-level.{i}') or '').casefold() for i in range(1, 10)}
    missing = iter(level for level in levels if level.casefold() not in existing)
    for i in range(1, 10):
        if not row.get(f'Competition-level.{i}'):
            level = next(missing, None)
            if level is None:
                break
            row[f'Competition-level.{i}'] = level
    return row, details
