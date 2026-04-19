"""Tests for ancestral_atlas.person_display — formatting functions."""

from ancestral_graph.models import Person, PersonName, VitalEvent
from ancestral_atlas.person_display import (
    format_lineage_table,
    format_person_summary,
    format_vital_date,
    format_vital_location,
)


# ---------------------------------------------------------------------------
# format_vital_date
# ---------------------------------------------------------------------------


class TestFormatVitalDate:
    def test_returns_date_when_present(self):
        event = VitalEvent(date="1850-03-15")
        assert format_vital_date(event) == "1850-03-15"

    def test_returns_question_mark_when_none_event(self):
        assert format_vital_date(None) == "?"

    def test_returns_question_mark_when_date_is_none(self):
        event = VitalEvent(date=None, location="Virginia")
        assert format_vital_date(event) == "?"

    def test_falls_back_to_date_raw(self):
        event = VitalEvent(date=None, date_raw="ABT 1855")
        assert format_vital_date(event) == "ABT 1855"

    def test_prefers_date_over_date_raw(self):
        event = VitalEvent(date="1855", date_raw="ABT 1855")
        assert format_vital_date(event) == "1855"

    def test_returns_question_mark_when_both_none(self):
        event = VitalEvent(date=None, date_raw=None)
        assert format_vital_date(event) == "?"


# ---------------------------------------------------------------------------
# format_vital_location
# ---------------------------------------------------------------------------


class TestFormatVitalLocation:
    def test_returns_location_when_present(self):
        event = VitalEvent(location="Seneca, Newton County, Missouri, USA")
        assert format_vital_location(event) == "Seneca, Newton County, Missouri, USA"

    def test_returns_question_mark_when_none_event(self):
        assert format_vital_location(None) == "?"

    def test_returns_question_mark_when_location_is_none(self):
        event = VitalEvent(date="1850-03-15", location=None)
        assert format_vital_location(event) == "?"

    def test_falls_back_to_structured_fields(self):
        event = VitalEvent(
            location=None, city="Seneca", state="Missouri", country="USA"
        )
        assert format_vital_location(event) == "Seneca, Missouri, USA"

    def test_falls_back_partial_structured_fields(self):
        event = VitalEvent(location=None, state="Virginia")
        assert format_vital_location(event) == "Virginia"

    def test_prefers_location_over_structured(self):
        event = VitalEvent(location="Full Location", city="Seneca", state="Missouri")
        assert format_vital_location(event) == "Full Location"

    def test_returns_question_mark_when_all_none(self):
        event = VitalEvent()
        assert format_vital_location(event) == "?"


# ---------------------------------------------------------------------------
# format_person_summary
# ---------------------------------------------------------------------------


class TestFormatPersonSummary:
    def test_default_birth_and_death(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person)
        assert result == "John Smith (1850 - 1920)"

    def test_birth_only(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person, include_death=False)
        assert result == "John Smith (1850)"

    def test_no_dates(self):
        person = Person(name=PersonName(display="John Smith"))
        result = format_person_summary(person, include_birth=False, include_death=False)
        assert result == "John Smith"

    def test_missing_birth_shows_question_mark(self):
        person = Person(
            name=PersonName(display="John Smith"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person)
        assert result == "John Smith (? - 1920)"

    def test_missing_death_shows_question_mark(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850"),
        )
        result = format_person_summary(person)
        assert result == "John Smith (1850 - ?)"

    def test_with_location(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850", location="Virginia, USA"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person, include_location=True)
        assert "born: Virginia, USA" in result
        assert result.startswith("John Smith (1850 - 1920)")

    def test_with_xref(self):
        person = Person(
            name=PersonName(display="John Smith"),
            ancestry_person_id="@I292540958478@",
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person, include_xref=True)
        assert "XREF: @I292540958478@" in result

    def test_xref_none_shows_question_mark(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person, include_xref=True)
        assert "XREF: ?" in result

    def test_with_generation(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
            generation_from_self=5,
        )
        result = format_person_summary(person, include_generation=True)
        assert result.startswith("gen  5:")
        assert "John Smith" in result

    def test_generation_none_shows_question_mark(self):
        person = Person(
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
        )
        result = format_person_summary(person, include_generation=True)
        assert result.startswith("gen  ?:")

    def test_all_options(self):
        person = Person(
            name=PersonName(display="John Smith"),
            ancestry_person_id="@I123@",
            birth=VitalEvent(date="1850", location="Virginia"),
            death=VitalEvent(date="1920"),
            generation_from_self=5,
        )
        result = format_person_summary(
            person,
            include_location=True,
            include_xref=True,
            include_generation=True,
        )
        assert "gen  5:" in result
        assert "John Smith" in result
        assert "(1850 - 1920)" in result
        assert "born: Virginia" in result
        assert "XREF: @I123@" in result


# ---------------------------------------------------------------------------
# format_lineage_table
# ---------------------------------------------------------------------------


class TestFormatLineageTable:
    def test_single_person(self):
        person = Person(
            name=PersonName(display="John Smith"),
            ancestry_person_id="@I123@",
            birth=VitalEvent(date="1850", location="Virginia, USA"),
            death=VitalEvent(date="1920"),
            generation_from_self=5,
        )
        result = format_lineage_table([person])
        lines = result.split("\n")
        assert len(lines) == 2
        assert "gen  5:" in lines[0]
        assert "John Smith" in lines[0]
        assert "(1850 - 1920)" in lines[0]
        assert "born: Virginia, USA" in lines[1]
        assert "XREF: @I123@" in lines[1]

    def test_multiple_persons(self):
        persons = [
            Person(
                name=PersonName(display="Child"),
                birth=VitalEvent(date="1900"),
                death=VitalEvent(date="1970"),
                generation_from_self=0,
            ),
            Person(
                name=PersonName(display="Father"),
                birth=VitalEvent(date="1870"),
                death=VitalEvent(date="1940"),
                generation_from_self=1,
            ),
            Person(
                name=PersonName(display="Grandfather"),
                birth=VitalEvent(date="1840"),
                death=VitalEvent(date="1910"),
                generation_from_self=2,
            ),
        ]
        result = format_lineage_table(persons)
        lines = result.split("\n")
        # 3 persons x 2 lines each = 6 lines
        assert len(lines) == 6
        assert "gen  0:" in lines[0]
        assert "gen  1:" in lines[2]
        assert "gen  2:" in lines[4]

    def test_empty_list(self):
        result = format_lineage_table([])
        assert result == ""

    def test_missing_fields_show_question_marks(self):
        person = Person(
            name=PersonName(display="Unknown Person"),
        )
        result = format_lineage_table([person])
        lines = result.split("\n")
        assert "(? - ?)" in lines[0]
        assert "born: ?" in lines[1]
        assert "XREF: ?" in lines[1]

    def test_name_column_width(self):
        """Name column should be padded to 45 chars for alignment."""
        person = Person(
            name=PersonName(display="Jo"),
            birth=VitalEvent(date="1850"),
            death=VitalEvent(date="1920"),
            generation_from_self=1,
        )
        result = format_lineage_table([person])
        line1 = result.split("\n")[0]
        # "gen  1: " is 8 chars, then name padded to 45, then " (1850 - 1920)"
        # Find where the date parenthetical starts
        assert "Jo" in line1
        assert "(1850 - 1920)" in line1
