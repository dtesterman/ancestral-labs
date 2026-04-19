"""JSON migration — reads Phase 1 extraction JSON and populates TreeStore.

Handles 5 distinct JSON shape variants across 12 family lines,
with deduplication by ancestry_person_id (primary) and name+birth-year (fallback).
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from typing import Optional

from ancestral_graph.date_parser import parse_date
from ancestral_graph.exceptions import (
    DuplicatePersonError,
    DuplicateRelationshipError,
)
from ancestral_graph.location_parser import parse_location
from ancestral_graph.models import (
    MigrationReport,
    NotableDetail,
    Person,
    PersonName,
    Relationship,
    Source,
    VitalEvent,
)
from ancestral_graph.tree_store import TreeStore

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Generation resolution from relationship text
# ---------------------------------------------------------------------------

_RE_NTH_GREAT = re.compile(r"^(\d+)(?:st|nd|rd|th)\s+great[- ]", re.IGNORECASE)
_RE_GREAT_CHAIN = re.compile(r"(great[- ]?)", re.IGNORECASE)
_RE_PARENTHETICAL = re.compile(r"\s*\(.*\)\s*$")


def _resolve_generation(relationship: str) -> Optional[int]:
    """Resolve a relationship text string to a generation number.

    Returns:
        Integer generation number (0=self, 1=parent, 2=grandparent, etc.)
        or None if unrecognized.
    """
    if not relationship:
        return None

    # Strip parenthetical suffixes
    cleaned = _RE_PARENTHETICAL.sub("", relationship).strip()
    lower = cleaned.lower()

    if lower == "self":
        return 0

    if lower in ("father", "mother"):
        return 1

    if lower in (
        "grandfather",
        "grandmother",
        "paternal grandfather",
        "paternal grandmother",
        "maternal grandfather",
        "maternal grandmother",
    ):
        return 2

    # "Nth Great-grandfather/grandmother" pattern -> N + 2
    m = _RE_NTH_GREAT.match(cleaned)
    if m:
        n = int(m.group(1))
        return n + 2

    # "Great-great-...-grandfather/grandmother" pattern
    if "great" in lower:
        count = len(_RE_GREAT_CHAIN.findall(cleaned))
        if count > 0:
            return count + 2

    return None


# ---------------------------------------------------------------------------
# Shape 4 parent string parsing
# ---------------------------------------------------------------------------

_RE_SHAPE4_PARENT = re.compile(
    r"^(.+?)\s*\((\d+),\s*(?:Abt\.?\s*)?(\d{4})-(\d{4})(?:,\s*.*)?\)$"
)
_RE_SHAPE4_PARENT_NAME_ONLY = re.compile(r"^(.+?)\s*\(([^)]+)\)$")


def _parse_shape4_parent_string(raw: Optional[str]) -> Optional[dict]:
    """Parse a Shape 4 parent string like 'Name (personId, birth-death)'.

    Returns dict with name, person_id, birth_year, death_year, or None if unparseable.
    Also handles:
    - 'Name (personId, Abt. birth-death)' — approximate birth
    - 'Name (personId, birth-death, location)' — extra location data
    - 'Name (free text)' — name-only fallback with no structured data
    """
    if not raw:
        return None

    stripped = raw.strip()

    # Standard format with optional Abt. prefix and trailing location
    m = _RE_SHAPE4_PARENT.match(stripped)
    if m:
        return {
            "name": m.group(1).strip(),
            "person_id": m.group(2),
            "birth_year": m.group(3),
            "death_year": m.group(4),
        }

    # Name-only fallback: "Name (free text)" — return name, no structured data
    m = _RE_SHAPE4_PARENT_NAME_ONLY.match(stripped)
    if m:
        name = m.group(1).strip()
        paren_content = m.group(2).strip()
        # Check if paren content starts with a digit (might be a personId)
        pid_match = re.match(r"^(\d{6,})", paren_content)
        if pid_match:
            return {
                "name": name,
                "person_id": pid_match.group(1),
                "birth_year": None,
                "death_year": None,
            }
        # Pure descriptive text — return name only
        return {
            "name": name,
            "person_id": None,
            "birth_year": None,
            "death_year": None,
        }

    return None


# ---------------------------------------------------------------------------
# Deduplication state
# ---------------------------------------------------------------------------


class _DedupState:
    """Tracks seen persons for deduplication during migration."""

    def __init__(self) -> None:
        self.ancestry_id_to_uuid: dict[str, str] = {}
        self.name_birth_to_uuid: dict[tuple[str, str], str] = {}

    def find_existing(
        self, ancestry_id: Optional[str], name: str, birth_year: Optional[str]
    ) -> Optional[str]:
        """Check if a person already exists. Returns existing UUID or None."""
        if ancestry_id and ancestry_id in self.ancestry_id_to_uuid:
            return self.ancestry_id_to_uuid[ancestry_id]

        if birth_year:
            key = (_normalize_name(name), birth_year)
            if key in self.name_birth_to_uuid:
                return self.name_birth_to_uuid[key]

        return None

    def register(
        self,
        uuid: str,
        ancestry_id: Optional[str],
        name: str,
        birth_year: Optional[str],
    ) -> None:
        """Register a person in the dedup state."""
        if ancestry_id:
            self.ancestry_id_to_uuid[ancestry_id] = uuid
        if birth_year:
            key = (_normalize_name(name), birth_year)
            self.name_birth_to_uuid[key] = uuid


def _normalize_name(name: str) -> str:
    """Normalize a name for dedup comparison."""
    # Remove quotes, extra whitespace
    cleaned = re.sub(r'["\']', "", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def _extract_birth_year(birth_date: Optional[str]) -> Optional[str]:
    """Extract a 4-digit year from a date string."""
    if not birth_date:
        return None
    m = re.search(r"(\d{4})", birth_date)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Person construction helpers
# ---------------------------------------------------------------------------


def _build_vital_event(raw: Optional[dict]) -> Optional[VitalEvent]:
    """Build a VitalEvent from a JSON birth/death object."""
    if not raw:
        return None

    date_str = raw.get("date")
    location_str = raw.get("location")

    normalized_date, raw_date = parse_date(date_str)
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

    if not date_str and not location_str:
        return None

    return VitalEvent(
        date=normalized_date,
        date_raw=raw_date,
        location=location_str,
        city=loc.get("city"),
        county=loc.get("county"),
        state=loc.get("state"),
        country=loc.get("country"),
    )


def _build_notable_details(raw_list: Optional[list]) -> list[NotableDetail]:
    """Build NotableDetail list from JSON array of strings."""
    if not raw_list:
        return []
    return [NotableDetail(text=text) for text in raw_list if text]


def _build_sources(raw_list: Optional[list]) -> list[Source]:
    """Build Source list from JSON array of strings."""
    if not raw_list:
        return []
    return [Source(title=title) for title in raw_list if title]


def _is_living(birth_data: Optional[dict], death_data: Optional[dict]) -> bool:
    """Check if a person is living based on their death date."""
    if death_data:
        date_str = death_data.get("date", "")
        if date_str and date_str.lower() == "living":
            return True
    return False


def _strip_parenthetical(name: str) -> str:
    """Remove parenthetical annotations from a name string.

    'Johann Friedrich Fiscus (IMMIGRANT ANCESTOR)' -> 'Johann Friedrich Fiscus'
    'Edward Tipton (IMMIGRANT - 1668 "Friendship" in MD)' -> 'Edward Tipton'
    'Mary "Dolly" Sharp' -> 'Mary "Dolly" Sharp' (quotes are not parentheticals)
    """
    return re.sub(r"\s*\([^)]*\)\s*", " ", name).strip()


def _split_name(full_name: str) -> PersonName:
    """Split a full display name into components."""
    display = full_name.strip()
    # Strip parenthetical annotations before splitting
    clean = _strip_parenthetical(display)

    parts = clean.split()
    if not parts:
        return PersonName(display=display)

    # Handle quoted nicknames: "Mary \"Dolly\" Sharp"
    cleaned_parts = [p.strip('"').strip("'") for p in parts]

    suffix = None
    if cleaned_parts[-1] in ("Jr.", "Sr.", "Jr", "Sr", "II", "III", "IV"):
        suffix = cleaned_parts.pop()

    if len(cleaned_parts) >= 2:
        surname = cleaned_parts[-1]
        given = " ".join(cleaned_parts[:-1])
    elif len(cleaned_parts) == 1:
        surname = cleaned_parts[0]
        given = None
    else:
        surname = None
        given = None

    return PersonName(
        display=display,
        given=given,
        surname=surname,
        suffix=suffix,
    )


# ---------------------------------------------------------------------------
# Shape handlers
# ---------------------------------------------------------------------------


def _process_shape1_people(
    store: TreeStore,
    line_name: str,
    people: list[dict],
    report: MigrationReport,
    dedup: _DedupState,
) -> dict[int, str]:
    """Process a Shape 1/2 people array. Returns {generation: person_uuid} map."""
    gen_to_uuid: dict[int, str] = {}

    for entry in people:
        person_id_str = entry.get("personId")
        name_str = entry.get("name", "Unknown")
        birth_data = entry.get("birth", {})
        death_data = entry.get("death", {})
        relationship = entry.get("relationship", "")

        report.total_persons_in_json += 1

        if not person_id_str:
            report.null_person_id_count += 1
            report.warnings.append(f"Null personId for '{name_str}' in {line_name}")

        birth_event = _build_vital_event(birth_data)
        birth_year = _extract_birth_year(birth_data.get("date"))

        # Generation from relationship text
        gen = _resolve_generation(relationship)
        if gen is None:
            gen = entry.get("generation")

        # Dedup check
        existing_uuid = dedup.find_existing(person_id_str, name_str, birth_year)

        if existing_uuid:
            # Merge into existing
            new_data = Person(
                name=_split_name(name_str),
                ancestry_person_id=person_id_str,
                birth=birth_event,
                death=_build_vital_event(death_data),
                is_living=_is_living(birth_data, death_data),
                gender=None,
                lineages=[line_name],
                generation_from_self=gen,
                notable_details=_build_notable_details(entry.get("notableDetails")),
                sources=_build_sources(entry.get("sources")),
            )
            try:
                store.merge_person(existing_uuid, new_data)
                report.duplicates_merged += 1
            except Exception as e:
                logger.warning("Merge failed for %s: %s", name_str, e)

            if gen is not None:
                gen_to_uuid[gen] = existing_uuid
        else:
            # Create new person
            person = Person(
                name=_split_name(name_str),
                ancestry_person_id=person_id_str,
                birth=birth_event,
                death=_build_vital_event(death_data),
                is_living=_is_living(birth_data, death_data),
                lineages=[line_name],
                generation_from_self=gen,
                notable_details=_build_notable_details(entry.get("notableDetails")),
                sources=_build_sources(entry.get("sources")),
            )

            try:
                store.add_person(person)
                report.unique_persons_created += 1
                dedup.register(person.id, person_id_str, name_str, birth_year)
                if gen is not None:
                    gen_to_uuid[gen] = person.id
            except DuplicatePersonError:
                # Race condition or unexpected dup — try merge
                existing = (
                    store.get_person_by_ancestry_id(person_id_str)
                    if person_id_str
                    else None
                )
                if existing:
                    store.merge_person(existing.id, person)
                    report.duplicates_merged += 1
                    dedup.register(existing.id, person_id_str, name_str, birth_year)
                    if gen is not None:
                        gen_to_uuid[gen] = existing.id

    return gen_to_uuid


def _infer_relationships_consecutive(
    store: TreeStore,
    gen_to_uuid: dict[int, str],
    line_name: str,
    report: MigrationReport,
) -> None:
    """Infer parent-child relationships from consecutive generations.

    Person at gen N+1 is parent of person at gen N.
    """
    sorted_gens = sorted(gen_to_uuid.keys())

    for i in range(len(sorted_gens) - 1):
        child_gen = sorted_gens[i]
        parent_gen = sorted_gens[i + 1]

        # Only connect if they're actually consecutive or close
        if parent_gen - child_gen > 2:
            continue

        child_uuid = gen_to_uuid[child_gen]
        parent_uuid = gen_to_uuid[parent_gen]

        try:
            store.add_relationship(
                Relationship(
                    type="parent_child",
                    person1_id=parent_uuid,
                    person2_id=child_uuid,
                )
            )
            report.relationships_created += 1
        except DuplicateRelationshipError:
            pass  # Already exists from another line


def _process_shape3_generations(
    store: TreeStore,
    line_name: str,
    generations: list[dict],
    report: MigrationReport,
    dedup: _DedupState,
) -> None:
    """Process a Shape 3 generations array (lines 10, 11)."""
    for entry in generations:
        person_id_str = entry.get("personId")
        name_str = entry.get("name", "Unknown")
        birth_data = entry.get("birth", {})
        death_data = entry.get("death", {})
        relationship = entry.get("relationship", "")

        report.total_persons_in_json += 1

        birth_event = _build_vital_event(birth_data)

        gen = _resolve_generation(relationship)
        if gen is None:
            gen = entry.get("gen")

        # Dedup and create/merge the main person
        person_uuid = _create_or_merge_person(
            store,
            dedup,
            report,
            line_name,
            person_id_str,
            name_str,
            birth_event,
            _build_vital_event(death_data),
            _is_living(birth_data, death_data),
            gen,
            entry,
        )

        # Process explicit parents
        parents_data = entry.get("parents", {})
        if parents_data and person_uuid:
            _process_shape3_parents(
                store,
                dedup,
                report,
                line_name,
                parents_data,
                person_uuid,
            )

        # Process marriage/spouse
        marriage_data = entry.get("marriage", {})
        if marriage_data and person_uuid:
            _process_shape3_marriage(
                store,
                dedup,
                report,
                line_name,
                marriage_data,
                person_uuid,
            )


def _process_shape3_parents(
    store: TreeStore,
    dedup: _DedupState,
    report: MigrationReport,
    line_name: str,
    parents_data: dict,
    child_uuid: str,
) -> None:
    """Process Shape 3 explicit parents (nested objects with personId)."""
    for role in ("father", "mother"):
        parent_info = parents_data.get(role)
        if not parent_info or not isinstance(parent_info, dict):
            continue

        parent_name = parent_info.get("name", "Unknown")
        parent_pid = parent_info.get("personId")
        parent_birth_str = parent_info.get("birth", "")
        parent_death_str = parent_info.get("death", "")

        # Parse combined date+location strings
        parent_birth_year = _extract_birth_year(parent_birth_str)

        parent_birth_event = None
        if parent_birth_str:
            norm_date, raw_date = parse_date(parent_birth_str)
            parent_birth_event = VitalEvent(date=norm_date, date_raw=raw_date)

        parent_death_event = None
        if parent_death_str:
            norm_date, raw_date = parse_date(parent_death_str)
            parent_death_event = VitalEvent(date=norm_date, date_raw=raw_date)

        gender = "male" if role == "father" else "female"

        parent_uuid = _create_or_merge_stub(
            store,
            dedup,
            report,
            line_name,
            parent_pid,
            parent_name,
            parent_birth_event,
            parent_death_event,
            gender,
            parent_birth_year,
        )

        if parent_uuid:
            try:
                store.add_relationship(
                    Relationship(
                        type="parent_child",
                        person1_id=parent_uuid,
                        person2_id=child_uuid,
                        parent_type="biological",
                    )
                )
                report.relationships_created += 1
            except DuplicateRelationshipError:
                pass


def _process_shape3_marriage(
    store: TreeStore,
    dedup: _DedupState,
    report: MigrationReport,
    line_name: str,
    marriage_data: dict,
    person_uuid: str,
) -> None:
    """Process Shape 3 marriage object."""
    spouse_str = marriage_data.get("spouse", "")
    if not spouse_str:
        return

    # Parse "Name (personId)" format
    m = re.match(r"^(.+?)\s*\((\d+)\)$", spouse_str)
    if m:
        spouse_name = m.group(1).strip()
        spouse_pid = m.group(2)
    else:
        spouse_name = spouse_str.strip()
        spouse_pid = None

    spouse_uuid = _create_or_merge_stub(
        store,
        dedup,
        report,
        line_name,
        spouse_pid,
        spouse_name,
        None,
        None,
        None,
        None,
    )

    if spouse_uuid:
        marriage_date_str = marriage_data.get("date")
        norm_date, _ = (
            parse_date(marriage_date_str) if marriage_date_str else (None, None)
        )

        try:
            store.add_relationship(
                Relationship(
                    type="spouse",
                    person1_id=person_uuid,
                    person2_id=spouse_uuid,
                    marriage_date=norm_date,
                    marriage_location=marriage_data.get("location"),
                )
            )
            report.relationships_created += 1
        except DuplicateRelationshipError:
            pass


def _process_shape4_generations(
    store: TreeStore,
    line_name: str,
    generations: list[dict],
    report: MigrationReport,
    dedup: _DedupState,
) -> None:
    """Process a Shape 4 generations array (line 12)."""
    for entry in generations:
        person_id_str = entry.get("personId")
        name_str = entry.get("name", "Unknown")
        birth_data = entry.get("birth", {})
        death_data = entry.get("death", {})
        relationship = entry.get("relationship", "")

        report.total_persons_in_json += 1

        birth_event = _build_vital_event(birth_data)

        gen = _resolve_generation(relationship)
        if gen is None:
            gen = entry.get("generation")

        person_uuid = _create_or_merge_person(
            store,
            dedup,
            report,
            line_name,
            person_id_str,
            name_str,
            birth_event,
            _build_vital_event(death_data),
            _is_living(birth_data, death_data),
            gen,
            entry,
        )

        # Process string-format parents
        parents_data = entry.get("parents", {})
        if parents_data and person_uuid:
            _process_shape4_parents(
                store,
                dedup,
                report,
                line_name,
                parents_data,
                person_uuid,
            )

        # Process spouse/spouse2
        if person_uuid:
            for spouse_key in ("spouse", "spouse2"):
                spouse_data = entry.get(spouse_key, {})
                if spouse_data:
                    _process_shape4_spouse(
                        store,
                        dedup,
                        report,
                        line_name,
                        spouse_data,
                        person_uuid,
                    )


def _process_shape4_parents(
    store: TreeStore,
    dedup: _DedupState,
    report: MigrationReport,
    line_name: str,
    parents_data: dict,
    child_uuid: str,
) -> None:
    """Process Shape 4 parent strings like 'Name (personId, birth-death)'."""
    for role in ("father", "mother"):
        parent_str = parents_data.get(role)
        if not parent_str or not isinstance(parent_str, str):
            continue

        parsed = _parse_shape4_parent_string(parent_str)
        if not parsed:
            logger.warning("Could not parse parent string: %s", parent_str)
            continue

        gender = "male" if role == "father" else "female"

        parent_birth = VitalEvent(
            date=parsed["birth_year"], date_raw=parsed["birth_year"]
        )
        parent_death = VitalEvent(
            date=parsed["death_year"], date_raw=parsed["death_year"]
        )

        parent_uuid = _create_or_merge_stub(
            store,
            dedup,
            report,
            line_name,
            parsed["person_id"],
            parsed["name"],
            parent_birth,
            parent_death,
            gender,
            parsed["birth_year"],
        )

        if parent_uuid:
            try:
                store.add_relationship(
                    Relationship(
                        type="parent_child",
                        person1_id=parent_uuid,
                        person2_id=child_uuid,
                        parent_type="biological",
                    )
                )
                report.relationships_created += 1
            except DuplicateRelationshipError:
                pass


def _process_shape4_spouse(
    store: TreeStore,
    dedup: _DedupState,
    report: MigrationReport,
    line_name: str,
    spouse_data: dict,
    person_uuid: str,
) -> None:
    """Process Shape 4 spouse object."""
    spouse_name = spouse_data.get("name", "")
    if not spouse_name:
        return

    spouse_pid = spouse_data.get("personId")
    spouse_birth_str = spouse_data.get("birth", "")
    spouse_death_str = spouse_data.get("death", "")

    spouse_birth_year = _extract_birth_year(spouse_birth_str)

    spouse_birth = None
    if spouse_birth_str:
        norm, raw = parse_date(spouse_birth_str)
        spouse_birth = VitalEvent(date=norm, date_raw=raw)

    spouse_death = None
    if spouse_death_str:
        norm, raw = parse_date(spouse_death_str)
        spouse_death = VitalEvent(date=norm, date_raw=raw)

    spouse_uuid = _create_or_merge_stub(
        store,
        dedup,
        report,
        line_name,
        spouse_pid,
        spouse_name,
        spouse_birth,
        spouse_death,
        None,
        spouse_birth_year,
    )

    if spouse_uuid:
        try:
            store.add_relationship(
                Relationship(
                    type="spouse",
                    person1_id=person_uuid,
                    person2_id=spouse_uuid,
                )
            )
            report.relationships_created += 1
        except DuplicateRelationshipError:
            pass


# ---------------------------------------------------------------------------
# Shared create/merge helpers
# ---------------------------------------------------------------------------


def _create_or_merge_person(
    store: TreeStore,
    dedup: _DedupState,
    report: MigrationReport,
    line_name: str,
    ancestry_id: Optional[str],
    name_str: str,
    birth_event: Optional[VitalEvent],
    death_event: Optional[VitalEvent],
    is_living: bool,
    gen: Optional[int],
    raw_entry: dict,
) -> Optional[str]:
    """Create or merge a main person entry. Returns the person's UUID."""
    birth_year = _extract_birth_year(birth_event.date_raw if birth_event else None)

    existing_uuid = dedup.find_existing(ancestry_id, name_str, birth_year)

    if existing_uuid:
        new_data = Person(
            name=_split_name(name_str),
            ancestry_person_id=ancestry_id,
            birth=birth_event,
            death=death_event,
            is_living=is_living,
            lineages=[line_name],
            generation_from_self=gen,
            notable_details=_build_notable_details(raw_entry.get("notableDetails")),
            sources=_build_sources(raw_entry.get("sources")),
        )
        try:
            store.merge_person(existing_uuid, new_data)
            report.duplicates_merged += 1
        except Exception as e:
            logger.warning("Merge failed for %s: %s", name_str, e)
        return existing_uuid

    person = Person(
        name=_split_name(name_str),
        ancestry_person_id=ancestry_id,
        birth=birth_event,
        death=death_event,
        is_living=is_living,
        lineages=[line_name],
        generation_from_self=gen,
        notable_details=_build_notable_details(raw_entry.get("notableDetails")),
        sources=_build_sources(raw_entry.get("sources")),
    )

    try:
        store.add_person(person)
        report.unique_persons_created += 1
        dedup.register(person.id, ancestry_id, name_str, birth_year)
        return person.id
    except DuplicatePersonError:
        existing = store.get_person_by_ancestry_id(ancestry_id) if ancestry_id else None
        if existing:
            store.merge_person(existing.id, person)
            report.duplicates_merged += 1
            dedup.register(existing.id, ancestry_id, name_str, birth_year)
            return existing.id
        return None


