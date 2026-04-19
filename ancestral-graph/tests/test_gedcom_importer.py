"""Tests for ancestral_graph.gedcom_importer — GEDCOM 5.5.1 import."""

import os
import tempfile


from ancestral_graph.gedcom_importer import (
    GedcomImportReport,
    _compute_generations,
    _parse_gedcom_name,
    import_gedcom,
)
from ancestral_graph.models import Person, PersonName, Relationship
from ancestral_graph.tree_store import TreeStore

# ---------------------------------------------------------------------------
# Minimal GEDCOM test fixture
# ---------------------------------------------------------------------------

_MINIMAL_GEDCOM = """\
0 HEAD
1 SOUR Test
1 GEDC
2 VERS 5.5.1
2 FORM LINEAGE-LINKED
1 CHAR UTF-8
0 @I1@ INDI
1 NAME John /Smith/
2 GIVN John
2 SURN Smith
1 SEX M
1 BIRT
2 DATE 15 JAN 1850
2 PLAC Richmond, Henrico, Virginia, USA
1 DEAT
2 DATE 3 Mar 1920
2 PLAC Norfolk, Virginia, USA
1 OCCU Farmer
0 @I2@ INDI
1 NAME Mary /Jones/
2 GIVN Mary
2 SURN Jones
1 SEX F
1 BIRT
2 DATE ABT 1855
0 @I3@ INDI
1 NAME John Jr /Smith/
2 GIVN John Jr
2 SURN Smith
2 NSFX Jr
1 SEX M
1 BIRT
2 DATE 1880
0 @S1@ SOUR
1 TITL Census Records 1850
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 CHIL @I3@
1 MARR
2 DATE 12 Jun 1875
2 PLAC Richmond, Virginia, USA
0 TRLR
"""


def _write_gedcom(content: str) -> str:
    """Write GEDCOM content to a temp file and return the path."""
    f = tempfile.NamedTemporaryFile(
        mode="w", suffix=".ged", delete=False, encoding="utf-8"
    )
    f.write(content)
    f.close()
    return f.name


# ---------------------------------------------------------------------------
# Unit tests: name parsing
# ---------------------------------------------------------------------------


class TestParseGedcomName:
    def test_standard_name(self):
        name = _parse_gedcom_name("John /Smith/")
        assert name.display == "John Smith"
        assert name.given == "John"
        assert name.surname == "Smith"

    def test_name_with_suffix(self):
        name = _parse_gedcom_name("John Jr /Smith/ Jr")
        assert name.surname == "Smith"
        assert name.suffix == "Jr"

    def test_name_without_surname_delimiters(self):
        name = _parse_gedcom_name("John Smith")
        assert name.display == "John Smith"

    def test_name_with_middle_name(self):
        name = _parse_gedcom_name("John William /Smith/")
        assert name.given == "John William"
        assert name.surname == "Smith"

    def test_empty_name(self):
        name = _parse_gedcom_name("")
        assert name.display == ""


# ---------------------------------------------------------------------------
# Unit tests: full import
# ---------------------------------------------------------------------------


