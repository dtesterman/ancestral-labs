"""Location string parsing for genealogy data.

Parses comma-separated location strings into structured components:
{city, county, state, country}.
"""

from __future__ import annotations

import re
from typing import Optional

_US_STATES: set[str] = {
    "Alabama",
    "Alaska",
    "Arizona",
    "Arkansas",
    "California",
    "Colorado",
    "Connecticut",
    "Delaware",
    "Florida",
    "Georgia",
    "Hawaii",
    "Idaho",
    "Illinois",
    "Indiana",
    "Iowa",
    "Kansas",
    "Kentucky",
    "Louisiana",
    "Maine",
    "Maryland",
    "Massachusetts",
    "Michigan",
    "Minnesota",
    "Mississippi",
    "Missouri",
    "Montana",
    "Nebraska",
    "Nevada",
    "New Hampshire",
    "New Jersey",
    "New Mexico",
    "New York",
    "North Carolina",
    "North Dakota",
    "Ohio",
    "Oklahoma",
    "Oregon",
    "Pennsylvania",
    "Rhode Island",
    "South Carolina",
    "South Dakota",
    "Tennessee",
    "Texas",
    "Utah",
    "Vermont",
    "Virginia",
    "Washington",
    "West Virginia",
    "Wisconsin",
    "Wyoming",
    # Territories
    "District of Columbia",
    "Puerto Rico",
}

_KNOWN_COUNTRIES: set[str] = {
    "USA",
    "United States",
    "United States of America",
    "Canada",
    "England",
    "Scotland",
    "Ireland",
    "Wales",
    "Germany",
    "France",
    "Netherlands",
    "Sweden",
    "Norway",
    "Denmark",
    "Italy",
    "Spain",
    "Poland",
    "Switzerland",
    "Austria",
    "Mexico",
    "Australia",
}

# Normalized country names
_COUNTRY_NORMALIZE: dict[str, str] = {
    "united states": "USA",
    "united states of america": "USA",
}

_RE_COUNTY = re.compile(r"^(.+?)\s+County$", re.IGNORECASE)


def _is_us_state(text: str) -> bool:
    return text in _US_STATES


def _is_known_country(text: str) -> bool:
    return text in _KNOWN_COUNTRIES


def _normalize_country(text: str) -> str:
    return _COUNTRY_NORMALIZE.get(text.lower(), text)


def _has_county_keyword(text: str) -> bool:
    return bool(_RE_COUNTY.match(text))


def _extract_county_name(text: str) -> str:
    m = _RE_COUNTY.match(text)
    return m.group(1) if m else text


def _empty_result() -> dict[str, Optional[str]]:
    return {"city": None, "county": None, "state": None, "country": None}


def parse_location(raw: Optional[str]) -> dict[str, Optional[str]]:
    """Parse a comma-separated location string into structured components.

    Args:
        raw: Location string like "Marietta, Love County, Oklahoma, USA"

    Returns:
        Dict with keys: city, county, state, country. Missing parts are None.
    """
    if raw is None or not raw.strip():
        return _empty_result()

    parts = [p.strip() for p in raw.split(",")]
    parts = [p for p in parts if p]  # drop empty segments

    if not parts:
        return _empty_result()

    result = _empty_result()

    if len(parts) == 1:
        token = parts[0]
        if _is_us_state(token):
            result["state"] = token
            result["country"] = "USA"
        elif _is_known_country(token):
            result["country"] = _normalize_country(token)
        else:
            # Unknown single token — best guess is city
            result["city"] = token
        return result

    if len(parts) == 2:
        # state, country  OR  city, country  OR  county, state
        second = _normalize_country(parts[1])
        if _is_known_country(parts[1]):
            # First part is state or city
            if _is_us_state(parts[0]):
                result["state"] = parts[0]
            else:
                result["state"] = parts[0]
            result["country"] = second
        elif _is_us_state(parts[1]):
            result["city"] = parts[0]
            result["state"] = parts[1]
            result["country"] = "USA"
        else:
            result["city"] = parts[0]
            result["state"] = parts[1]
        return result

    if len(parts) == 3:
        # Could be: city, state, country  OR  county, state, country
        country = _normalize_country(parts[2])
        if _is_known_country(parts[2]):
            result["country"] = country
        else:
            result["country"] = parts[2]

        if _has_county_keyword(parts[0]):
            result["county"] = _extract_county_name(parts[0])
            result["state"] = parts[1]
        else:
            result["city"] = parts[0]
            result["state"] = parts[1]
        return result

    if len(parts) >= 4:
        # city, county, state, country
        country = _normalize_country(parts[-1])
        if _is_known_country(parts[-1]):
            result["country"] = country
        else:
            result["country"] = parts[-1]

        result["state"] = parts[-2]

        if _has_county_keyword(parts[-3]):
            result["county"] = _extract_county_name(parts[-3])
            # Everything before county is city
            city_parts = parts[:-3]
            if city_parts:
                result["city"] = ", ".join(city_parts)
        else:
            # No county keyword — second-to-last before state is ambiguous
            # Treat as: city, [extra], state, country
            result["city"] = ", ".join(parts[:-2])
        return result

    return result
