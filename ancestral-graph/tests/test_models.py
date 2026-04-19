"""Tests for ancestral_graph.models — domain dataclasses."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from ancestral_graph.models import (
    Confidence,
    FamilyGroup,
    MigrationReport,
    NotableDetail,
    Person,
    PersonName,
    Relationship,
    Source,
    VitalEvent,
)


# ---------------------------------------------------------------------------
# Frozen value objects
# ---------------------------------------------------------------------------


class TestPersonName:
    def test_create_minimal(self):
        name = PersonName(display="John Smith")
        assert name.display == "John Smith"
        assert name.given is None
        assert name.surname is None
        assert name.suffix is None
        assert name.alternate_names == ()

    def test_create_full(self):
        name = PersonName(
            display="John Adam Smith Jr.",
            given="John Adam",
            surname="Smith",
            suffix="Jr.",
            alternate_names=("J.A. Smith", "Johnny Smith"),
        )
        assert name.given == "John Adam"
        assert name.surname == "Smith"
        assert name.suffix == "Jr."
        assert len(name.alternate_names) == 2

    def test_frozen(self):
        name = PersonName(display="John Smith")
        with pytest.raises(AttributeError):
            name.display = "Jane Smith"


class TestVitalEvent:
    def test_create_minimal(self):
        event = VitalEvent()
        assert event.date is None
        assert event.date_raw is None
        assert event.location is None

    def test_create_full(self):
        event = VitalEvent(
            date="1911-06-03",
            date_raw="3 June 1911",
            location="Marietta, Love County, Oklahoma, USA",
            city="Marietta",
            county="Love",
            state="Oklahoma",
            country="USA",
        )
        assert event.date == "1911-06-03"
        assert event.city == "Marietta"
        assert event.country == "USA"

    def test_frozen(self):
        event = VitalEvent(date="1911-06-03")
        with pytest.raises(AttributeError):
            event.date = "1912-01-01"


class TestNotableDetail:
    def test_create(self):
        detail = NotableDetail(text="Served in Civil War")
        assert detail.text == "Served in Civil War"
        assert detail.category is None
        assert detail.date_range is None

    def test_create_with_category(self):
        detail = NotableDetail(
            text="Served in Civil War",
            category="military",
            date_range="1861-1865",
        )
        assert detail.category == "military"

    def test_frozen(self):
        detail = NotableDetail(text="test")
        with pytest.raises(AttributeError):
            detail.text = "changed"


class TestSource:
    def test_create_minimal(self):
        source = Source(title="1880 Census")
        assert source.title == "1880 Census"
        assert source.url is None
        assert source.type is None
        assert source.extracted_at is None

    def test_create_full(self):
        source = Source(
            title="1880 Census",
            url="https://ancestry.com/record/123",
            type="census",
            extracted_at="2026-03-28T12:00:00Z",
        )
        assert source.type == "census"

    def test_frozen(self):
        source = Source(title="test")
        with pytest.raises(AttributeError):
            source.title = "changed"


# ---------------------------------------------------------------------------
# Confidence enum
# ---------------------------------------------------------------------------


class TestConfidence:
    def test_values(self):
        assert Confidence.CERTAIN.value == "certain"
        assert Confidence.PROBABLE.value == "probable"
        assert Confidence.POSSIBLE.value == "possible"
        assert Confidence.UNCERTAIN.value == "uncertain"

    def test_default_is_probable(self):
        person = Person(name=PersonName(display="Test"))
        assert person.confidence == Confidence.PROBABLE


# ---------------------------------------------------------------------------
# Mutable entities
# ---------------------------------------------------------------------------


class TestPerson:
    def test_create_minimal(self):
        person = Person(name=PersonName(display="John Smith"))
        assert person.name.display == "John Smith"
        assert person.id is not None  # auto-generated UUID
        assert person.is_living is False
        assert person.gender is None
        assert person.lineages == []
        assert person.notable_details == []
        assert person.sources == []
        assert person.confidence == Confidence.PROBABLE
        assert person.created_at is not None
        assert person.updated_at is not None

    def test_create_full(self):
        pid = str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        person = Person(
            id=pid,
            name=PersonName(
                display="Foy Clinton Testerman",
                given="Foy Clinton",
                surname="Testerman",
            ),
            ancestry_person_id="292540958478",
            family_search_id=None,
            birth=VitalEvent(date="1911-06-03", date_raw="3 June 1911"),
            death=VitalEvent(date="1978-11-15", date_raw="15 November 1978"),
            is_living=False,
            gender="male",
            lineages=["testerman_paternal"],
            generation_from_self=1,
            notable_details=[NotableDetail(text="WWII veteran", category="military")],
            sources=[Source(title="1940 Census")],
            confidence=Confidence.CERTAIN,
            notes="Grandfather",
            created_at=now,
            updated_at=now,
        )
        assert person.id == pid
        assert person.ancestry_person_id == "292540958478"
        assert person.generation_from_self == 1
        assert person.gender == "male"

    def test_mutable(self):
        person = Person(name=PersonName(display="John Smith"))
        person.lineages.append("smith_line")
        assert "smith_line" in person.lineages

    def test_auto_generated_id_is_unique(self):
        p1 = Person(name=PersonName(display="A"))
        p2 = Person(name=PersonName(display="B"))
        assert p1.id != p2.id

    def test_auto_generated_timestamps(self):
        person = Person(name=PersonName(display="Test"))
        assert person.created_at is not None
        assert person.updated_at is not None
        # Timestamps should be parseable ISO format
        datetime.fromisoformat(person.created_at)
        datetime.fromisoformat(person.updated_at)


class TestRelationship:
    def test_create_parent_child(self):
        rel = Relationship(
            type="parent_child",
            person1_id="parent-uuid",
            person2_id="child-uuid",
        )
        assert rel.type == "parent_child"
        assert rel.person1_id == "parent-uuid"
        assert rel.person2_id == "child-uuid"
        assert rel.id is not None
        assert rel.confidence == Confidence.PROBABLE

    def test_create_spouse(self):
        rel = Relationship(
            type="spouse",
            person1_id="spouse1-uuid",
            person2_id="spouse2-uuid",
            marriage_date="1935-06-15",
            marriage_location="Oklahoma City, Oklahoma, USA",
        )
        assert rel.type == "spouse"
        assert rel.marriage_date == "1935-06-15"

    def test_parent_type(self):
        rel = Relationship(
            type="parent_child",
            person1_id="parent-uuid",
            person2_id="child-uuid",
            parent_type="biological",
        )
        assert rel.parent_type == "biological"

    def test_mutable(self):
        rel = Relationship(
            type="parent_child",
            person1_id="a",
            person2_id="b",
        )
        rel.confidence = Confidence.CERTAIN
        assert rel.confidence == Confidence.CERTAIN


class TestFamilyGroup:
    def test_create_minimal(self):
        person = Person(name=PersonName(display="John Smith"))
        fg = FamilyGroup(person=person)
        assert fg.person is person
        assert fg.father is None
        assert fg.mother is None
        assert fg.spouses == ()
        assert fg.children == ()

    def test_create_full(self):
        person = Person(name=PersonName(display="Child"))
        father = Person(name=PersonName(display="Father"), gender="male")
        mother = Person(name=PersonName(display="Mother"), gender="female")
        spouse = Person(name=PersonName(display="Spouse"))
        child = Person(name=PersonName(display="Grandchild"))
        fg = FamilyGroup(
            person=person,
            father=father,
            mother=mother,
            spouses=(spouse,),
            children=(child,),
        )
        assert fg.father.name.display == "Father"
        assert fg.mother.name.display == "Mother"
        assert len(fg.spouses) == 1
        assert len(fg.children) == 1

    def test_frozen(self):
        person = Person(name=PersonName(display="Test"))
        fg = FamilyGroup(person=person)
        with pytest.raises(AttributeError):
            fg.father = Person(name=PersonName(display="New Father"))


class TestMigrationReport:
    def test_create_default(self):
        report = MigrationReport()
        assert report.total_persons_in_json == 0
        assert report.unique_persons_created == 0
        assert report.duplicates_merged == 0
        assert report.relationships_created == 0
        assert report.null_person_id_count == 0
        assert report.warnings == []
        assert report.line_summaries == {}

    def test_mutable(self):
        report = MigrationReport()
        report.unique_persons_created = 135
        report.warnings.append("Null personId for James D Testerman")
        report.line_summaries["line1"] = {"persons": 10, "relationships": 9}
        assert report.unique_persons_created == 135
        assert len(report.warnings) == 1
        assert "line1" in report.line_summaries
