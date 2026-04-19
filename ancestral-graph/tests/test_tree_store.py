"""Tests for ancestral_graph.tree_store — SQLite persistence layer."""

import pytest

from ancestral_graph.models import (
    Confidence,
    FamilyGroup,
    NotableDetail,
    Person,
    PersonName,
    Relationship,
    Source,
    VitalEvent,
)
from ancestral_graph.exceptions import (
    DuplicatePersonError,
    DuplicateRelationshipError,
    PersonNotFoundError,
)
from ancestral_graph.tree_store import TreeStore


@pytest.fixture
def store():
    """In-memory TreeStore for testing."""
    return TreeStore(":memory:")


@pytest.fixture
def populated_store(store):
    """Store with a small family: grandparent -> parent -> child."""
    grandparent = Person(
        id="gp-1",
        name=PersonName(display="Foy Testerman", given="Foy", surname="Testerman"),
        ancestry_person_id="292540958478",
        birth=VitalEvent(date="1911-06-03", date_raw="3 June 1911", state="Oklahoma"),
        death=VitalEvent(date="1978-11-15"),
        gender="male",
        lineages=["testerman_paternal"],
        generation_from_self=2,
    )
    parent = Person(
        id="p-1",
        name=PersonName(display="Jimmy Testerman", given="Jimmy", surname="Testerman"),
        gender="male",
        lineages=["testerman_paternal"],
        generation_from_self=1,
    )
    child = Person(
        id="c-1",
        name=PersonName(
            display="Darrell Testerman", given="Darrell", surname="Testerman"
        ),
        gender="male",
        lineages=["testerman_paternal"],
        generation_from_self=0,
    )
    spouse = Person(
        id="sp-1",
        name=PersonName(display="Mary Testerman", given="Mary", surname="Smith"),
        gender="female",
        lineages=["testerman_paternal"],
    )
    store.add_person(grandparent)
    store.add_person(parent)
    store.add_person(child)
    store.add_person(spouse)

    store.add_relationship(
        Relationship(
            id="rel-1",
            type="parent_child",
            person1_id="gp-1",
            person2_id="p-1",
        )
    )
    store.add_relationship(
        Relationship(
            id="rel-2",
            type="parent_child",
            person1_id="p-1",
            person2_id="c-1",
        )
    )
    store.add_relationship(
        Relationship(
            id="rel-3",
            type="spouse",
            person1_id="p-1",
            person2_id="sp-1",
            marriage_date="1970-06-15",
        )
    )
    return store


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


class TestSchema:
    def test_schema_created_on_init(self, store):
        stats = store.get_stats()
        assert stats["person_count"] == 0
        assert stats["relationship_count"] == 0

    def test_schema_idempotent(self):
        """Creating TreeStore twice on same db should not error."""
        store1 = TreeStore(":memory:")
        # Simulate re-init on same connection
        store1._init_schema()
        stats = store1.get_stats()
        assert stats["person_count"] == 0


# ---------------------------------------------------------------------------
# Person CRUD
# ---------------------------------------------------------------------------


class TestAddPerson:
    def test_add_and_get(self, store):
        person = Person(
            id="test-1",
            name=PersonName(display="John Smith", given="John", surname="Smith"),
            ancestry_person_id="12345",
            birth=VitalEvent(date="1800-01-01"),
            lineages=["smith_line"],
            generation_from_self=3,
        )
        store.add_person(person)
        retrieved = store.get_person("test-1")
        assert retrieved.id == "test-1"
        assert retrieved.name.display == "John Smith"
        assert retrieved.name.given == "John"
        assert retrieved.name.surname == "Smith"
        assert retrieved.ancestry_person_id == "12345"
        assert retrieved.birth.date == "1800-01-01"
        assert retrieved.lineages == ["smith_line"]
        assert retrieved.generation_from_self == 3
        assert retrieved.confidence == Confidence.PROBABLE

    def test_add_duplicate_id_raises(self, store):
        person = Person(id="dup-1", name=PersonName(display="A"))
        store.add_person(person)
        with pytest.raises(DuplicatePersonError):
            store.add_person(Person(id="dup-1", name=PersonName(display="B")))

    def test_add_duplicate_ancestry_id_raises(self, store):
        store.add_person(
            Person(id="a1", name=PersonName(display="A"), ancestry_person_id="ANC-1")
        )
        with pytest.raises(DuplicatePersonError):
            store.add_person(
                Person(
                    id="a2", name=PersonName(display="B"), ancestry_person_id="ANC-1"
                )
            )

    def test_add_populates_person_lineages(self, store):
        person = Person(
            id="lin-1",
            name=PersonName(display="Test"),
            lineages=["line_a", "line_b"],
        )
        store.add_person(person)
        retrieved = store.get_person("lin-1")
        assert set(retrieved.lineages) == {"line_a", "line_b"}


