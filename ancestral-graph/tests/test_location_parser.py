"""Tests for ancestral_graph.location_parser — location string parsing."""

from ancestral_graph.location_parser import parse_location


class TestFullUSLocations:
    """4-part US locations: city, county, state, country."""

    def test_city_county_state_country(self):
        result = parse_location("Marietta, Love County, Oklahoma, USA")
        assert result["city"] == "Marietta"
        assert result["county"] == "Love"
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"

    def test_another_full(self):
        result = parse_location("Seneca, Newton County, Missouri, USA")
        assert result["city"] == "Seneca"
        assert result["county"] == "Newton"
        assert result["state"] == "Missouri"
        assert result["country"] == "USA"


class TestCountyStateCountry:
    """3-part with county keyword: county, state, country."""

    def test_county_state_country(self):
        result = parse_location("Newton County, Missouri, USA")
        assert result["city"] is None
        assert result["county"] == "Newton"
        assert result["state"] == "Missouri"
        assert result["country"] == "USA"

    def test_another_county(self):
        result = parse_location("Love County, Oklahoma, USA")
        assert result["city"] is None
        assert result["county"] == "Love"
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"


class TestCityStateCountry:
    """3-part without county keyword: city, state, country."""

    def test_city_state_country(self):
        result = parse_location("Wittenberg, Saxony-Anhalt, Germany")
        assert result["city"] == "Wittenberg"
        assert result["county"] is None
        assert result["state"] == "Saxony-Anhalt"
        assert result["country"] == "Germany"

    def test_us_city_state_country(self):
        result = parse_location("Oklahoma City, Oklahoma, USA")
        assert result["city"] == "Oklahoma City"
        assert result["county"] is None
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"


class TestStateOnly:
    """Single US state name."""

    def test_north_carolina(self):
        result = parse_location("North Carolina")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] == "North Carolina"
        assert result["country"] == "USA"

    def test_oklahoma(self):
        result = parse_location("Oklahoma")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"

    def test_virginia(self):
        result = parse_location("Virginia")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] == "Virginia"
        assert result["country"] == "USA"


class TestCountryOnly:
    """Single known country."""

    def test_germany(self):
        result = parse_location("Germany")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] is None
        assert result["country"] == "Germany"

    def test_england(self):
        result = parse_location("England")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] is None
        assert result["country"] == "England"

    def test_usa(self):
        result = parse_location("USA")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] is None
        assert result["country"] == "USA"


class TestStateCountry:
    """2-part: state, country."""

    def test_state_country(self):
        result = parse_location("Oklahoma, USA")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"

    def test_foreign_state_country(self):
        result = parse_location("Saxony-Anhalt, Germany")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] == "Saxony-Anhalt"
        assert result["country"] == "Germany"


class TestEdgeCases:
    def test_empty_string(self):
        result = parse_location("")
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] is None
        assert result["country"] is None

    def test_none(self):
        result = parse_location(None)
        assert result["city"] is None
        assert result["county"] is None
        assert result["state"] is None
        assert result["country"] is None

    def test_whitespace_stripped(self):
        result = parse_location("  Marietta , Love County , Oklahoma , USA  ")
        assert result["city"] == "Marietta"
        assert result["county"] == "Love"
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"

    def test_united_states(self):
        """'United States' should normalize to USA."""
        result = parse_location("Oklahoma, United States")
        assert result["state"] == "Oklahoma"
        assert result["country"] == "USA"

    def test_unknown_single_token(self):
        """Unrecognized single value goes to city as fallback."""
        result = parse_location("SomePlace")
        assert result["city"] == "SomePlace"
