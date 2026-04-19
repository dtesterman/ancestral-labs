"""Tests for ancestral_graph.session_builder — token-optimized context payloads."""

import json
import os
import tempfile
from datetime import datetime, timezone, timedelta

import pytest

from ancestral_graph.models import (
    Person,
    PersonName,
    Relationship,
    VitalEvent,
)
from ancestral_graph.tree_store import TreeStore
from ancestral_graph.graph_engine import GraphEngine
from ancestral_graph.session_builder import build_context, write_context


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def store():
    """Store with two lineages for filtering tests."""
    s = TreeStore(":memory:")

    now = datetime.now(timezone.utc).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()

    # Smith lineage
    s.add_person(
        Person(
            id="s1",
            name=PersonName(display="John Smith", given="John", surname="Smith"),
            lineages=["smith_line"],
            generation_from_self=2,
            birth=VitalEvent(date="1800-01-01"),
            created_at=old,
            updated_at=old,
        )
    )
    s.add_person(
        Person(
            id="s2",
            name=PersonName(display="Jane Smith", given="Jane", surname="Smith"),
            lineages=["smith_line"],
            generation_from_self=1,
            birth=VitalEvent(date="1830-05-15"),
            created_at=old,
            updated_at=old,
        )
    )
    s.add_person(
        Person(
            id="s3",
            name=PersonName(display="Bob Smith", given="Bob", surname="Smith"),
            lineages=["smith_line"],
            generation_from_self=0,
            created_at=now,
            updated_at=now,
        )
    )

    # Jones lineage
    s.add_person(
        Person(
            id="j1",
            name=PersonName(display="Mary Jones", given="Mary", surname="Jones"),
            lineages=["jones_line"],
            generation_from_self=1,
            created_at=old,
            updated_at=old,
        )
    )
    s.add_person(
        Person(
            id="j2",
            name=PersonName(display="Tom Jones", given="Tom", surname="Jones"),
            lineages=["jones_line"],
            generation_from_self=0,
            created_at=now,
            updated_at=now,
        )
    )

    # Relationships
    s.add_relationship(
        Relationship(
            id="r1",
            type="parent_child",
            person1_id="s1",
            person2_id="s2",
        )
    )
    s.add_relationship(
        Relationship(
            id="r2",
            type="parent_child",
            person1_id="s2",
            person2_id="s3",
        )
    )
    s.add_relationship(
        Relationship(
            id="r3",
            type="parent_child",
            person1_id="j1",
            person2_id="j2",
        )
    )
    # Cross-lineage spouse
    s.add_relationship(
        Relationship(
            id="r4",
            type="spouse",
            person1_id="s2",
            person2_id="j1",
            marriage_date="1860-06-15",
        )
    )

    return s


@pytest.fixture
def engine(store):
    return GraphEngine(store)


# ---------------------------------------------------------------------------
# Filter by lineage
# ---------------------------------------------------------------------------


class TestFilterByLineage:
    def test_smith_lineage_only(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Smith family research",
            lineages=["smith_line"],
        )
        person_ids = {p["id"] for p in ctx["persons"]}
        assert "s1" in person_ids
        assert "s2" in person_ids
        assert "s3" in person_ids
        assert "j1" not in person_ids
        assert "j2" not in person_ids

    def test_jones_lineage_only(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Jones family research",
            lineages=["jones_line"],
        )
        person_ids = {p["id"] for p in ctx["persons"]}
        assert "j1" in person_ids
        assert "j2" in person_ids
        assert "s1" not in person_ids

    def test_multiple_lineages(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Both families",
            lineages=["smith_line", "jones_line"],
        )
        person_ids = {p["id"] for p in ctx["persons"]}
        assert len(person_ids) == 5


# ---------------------------------------------------------------------------
# Filter by generation range
# ---------------------------------------------------------------------------


class TestFilterByGenerationRange:
    def test_generation_range(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Recent generations",
            generation_range=(0, 1),
        )
        person_ids = {p["id"] for p in ctx["persons"]}
        assert "s2" in person_ids  # gen 1
        assert "s3" in person_ids  # gen 0
        assert "j1" in person_ids  # gen 1
        assert "j2" in person_ids  # gen 0
        assert "s1" not in person_ids  # gen 2

    def test_combined_lineage_and_generation(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Smith gen 0-1",
            lineages=["smith_line"],
            generation_range=(0, 1),
        )
        person_ids = {p["id"] for p in ctx["persons"]}
        assert person_ids == {"s2", "s3"}