class TestImportGedcom:
    def test_import_creates_persons(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            report = import_gedcom(ged_path, db_path)
            assert report.individuals_parsed == 3
            assert report.persons_created >= 3
            store = TreeStore(db_path)
            assert store.get_stats()["person_count"] == 3
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_creates_spouse_relationship(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            report = import_gedcom(ged_path, db_path)
            assert report.families_parsed == 1
            store = TreeStore(db_path)
            johns = store.find_persons(name_search="John Smith")
            john = [p for p in johns if "Jr" not in p.name.display][0]
            spouses = store.get_spouses(john.id)
            assert len(spouses) == 1
            assert spouses[0].name.surname == "Jones"
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_creates_parent_child_relationships(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            store = TreeStore(db_path)
            jrs = store.find_persons(name_search="John Jr Smith")
            assert len(jrs) >= 1
            parents = store.get_parents(jrs[0].id)
            assert len(parents) == 2
            parent_surnames = sorted(p.name.surname for p in parents)
            assert parent_surnames == ["Jones", "Smith"]
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_parses_birth_data(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            store = TreeStore(db_path)
            johns = store.find_persons(name_search="John Smith")
            john = [p for p in johns if "Jr" not in p.name.display][0]
            assert john.birth is not None
            assert john.birth.date == "1850-01-15"
            assert john.gender == "male"
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_parses_death_data(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            store = TreeStore(db_path)
            johns = store.find_persons(name_search="John Smith")
            john = [p for p in johns if "Jr" not in p.name.display][0]
            assert john.death is not None
            assert john.death.date == "1920-03-03"
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_captures_occupation(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            store = TreeStore(db_path)
            johns = store.find_persons(name_search="John Smith")
            john = [p for p in johns if "Jr" not in p.name.display][0]
            occupations = [
                d for d in john.notable_details if d.category == "occupation"
            ]
            assert len(occupations) == 1
            assert occupations[0].text == "Farmer"
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_captures_marriage_date(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            store = TreeStore(db_path)
            johns = store.find_persons(name_search="John Smith")
            john = [p for p in johns if "Jr" not in p.name.display][0]
            rels = store.get_relationships_for_person(john.id)
            spouse_rels = [r for r in rels if r.type == "spouse"]
            assert len(spouse_rels) == 1
            assert spouse_rels[0].marriage_date == "1875-06-12"
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_stores_xref_as_ancestry_id(self):
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            store = TreeStore(db_path)
            john = store.get_person_by_ancestry_id("@I1@")
            assert john is not None
            assert john.name.surname == "Smith"
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)

    def test_import_report_structure(self):
        report = GedcomImportReport()
        assert report.individuals_parsed == 0
        assert report.warnings == []


# ---------------------------------------------------------------------------
# Unit tests: generation computation
# ---------------------------------------------------------------------------


class TestComputeGenerations:
    def test_assigns_generations_single_root(self):
        store = TreeStore(":memory:")
        child = Person(id="c", name=PersonName(display="Child"))
        parent = Person(id="p", name=PersonName(display="Parent"))
        grandparent = Person(id="gp", name=PersonName(display="Grandparent"))
        store.add_person(child)
        store.add_person(parent)
        store.add_person(grandparent)
        store.add_relationship(
            Relationship(type="parent_child", person1_id="p", person2_id="c")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="gp", person2_id="p")
        )

        count = _compute_generations(store, ["c"])
        assert count == 3  # child=0, parent=1, grandparent=2

        assert store.get_person("c").generation_from_self == 0
        assert store.get_person("p").generation_from_self == 1
        assert store.get_person("gp").generation_from_self == 2

        # Per-root data should also be stored
        assert store.get_generations("c") == {"c": 0}
        assert store.get_generations("p") == {"c": 1}
        assert store.get_generations("gp") == {"c": 2}

    def test_multi_root_generations(self):
        """Two roots at gen 0, each with their own ancestor chain."""
        store = TreeStore(":memory:")
        # Root A -> PA -> GPA
        store.add_person(Person(id="a", name=PersonName(display="Root A")))
        store.add_person(Person(id="pa", name=PersonName(display="Parent A")))
        store.add_person(Person(id="gpa", name=PersonName(display="GP A")))
        store.add_relationship(
            Relationship(type="parent_child", person1_id="pa", person2_id="a")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="gpa", person2_id="pa")
        )
        # Root B -> PB
        store.add_person(Person(id="b", name=PersonName(display="Root B")))
        store.add_person(Person(id="pb", name=PersonName(display="Parent B")))
        store.add_relationship(
            Relationship(type="parent_child", person1_id="pb", person2_id="b")
        )

        count = _compute_generations(store, ["a", "b"])
        assert count == 5  # a=0, pa=1, gpa=2, b=0, pb=1

        # Both roots are gen 0
        assert store.get_person("a").generation_from_self == 0
        assert store.get_person("b").generation_from_self == 0

        # Per-root data
        assert store.get_generations("pa") == {"a": 1}
        assert store.get_generations("pb") == {"b": 1}

    def test_shared_ancestor_different_distances(self):
        """Shared ancestor has different generation from each root."""
        store = TreeStore(":memory:")
        # Shared ancestor
        store.add_person(Person(id="shared", name=PersonName(display="Shared")))
        # Root A: shared is grandparent (gen 2)
        store.add_person(Person(id="a", name=PersonName(display="Root A")))
        store.add_person(Person(id="pa", name=PersonName(display="Parent A")))
        store.add_relationship(
            Relationship(type="parent_child", person1_id="pa", person2_id="a")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="shared", person2_id="pa")
        )
        # Root B: shared is great-grandparent (gen 3)
        store.add_person(Person(id="b", name=PersonName(display="Root B")))
        store.add_person(Person(id="pb", name=PersonName(display="Parent B")))
        store.add_person(Person(id="gpb", name=PersonName(display="GP B")))
        store.add_relationship(
            Relationship(type="parent_child", person1_id="pb", person2_id="b")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="gpb", person2_id="pb")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="shared", person2_id="gpb")
        )

        _compute_generations(store, ["a", "b"])

        # Per-root: different distances
        gens = store.get_generations("shared")
        assert gens["a"] == 2
        assert gens["b"] == 3

        # generation_from_self = minimum = 2
        assert store.get_person("shared").generation_from_self == 2

        # Shared ancestor detection
        shared_list = store.get_shared_ancestors("a", "b")
        assert len(shared_list) == 1
        person, gen_a, gen_b = shared_list[0]
        assert person.id == "shared"
        assert gen_a == 2
        assert gen_b == 3

    def test_root_xrefs_import(self):
        """Full import with --root-id should assign generations."""
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            report = import_gedcom(ged_path, db_path, root_xrefs=["@I3@"])
            assert report.generations_assigned >= 3
            store = TreeStore(db_path)
            jrs = store.find_persons(name_search="John Jr Smith")
            assert jrs[0].generation_from_self == 0
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)


