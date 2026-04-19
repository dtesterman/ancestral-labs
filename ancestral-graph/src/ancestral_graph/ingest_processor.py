"""Ingest processor — processes extraction inbox JSON files into TreeStore.

Validates batch files, deduplicates persons by ancestry_person_id,
creates/merges records, and manages file lifecycle (processed/failed).
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ancestral_graph.date_parser import parse_date
from ancestral_graph.exceptions import (
    DuplicatePersonError,
    DuplicateRelationshipError,
)
from ancestral_graph.location_parser import parse_location
from ancestral_graph.models import (
    NotableDetail,
    Person,
    PersonName,
    Relationship,
    Source,
    VitalEvent,
)
from ancestral_graph.tree_store import TreeStore

logger = logging.getLogger(__name__)


@dataclass
class IngestReport:
    """Summary of an ingest processing run."""

    files_processed: int = 0
    records_processed: int = 0
    persons_created: int = 0
    persons_merged: int = 0
    relationships_created: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def process_inbox(inbox_dir: Path, store: TreeStore) -> IngestReport:
    """Process all *.json files in the inbox directory.

    Uses a two-pass approach across all files:
      Pass 1: create/merge all persons from all files
      Pass 2: resolve relationships, documents, and other record types

    This ensures relationships can reference persons from any file in the
    inbox, regardless of file ordering.

    Args:
        inbox_dir: Path to the extraction_inbox directory.
        store: The TreeStore to merge records into.

    Returns:
        Aggregated IngestReport across all files.
    """
    inbox = Path(inbox_dir)
    processed_dir = inbox / "processed"
    failed_dir = inbox / "failed"
    processed_dir.mkdir(exist_ok=True)
    failed_dir.mkdir(exist_ok=True)

    report = IngestReport()

    # Collect and validate all batch files
    batches: list[tuple[Path, list[dict]]] = []
    for path in sorted(inbox.glob("*.json")):
        records = _parse_and_validate(path, report, failed_dir)
        if records is not None:
            batches.append((path, records))
            report.files_processed += 1

    # Pass 1: create/merge all persons across all files
    for _, records in batches:
        for record in records:
            record_type = record.get("record_type")
            if not record_type:
                report.warnings.append("Record missing record_type")
                continue
            if record_type == "person":
                report.records_processed += 1
                try:
                    _handle_person(record, store, report)
                except Exception as e:
                    report.warnings.append(f"Error processing person record: {e}")

    # Pass 2: relationships, documents, and other record types
    for _, records in batches:
        for record in records:
            record_type = record.get("record_type")
            if not record_type or record_type == "person":
                continue
            report.records_processed += 1
            try:
                if record_type == "relationship":
                    _handle_relationship(record, store, report)
                elif record_type in _DOCUMENT_TYPES:
                    _handle_document(record, store, report)
                else:
                    report.warnings.append(f"Unknown record type: {record_type}")
            except Exception as e:
                report.warnings.append(f"Error processing {record_type} record: {e}")

    # Move all successful files to processed
    for path, _ in batches:
        _move_file(path, processed_dir)

    return report


def process_file(
    path: Path,
    store: TreeStore,
    *,
    processed_dir: Optional[Path] = None,
    failed_dir: Optional[Path] = None,
) -> IngestReport:
    """Process a single extraction batch JSON file.

    Uses a two-pass approach within the file:
      Pass 1: create/merge all persons
      Pass 2: resolve relationships, documents, and other record types

    Args:
        path: Path to the batch JSON file.
        store: The TreeStore to merge records into.
        processed_dir: Directory to move successful files to.
        failed_dir: Directory to move failed files to.

    Returns:
        IngestReport for this file.
    """
    path = Path(path)
    report = IngestReport(files_processed=1)

    records = _parse_and_validate(path, report, failed_dir)
    if records is None:
        return report

    # Pass 1: create/merge all persons
    for record in records:
        record_type = record.get("record_type")
        if not record_type:
            report.warnings.append(f"Record missing record_type in {path.name}")
            continue
        if record_type == "person":
            report.records_processed += 1
            try:
                _handle_person(record, store, report)
            except Exception as e:
                report.warnings.append(f"Error processing person record: {e}")

    # Pass 2: relationships, documents, and other record types
    for record in records:
        record_type = record.get("record_type")
        if not record_type or record_type == "person":
            continue
        report.records_processed += 1
        try:
            if record_type == "relationship":
                _handle_relationship(record, store, report)
            elif record_type in _DOCUMENT_TYPES:
                _handle_document(record, store, report)
            else:
                report.warnings.append(f"Unknown record type: {record_type}")
        except Exception as e:
            report.warnings.append(f"Error processing {record_type} record: {e}")

    # Move to processed
    _move_file(path, processed_dir)
    return report


# ---------------------------------------------------------------------------
# Parsing and validation
# ---------------------------------------------------------------------------

_DOCUMENT_TYPES = {
    "source_document",
    "census_record",
    "vital_record",
    "military_record",
    "immigration_record",
}


def _parse_and_validate(
    path: Path,
    report: IngestReport,
    failed_dir: Optional[Path],
) -> Optional[list[dict]]:
    """Parse and validate a batch JSON file.

    Returns the records list on success, or None on failure (file moved to failed_dir).
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        report.errors.append(f"Invalid JSON in {path.name}: {e}")
        _move_file(path, failed_dir)
        return None

    if not isinstance(data, dict) or "records" not in data:
        report.errors.append(f"Missing 'records' key in {path.name}")
        _move_file(path, failed_dir)
        return None

    records = data["records"]
    if not isinstance(records, list):
        report.errors.append(f"'records' is not a list in {path.name}")
        _move_file(path, failed_dir)
        return None

    return records