# ---------------------------------------------------------------------------
# No dangling relationship edges
# ---------------------------------------------------------------------------


class TestNoDanglingEdges:
    def test_relationships_have_both_endpoints(self, store, engine):
        """When filtering to smith_line only, the cross-lineage spouse
        relationship to j1 should be excluded."""
        ctx = build_context(
            store,
            engine,
            focus_description="Smith only",
            lineages=["smith_line"],
        )
        person_ids = {p["id"] for p in ctx["persons"]}
        for rel in ctx["relationships"]:
            assert rel["person1_id"] in person_ids, (
                f"Dangling person1_id: {rel['person1_id']}"
            )
            assert rel["person2_id"] in person_ids, (
                f"Dangling person2_id: {rel['person2_id']}"
            )

    def test_all_persons_included_keeps_all_rels(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Everything",
        )
        assert len(ctx["relationships"]) == 4  # all 4 relationships


# ---------------------------------------------------------------------------
# Delta computation
# ---------------------------------------------------------------------------


class TestDelta:
    def test_since_filters_to_recent(self, store, engine):
        since = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        ctx = build_context(
            store,
            engine,
            focus_description="Recent changes",
            since=since,
        )
        # Delta should contain only recently created/updated persons
        delta_ids = {p["id"] for p in ctx.get("delta", {}).get("persons", [])}
        assert "s3" in delta_ids  # created now
        assert "j2" in delta_ids  # created now
        assert "s1" not in delta_ids  # created 10 days ago

    def test_no_since_means_no_delta(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="No delta",
        )
        assert "delta" not in ctx or ctx.get("delta") is None


# ---------------------------------------------------------------------------
# Context metadata
# ---------------------------------------------------------------------------


class TestContextMetadata:
    def test_has_focus_description(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Fiscus research",
        )
        assert ctx["focus"] == "Fiscus research"

    def test_has_stats(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Test",
        )
        assert "stats" in ctx
        assert ctx["stats"]["total_persons_in_tree"] == 5
        assert ctx["stats"]["total_relationships_in_tree"] == 4
        assert "persons_in_payload" in ctx["stats"]

    def test_has_generated_at(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Test",
        )
        assert "generated_at" in ctx

    def test_open_questions_included(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Test",
            open_questions=["Who was John's mother?", "Birth date of s1?"],
        )
        assert ctx["open_questions"] == ["Who was John's mother?", "Birth date of s1?"]


# ---------------------------------------------------------------------------
# Token optimization: null/empty field omission
# ---------------------------------------------------------------------------


class TestTokenOptimization:
    def test_null_fields_omitted(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="Test",
        )
        for person in ctx["persons"]:
            for key, value in person.items():
                assert value is not None, f"Null field '{key}' should be omitted"
                if isinstance(value, (list, dict)):
                    assert len(value) > 0 or key in ("lineages",), (
                        f"Empty field '{key}' should be omitted"
                    )


# ---------------------------------------------------------------------------
# write_context
# ---------------------------------------------------------------------------


class TestWriteContext:
    def test_writes_json_file(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="fiscus",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            path = write_context(ctx, tmpdir)
            assert path.exists()
            assert path.suffix == ".json"
            assert "fiscus" in path.name

            # Verify valid JSON
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            assert loaded["focus"] == "fiscus"

    def test_filename_format(self, store, engine):
        ctx = build_context(
            store,
            engine,
            focus_description="testerman paternal",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            path = write_context(ctx, tmpdir)
            # Should contain date and sanitized focus
            assert (
                "testerman_paternal" in path.name or "testerman-paternal" in path.name
            )


# ---------------------------------------------------------------------------
# Integration with migrated data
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
    @pytest.fixture(autouse=True)
    def setup(self):
        from ancestral_graph.migrate_json import migrate

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            self.db_path = f.name
        migrate(_SOURCE_JSON, self.db_path)
        self.store = TreeStore(self.db_path)
        self.engine = GraphEngine(self.store)
        yield
        self.store.close()
        os.unlink(self.db_path)

    def test_fiscus_lineage_context(self):
        ctx = build_context(
            self.store,
            self.engine,
            focus_description="Fiscus family research",
            lineages=["line9_fiscus"],
        )
        assert len(ctx["persons"]) > 0
        # No dangling edges
        pids = {p["id"] for p in ctx["persons"]}
        for rel in ctx["relationships"]:
            assert rel["person1_id"] in pids
            assert rel["person2_id"] in pids
