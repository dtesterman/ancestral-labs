"""Tests for ancestral_graph.ingest_processor — extraction inbox processing."""

import json
from pathlib import Path


from ancestral_graph.models import Person, PersonName
from ancestral_graph.tree_store import TreeStore
from ancestral_graph.ingest_processor import process_inbox, process_file


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_inbox(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Create inbox directory structure. Returns (inbox, processed, failed)."""
    inbox = tmp_path / "extraction_inbox"
    processed = inbox / "processed"
    failed = inbox / "failed"
    inbox.mkdir()
    processed.mkdir()
    failed.mkdir()
    return inbox, processed, failed


def _write_batch(inbox: Path, filename: str, records: list[dict]) -> Path:
    """Write a batch JSON file to the inbox."""
    batch = {"records": records}
    path = inbox / filename
    with open(path, "w", encoding="utf-8") as f:
        json.dump(batch, f)
    return path


def _person_record(
    name: str,
    person_id: str | None = None,
    ancestry_id: str | None = None,
    birth_date: str | None = None,
    death_date: str | None = None,
    gender: str | None = None,
    lineages: list[str] | None = None,
) -> dict:
    d: dict = {"record_type": "person", "name": name}
    if person_id:
        d["person_id"] = person_id
    if ancestry_id:
        d["ancestry_person_id"] = ancestry_id
    if birth_date:
        d["birth"] = {"date": birth_date}
    if death_date:
        d["death"] = {"date": death_date}
    if gender:
        d["gender"] = gender
    if lineages:
        d["lineages"] = lineages
    return d


def _relationship_record(
    rel_type: str,
    person1_id: str,
    person2_id: str,
    **kwargs,
) -> dict:
    d = {
        "record_type": "relationship",
        "type": rel_type,
        "person1_id": person1_id,
        "person2_id": person2_id,
    }
    d.update(kwargs)
    return d


# ---------------------------------------------------------------------------
# Valid record processing
# ---------------------------------------------------------------------------


class TestValidPersonRecords:
    def test_create_new_person(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        batch_path = _write_batch(
            inbox,
            "batch1.json",
            [
                _person_record(
                    "John Smith",
                    ancestry_id="ANC-100",
                    birth_date="1850",
                    gender="male",
                ),
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )

        assert report.persons_created == 1
        assert report.persons_merged == 0
        assert report.errors == []

        person = store.get_person_by_ancestry_id("ANC-100")
        assert person is not None
        assert person.name.display == "John Smith"
        assert person.gender == "male"

    def test_merge_existing_person(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        # Pre-populate
        store.add_person(
            Person(
                id="existing-1",
                name=PersonName(display="John Smith"),
                ancestry_person_id="ANC-100",
                lineages=["line_a"],
            )
        )

        batch_path = _write_batch(
            inbox,
            "batch2.json",
            [
                _person_record(
                    "John Smith",
                    ancestry_id="ANC-100",
                    birth_date="1850",
                    lineages=["line_b"],
                ),
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )

        assert report.persons_created == 0
        assert report.persons_merged == 1

        merged = store.get_person_by_ancestry_id("ANC-100")
        assert set(merged.lineages) == {"line_a", "line_b"}

    def test_multiple_persons_in_batch(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        batch_path = _write_batch(
            inbox,
            "batch3.json",
            [
                _person_record("Alice", ancestry_id="A1"),
                _person_record("Bob", ancestry_id="A2"),
                _person_record("Carol", ancestry_id="A3"),
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )
        assert report.persons_created == 3


class TestValidRelationshipRecords:
    def test_create_relationship(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        store.add_person(Person(id="p1", name=PersonName(display="Parent")))
        store.add_person(Person(id="p2", name=PersonName(display="Child")))

        batch_path = _write_batch(
            inbox,
            "rel1.json",
            [
                _relationship_record("parent_child", "p1", "p2"),
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )
        assert report.relationships_created == 1

        rels = store.get_relationships_for_person("p1")
        assert len(rels) == 1
        assert rels[0].type == "parent_child"

    def test_missing_person_in_relationship_warns(self, tmp_path):
        """Missing person references should warn, not crash."""
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        store.add_person(Person(id="p1", name=PersonName(display="Parent")))
        # p2 does NOT exist

        batch_path = _write_batch(
            inbox,
            "rel2.json",
            [
                _relationship_record("parent_child", "p1", "ghost-id"),
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )
        assert report.relationships_created == 0
        assert len(report.warnings) >= 1
        assert any("ghost-id" in w for w in report.warnings)


class TestDocumentRecords:
    def test_source_document_attached_to_person(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        store.add_person(
            Person(
                id="p1",
                name=PersonName(display="Test"),
                ancestry_person_id="ANC-1",
            )
        )

        batch_path = _write_batch(
            inbox,
            "docs.json",
            [
                {
                    "record_type": "source_document",
                    "person_ancestry_id": "ANC-1",
                    "title": "1880 Census",
                    "url": "https://example.com/census",
                    "type": "census",
                },
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )
        assert report.records_processed >= 1

        person = store.get_person_by_ancestry_id("ANC-1")
        assert any(s.title == "1880 Census" for s in person.sources)


# ---------------------------------------------------------------------------
# Invalid batch rejection
# ---------------------------------------------------------------------------


class TestInvalidBatchRejection:
    def test_invalid_json_moves_to_failed(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        bad_file = inbox / "bad.json"
        bad_file.write_text("not valid json {{{", encoding="utf-8")

        report = process_file(
            bad_file, store, processed_dir=processed, failed_dir=failed
        )
        assert len(report.errors) >= 1
        assert (failed / "bad.json").exists()
        assert not bad_file.exists()

    def test_missing_records_key_moves_to_failed(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        bad_file = inbox / "no_records.json"
        with open(bad_file, "w") as f:
            json.dump({"data": []}, f)

        report = process_file(
            bad_file, store, processed_dir=processed, failed_dir=failed
        )
        assert len(report.errors) >= 1
        assert (failed / "no_records.json").exists()

    def test_unknown_record_type_warns(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        batch_path = _write_batch(
            inbox,
            "unknown.json",
            [
                {"record_type": "alien_signal", "data": "beep"},
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )
        assert len(report.warnings) >= 1


# ---------------------------------------------------------------------------
# File lifecycle
# ---------------------------------------------------------------------------


class TestFileLifecycle:
    def test_success_moves_to_processed(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        batch_path = _write_batch(
            inbox,
            "good.json",
            [
                _person_record("Test Person", ancestry_id="TP-1"),
            ],
        )

        process_file(batch_path, store, processed_dir=processed, failed_dir=failed)

        assert (processed / "good.json").exists()
        assert not batch_path.exists()

    def test_failure_moves_to_failed(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        bad_file = inbox / "broken.json"
        bad_file.write_text("{invalid", encoding="utf-8")

        process_file(bad_file, store, processed_dir=processed, failed_dir=failed)

        assert (failed / "broken.json").exists()
        assert not bad_file.exists()


# ---------------------------------------------------------------------------
# process_inbox (batch processing)
# ---------------------------------------------------------------------------


class TestProcessInbox:
    def test_processes_all_json_files(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        _write_batch(inbox, "a.json", [_person_record("Alice", ancestry_id="A1")])
        _write_batch(inbox, "b.json", [_person_record("Bob", ancestry_id="A2")])

        report = process_inbox(inbox, store)

        assert report.persons_created == 2
        assert (processed / "a.json").exists()
        assert (processed / "b.json").exists()

    def test_ignores_non_json_files(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        _write_batch(inbox, "good.json", [_person_record("Alice", ancestry_id="A1")])
        (inbox / "readme.txt").write_text("not a batch", encoding="utf-8")

        report = process_inbox(inbox, store)
        assert report.persons_created == 1
        # txt file should still be in inbox
        assert (inbox / "readme.txt").exists()

    def test_empty_inbox(self, tmp_path):
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        report = process_inbox(inbox, store)
        assert report.persons_created == 0
        assert report.files_processed == 0


# ---------------------------------------------------------------------------
# Two-pass: relationships resolve against same-batch and cross-file persons
# ---------------------------------------------------------------------------


class TestTwoPassResolution:
    def test_relationship_resolves_against_same_batch_person(self, tmp_path):
        """A batch with persons then relationships should resolve within the file."""
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        batch_path = _write_batch(
            inbox,
            "combo.json",
            [
                _person_record("Parent", person_id="p-new-1"),
                _person_record("Child", person_id="p-new-2"),
                _relationship_record("parent_child", "p-new-1", "p-new-2"),
            ],
        )

        report = process_file(
            batch_path, store, processed_dir=processed, failed_dir=failed
        )

        assert report.persons_created == 2
        assert report.relationships_created == 1
        assert not any("not found" in w for w in report.warnings)

    def test_cross_file_relationship_resolves(self, tmp_path):
        """Relationship in a.json references persons created in b.json.
        Under alphabetical ordering a.json is processed first, but two-pass
        across all files ensures persons from b.json exist before relationships."""
        inbox, processed, failed = _make_inbox(tmp_path)
        store = TreeStore(":memory:")

        # a.json has only a relationship — persons are in b.json
        _write_batch(
            inbox,
            "a_rels.json",
            [
                _relationship_record("parent_child", "cross-p1", "cross-p2"),
            ],
        )
        _write_batch(
            inbox,
            "b_persons.json",
            [
                _person_record("Cross Parent", person_id="cross-p1"),
                _person_record("Cross Child", person_id="cross-p2"),
            ],
        )

        report = process_inbox(inbox, store)

        assert report.persons_created == 2
        assert report.relationships_created == 1
        assert not any("not found" in w for w in report.warnings)


# ---------------------------------------------------------------------------
# CLI subcommand (F015)
# ---------------------------------------------------------------------------


class TestCLISubcommand:
    def test_ingest_subcommand_processes_inbox(self, tmp_path):
        """The 'ingest' subcommand invokes process_inbox and returns 0 on success."""
        inbox, processed, _ = _make_inbox(tmp_path)
        db_path = tmp_path / "test.db"
        _write_batch(inbox, "one.json", [_person_record("Alice", ancestry_id="A1")])

        import sys
        from unittest.mock import patch

        from ancestral_graph.__main__ import main

        with patch.object(
            sys,
            "argv",
            ["prog", "ingest", "--inbox", str(inbox), "--db", str(db_path)],
        ):
            exit_code = main()

        assert exit_code == 0
        assert (processed / "one.json").exists()

        # Verify the person was actually written to the database
        store = TreeStore(str(db_path))
        person = store.get_person_by_ancestry_id("A1")
        assert person is not None
        assert person.name.display == "Alice"
        store.close()

    def test_ingest_subcommand_returns_1_on_errors(self, tmp_path):
        """The 'ingest' subcommand returns 1 when batch files have errors."""
        inbox, _, failed = _make_inbox(tmp_path)
        db_path = tmp_path / "test.db"
        bad_file = inbox / "bad.json"
        bad_file.write_text("not valid json {{{", encoding="utf-8")

        import sys
        from unittest.mock import patch

        from ancestral_graph.__main__ import main

        with patch.object(
            sys,
            "argv",
            ["prog", "ingest", "--inbox", str(inbox), "--db", str(db_path)],
        ):
            exit_code = main()

        assert exit_code == 1
        assert (failed / "bad.json").exists()

    def test_ingest_subcommand_appears_in_help(self, capsys):
        """The 'ingest' subcommand is listed in --help output."""
        import sys
        from unittest.mock import patch

        from ancestral_graph.__main__ import main

        with patch.object(sys, "argv", ["prog", "--help"]):
            try:
                main()
            except SystemExit:
                pass

        captured = capsys.readouterr()
        assert "ingest" in captured.out
