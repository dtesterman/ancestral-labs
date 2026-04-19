"""Date normalization for genealogy date strings.

Handles all formats found in the Phase 1 extraction data:
full dates, year-only, approximate, month-year, Living, and qualifiers.
"""

from __future__ import annotations

import datetime
import re
from typing import Optional

_MONTHS_FULL = {
    "january": ("01", "January"),
    "february": ("02", "February"),
    "march": ("03", "March"),
    "april": ("04", "April"),
    "may": ("05", "May"),
    "june": ("06", "June"),
    "july": ("07", "July"),
    "august": ("08", "August"),
    "september": ("09", "September"),
    "october": ("10", "October"),
    "november": ("11", "November"),
    "december": ("12", "December"),
}

_MONTHS_ABBR = {
    "jan": "01",
    "feb": "02",
    "mar": "03",
    "apr": "04",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "aug": "08",
    "sep": "09",
    "oct": "10",
    "nov": "11",
    "dec": "12",
}

# Combine for lookup: lowercase key -> month number string
_MONTH_LOOKUP: dict[str, str] = {}
for _name, (_num, _) in _MONTHS_FULL.items():
    _MONTH_LOOKUP[_name] = _num
for _abbr, _num in _MONTHS_ABBR.items():
    _MONTH_LOOKUP[_abbr] = _num

# Approximate/qualifier prefixes (normalized form -> accepted variants)
_APPROX_PREFIXES = {
    "abt": {"abt", "about", "circa", "ca", "approx"},
    "est": {"est", "estimated"},
    "cal": {"cal", "calculated"},
    "bef": {"bef", "before"},
    "aft": {"aft", "after"},
}

# GEDCOM range patterns: BET <date> AND <date>, FROM <date> TO <date>
_RE_BET_AND = re.compile(r"^bet(?:ween)?\s+(.+?)\s+and\s+(.+)$", re.IGNORECASE)
_RE_FROM_TO = re.compile(r"^from\s+(.+?)\s+to\s+(.+)$", re.IGNORECASE)

# Reverse lookup: variant -> normalized prefix
_PREFIX_LOOKUP: dict[str, str] = {}
for _norm, _variants in _APPROX_PREFIXES.items():
    for _v in _variants:
        _PREFIX_LOOKUP[_v] = _norm

# Pattern: optional prefix, then day-month-year, month-year, or year
_RE_FULL_DATE = re.compile(r"^(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})$")
_RE_MONTH_YEAR = re.compile(r"^([A-Za-z]+)\s+(\d{4})$")
_RE_YEAR_ONLY = re.compile(r"^(\d{4})$")


def _resolve_month(token: str) -> Optional[str]:
    """Resolve a month name or abbreviation to a two-digit month number."""
    return _MONTH_LOOKUP.get(token.lower())


def _parse_core(text: str) -> Optional[str]:
    """Parse the core date (without prefix) into a normalized string.

    Returns:
        Normalized date string, or None if unparseable.
        - Full date: "YYYY-MM-DD"
        - Month-year: "YYYY-MM"
        - Year only: "YYYY"
    """
    # Full date: "3 June 1911" or "12 Sep 1845"
    m = _RE_FULL_DATE.match(text)
    if m:
        day, month_str, year = m.groups()
        month_num = _resolve_month(month_str)
        if month_num:
            try:
                datetime.date(int(year), int(month_num), int(day))
            except ValueError:
                return None
            return f"{year}-{month_num}-{int(day):02d}"

    # Month-year: "February 1880" or "Sep 1845"
    m = _RE_MONTH_YEAR.match(text)
    if m:
        month_str, year = m.groups()
        month_num = _resolve_month(month_str)
        if month_num:
            return f"{year}-{month_num}"

    # Year only: "1818"
    m = _RE_YEAR_ONLY.match(text)
    if m:
        return m.group(1)

    return None


def parse_date(raw: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """Normalize a genealogy date string.

    Args:
        raw: The raw date string from the source data.

    Returns:
        A tuple of (normalized_date, raw_date).
        - normalized_date is None for "Living", "Unknown", empty, or None input.
        - raw_date is always the original input (stripped if string).
    """
    if raw is None:
        return (None, None)

    stripped = raw.strip()
    if not stripped:
        return (None, "")

    # Preserve original for the raw return value
    original = stripped

    # Living / Unknown -> no normalized date
    if stripped.lower() in ("living", "unknown"):
        return (None, raw.strip())

    # GEDCOM range: BET <date> AND <date>
    m = _RE_BET_AND.match(stripped)
    if m:
        d1 = _parse_core(m.group(1).strip())
        d2 = _parse_core(m.group(2).strip())
        if d1 and d2:
            return (f"bet {d1} and {d2}", original)
        return (None, original)

    # GEDCOM range: FROM <date> TO <date>
    m = _RE_FROM_TO.match(stripped)
    if m:
        d1 = _parse_core(m.group(1).strip())
        d2 = _parse_core(m.group(2).strip())
        if d1 and d2:
            return (f"from {d1} to {d2}", original)
        return (None, original)

    # Check for qualifier prefix
    first_token = stripped.split()[0].lower()
    prefix = _PREFIX_LOOKUP.get(first_token)

    if prefix:
        # Remove the prefix and try to parse the rest
        remainder = stripped[len(stripped.split()[0]) :].strip()
        core = _parse_core(remainder)
        if core:
            return (f"{prefix} {core}", original)
        # Prefix + year only (e.g., "abt 1790")
        year_match = _RE_YEAR_ONLY.match(remainder)
        if year_match:
            return (f"{prefix} {remainder}", original)
        # Prefix but unparseable remainder
        return (None, original)

    # No prefix — parse directly
    core = _parse_core(stripped)
    if core:
        return (core, original)

    # Unrecognized format — return as-is
    return (None, original)
