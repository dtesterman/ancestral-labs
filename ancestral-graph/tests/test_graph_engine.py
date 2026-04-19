"""Tests for ancestral_graph.graph_engine — graph traversal and cousinship."""

import os
import tempfile

import pytest

from ancestral_graph.models import (
    Person,
    PersonName,
    Relationship,
)
from ancestral_graph.tree_store import TreeStore
from ancestral_graph.graph_engine import GraphEngine


# ---------------------------------------------------------------------------
# Fixtures: small family graph
# ---------------------------------------------------------------------------
#
#  GGF (gen 3)
#   |
#  GF (gen 2) -- GM (spouse)
#   |
#  Father (gen 1) -- Mother (spouse)
#   |         |
#  Self (0)  Sibling (0)
#
#  GGF also has a second child: Uncle (gen 1)
#   |
#  Cousin (gen 0)


@pytest.fixture
def family_store():
    store = TreeStore(":memory:")

    persons = {
        "ggf": Person(
            id="ggf",
            name=PersonName(display="Great Grandpa", surname="Test"),
            gender="male",
            generation_from_self=3,
        ),
        "gf": Person(
            id="gf",
            name=PersonName(display="Grandpa Test", surname="Test"),
            gender="male",
            generation_from_self=2,
        ),
        "gm": Person(
            id="gm",
            name=PersonName(display="Grandma Test", surname="Smith"),
            gender="female",
        ),
        "father": Person(
            id="father",
            name=PersonName(display="Dad Test", surname="Test"),
            gender="male",
            generation_from_self=1,
        ),
        "mother": Person(
            id="mother",
            name=PersonName(display="Mom Test", surname="Jones"),
            gender="female",
        ),
        "self": Person(
            id="self",
            name=PersonName(display="Self Test", surname="Test"),
            generation_from_self=0,
        ),
        "sibling": Person(
            id="sibling",
            name=PersonName(display="Sib Test", surname="Test"),
            generation_from_self=0,
        ),
        "uncle": Person(
            id="uncle", name=PersonName(display="Uncle Test", surname="Test")
        ),
        "cousin": Person(
            id="cousin", name=PersonName(display="Cousin Test", surname="Test")
        ),
    }
    for p in persons.values():
        store.add_person(p)

    rels = [
        Relationship(id="r1", type="parent_child", person1_id="ggf", person2_id="gf"),
        Relationship(
            id="r2", type="parent_child", person1_id="gf", person2_id="father"
        ),
        Relationship(
            id="r3", type="parent_child", person1_id="gm", person2_id="father"
        ),
        Relationship(
            id="r4", type="parent_child", person1_id="father", person2_id="self"
        ),
        Relationship(
            id="r5", type="parent_child", person1_id="mother", person2_id="self"
        ),
        Relationship(
            id="r6", type="parent_child", person1_id="father", person2_id="sibling"
        ),
        Relationship(
            id="r7", type="parent_child", person1_id="mother", person2_id="sibling"
        ),
        Relationship(id="r8", type="spouse", person1_id="gf", person2_id="gm"),
        Relationship(id="r9", type="spouse", person1_id="father", person2_id="mother"),
        # Uncle branch
        Relationship(
            id="r10", type="parent_child", person1_id="gf", person2_id="uncle"
        ),
        Relationship(
            id="r11", type="parent_child", person1_id="uncle", person2_id="cousin"
        ),
    ]
    for r in rels:
        store.add_relationship(r)

    return store


@pytest.fixture
def engine(family_store):
    return GraphEngine(family_store)


# ---------------------------------------------------------------------------
# Ancestor / descendant traversal
# ---------------------------------------------------------------------------


class TestGetAncestors:
    def test_self_ancestors(self, engine):
        ancestors = engine.get_ancestors("self")
        ids = {a.id for a in ancestors}
        assert "father" in ids
        assert "mother" in ids
        assert "gf" in ids
        assert "gm" in ids
        assert "ggf" in ids
        assert "self" not in ids

    def test_ancestors_with_max_gen(self, engine):
        ancestors = engine.get_ancestors("self", max_gen=1)
        ids = {a.id for a in ancestors}
        assert "father" in ids
        assert "mother" in ids
        assert "gf" not in ids  # 2 generations up

    def test_root_has_no_ancestors(self, engine):
        ancestors = engine.get_ancestors("ggf")
        assert ancestors == []


