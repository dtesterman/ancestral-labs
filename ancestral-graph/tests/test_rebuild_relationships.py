"""Tests for ancestral_graph.rebuild_relationships — infer missing relationships."""

import os
import tempfile

import pytest

from ancestral_graph.models import Person, PersonName, Relationship
from ancestral_graph.tree_store import TreeStore
from ancestral_graph.rebuild_relationships import rebuild


@pytest.fixture
def store():
    """Store with persons across two lineages but NO relationships."""
    s = TreeStore(":memory:")

    # Lineage A: 3 generations (gen 0, 1, 2)
    s.add_person(
        Person(
            id="a0",
            name=PersonName(display="Alice Zero", surname="A"),
            lineages=["line_a"],
            generation_from_self=0,
        )
    )
    s.add_person(
        Person(
            id="a1",
            name=PersonName(display="Alice One", surname="A"),
            lineages=["line_a"],
            generation_from_self=1,
        )
    )
    s.add_person(
        Person(
            id="a2",
            name=PersonName(display="Alice Two", surname="A"),
            lineages=["line_a"],
            generation_from_self=2,
        )
    )

    # Lineage B: 2 generations (gen 0, 1)
    s.add_person(
        Person(
            id="b0",
            name=PersonName(display="Bob Zero", surname="B"),
            lineages=["line_b"],
            generation_from_self=0,
        )
    )
    s.add_person(
        Person(
            id="b1",
            name=PersonName(display="Bob One", surname="B"),
            lineages=["line_b"],
            generation_from_self=1,
        )
    )

    # Person with no generation (should be skipped)
    s.add_person(
        Person(
            id="nogen",
            name=PersonName(display="No Gen", surname="X"),
            lineages=["line_a"],
        )
    )

    return s


class TestAddsRelationships:
    def test_creates_parent_child_from_generations(self, store):
        report = rebuild(store)

        assert report.relationships_added == 3  # a2->a1, a1->a0, b1->b0
        assert report.lineages_scanned == 2

        # Verify specific relationships
        parents_of_a0 = store.get_parents("a0")
        assert len(parents_of_a0) == 1
        assert parents_of_a0[0].id == "a1"

        parents_of_a1 = store.get_parents("a1")
        assert len(parents_of_a1) == 1
        assert parents_of_a1[0].id == "a2"

        parents_of_b0 = store.get_parents("b0")
        assert len(parents_of_b0) == 1
        assert parents_of_b0[0].id == "b1"


class TestSkipsExisting:
    def test_no_duplicates_on_second_run(self, store):
        report1 = rebuild(store)
        assert report1.relationships_added == 3

        report2 = rebuild(store)
        assert report2.relationships_added == 0
        assert report2.relationships_skipped == 3

    def test_skips_preexisting_relationships(self, store):
        # Manually add one relationship
        store.add_relationship(
            Relationship(
                id="pre-1",
                type="parent_child",
                person1_id="a1",
                person2_id="a0",
            )
        )

        report = rebuild(store)
        assert report.relationships_added == 2  # a2->a1 and b1->b0
        assert report.relationships_skipped == 1  # a1->a0


class TestLineageIndependence:
    def test_no_cross_lineage_connections(self, store):
        rebuild(store)

        # a0 and b0 are both gen 0 but different lineages — no relationship
        rels = store.get_relationships_for_person("a0")
        connected_ids = set()
        for r in rels:
            connected_ids.add(r.person1_id)
            connected_ids.add(r.person2_id)
        assert "b0" not in connected_ids
        assert "b1" not in connected_ids


class TestSkipsPersonsWithoutGeneration:
    def test_nogen_person_not_connected(self, store):
        rebuild(store)

        rels = store.get_relationships_for_person("nogen")
        assert rels == []


class TestGenerationGap:
    def test_skips_large_gaps(self):
        """If generation gap > 2, don't connect."""
        s = TreeStore(":memory:")
        s.add_person(
            Person(
                id="g0",
                name=PersonName(display="Gen0"),
                lineages=["line_x"],
                generation_from_self=0,
            )
        )
        s.add_person(
            Person(
                id="g5",
                name=PersonName(display="Gen5"),
                lineages=["line_x"],
                generation_from_self=5,
            )
        )

        report = rebuild(s)
        assert report.relationships_added == 0

    def test_connects_gap_of_two(self):
        """Gap of 2 (e.g., gen 0 and gen 2) should connect — handles Line 1 style."""
        s = TreeStore(":memory:")
        s.add_person(
            Person(
                id="g0",
                name=PersonName(display="Gen0"),
                lineages=["line_x"],
                generation_from_self=0,
            )
        )
        s.add_person(
            Person(
                id="g2",
                name=PersonName(display="Gen2"),
                lineages=["line_x"],
                generation_from_self=2,
            )
        )

        report = rebuild(s)
        assert report.relationships_added == 1
        parents = s.get_parents("g0")
        assert len(parents) == 1
        assert parents[0].id == "g2"


# ---------------------------------------------------------------------------
# Integration: rebuild after migration
# ---------------------------------------------------------------------------

_SOURCE_JSON = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "family-tree-extraction-phase1.json",
)


@pytest.mark.skipif(
    not os.path.exists(_SOURCE_JSON),
    reason="Source JSON not present",
)
class TestIntegrationWithMigratedData:
    def test_rebuild_on_fresh_migration_adds_few(self):
        """A fresh migration has most relationships — rebuild adds only a handful
        from lineage sub-sides that the migration processed separately."""
        from ancestral_graph.migrate_json import migrate

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            migrate(_SOURCE_JSON, db_path)
            store = TreeStore(db_path)

            report = rebuild(store)
            assert report.relationships_added <= 15, (
                f"Expected few new relationships on fresh migration, got {report.relationships_added}"
            )
            store.close()
        finally:
            try:
                os.unlink(db_path)
            except PermissionError:
                pass  # Windows file lock

    def test_rebuild_after_clearing_relationships(self):
        """Delete all relationships, then rebuild — should restore consecutive-gen ones."""
        from ancestral_graph.migrate_json import migrate

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            migrate(_SOURCE_JSON, db_path)
            store = TreeStore(db_path)

            original_count = store.get_stats()["relationship_count"]

            # Clear all relationships
            store._conn.execute("DELETE FROM relationships")
            store._conn.commit()
            assert store.get_stats()["relationship_count"] == 0

            report = rebuild(store)
            assert report.relationships_added > 0

            restored_count = store.get_stats()["relationship_count"]
            # Should restore a significant portion (consecutive-gen only, not explicit parents/spouses)
            assert restored_count >= original_count * 0.3, (
                f"Expected to restore >=30% of {original_count} relationships, got {restored_count}"
            )
            store.close()
        finally:
            try:
                os.unlink(db_path)
            except PermissionError:
                pass  # Windows file lock