class TestGetPerson:
    def test_get_nonexistent_returns_none(self, store):
        assert store.get_person("nonexistent") is None

    def test_get_by_ancestry_id(self, populated_store):
        person = populated_store.get_person_by_ancestry_id("292540958478")
        assert person is not None
        assert person.id == "gp-1"
        assert person.name.display == "Foy Testerman"

    def test_get_by_ancestry_id_nonexistent(self, store):
        assert store.get_person_by_ancestry_id("nonexistent") is None


class TestUpdatePerson:
    def test_update_fields(self, store):
        person = Person(id="u-1", name=PersonName(display="John"))
        store.add_person(person)

        person.notes = "Updated notes"
        person.confidence = Confidence.CERTAIN
        store.update_person(person)

        retrieved = store.get_person("u-1")
        assert retrieved.notes == "Updated notes"
        assert retrieved.confidence == Confidence.CERTAIN

    def test_update_nonexistent_raises(self, store):
        person = Person(id="ghost", name=PersonName(display="Ghost"))
        with pytest.raises(PersonNotFoundError):
            store.update_person(person)


class TestMergePerson:
    def test_merge_fills_nulls(self, store):
        """Merge should fill in fields that were None on the existing record."""
        store.add_person(
            Person(
                id="m-1",
                name=PersonName(display="John Smith"),
                lineages=["line_a"],
            )
        )
        new_data = Person(
            id="ignored",
            name=PersonName(display="John Smith"),
            birth=VitalEvent(date="1800-01-01"),
            gender="male",
            lineages=["line_b"],
            notable_details=[NotableDetail(text="Farmer", category="occupation")],
            sources=[Source(title="1880 Census")],
        )
        store.merge_person("m-1", new_data)

        merged = store.get_person("m-1")
        assert merged.birth.date == "1800-01-01"
        assert merged.gender == "male"
        assert set(merged.lineages) == {"line_a", "line_b"}
        assert len(merged.notable_details) == 1
        assert len(merged.sources) == 1

    def test_merge_last_write_wins(self, store):
        """When both have non-null values, newer data wins."""
        store.add_person(
            Person(
                id="m-2",
                name=PersonName(display="John Smith"),
                gender="male",
                birth=VitalEvent(date="1800-01-01"),
            )
        )
        new_data = Person(
            id="ignored",
            name=PersonName(display="John A. Smith"),
            birth=VitalEvent(date="1800-03-15"),
        )
        store.merge_person("m-2", new_data)

        merged = store.get_person("m-2")
        assert merged.name.display == "John A. Smith"
        assert merged.birth.date == "1800-03-15"
        # gender was not in new_data, so existing value stays
        assert merged.gender == "male"

    def test_merge_appends_lineages(self, store):
        store.add_person(
            Person(
                id="m-3",
                name=PersonName(display="Test"),
                lineages=["a", "b"],
            )
        )
        new_data = Person(
            id="ignored",
            name=PersonName(display="Test"),
            lineages=["b", "c"],
        )
        store.merge_person("m-3", new_data)

        merged = store.get_person("m-3")
        assert set(merged.lineages) == {"a", "b", "c"}

    def test_merge_appends_sources(self, store):
        s1 = Source(title="Source A")
        s2 = Source(title="Source B")
        store.add_person(
            Person(
                id="m-4",
                name=PersonName(display="Test"),
                sources=[s1],
            )
        )
        new_data = Person(
            id="ignored",
            name=PersonName(display="Test"),
            sources=[s2],
        )
        store.merge_person("m-4", new_data)

        merged = store.get_person("m-4")
        titles = {s.title for s in merged.sources}
        assert titles == {"Source A", "Source B"}

    def test_merge_appends_notable_details(self, store):
        d1 = NotableDetail(text="Farmer")
        d2 = NotableDetail(text="Veteran")
        store.add_person(
            Person(
                id="m-5",
                name=PersonName(display="Test"),
                notable_details=[d1],
            )
        )
        new_data = Person(
            id="ignored",
            name=PersonName(display="Test"),
            notable_details=[d2],
        )
        store.merge_person("m-5", new_data)

        merged = store.get_person("m-5")
        texts = {d.text for d in merged.notable_details}
        assert texts == {"Farmer", "Veteran"}

    def test_merge_nonexistent_raises(self, store):
        with pytest.raises(PersonNotFoundError):
            store.merge_person("ghost", Person(id="x", name=PersonName(display="X")))

    def test_merge_updates_person_lineages_table(self, store):
        store.add_person(
            Person(
                id="m-6",
                name=PersonName(display="Test"),
                lineages=["a"],
            )
        )
        store.merge_person(
            "m-6",
            Person(
                id="ignored",
                name=PersonName(display="Test"),
                lineages=["b"],
            ),
        )
        # Verify via find_persons with lineage filter
        results = store.find_persons(lineage="b")
        assert any(p.id == "m-6" for p in results)