class TestGetDescendants:
    def test_gf_descendants(self, engine):
        descendants = engine.get_descendants("gf")
        ids = {d.id for d in descendants}
        assert "father" in ids
        assert "uncle" in ids
        assert "self" in ids
        assert "sibling" in ids
        assert "cousin" in ids

    def test_descendants_with_max_gen(self, engine):
        descendants = engine.get_descendants("gf", max_gen=1)
        ids = {d.id for d in descendants}
        assert "father" in ids
        assert "uncle" in ids
        assert "self" not in ids  # 2 generations down

    def test_leaf_has_no_descendants(self, engine):
        descendants = engine.get_descendants("self")
        assert descendants == []


# ---------------------------------------------------------------------------
# Common ancestors
# ---------------------------------------------------------------------------


class TestFindCommonAncestors:
    def test_siblings_share_parents(self, engine):
        common = engine.find_common_ancestors("self", "sibling")
        ids = {c.id for c in common}
        assert "father" in ids
        assert "mother" in ids

    def test_cousins_share_grandparent(self, engine):
        common = engine.find_common_ancestors("self", "cousin")
        ids = {c.id for c in common}
        assert "gf" in ids

    def test_no_common_ancestors(self, engine):
        """Mother and ggf have no common ancestor in this graph."""
        common = engine.find_common_ancestors("mother", "ggf")
        assert common == []

    def test_direct_ancestor(self, engine):
        """Self and grandfather — gf is a direct ancestor, not a shared one."""
        common = engine.find_common_ancestors("self", "gf")
        # gf itself is the common ancestor (self descends from gf, gf is gf)
        ids = {c.id for c in common}
        assert "gf" in ids


# ---------------------------------------------------------------------------
# Cousinship computation
# ---------------------------------------------------------------------------


class TestComputeCousinship:
    def test_siblings(self, engine):
        result = engine.compute_cousinship("self", "sibling")
        assert result is not None
        assert "sibling" in result.description.lower()

    def test_first_cousins(self, engine):
        result = engine.compute_cousinship("self", "cousin")
        assert result is not None
        assert result.degree == 1
        assert result.removal == 0
        assert "1st cousin" in result.description.lower()

    def test_parent_is_not_cousin(self, engine):
        """Direct ancestor should be described as ancestor, not cousin."""
        result = engine.compute_cousinship("self", "father")
        assert result is not None
        assert (
            "ancestor" in result.description.lower()
            or "parent" in result.description.lower()
        )

    def test_grandparent_is_direct_ancestor(self, engine):
        result = engine.compute_cousinship("self", "gf")
        assert result is not None
        assert (
            "ancestor" in result.description.lower()
            or "grandparent" in result.description.lower()
        )

    def test_uncle(self, engine):
        result = engine.compute_cousinship("self", "uncle")
        assert result is not None
        assert (
            "uncle" in result.description.lower()
            or "aunt" in result.description.lower()
            or "removed" in result.description.lower()
        )

    def test_no_relationship(self, engine):
        """Mother and ggf are not connected through common ancestry."""
        result = engine.compute_cousinship("mother", "ggf")
        assert result is None or "no common ancestor" in result.description.lower()


# ---------------------------------------------------------------------------
# Find relationship (human-readable)
# ---------------------------------------------------------------------------


class TestFindRelationship:
    def test_parent_child(self, engine):
        desc = engine.find_relationship("father", "self")
        assert (
            "parent" in desc.lower()
            or "father" in desc.lower()
            or "child" in desc.lower()
        )

    def test_spouse(self, engine):
        desc = engine.find_relationship("father", "mother")
        assert "spouse" in desc.lower()

    def test_grandparent(self, engine):
        desc = engine.find_relationship("gf", "self")
        assert "grand" in desc.lower() or "ancestor" in desc.lower()

    def test_sibling(self, engine):
        desc = engine.find_relationship("self", "sibling")
        assert "sibling" in desc.lower()

    def test_no_relationship(self, engine):
        desc = engine.find_relationship("mother", "ggf")
        assert "no" in desc.lower() or "unknown" in desc.lower()