# ---------------------------------------------------------------------------
# Unit tests: dedup
# ---------------------------------------------------------------------------


class TestDedup:
    def test_duplicate_import_merges_on_xref(self):
        """Importing the same GEDCOM twice should merge on XREF, not duplicate."""
        ged_path = _write_gedcom(_MINIMAL_GEDCOM)
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
            db_path = f.name
        try:
            import_gedcom(ged_path, db_path)
            report2 = import_gedcom(ged_path, db_path)
            assert report2.persons_merged >= 3
            assert report2.persons_created == 0
            store = TreeStore(db_path)
            assert store.get_stats()["person_count"] == 3
            # Verify XREF-based lookup works
            john = store.get_person_by_ancestry_id("@I1@")
            assert john is not None
            store.close()
        finally:
            os.unlink(ged_path)
            os.unlink(db_path)


class TestGenerationRerun:
    def test_rerun_clears_stale_generations(self):
        """Running _compute_generations with a different root clears old values."""
        store = TreeStore(":memory:")
        # Build a small tree: A -> B -> C (A is grandparent)
        store.add_person(
            Person(id="a", name=PersonName(display="A"), generation_from_self=2)
        )
        store.add_person(
            Person(id="b", name=PersonName(display="B"), generation_from_self=1)
        )
        store.add_person(
            Person(id="c", name=PersonName(display="C"), generation_from_self=0)
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="a", person2_id="b")
        )
        store.add_relationship(
            Relationship(type="parent_child", person1_id="b", person2_id="c")
        )

        # Rerun with B as the new root
        count = _compute_generations(store, ["b"])
        assert count == 2  # B=0, A=1 (C is not an ancestor of B)

        b = store.get_person("b")
        assert b is not None
        assert b.generation_from_self == 0
        a = store.get_person("a")
        assert a is not None
        assert a.generation_from_self == 1
        # C should be cleared (was 0 from old root, now unreachable from B)
        c = store.get_person("c")
        assert c is not None
        assert c.generation_from_self is None
