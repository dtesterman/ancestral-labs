"""GEDCOM 5.5.1 importer — parse GEDCOM files into TreeStore.

Handles INDI (persons), FAM (families/relationships), and SOUR (sources).
Persists all data to SQLite via TreeStore with dedup on (name, birth_year).
Optional --root-id (repeatable) to compute generation_from_self via BFS.
"""

from __future__ import annotations

import logging
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from gedcom.element.family import FamilyElement
from gedcom.element.individual import IndividualElement
from gedcom.parser import Parser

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

# GEDCOM name pattern: "Given /Surname/ Suffix"
_RE_GEDCOM_NAME = re.compile(r"^(.*?)\s*/([^/]*)/\s*(.*)$")

# Known suffixes
_SUFFIXES = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v"}


@dataclass
class GedcomImportReport:
    """Summary of a GEDCOM import run."""

    source_file: str = ""
    individuals_parsed: int = 0
    families_parsed: int = 0
    persons_created: int = 0
    persons_merged: int = 0
    relationships_created: int = 0
    relationships_skipped: int = 0
    sources_resolved: int = 0
    generations_assigned: int = 0
    warnings: list[str] = field(default_factory=list)


def _normalize_name(name: str) -> str:
    """Normalize a name for dedup matching: lowercase, collapse whitespace."""
    return re.sub(r"\s+", " ", name.lower().strip())


def _extract_birth_year(date_str: Optional[str]) -> Optional[str]:
    """Extract a 4-digit year from a date string for dedup matching."""
    if not date_str:
        return None
    m = re.search(r"(\d{4})", date_str)
    return m.group(1) if m else None


def import_gedcom(
    source_path: str,
    db_path: str,
    root_xrefs: Optional[list[str]] = None,
) -> GedcomImportReport:
    """Import a GEDCOM 5.5.1 file into the TreeStore.

    Args:
        source_path: Path to the .ged file.
        db_path: Path to the SQLite database.
        root_xrefs: Optional list of GEDCOM XREF IDs (e.g. ['@I1@', '@I2@'])
                     for root persons. If provided, generation_from_self is
                     computed via BFS from each root.

    Returns:
        GedcomImportReport with counts and warnings.
    """
    report = GedcomImportReport(source_file=source_path)
    parser = Parser()
    parser.parse_file(source_path)

    store = TreeStore(db_path)

    try:
        return _do_import(parser, store, report, root_xrefs)
    finally:
        store.close()


def _do_import(
    parser: Parser,
    store: TreeStore,
    report: GedcomImportReport,
    root_xrefs: Optional[list[str]],
) -> GedcomImportReport:
    """Inner import logic wrapped for try/finally on store.close()."""
    # Build source record lookup: XREF -> title
    source_records: dict[str, str] = {}
    for element in parser.get_root_child_elements():
        if element.get_tag() == "SOUR" and element.get_pointer():
            for child in element.get_child_elements():
                if child.get_tag() == "TITL":
                    source_records[element.get_pointer()] = child.get_value()
                    break

    # Phase 1: Process INDI records → create/merge Persons
    xref_map: dict[str, str] = {}  # GEDCOM XREF -> internal UUID

    for element in parser.get_root_child_elements():
        if not isinstance(element, IndividualElement):
            continue

        report.individuals_parsed += 1
        person = _indi_to_person(element, source_records)
        xref = element.get_pointer()

        # Store XREF as ancestry_person_id for dedup
        if xref:
            person.ancestry_person_id = xref

        # Dedup: primary key is XREF via ancestry_person_id
        existing = store.get_person_by_ancestry_id(xref) if xref else None

        if existing:
            store.merge_person(existing.id, person)
            xref_map[xref] = existing.id
            report.persons_merged += 1
            logger.info("Merged %s into existing %s", person.name.display, existing.id)
        else:
            try:
                store.add_person(person)
            except DuplicatePersonError:
                report.warnings.append(
                    f"Duplicate person skipped: {person.name.display}"
                )
                continue
            xref_map[xref] = person.id
            report.persons_created += 1
            logger.info("Created %s (%s)", person.name.display, person.id)

    # Phase 2: Process FAM records → create Relationships
    for element in parser.get_root_child_elements():
        if not isinstance(element, FamilyElement):
            continue

        report.families_parsed += 1
        relationships = _fam_to_relationships(
            parser, element, xref_map, warnings=report.warnings
        )

        for rel in relationships:
            try:
                store.add_relationship(rel)
                report.relationships_created += 1
            except DuplicateRelationshipError:
                report.relationships_skipped += 1
            except Exception as exc:
                report.warnings.append(f"Relationship error: {exc}")

    # Phase 3: Compute generations if root_xrefs provided
    if root_xrefs:
        root_uuids = []
        for xref in root_xrefs:
            if xref in xref_map:
                root_uuids.append(xref_map[xref])
            else:
                report.warnings.append(f"root_xref {xref} not found in GEDCOM")
        if root_uuids:
            report.generations_assigned = _compute_generations(store, root_uuids)
        else:
            # All roots invalid — clear stale generation data
            store.clear_all_generations()

    return report