# ---------------------------------------------------------------------------
# Find queries
# ---------------------------------------------------------------------------


class TestFindPersons:
    def test_find_by_surname(self, populated_store):
        results = populated_store.find_persons(surname="Testerman")
        assert len(results) == 3  # grandparent, parent, child

    def test_find_by_lineage(self, populated_store):
        results = populated_store.find_persons(lineage="testerman_paternal")
        assert len(results) == 4  # all four

    def test_find_by_generation_range(self, populated_store):
        results = populated_store.find_persons(generation_range=(0, 1))
        assert len(results) == 2  # child (0) and parent (1)

    def test_find_by_name_search(self, populated_store):
        results = populated_store.find_persons(name_search="Foy")
        assert len(results) == 1
        assert results[0].id == "gp-1"

    def test_find_combined_filters(self, populated_store):
        results = populated_store.find_persons(
            surname="Testerman", generation_range=(0, 0)
        )
        assert len(results) == 1
        assert results[0].id == "c-1"

    def test_find_no_results(self, populated_store):
        results = populated_store.find_persons(surname="Nonexistent")
        assert results == []


class TestGetAllPersons:
    def test_get_all(self, populated_store):
        persons = populated_store.get_all_persons()
        assert len(persons) == 4


# ---------------------------------------------------------------------------
# Relationship CRUD
# ---------------------------------------------------------------------------


class TestAddRelationship:
    def test_add_and_get(self, populated_store):
        rels = populated_store.get_relationships_for_person("p-1")
        assert len(rels) == 3  # parent of child, child of grandparent, spouse

    def test_duplicate_relationship_raises(self, populated_store):
        with pytest.raises(DuplicateRelationshipError):
            populated_store.add_relationship(
                Relationship(
                    id="dup-rel",
                    type="parent_child",
                    person1_id="gp-1",
                    person2_id="p-1",
                )
            )

    def test_foreign_key_enforcement(self, store):
        """Adding relationship with nonexistent person should fail."""
        with pytest.raises(PersonNotFoundError):
            store.add_relationship(
                Relationship(
                    type="parent_child",
                    person1_id="ghost-1",
                    person2_id="ghost-2",
                )
            )


class TestRelationshipTraversal:
    def test_get_parents(self, populated_store):
        parents = populated_store.get_parents("c-1")
        assert len(parents) == 1
        assert parents[0].id == "p-1"

    def test_get_children(self, populated_store):
        children = populated_store.get_children("p-1")
        assert len(children) == 1
        assert children[0].id == "c-1"

    def test_get_spouses(self, populated_store):
        spouses = populated_store.get_spouses("p-1")
        assert len(spouses) == 1
        assert spouses[0].id == "sp-1"

    def test_get_parents_none(self, populated_store):
        """Root person has no parents."""
        parents = populated_store.get_parents("gp-1")
        assert parents == []

    def test_get_children_none(self, populated_store):
        """Leaf person has no children."""
        children = populated_store.get_children("c-1")
        assert children == []

    def test_spouse_bidirectional(self, populated_store):
        """Spouse lookup works from either direction."""
        spouses = populated_store.get_spouses("sp-1")
        assert len(spouses) == 1
        assert spouses[0].id == "p-1"


