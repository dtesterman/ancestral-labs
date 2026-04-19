"""Tests for ancestral_graph.migrate_json — JSON migration with dedup."""

import os
import tempfile

import pytest

from ancestral_graph.migrate_json import (
    migrate,
    _resolve_generation,
    _parse_shape4_parent_string,
)
from ancestral_graph.tree_store import TreeStore


# ---------------------------------------------------------------------------
# Unit tests: generation resolution from relationship text
# ---------------------------------------------------------------------------


class TestResolveGeneration:
    def test_self(self):
        assert _resolve_generation("Self") == 0

    def test_paternal_grandfather(self):
        assert _resolve_generation("Paternal Grandfather") == 2

    def test_maternal_grandmother(self):
        assert _resolve_generation("Maternal Grandmother") == 2

    def test_great_grandfather(self):
        assert _resolve_generation("Great-grandfather") == 3

    def test_great_grandmother(self):
        assert _resolve_generation("Great-grandmother") == 3

    def test_great_great_grandfather(self):
        assert _resolve_generation("Great-great-grandfather") == 4

    def test_great_great_great_grandmother(self):
        assert _resolve_generation("Great-great-great-grandmother") == 5

    def test_2nd_great_grandmother(self):
        assert _resolve_generation("2nd Great-grandmother") == 4

    def test_3rd_great_grandfather(self):
        assert _resolve_generation("3rd Great-grandfather") == 5

    def test_4th_great_grandmother(self):
        assert _resolve_generation("4th Great-grandmother") == 6

    def test_5th_great_grandfather(self):
        assert _resolve_generation("5th Great-grandfather") == 7

    def test_strip_parenthetical(self):
        assert (
            _resolve_generation(
                "3rd Great-grandmother (also in line9 as Solomon's wife)"
            )
            == 5
        )

    def test_paternal_grandmother(self):
        assert _resolve_generation("Paternal Grandmother") == 2

    def test_connection_prefix(self):
        """Relationship text like '4th Great-grandmother (connection to Poynor line4)'."""
        assert (
            _resolve_generation("4th Great-grandmother (connection to Poynor line4)")
            == 6
        )

    def test_grandmother_with_note(self):
        assert _resolve_generation("Grandmother (Ada Alice Poynor's mother)") == 2

    def test_grandfather(self):
        assert _resolve_generation("Grandfather") == 2

    def test_grandmother(self):
        assert _resolve_generation("Grandmother") == 2

    def test_returns_none_for_unrecognized(self):
        assert _resolve_generation("Unknown relationship") is None

    def test_father(self):
        assert _resolve_generation("Father") == 1

    def test_mother(self):
        assert _resolve_generation("Mother") == 1


# ---------------------------------------------------------------------------
# Unit tests: Shape 4 parent string parsing
# ---------------------------------------------------------------------------


class TestParseShape4ParentString:
    def test_standard_format(self):
        result = _parse_shape4_parent_string(
            "Joseph Samuel McAdoo (292621966798, 1805-1865)"
        )
        assert result["name"] == "Joseph Samuel McAdoo"
        assert result["person_id"] == "292621966798"
        assert result["birth_year"] == "1805"
        assert result["death_year"] == "1865"

    def test_another(self):
        result = _parse_shape4_parent_string(
            "Mary Celia Palmer (292615951022, 1810-1885)"
        )
        assert result["name"] == "Mary Celia Palmer"
        assert result["person_id"] == "292615951022"
        assert result["birth_year"] == "1810"
        assert result["death_year"] == "1885"

    def test_abt_prefix(self):
        result = _parse_shape4_parent_string(
            "William James McAdoo (292659912563, Abt. 1680-1771)"
        )
        assert result["name"] == "William James McAdoo"
        assert result["person_id"] == "292659912563"
        assert result["birth_year"] == "1680"
        assert result["death_year"] == "1771"

    def test_extra_location_data(self):
        result = _parse_shape4_parent_string(
            "James McADOO (292717505686, 1655-1711, Ulster, Ireland)"
        )
        assert result["name"] == "James McADOO"
        assert result["person_id"] == "292717505686"
        assert result["birth_year"] == "1655"
        assert result["death_year"] == "1711"

    def test_name_only_fallback(self):
        result = _parse_shape4_parent_string("Ellen Nelson (Potential mother)")
        assert result["name"] == "Ellen Nelson"
        assert result["person_id"] is None
        assert result["birth_year"] is None

    def test_returns_none_for_unparseable(self):
        result = _parse_shape4_parent_string("Unknown")
        assert result is None

    def test_empty_string(self):
        result = _parse_shape4_parent_string("")
        assert result is None

    def test_none_input(self):
        result = _parse_shape4_parent_string(None)
        assert result is None