def _create_or_merge_stub(
    store: TreeStore,
    dedup: _DedupState,
    report: MigrationReport,
    line_name: str,
    ancestry_id: Optional[str],
    name_str: str,
    birth_event: Optional[VitalEvent],
    death_event: Optional[VitalEvent],
    gender: Optional[str],
    birth_year: Optional[str],
) -> Optional[str]:
    """Create or merge a stub person (parent/spouse from embedded data)."""
    existing_uuid = dedup.find_existing(ancestry_id, name_str, birth_year)

    if existing_uuid:
        new_data = Person(
            name=_split_name(name_str),
            ancestry_person_id=ancestry_id,
            birth=birth_event,
            death=death_event,
            gender=gender,
            lineages=[line_name],
        )
        try:
            store.merge_person(existing_uuid, new_data)
            report.duplicates_merged += 1
        except Exception as e:
            logger.warning("Stub merge failed for %s: %s", name_str, e)
        return existing_uuid

    person = Person(
        name=_split_name(name_str),
        ancestry_person_id=ancestry_id,
        birth=birth_event,
        death=death_event,
        gender=gender,
        lineages=[line_name],
    )

    try:
        store.add_person(person)
        report.unique_persons_created += 1
        dedup.register(person.id, ancestry_id, name_str, birth_year)
        return person.id
    except DuplicatePersonError:
        existing = store.get_person_by_ancestry_id(ancestry_id) if ancestry_id else None
        if existing:
            store.merge_person(existing.id, person)
            report.duplicates_merged += 1
            dedup.register(existing.id, ancestry_id, name_str, birth_year)
            return existing.id
        return None