# ---------------------------------------------------------------------------
# Find by name
# ---------------------------------------------------------------------------


class TestFindByName:
    def test_find_exact(self, engine):
        results = engine.find_by_name("Grandpa Test")
        assert len(results) == 1
        assert results[0].id == "gf"

    def test_find_partial(self, engine):
        results = engine.find_by_name("Test")
        assert len(results) >= 5  # Several people with surname Test

    def test_find_none(self, engine):
        results = engine.find_by_name("Nonexistent Person")
        assert results == []


# ---------------------------------------------------------------------------
# Integration test against migrated data
# ---------------------------------------------------------------------------

_SOURCE_JSON = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "family-tree-extraction-phase1.json",
)


# ---------------------------------------------------------------------------
# Paternal / Maternal line traversal
# ---------------------------------------------------------------------------


class TestGetPaternalLine:
    def test_paternal_line(self, engine):
        """Self → Father → GF → GGF (all male)."""
        line = engine.get_paternal_line("self")
        ids = [p.id for p in line]
        assert ids == ["father", "gf", "ggf"]

    def test_paternal_line_with_max_gen(self, engine):
        """max_gen=1 returns only the father."""
        line = engine.get_paternal_line("self", max_gen=1)
        assert len(line) == 1
        assert line[0].id == "father"

    def test_paternal_line_unknown_person(self, engine):
        line = engine.get_paternal_line("nonexistent")
        assert line == []

    def test_paternal_line_from_root(self, engine):
        """GGF has no male parent — returns empty."""
        line = engine.get_paternal_line("ggf")
        assert line == []


class TestGetMaternalLine:
    def test_maternal_line(self, engine):
        """Self → Mother. GM is not Mother's parent, so line stops at Mother."""
        line = engine.get_maternal_line("self")
        ids = [p.id for p in line]
        assert ids == ["mother"]

    def test_maternal_line_stops_at_missing(self, engine):
        """Father has no female parent in the fixture (GM is GF's wife, not Father's mother via parent_child... wait, r3 connects GM→Father)."""
        # Actually GM IS Father's mother via r3. So Father's maternal line = [GM].
        line = engine.get_maternal_line("father")
        assert len(line) == 1
        assert line[0].id == "gm"

    def test_maternal_line_unknown_person(self, engine):
        line = engine.get_maternal_line("nonexistent")
        assert line == []


class TestLineTraversalCycle:
    def test_paternal_cycle_terminates(self):
        """Circular parent-child data should not cause infinite loop."""
        store = TreeStore(":memory:")
        store.add_person(Person(id="a", name=PersonName(display="A"), gender="male"))
        store.add_person(Person(id="b", name=PersonName(display="B"), gender="male"))
        store.add_relationship(
            Relationship(type="parent_child", person1_id="a", person2_id="b")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="b", person2_id="a")
        )
        engine = GraphEngine(store)
        line = engine.get_paternal_line("b")
        # Should return [A] and stop — not loop forever
        assert len(line) <= 1


