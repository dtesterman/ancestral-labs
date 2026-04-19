"""Person display formatting — pure functions for human-readable output.

Transforms Person data into formatted strings for console display and
ad-hoc query scripts. No I/O, no store/engine dependency.
"""

from __future__ import annotations

from typing import Optional

from ancestral_graph.models import Person, VitalEvent

_NAME_WIDTH = 45


def format_vital_date(event: Optional[VitalEvent]) -> str:
    """Extract a date string from a VitalEvent, returning '?' if absent.

    Falls back to date_raw when the normalized date is missing.
    """
    if event is None:
        return "?"
    if event.date is not None:
        return event.date
    if event.date_raw is not None:
        return event.date_raw
    return "?"


def format_vital_location(event: Optional[VitalEvent]) -> str:
    """Extract location string from a VitalEvent, returning '?' if absent.

    Falls back to structured fields (city, county, state, country) when
    the composite location string is missing.
    """
    if event is None:
        return "?"
    if event.location is not None:
        return event.location
    parts = [p for p in (event.city, event.county, event.state, event.country) if p]
    if parts:
        return ", ".join(parts)
    return "?"


def format_person_summary(
    person: Person,
    *,
    include_birth: bool = True,
    include_death: bool = True,
    include_location: bool = False,
    include_xref: bool = False,
    include_generation: bool = False,
) -> str:
    """One-line summary of a person.

    Default: 'John Smith (1850 - 1920)'
    With location: 'John Smith (1850 - 1920) born: Virginia, USA'
    With xref: 'John Smith (1850 - 1920) XREF: @I123@'
    With generation: 'gen  5: John Smith (1850 - 1920)'
    """
    parts: list[str] = []

    # Generation prefix
    if include_generation:
        gen = (
            str(person.generation_from_self)
            if person.generation_from_self is not None
            else "?"
        )
        parts.append(f"gen {gen:>2}: ")

    # Name
    parts.append(person.name.display)

    # Date parenthetical
    if include_birth or include_death:
        birth = format_vital_date(person.birth) if include_birth else None
        death = format_vital_date(person.death) if include_death else None
        if include_birth and include_death:
            parts.append(f" ({birth} - {death})")
        elif include_birth:
            parts.append(f" ({birth})")
        else:
            parts.append(f" ({death})")

    # Trailing annotations
    if include_location:
        parts.append(f" born: {format_vital_location(person.birth)}")

    if include_xref:
        xref = person.ancestry_person_id or "?"
        parts.append(f" XREF: {xref}")

    return "".join(parts)


def format_lineage_table(persons: list[Person]) -> str:
    """Multi-line formatted table of a lineage (paternal/maternal line).

    Preserves the input order — callers are responsible for sorting
    (e.g. get_paternal_line / get_maternal_line already return ordered lists).

    Each person gets two lines::

        gen  5: John William Smith                        (1850 - 1920)
               born: Virginia, USA  XREF: @I292540958478@

    Returns the complete formatted string (no trailing newline).
    """
    if not persons:
        return ""

    lines: list[str] = []
    for person in persons:
        gen = (
            str(person.generation_from_self)
            if person.generation_from_self is not None
            else "?"
        )
        birth = format_vital_date(person.birth)
        death = format_vital_date(person.death)
        loc = format_vital_location(person.birth)
        xref = person.ancestry_person_id or "?"

        lines.append(
            f"  gen {gen:>2}: {person.name.display:<{_NAME_WIDTH}} ({birth} - {death})"
        )
        lines.append(f"         born: {loc}  XREF: {xref}")

    return "\n".join(lines)