def _parse_gedcom_name(name_value: str) -> PersonName:
    """Parse a GEDCOM name string into a PersonName.

    GEDCOM format: 'Given Names /Surname/ Suffix'
    The /surname/ delimiters are the standard convention.
    """
    if not name_value:
        return PersonName(display="")

    m = _RE_GEDCOM_NAME.match(name_value)
    if m:
        given = m.group(1).strip()
        surname = m.group(2).strip()
        suffix_part = m.group(3).strip()

        # Check if suffix_part is a known suffix
        suffix = suffix_part if suffix_part.lower() in _SUFFIXES else None
        display = f"{given} {surname}".strip()
        if suffix:
            display = f"{display} {suffix}"

        return PersonName(
            display=display,
            given=given or None,
            surname=surname or None,
            suffix=suffix,
        )

    # No /surname/ delimiters — treat as plain name
    return PersonName(display=name_value.strip())


def _indi_to_person(
    indi: IndividualElement,
    source_records: dict[str, str],
) -> Person:
    """Convert a python-gedcom IndividualElement to a Person model."""
    # Name — prefer structured subfields (GIVN, SURN, NSFX) over free-text NAME
    given_name, surname = indi.get_name()
    all_names = indi.get_all_names()

    # Extract NSFX from subfields
    nsfx = None
    for child in indi.get_child_elements():
        if child.get_tag() == "NAME":
            for sub in child.get_child_elements():
                if sub.get_tag() == "NSFX":
                    nsfx = sub.get_value()
                    break
            break

    # Build primary name: parse from GEDCOM string, then overlay subfield data
    if all_names:
        primary_name = _parse_gedcom_name(all_names[0])
    else:
        display = f"{given_name} {surname}".strip()
        primary_name = PersonName(
            display=display,
            given=given_name or None,
            surname=surname or None,
        )

    # Overlay structured subfields when available
    effective_given = primary_name.given or given_name or None
    effective_surname = primary_name.surname or surname or None
    effective_suffix = nsfx or primary_name.suffix
    effective_display = f"{effective_given or ''} {effective_surname or ''}".strip()
    if effective_suffix:
        effective_display = f"{effective_display} {effective_suffix}"

    primary_name = PersonName(
        display=effective_display or primary_name.display,
        given=effective_given,
        surname=effective_surname,
        suffix=effective_suffix,
        alternate_names=primary_name.alternate_names,
    )

    # Alternate names
    alt_names = []
    if len(all_names) > 1:
        for name_str in all_names[1:]:
            parsed = _parse_gedcom_name(name_str)
            if parsed.display:
                alt_names.append(parsed.display)
    if alt_names:
        primary_name = PersonName(
            display=primary_name.display,
            given=primary_name.given,
            surname=primary_name.surname,
            suffix=primary_name.suffix,
            alternate_names=tuple(alt_names),
        )

    # Gender
    gender_raw = indi.get_gender()
    gender = None
    if gender_raw == "M":
        gender = "male"
    elif gender_raw == "F":
        gender = "female"

    # Birth and death
    birth = _event_to_vital(indi, "BIRT")
    death = _event_to_vital(indi, "DEAT")

    # Occupation
    notable_details = []
    occupation = indi.get_occupation()
    if occupation:
        notable_details.append(NotableDetail(text=occupation, category="occupation"))

    # Sources
    sources = _resolve_sources(indi, source_records)

    # Notes
    notes = None
    for child in indi.get_child_elements():
        if child.get_tag() == "NOTE":
            note_text = child.get_multi_line_value()
            if note_text:
                notes = note_text
                break

    return Person(
        name=primary_name,
        gender=gender,
        birth=birth,
        death=death,
        is_living=not indi.is_deceased(),
        notable_details=notable_details,
        sources=sources,
        notes=notes,
    )