class TestGetAllRelationships:
    def test_get_all(self, populated_store):
        rels = populated_store.get_all_relationships()
        assert len(rels) == 3


# ---------------------------------------------------------------------------
# Stats and transactions
# ---------------------------------------------------------------------------


class TestStats:
    def test_stats(self, populated_store):
        stats = populated_store.get_stats()
        assert stats["person_count"] == 4
        assert stats["relationship_count"] == 3


class TestClearAllGenerations:
    def test_clears_all(self, store):
        store.add_person(
            Person(
                id="g1",
                name=PersonName(display="Gen1"),
                generation_from_self=1,
            )
        )
        store.add_person(
            Person(
                id="g2",
                name=PersonName(display="Gen2"),
                generation_from_self=2,
            )
        )
        store.add_person(Person(id="g3", name=PersonName(display="NoGen")))

        count = store.clear_all_generations()
        assert count == 2

        assert store.get_person("g1").generation_from_self is None
        assert store.get_person("g2").generation_from_self is None
        assert store.get_person("g3").generation_from_self is None

    def test_clears_person_generations_table(self, store):
        """clear_all_generations also empties the person_generations table."""
        store.add_person(Person(id="p1", name=PersonName(display="P1")))
        store.add_person(Person(id="r1", name=PersonName(display="R1")))
        store.set_generation("p1", "r1", 3)
        assert store.get_generations("p1") == {"r1": 3}

        store.clear_all_generations()
        assert store.get_generations("p1") == {}


class TestPersonGenerations:
    def test_set_and_get_generation(self, store):
        store.add_person(Person(id="p1", name=PersonName(display="P1")))
        store.add_person(Person(id="root1", name=PersonName(display="Root1")))
        store.set_generation("p1", "root1", 3)
        gens = store.get_generations("p1")
        assert gens == {"root1": 3}

    def test_multiple_roots(self, store):
        store.add_person(Person(id="p1", name=PersonName(display="P1")))
        store.add_person(Person(id="r1", name=PersonName(display="Root1")))
        store.add_person(Person(id="r2", name=PersonName(display="Root2")))
        store.set_generation("p1", "r1", 5)
        store.set_generation("p1", "r2", 7)
        gens = store.get_generations("p1")
        assert gens == {"r1": 5, "r2": 7}

    def test_upsert(self, store):
        store.add_person(Person(id="p1", name=PersonName(display="P1")))
        store.add_person(Person(id="r1", name=PersonName(display="Root1")))
        store.set_generation("p1", "r1", 3)
        store.set_generation("p1", "r1", 5)
        gens = store.get_generations("p1")
        assert gens == {"r1": 5}

    def test_clear_for_root(self, store):
        store.add_person(Person(id="p1", name=PersonName(display="P1")))
        store.add_person(Person(id="r1", name=PersonName(display="Root1")))
        store.add_person(Person(id="r2", name=PersonName(display="Root2")))
        store.set_generation("p1", "r1", 3)
        store.set_generation("p1", "r2", 5)
        # Simulate generation_from_self = min(3, 5) = 3
        p1 = store.get_person("p1")
        p1.generation_from_self = 3
        store.update_person(p1)

        store.clear_generations_for_root("r1")
        gens = store.get_generations("p1")
        assert gens == {"r2": 5}
        # generation_from_self must be recomputed to remaining min = 5
        assert store.get_person("p1").generation_from_self == 5

    def test_clear_for_root_no_remaining(self, store):
        """Clearing the only root sets generation_from_self to None."""
        store.add_person(Person(id="p1", name=PersonName(display="P1")))
        store.add_person(Person(id="r1", name=PersonName(display="Root1")))
        store.set_generation("p1", "r1", 3)
        p1 = store.get_person("p1")
        p1.generation_from_self = 3
        store.update_person(p1)

        store.clear_generations_for_root("r1")
        assert store.get_person("p1").generation_from_self is None

    def test_get_shared_ancestors(self, store):
        store.add_person(Person(id="shared", name=PersonName(display="Shared")))
        store.add_person(Person(id="r1", name=PersonName(display="Root1")))
        store.add_person(Person(id="r2", name=PersonName(display="Root2")))
        store.set_generation("shared", "r1", 6)
        store.set_generation("shared", "r2", 7)
        results = store.get_shared_ancestors("r1", "r2")
        assert len(results) == 1
        person, gen1, gen2 = results[0]
        assert person.id == "shared"
        assert gen1 == 6
        assert gen2 == 7

    def test_no_shared_ancestors(self, store):
        store.add_person(Person(id="a", name=PersonName(display="A")))
        store.add_person(Person(id="b", name=PersonName(display="B")))
        store.add_person(Person(id="r1", name=PersonName(display="Root1")))
        store.add_person(Person(id="r2", name=PersonName(display="Root2")))
        store.set_generation("a", "r1", 3)
        store.set_generation("b", "r2", 4)
        results = store.get_shared_ancestors("r1", "r2")
        assert results == []