# ---------------------------------------------------------------------------
# Line routing
# ---------------------------------------------------------------------------

_SHAPE2_LINES = {"line2_allen_langston", "line4_poynor_fiscus"}
_SHAPE3_LINES = {"line10_thomas", "line11_howland"}
_SHAPE4_LINES = {"line12_mcadoo"}


def _detect_people_arrays(line_data: dict) -> list[tuple[str, list]]:
    """Find all people/generation arrays in a line data dict.

    Returns list of (side_name, people_array) tuples.
    """
    arrays = []
    for key, value in line_data.items():
        if key in (
            "name",
            "lineName",
            "lineDescription",
            "connectionPoint",
            "connectionToTree",
            "metadata",
        ):
            continue
        if isinstance(value, list) and len(value) > 0:
            arrays.append((key, value))
    return arrays


def _process_line(
    store: TreeStore,
    line_key: str,
    line_data: dict,
    report: MigrationReport,
    dedup: _DedupState,
) -> None:
    """Route a line to the appropriate shape handler."""
    line_summary = {"persons_before": report.unique_persons_created}

    if line_key in _SHAPE2_LINES:
        # Shape 2: multiple named sides
        arrays = _detect_people_arrays(line_data)
        for side_name, people in arrays:
            side_label = f"{line_key}.{side_name}"
            gen_map = _process_shape1_people(store, side_label, people, report, dedup)
            _infer_relationships_consecutive(store, gen_map, side_label, report)

    elif line_key in _SHAPE3_LINES:
        # Shape 3: generations with explicit parents
        generations = line_data.get("generations", [])
        _process_shape3_generations(store, line_key, generations, report, dedup)

        # Process additional ancestor arrays (same line, Shape 1 format)
        for key, value in line_data.items():
            if key == "generations":
                continue
            if (
                isinstance(value, list)
                and len(value) > 0
                and isinstance(value[0], dict)
            ):
                if "name" in value[0] or "personId" in value[0]:
                    side_label = f"{line_key}.{key}"
                    gen_map = _process_shape1_people(
                        store,
                        side_label,
                        value,
                        report,
                        dedup,
                    )
                    _infer_relationships_consecutive(
                        store,
                        gen_map,
                        side_label,
                        report,
                    )

    elif line_key in _SHAPE4_LINES:
        # Shape 4: generations with string-format parents
        generations = line_data.get("generations", [])
        _process_shape4_generations(store, line_key, generations, report, dedup)

        # Process additional ancestor arrays
        for key, value in line_data.items():
            if key in (
                "generations",
                "lineName",
                "lineDescription",
                "connectionToTree",
            ):
                continue
            if (
                isinstance(value, list)
                and len(value) > 0
                and isinstance(value[0], dict)
            ):
                if "name" in value[0] or "personId" in value[0]:
                    side_label = f"{line_key}.{key}"
                    gen_map = _process_shape1_people(
                        store,
                        side_label,
                        value,
                        report,
                        dedup,
                    )
                    _infer_relationships_consecutive(
                        store,
                        gen_map,
                        side_label,
                        report,
                    )

    else:
        # Shape 1: simple people array (possibly with additional ancestor arrays)
        people = line_data.get("people", [])
        if people:
            gen_map = _process_shape1_people(store, line_key, people, report, dedup)
            _infer_relationships_consecutive(store, gen_map, line_key, report)

        # Additional ancestor arrays
        for key, value in line_data.items():
            if key in ("name", "people"):
                continue
            if (
                isinstance(value, list)
                and len(value) > 0
                and isinstance(value[0], dict)
            ):
                if "name" in value[0] or "personId" in value[0]:
                    side_label = f"{line_key}.{key}"
                    gen_map = _process_shape1_people(
                        store,
                        side_label,
                        value,
                        report,
                        dedup,
                    )
                    _infer_relationships_consecutive(
                        store,
                        gen_map,
                        side_label,
                        report,
                    )

    line_summary["persons_after"] = report.unique_persons_created
    line_summary["persons_added"] = (
        line_summary["persons_after"] - line_summary["persons_before"]
    )
    report.line_summaries[line_key] = line_summary