def _fam_to_relationships(
    parser: Parser,
    fam: FamilyElement,
    xref_map: dict[str, str],
    warnings: Optional[list[str]] = None,
) -> list[Relationship]:
    """Convert a GEDCOM FAM element to Relationship models."""
    relationships: list[Relationship] = []
    fam_xref = fam.get_pointer() or "unknown"

    # Extract HUSB, WIFE, CHIL pointers from FAM children
    husb_xref = None
    wife_xref = None
    chil_xrefs: list[str] = []
    marriage_date_raw = None
    marriage_place_raw = None
    divorce_date_raw = None

    for child in fam.get_child_elements():
        tag = child.get_tag()
        if tag == "HUSB":
            husb_xref = child.get_value()
        elif tag == "WIFE":
            wife_xref = child.get_value()
        elif tag == "CHIL":
            chil_xrefs.append(child.get_value())
        elif tag == "MARR":
            for sub in child.get_child_elements():
                if sub.get_tag() == "DATE":
                    marriage_date_raw = sub.get_value()
                elif sub.get_tag() == "PLAC":
                    marriage_place_raw = sub.get_value()
        elif tag == "DIV":
            for sub in child.get_child_elements():
                if sub.get_tag() == "DATE":
                    divorce_date_raw = sub.get_value()

    # Normalize marriage date/place
    marriage_date = None
    marriage_location = None
    if marriage_date_raw:
        normalized, _ = parse_date(marriage_date_raw)
        marriage_date = normalized
    if marriage_place_raw:
        marriage_location = marriage_place_raw

    divorce_date = None
    if divorce_date_raw:
        normalized, _ = parse_date(divorce_date_raw)
        divorce_date = normalized

    # Spouse relationship
    husb_uuid = xref_map.get(husb_xref) if husb_xref else None
    wife_uuid = xref_map.get(wife_xref) if wife_xref else None

    # Warn on unresolved pointers
    if husb_xref and not husb_uuid and warnings is not None:
        warnings.append(f"FAM {fam_xref}: HUSB {husb_xref} not found in INDI records")
    if wife_xref and not wife_uuid and warnings is not None:
        warnings.append(f"FAM {fam_xref}: WIFE {wife_xref} not found in INDI records")

    if husb_uuid and wife_uuid:
        relationships.append(
            Relationship(
                type="spouse",
                person1_id=husb_uuid,
                person2_id=wife_uuid,
                marriage_date=marriage_date,
                marriage_location=marriage_location,
                divorce_date=divorce_date,
            )
        )

    # Parent-child relationships
    for chil_xref in chil_xrefs:
        chil_uuid = xref_map.get(chil_xref)
        if not chil_uuid:
            if warnings is not None:
                warnings.append(
                    f"FAM {fam_xref}: CHIL {chil_xref} not found in INDI records"
                )
            continue
        if husb_uuid:
            relationships.append(
                Relationship(
                    type="parent_child",
                    person1_id=husb_uuid,
                    person2_id=chil_uuid,
                )
            )
        if wife_uuid:
            relationships.append(
                Relationship(
                    type="parent_child",
                    person1_id=wife_uuid,
                    person2_id=chil_uuid,
                )
            )

    return relationships


def _event_to_vital(element: IndividualElement, event_tag: str) -> Optional[VitalEvent]:
    """Extract a VitalEvent from a GEDCOM birth or death event."""
    if event_tag == "BIRT":
        date_raw, place_raw, _ = element.get_birth_data()
    elif event_tag == "DEAT":
        date_raw, place_raw, _ = element.get_death_data()
    else:
        return None

    if not date_raw and not place_raw:
        return None

    # Normalize date
    date_normalized = None
    if date_raw:
        date_normalized, _ = parse_date(date_raw)

    # Parse location
    location_parts: dict[str, Optional[str]] = {}
    if place_raw:
        location_parts = parse_location(place_raw)

    return VitalEvent(
        date=date_normalized,
        date_raw=date_raw or None,
        location=place_raw or None,
        city=location_parts.get("city"),
        county=location_parts.get("county"),
        state=location_parts.get("state"),
        country=location_parts.get("country"),
    )


def _resolve_sources(
    indi: IndividualElement,
    source_records: dict[str, str],
) -> list[Source]:
    """Extract Source objects from an individual's SOUR citations."""
    sources: list[Source] = []
    for child in indi.get_child_elements():
        if child.get_tag() == "SOUR":
            xref = child.get_value()
            if xref and xref in source_records:
                sources.append(Source(title=source_records[xref]))
    return sources


def _compute_generations(
    store: TreeStore,
    root_uuids: list[str],
) -> int:
    """Compute generation_from_self for ancestors of one or more root persons.

    Each root is seeded at generation 0. Each root gets an independent BFS pass
    so generation distances are accurate per root. The per-root data is stored
    in the person_generations table. After all roots are processed,
    generation_from_self on Person is set to the minimum across all roots.

    Args:
        store: The TreeStore containing imported persons.
        root_uuids: Internal UUIDs of root persons (all treated as generation 0).

    Returns:
        Number of persons updated with generation data.
    """
    # Clear all stale generation data
    store.clear_all_generations()

    # Track all persons touched across all roots
    all_person_gens: dict[str, int] = {}  # person_id -> min generation

    for root_uuid in root_uuids:
        root = store.get_person(root_uuid)
        if not root:
            continue

        # Independent BFS per root
        visited: set[str] = set()
        queue: deque[tuple[str, int]] = deque()
        queue.append((root_uuid, 0))

        while queue:
            person_id, gen = queue.popleft()
            if person_id in visited:
                continue
            visited.add(person_id)

            person = store.get_person(person_id)
            if not person:
                continue

            # Store per-root generation
            store.set_generation(person_id, root_uuid, gen)

            # Track minimum generation across all roots
            if person_id not in all_person_gens or gen < all_person_gens[person_id]:
                all_person_gens[person_id] = gen

            # Add parents to queue
            for parent in store.get_parents(person_id):
                if parent.id not in visited:
                    queue.append((parent.id, gen + 1))

    # Update generation_from_self with the minimum across all roots
    for person_id, min_gen in all_person_gens.items():
        person = store.get_person(person_id)
        if person:
            person.generation_from_self = min_gen
            store.update_person(person)

    return len(all_person_gens)