class TestTransactions:
    def test_rollback(self, store):
        store.begin_transaction()
        store.add_person(Person(id="tx-1", name=PersonName(display="TX Test")))
        store.rollback()
        assert store.get_person("tx-1") is None

    def test_commit(self, store):
        store.begin_transaction()
        store.add_person(Person(id="tx-2", name=PersonName(display="TX Test")))
        store.commit()
        assert store.get_person("tx-2") is not None


# ---------------------------------------------------------------------------
# Round-trip fidelity
# ---------------------------------------------------------------------------


class TestRoundTrip:
    def test_full_person_round_trip(self, store):
        """All fields survive a write/read cycle."""
        person = Person(
            id="rt-1",
            name=PersonName(
                display="John Adam Smith Jr.",
                given="John Adam",
                surname="Smith",
                suffix="Jr.",
                alternate_names=("J.A. Smith",),
            ),
            ancestry_person_id="999",
            family_search_id="FS-111",
            birth=VitalEvent(
                date="1800-01-15",
                date_raw="15 Jan 1800",
                location="Seneca, Newton County, Missouri, USA",
                city="Seneca",
                county="Newton",
                state="Missouri",
                country="USA",
            ),
            death=VitalEvent(date="1870-12-25", date_raw="25 Dec 1870"),
            is_living=False,
            gender="male",
            lineages=["smith_line", "jones_line"],
            generation_from_self=4,
            notable_details=[
                NotableDetail(
                    text="Civil War veteran",
                    category="military",
                    date_range="1861-1865",
                ),
            ],
            sources=[
                Source(
                    title="1860 Census",
                    url="https://example.com",
                    type="census",
                    extracted_at="2026-01-01",
                ),
            ],
            confidence=Confidence.CERTAIN,
            notes="Test round trip",
        )
        store.add_person(person)
        rt = store.get_person("rt-1")

        assert rt.name.display == "John Adam Smith Jr."
        assert rt.name.given == "John Adam"
        assert rt.name.surname == "Smith"
        assert rt.name.suffix == "Jr."
        assert rt.name.alternate_names == ("J.A. Smith",)
        assert rt.ancestry_person_id == "999"
        assert rt.family_search_id == "FS-111"
        assert rt.birth.date == "1800-01-15"
        assert rt.birth.city == "Seneca"
        assert rt.birth.county == "Newton"
        assert rt.death.date == "1870-12-25"
        assert rt.is_living is False
        assert rt.gender == "male"
        assert set(rt.lineages) == {"smith_line", "jones_line"}
        assert rt.generation_from_self == 4
        assert len(rt.notable_details) == 1
        assert rt.notable_details[0].text == "Civil War veteran"
        assert rt.notable_details[0].category == "military"
        assert len(rt.sources) == 1
        assert rt.sources[0].title == "1860 Census"
        assert rt.sources[0].url == "https://example.com"
        assert rt.confidence == Confidence.CERTAIN
        assert rt.notes == "Test round trip"

    def test_full_relationship_round_trip(self, store):
        store.add_person(Person(id="rr-1", name=PersonName(display="A")))
        store.add_person(Person(id="rr-2", name=PersonName(display="B")))

        rel = Relationship(
            id="rr-rel-1",
            type="spouse",
            person1_id="rr-1",
            person2_id="rr-2",
            marriage_date="1935-06-15",
            marriage_location="Oklahoma City, Oklahoma, USA",
            confidence=Confidence.CERTAIN,
            sources=[Source(title="Marriage Record")],
        )
        store.add_relationship(rel)

        rels = store.get_relationships_for_person("rr-1")
        assert len(rels) == 1
        rr = rels[0]
        assert rr.id == "rr-rel-1"
        assert rr.type == "spouse"
        assert rr.marriage_date == "1935-06-15"
        assert rr.marriage_location == "Oklahoma City, Oklahoma, USA"
        assert rr.confidence == Confidence.CERTAIN
        assert len(rr.sources) == 1