# ---------------------------------------------------------------------------
# Person handler
# ---------------------------------------------------------------------------


def _handle_person(record: dict, store: TreeStore, report: IngestReport) -> None:
    """Create or merge a person record."""
    name_str = record.get("name", "Unknown")
    ancestry_id = record.get("ancestry_person_id")
    gender = record.get("gender")
    lineages = record.get("lineages", [])

    birth_event = _build_vital_event(record.get("birth"))
    death_event = _build_vital_event(record.get("death"))

    # Check for existing person by ancestry_id
    existing = store.get_person_by_ancestry_id(ancestry_id) if ancestry_id else None

    if existing:
        # Merge
        new_data = Person(
            name=_split_name(name_str),
            ancestry_person_id=ancestry_id,
            birth=birth_event,
            death=death_event,
            gender=gender,
            lineages=lineages,
            notable_details=_build_notable_details(record.get("notable_details")),
            sources=_build_sources(record.get("sources")),
        )
        store.merge_person(existing.id, new_data)
        report.persons_merged += 1
    else:
        # Create
        person = Person(
            name=_split_name(name_str),
            ancestry_person_id=ancestry_id,
            birth=birth_event,
            death=death_event,
            gender=gender,
            lineages=lineages,
            notable_details=_build_notable_details(record.get("notable_details")),
            sources=_build_sources(record.get("sources")),
        )
        if record.get("person_id"):
            person.id = record["person_id"]

        try:
            store.add_person(person)
            report.persons_created += 1
        except DuplicatePersonError:
            if ancestry_id:
                existing = store.get_person_by_ancestry_id(ancestry_id)
                if existing:
                    store.merge_person(existing.id, person)
                    report.persons_merged += 1


# ---------------------------------------------------------------------------
# Relationship handler
# ---------------------------------------------------------------------------


def _handle_relationship(record: dict, store: TreeStore, report: IngestReport) -> None:
    """Create a relationship, warning on missing person references."""
    rel_type = record.get("type")
    person1_id = record.get("person1_id")
    person2_id = record.get("person2_id")

    if not rel_type or not person1_id or not person2_id:
        report.warnings.append(
            f"Incomplete relationship record: type={rel_type}, p1={person1_id}, p2={person2_id}"
        )
        return

    # Check both persons exist
    if store.get_person(person1_id) is None:
        report.warnings.append(f"person1_id '{person1_id}' not found in store")
        return
    if store.get_person(person2_id) is None:
        report.warnings.append(f"person2_id '{person2_id}' not found in store")
        return

    try:
        store.add_relationship(
            Relationship(
                type=rel_type,
                person1_id=person1_id,
                person2_id=person2_id,
                marriage_date=record.get("marriage_date"),
                marriage_location=record.get("marriage_location"),
                parent_type=record.get("parent_type"),
            )
        )
        report.relationships_created += 1
    except DuplicateRelationshipError:
        report.warnings.append(
            f"Duplicate relationship: {rel_type} {person1_id} -> {person2_id}"
        )