# ---------------------------------------------------------------------------
# Integration test: full migration against real JSON
# ---------------------------------------------------------------------------

_SOURCE_JSON = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "family-tree-extraction-phase1.json",
)


@pytest.mark.skipif(
    not os.path.exists(_SOURCE_JSON),
    reason="Source JSON not present",
)
class TestFullMigration:
    def test_migration_completes(self):
        """Full migration runs without errors and produces expected counts."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        try:
            report = migrate(_SOURCE_JSON, db_path)

            # Basic sanity: no crashes, report populated
            assert report.total_persons_in_json > 0
            assert report.unique_persons_created > 0
            assert report.relationships_created > 0

            # Expected ranges from plan: ~135-140 unique persons after dedup
            assert 100 <= report.unique_persons_created <= 200, (
                f"Expected ~135-140 unique persons, got {report.unique_persons_created}"
            )

            # Duplicates should be merged
            assert report.duplicates_merged > 0

            # Null personId persons should be counted
            assert report.null_person_id_count > 0

            # Verify store contents
            store = TreeStore(db_path)
            stats = store.get_stats()
            assert stats["person_count"] == report.unique_persons_created
            assert stats["relationship_count"] == report.relationships_created
            store.close()

        finally:
            os.unlink(db_path)

    def test_known_duplicates_merged(self):
        """Known duplicates from the plan should be merged."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        try:
            migrate(_SOURCE_JSON, db_path)
            store = TreeStore(db_path)

            # Matilda Fiscus (292540977216) — appears in line4.fiscus_side and line9
            matilda = store.get_person_by_ancestry_id("292540977216")
            assert matilda is not None, "Matilda Fiscus should exist"
            assert len(matilda.lineages) >= 2, (
                f"Matilda should have lineages from multiple lines, got {matilda.lineages}"
            )

            # Soloman Sharp (292549429534) — appears in line10 and line11
            soloman = store.get_person_by_ancestry_id("292549429534")
            assert soloman is not None, "Soloman Sharp should exist"

            store.close()
        finally:
            os.unlink(db_path)

    def test_james_d_testerman_null_id(self):
        """James D Testerman has null personId — should be created and logged."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        try:
            report = migrate(_SOURCE_JSON, db_path)
            store = TreeStore(db_path)

            # Find by name search
            results = store.find_persons(name_search="James D Testerman")
            assert len(results) >= 1, (
                "James D Testerman should exist despite null personId"
            )

            # Should appear in warnings
            has_warning = any(
                "null" in w.lower() or "James" in w for w in report.warnings
            )
            assert has_warning, (
                f"Expected warning about null personId, got: {report.warnings[:5]}"
            )

            store.close()
        finally:
            os.unlink(db_path)

    def test_line1_gap_not_filled(self):
        """Line 1 skips the father generation (Darrell gen 0 -> grandfather Foy gen 2).
        No fake gap-filling should occur."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        try:
            migrate(_SOURCE_JSON, db_path)
            store = TreeStore(db_path)

            # Find Darrell (gen 0, null personId)
            darrells = store.find_persons(name_search="James D Testerman")
            assert len(darrells) >= 1

            # Line 1 has Darrell (gen 0) and Foy (gen 2) with no gen-1 person.
            # rebuild_relationships connects gap-of-2 as parent-child (by design),
            # but no fabricated intermediate person should be inserted to fill the gap.
            darrell = darrells[0]

            # Verify no fabricated gen-1 person exists in line1_testerman
            line1_persons = store.find_persons(lineage="line1_testerman")
            gen1_in_line1 = [p for p in line1_persons if p.generation_from_self == 1]
            assert len(gen1_in_line1) == 0, (
                f"No fabricated gen-1 person should exist in line1_testerman, "
                f"got: {[p.name.display for p in gen1_in_line1]}"
            )

            # Foy (gen 2) should be the sole direct parent via gap-of-2 rule
            parents = store.get_parents(darrell.id)
            assert len(parents) == 1, (
                f"Expected exactly 1 parent for Darrell, "
                f"got: {[p.name.display for p in parents]}"
            )
            assert parents[0].name.display == "Foy John Testerman", (
                f"Expected Foy John Testerman as parent, got: {parents[0].name.display}"
            )
            assert parents[0].generation_from_self == 2, (
                f"Foy should be gen 2, got: {parents[0].generation_from_self}"
            )

            store.close()
        finally:
            os.unlink(db_path)

    def test_migration_report_has_line_summaries(self):
        """Report should contain per-line summaries."""
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name

        try:
            report = migrate(_SOURCE_JSON, db_path)
            assert len(report.line_summaries) > 0, "Should have per-line summaries"
        finally:
            os.unlink(db_path)