# ---------------------------------------------------------------------------
# Context manager
# ---------------------------------------------------------------------------


class TestContextManager:
    def test_enter_returns_self(self):
        store = TreeStore(":memory:")
        with store as s:
            assert s is store

    def test_exit_closes_connection(self):
        with TreeStore(":memory:") as store:
            store.add_person(Person(id="cm-1", name=PersonName(display="Test")))
            assert store.get_person("cm-1") is not None
        # After exiting, the connection should be closed
        import sqlite3

        with pytest.raises(sqlite3.ProgrammingError):
            store.get_person("cm-1")

    def test_exit_closes_on_exception(self):
        import sqlite3

        store = TreeStore(":memory:")
        try:
            with store:
                raise ValueError("boom")
        except ValueError:
            pass
        with pytest.raises(sqlite3.ProgrammingError):
            store.get_person("nobody")


# ---------------------------------------------------------------------------
# Convenience queries
# ---------------------------------------------------------------------------


@pytest.fixture
def family_store(store):
    """Store with a full nuclear family: father + mother -> child, plus grandchild."""
    father = Person(
        id="father-1",
        name=PersonName(display="John Smith", given="John", surname="Smith"),
        gender="male",
    )
    mother = Person(
        id="mother-1",
        name=PersonName(display="Jane Doe", given="Jane", surname="Doe"),
        gender="female",
    )
    child = Person(
        id="child-1",
        name=PersonName(display="Jack Smith", given="Jack", surname="Smith"),
        gender="male",
    )
    spouse = Person(
        id="spouse-1",
        name=PersonName(display="Jill Jones", given="Jill", surname="Jones"),
        gender="female",
    )
    grandchild = Person(
        id="grandchild-1",
        name=PersonName(display="Junior Smith", given="Junior", surname="Smith"),
        gender="male",
    )
    for p in [father, mother, child, spouse, grandchild]:
        store.add_person(p)

    # father + mother -> child
    store.add_relationship(
        Relationship(
            id="r-fc", type="parent_child", person1_id="father-1", person2_id="child-1"
        )
    )
    store.add_relationship(
        Relationship(
            id="r-mc", type="parent_child", person1_id="mother-1", person2_id="child-1"
        )
    )
    # child married to spouse
    store.add_relationship(
        Relationship(
            id="r-cs", type="spouse", person1_id="child-1", person2_id="spouse-1"
        )
    )
    # child + spouse -> grandchild
    store.add_relationship(
        Relationship(
            id="r-cg",
            type="parent_child",
            person1_id="child-1",
            person2_id="grandchild-1",
        )
    )
    store.add_relationship(
        Relationship(
            id="r-sg",
            type="parent_child",
            person1_id="spouse-1",
            person2_id="grandchild-1",
        )
    )
    return store


class TestGetFather:
    def test_returns_male_parent(self, family_store):
        father = family_store.get_father("child-1")
        assert father is not None
        assert father.id == "father-1"

    def test_returns_none_when_no_male_parent(self, family_store):
        """Father has no parents at all."""
        father = family_store.get_father("father-1")
        assert father is None

    def test_returns_none_for_nonexistent_person(self, family_store):
        father = family_store.get_father("ghost-id")
        assert father is None

    def test_prefers_biological_over_step(self, family_store):
        """When multiple male parents exist, biological wins."""
        step_father = Person(
            id="step-father-1",
            name=PersonName(display="Step Dad", given="Step", surname="Dad"),
            gender="male",
        )
        family_store.add_person(step_father)
        family_store.add_relationship(
            Relationship(
                id="r-step",
                type="parent_child",
                person1_id="step-father-1",
                person2_id="child-1",
                parent_type="step",
            )
        )
        # Also tag the original father as biological
        family_store._conn.execute(
            "UPDATE relationships SET parent_type='biological' WHERE id='r-fc'"
        )
        family_store._conn.commit()

        father = family_store.get_father("child-1")
        assert father is not None
        assert father.id == "father-1"

    def test_returns_none_when_parent_has_unknown_gender(self, store):
        """A parent with gender=None is invisible to get_father."""
        store.add_person(
            Person(id="p-unk", name=PersonName(display="Unknown"), gender=None)
        )
        store.add_person(Person(id="c-unk", name=PersonName(display="Child")))
        store.add_relationship(
            Relationship(
                id="r-unk", type="parent_child", person1_id="p-unk", person2_id="c-unk"
            )
        )
        assert store.get_father("c-unk") is None


