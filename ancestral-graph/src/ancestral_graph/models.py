"""Domain dataclasses for ancestral-graph.

Frozen value objects: PersonName, VitalEvent, NotableDetail, Source
Mutable entities: Person, Relationship, MigrationReport
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4


class Confidence(enum.Enum):
    """Confidence level for person records and relationships."""

    CERTAIN = "certain"
    PROBABLE = "probable"
    POSSIBLE = "possible"
    UNCERTAIN = "uncertain"


# ---------------------------------------------------------------------------
# Frozen value objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PersonName:
    """Display and component parts of a person's name."""

    display: str
    given: Optional[str] = None
    surname: Optional[str] = None
    suffix: Optional[str] = None
    alternate_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class VitalEvent:
    """Birth or death event with normalized and raw date plus location."""

    date: Optional[str] = None
    date_raw: Optional[str] = None
    location: Optional[str] = None
    city: Optional[str] = None
    county: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None


@dataclass(frozen=True)
class NotableDetail:
    """A notable detail about a person (military, migration, occupation, etc.)."""

    text: str
    category: Optional[str] = None
    date_range: Optional[str] = None


@dataclass(frozen=True)
class Source:
    """A source document or record reference."""

    title: str
    url: Optional[str] = None
    type: Optional[str] = None
    extracted_at: Optional[str] = None


# ---------------------------------------------------------------------------
# Mutable entities
# ---------------------------------------------------------------------------


def _new_uuid() -> str:
    return str(uuid4())


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Person:
    """A person in the family tree. Mutable for merge operations."""

    name: PersonName
    id: str = field(default_factory=_new_uuid)
    ancestry_person_id: Optional[str] = None
    family_search_id: Optional[str] = None
    birth: Optional[VitalEvent] = None
    death: Optional[VitalEvent] = None
    is_living: bool = False
    gender: Optional[str] = None
    lineages: list[str] = field(default_factory=list)
    generation_from_self: Optional[int] = None
    notable_details: list[NotableDetail] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    confidence: Confidence = Confidence.PROBABLE
    notes: Optional[str] = None
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)


@dataclass
class Relationship:
    """A relationship between two persons. Mutable for merge operations.

    Convention: for parent_child type, person1 is the parent, person2 is the child.
    """

    type: str  # "parent_child" or "spouse"
    person1_id: str
    person2_id: str
    id: str = field(default_factory=_new_uuid)
    marriage_date: Optional[str] = None
    marriage_location: Optional[str] = None
    divorce_date: Optional[str] = None
    parent_type: Optional[str] = None  # "biological", "adoptive", "step"
    confidence: Confidence = Confidence.PROBABLE
    sources: list[Source] = field(default_factory=list)
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)


@dataclass(frozen=True)
class FamilyGroup:
    """A person bundled with their immediate family members.

    Shallow-frozen: top-level field rebinding is prevented, but the
    contained Person objects are mutable (same pattern as VitalEvent
    inside Person).  Tuples for collections, not lists.
    Populated by TreeStore.get_family_group().
    """

    person: Person
    father: Optional[Person] = None
    mother: Optional[Person] = None
    spouses: tuple[Person, ...] = ()
    children: tuple[Person, ...] = ()


@dataclass
class MigrationReport:
    """Summary of a JSON migration run."""

    total_persons_in_json: int = 0
    unique_persons_created: int = 0
    duplicates_merged: int = 0
    relationships_created: int = 0
    null_person_id_count: int = 0
    warnings: list[str] = field(default_factory=list)
    line_summaries: dict[str, dict] = field(default_factory=dict)