# ---------------------------------------------------------------------------
# Main migration entry point
# ---------------------------------------------------------------------------


def migrate(source_path: str, db_path: str) -> MigrationReport:
    """Run the full JSON migration.

    Args:
        source_path: Path to family-tree-extraction-phase1.json
        db_path: Path for the output SQLite database

    Returns:
        MigrationReport with counts and warnings
    """
    report = MigrationReport()
    dedup = _DedupState()

    with open(source_path, encoding="utf-8") as f:
        data = json.load(f)

    store = TreeStore(db_path)

    try:
        # Lines 1-4 are under data["lines"]
        lines_dict = data.get("lines", {})
        for line_key in sorted(lines_dict.keys()):
            logger.info("Processing %s", line_key)
            _process_line(store, line_key, lines_dict[line_key], report, dedup)

        # Lines 5-12 are top-level keys
        for key in sorted(data.keys()):
            if key.startswith("line") and key not in ("lines",):
                logger.info("Processing %s", key)
                _process_line(store, key, data[key], report, dedup)

    finally:
        store.close()

    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate Phase 1 JSON extraction into SQLite tree store.",
    )
    parser.add_argument(
        "--source",
        required=True,
        help="Path to family-tree-extraction-phase1.json",
    )
    parser.add_argument(
        "--db",
        required=True,
        help="Path to output SQLite database",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose logging",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    report = migrate(args.source, args.db)

    print("\n=== Migration Report ===")
    print(f"Total persons in JSON:    {report.total_persons_in_json}")
    print(f"Unique persons created:   {report.unique_persons_created}")
    print(f"Duplicates merged:        {report.duplicates_merged}")
    print(f"Relationships created:    {report.relationships_created}")
    print(f"Null personId count:      {report.null_person_id_count}")
    print(f"Warnings:                 {len(report.warnings)}")

    if report.warnings:
        print("\nWarnings:")
        for w in report.warnings:
            print(f"  - {w}")

    print("\nPer-line summaries:")
    for line_key, summary in sorted(report.line_summaries.items()):
        print(f"  {line_key}: +{summary.get('persons_added', 0)} persons")

    return 0


if __name__ == "__main__":
    sys.exit(main())