# ---------------------------------------------------------------------------
# Document handler (source_document, census_record, etc.)
# ---------------------------------------------------------------------------


def _handle_document(record: dict, store: TreeStore, report: IngestReport) -> None:
    """Attach a source document to a person."""
    person_ancestry_id = record.get("person_ancestry_id")
    person_id = record.get("person_id")

    # Find the person
    person = None
    if person_ancestry_id:
        person = store.get_person_by_ancestry_id(person_ancestry_id)
    if not person and person_id:
        person = store.get_person(person_id)

    if not person:
        report.warnings.append(
            f"Document record references unknown person: "
            f"ancestry_id={person_ancestry_id}, person_id={person_id}"
        )
        return

    source = Source(
        title=record.get("title", "Unknown"),
        url=record.get("url"),
        type=record.get("type", record.get("record_type")),
        extracted_at=record.get("extracted_at"),
    )

    # Merge the source into the person
    new_data = Person(
        name=person.name,
        sources=[source],
    )
    store.merge_person(person.id, new_data)
    report.records_processed  # already incremented by caller


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_vital_event(raw: Optional[dict]) -> Optional[VitalEvent]:
    if not raw:
        return None
    date_str = raw.get("date")
    location_str = raw.get("location")
    if not date_str and not location_str:
        return None

    norm_date, raw_date = parse_date(date_str) if date_str else (None, None)
    loc = (
        parse_location(location_str)
        if location_str
        else {
            "city": None,
            "county": None,
            "state": None,
            "country": None,
        }
    )

    return VitalEvent(
        date=norm_date,
        date_raw=raw_date,
        location=location_str,
        city=loc.get("city"),
        county=loc.get("county"),
        state=loc.get("state"),
        country=loc.get("country"),
    )


def _strip_parenthetical(name: str) -> str:
    """Remove parenthetical annotations from a name string."""
    return re.sub(r"\s*\([^)]*\)\s*", " ", name).strip()


def _split_name(full_name: str) -> PersonName:
    display = full_name.strip()
    clean = _strip_parenthetical(display)
    parts = clean.split()
    if len(parts) >= 2:
        return PersonName(
            display=display, given=" ".join(parts[:-1]), surname=parts[-1]
        )
    return PersonName(display=display)


def _build_notable_details(raw: Optional[list]) -> list[NotableDetail]:
    if not raw:
        return []
    return [NotableDetail(text=t) for t in raw if isinstance(t, str) and t]


def _build_sources(raw: Optional[list]) -> list[Source]:
    if not raw:
        return []
    result = []
    for item in raw:
        if isinstance(item, str):
            result.append(Source(title=item))
        elif isinstance(item, dict):
            result.append(
                Source(
                    title=item.get("title", "Unknown"),
                    url=item.get("url"),
                    type=item.get("type"),
                )
            )
    return result


def _move_file(path: Path, dest_dir: Optional[Path]) -> None:
    """Move a file to a destination directory."""
    if dest_dir and path.exists():
        dest = dest_dir / path.name
        shutil.move(str(path), str(dest))


def _merge_reports(target: IngestReport, source: IngestReport) -> None:
    """Merge source report into target."""
    target.files_processed += source.files_processed
    target.records_processed += source.records_processed
    target.persons_created += source.persons_created
    target.persons_merged += source.persons_merged
    target.relationships_created += source.relationships_created
    target.warnings.extend(source.warnings)
    target.errors.extend(source.errors)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Process extraction inbox JSON files into the tree store.",
    )
    parser.add_argument(
        "--inbox", required=True, help="Path to extraction_inbox directory"
    )
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    store = TreeStore(args.db)
    report = process_inbox(Path(args.inbox), store)
    store.close()

    print("\n=== Ingest Report ===")
    print(f"Files processed:       {report.files_processed}")
    print(f"Records processed:     {report.records_processed}")
    print(f"Persons created:       {report.persons_created}")
    print(f"Persons merged:        {report.persons_merged}")
    print(f"Relationships created: {report.relationships_created}")
    print(f"Warnings:              {len(report.warnings)}")
    print(f"Errors:                {len(report.errors)}")

    if report.warnings:
        print("\nWarnings:")
        for w in report.warnings:
            print(f"  - {w}")

    if report.errors:
        print("\nErrors:")
        for e in report.errors:
            print(f"  - {e}")

    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