class TestGetMother:
    def test_returns_female_parent(self, family_store):
        mother = family_store.get_mother("child-1")
        assert mother is not None
        assert mother.id == "mother-1"

    def test_returns_none_when_no_female_parent(self, family_store):
        """Grandchild has both parents, but test from father who has none."""
        mother = family_store.get_mother("father-1")
        assert mother is None

    def test_grandchild_has_mother(self, family_store):
        mother = family_store.get_mother("grandchild-1")
        assert mother is not None
        assert mother.id == "spouse-1"

    def test_prefers_biological_over_adoptive(self, family_store):
        """When multiple female parents exist, biological wins."""
        adoptive_mother = Person(
            id="adoptive-mother-1",
            name=PersonName(display="Adoptive Mom", given="Adoptive", surname="Mom"),
            gender="female",
        )
        family_store.add_person(adoptive_mother)
        family_store.add_relationship(
            Relationship(
                id="r-adopt",
                type="parent_child",
                person1_id="adoptive-mother-1",
                person2_id="child-1",
                parent_type="adoptive",
            )
        )
        # Tag the original mother as biological
        family_store._conn.execute(
            "UPDATE relationships SET parent_type='biological' WHERE id='r-mc'"
        )
        family_store._conn.commit()

        mother = family_store.get_mother("child-1")
        assert mother is not None
        assert mother.id == "mother-1"

    def test_returns_none_when_parent_has_unknown_gender(self, store):
        """A parent with gender=None is invisible to get_mother."""
        store.add_person(
            Person(id="p-unk2", name=PersonName(display="Unknown"), gender=None)
        )
        store.add_person(Person(id="c-unk2", name=PersonName(display="Child")))
        store.add_relationship(
            Relationship(
                id="r-unk2",
                type="parent_child",
                person1_id="p-unk2",
                person2_id="c-unk2",
            )
        )
        assert store.get_mother("c-unk2") is None


class TestHasParents:
    def test_true_when_has_parents(self, family_store):
        assert family_store.has_parents("child-1") is True

    def test_false_when_no_parents(self, family_store):
        assert family_store.has_parents("father-1") is False

    def test_false_for_nonexistent_person(self, family_store):
        assert family_store.has_parents("ghost-id") is False

    def test_true_when_parent_gender_unknown(self, store):
        """has_parents detects parents regardless of gender field."""
        store.add_person(
            Person(id="p-ng", name=PersonName(display="NoGender"), gender=None)
        )
        store.add_person(Person(id="c-ng", name=PersonName(display="Child")))
        store.add_relationship(
            Relationship(
                id="r-ng", type="parent_child", person1_id="p-ng", person2_id="c-ng"
            )
        )
        assert store.has_parents("c-ng") is True


class TestGetFamilyGroup:
    def test_returns_complete_family(self, family_store):
        fg = family_store.get_family_group("child-1")
        assert fg is not None
        assert isinstance(fg, FamilyGroup)
        assert fg.person.id == "child-1"
        assert fg.father is not None
        assert fg.father.id == "father-1"
        assert fg.mother is not None
        assert fg.mother.id == "mother-1"
        assert len(fg.spouses) == 1
        assert fg.spouses[0].id == "spouse-1"
        assert len(fg.children) == 1
        assert fg.children[0].id == "grandchild-1"

    def test_returns_none_for_nonexistent(self, family_store):
        fg = family_store.get_family_group("ghost-id")
        assert fg is None

    def test_root_person_has_no_parents(self, family_store):
        fg = family_store.get_family_group("father-1")
        assert fg is not None
        assert fg.father is None
        assert fg.mother is None
        assert fg.children == ("child-1",) or len(fg.children) == 1
        assert fg.children[0].id == "child-1"

    def test_leaf_person_has_no_children(self, family_store):
        fg = family_store.get_family_group("grandchild-1")
        assert fg is not None
        assert fg.children == ()
        assert fg.father.id == "child-1"
        assert fg.mother.id == "spouse-1"