class TestGetDescendantsByGeneration:
    def test_gf_descendants_grouped(self, engine):
        result = engine.get_descendants_by_generation("gf")
        # gen 1: father, uncle
        assert set(p.id for p in result[1]) == {"father", "uncle"}
        # gen 2: self, sibling, cousin
        assert set(p.id for p in result[2]) == {"self", "sibling", "cousin"}
        # no gen 3
        assert 3 not in result

    def test_with_max_gen(self, engine):
        result = engine.get_descendants_by_generation("gf", max_gen=1)
        assert 1 in result
        assert set(p.id for p in result[1]) == {"father", "uncle"}
        assert 2 not in result

    def test_leaf_has_no_descendants(self, engine):
        result = engine.get_descendants_by_generation("self")
        assert result == {}

    def test_unknown_person_returns_empty(self, engine):
        result = engine.get_descendants_by_generation("ghost-id")
        assert result == {}

    def test_ggf_three_generations(self, engine):
        result = engine.get_descendants_by_generation("ggf")
        assert set(p.id for p in result[1]) == {"gf"}
        assert set(p.id for p in result[2]) == {"father", "uncle"}
        assert set(p.id for p in result[3]) == {"self", "sibling", "cousin"}

    def test_max_gen_zero_returns_empty(self, engine):
        result = engine.get_descendants_by_generation("gf", max_gen=0)
        assert result == {}

    def test_shared_descendant_appears_once(self):
        """Self has both father and mother as parents; from gf's perspective
        self is reachable via father only (gf is not mother's parent).
        But in the fixture, both father and mother are parents of self,
        so self should appear exactly once at depth 2 from gf."""
        store = TreeStore(":memory:")
        # A -> B, A -> C, B -> D, C -> D (D reachable via two paths)
        for pid in ["A", "B", "C", "D"]:
            store.add_person(Person(id=pid, name=PersonName(display=pid)))
        store.add_relationship(
            Relationship(id="r1", type="parent_child", person1_id="A", person2_id="B")
        )
        store.add_relationship(
            Relationship(id="r2", type="parent_child", person1_id="A", person2_id="C")
        )
        store.add_relationship(
            Relationship(id="r3", type="parent_child", person1_id="B", person2_id="D")
        )
        store.add_relationship(
            Relationship(id="r4", type="parent_child", person1_id="C", person2_id="D")
        )
        engine = GraphEngine(store)
        result = engine.get_descendants_by_generation("A")
        # D appears once at depth 2, not twice
        gen2_ids = [p.id for p in result[2]]
        assert gen2_ids.count("D") == 1

    def test_cycle_terminates(self):
        """BFS with visited guard terminates on cycles."""
        store = TreeStore(":memory:")
        store.add_person(Person(id="X", name=PersonName(display="X")))
        store.add_person(Person(id="Y", name=PersonName(display="Y")))
        store.add_relationship(
            Relationship(id="r1", type="parent_child", person1_id="X", person2_id="Y")
        )
        # Manually inject a back-edge to create cycle
        store._conn.execute(
            "INSERT INTO relationships (id, type, person1_id, person2_id, confidence, created_at, updated_at) "
            "VALUES ('r2', 'parent_child', 'Y', 'X', 'probable', '2026-01-01', '2026-01-01')"
        )
        store._conn.commit()
        engine = GraphEngine(store)
        result = engine.get_descendants_by_generation("X")
        # Should terminate and include Y at depth 1
        assert set(p.id for p in result.get(1, [])) == {"Y"}


@pytest.mark.skipif(
    not os.path.exists(_SOURCE_JSON),
    reason="Source JSON not present",
)
class TestIntegrationWithMigratedData:
    @pytest.fixture(autouse=True)
    def setup_migrated_store(self):
        from ancestral_graph.migrate_json import migrate

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            self.db_path = f.name
        migrate(_SOURCE_JSON, self.db_path)
        self.store = TreeStore(self.db_path)
        self.engine = GraphEngine(self.store)
        yield
        self.store.close()
        os.unlink(self.db_path)

    def test_engine_loads(self):
        """Graph engine loads all persons and relationships from migrated data."""
        assert self.engine.person_count() > 100
        assert self.engine.relationship_count() > 50

    def test_find_testerman_by_name(self):
        results = self.engine.find_by_name("Testerman")
        assert len(results) >= 2

    def test_ancestor_traversal(self):
        """Find ancestors of James D Testerman (self, gen 0)."""
        darrells = self.engine.find_by_name("James D Testerman")
        assert len(darrells) >= 1
        ancestors = self.engine.get_ancestors(darrells[0].id)
        assert len(ancestors) >= 1  # At least grandfather Foy
