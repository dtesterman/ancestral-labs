"""MCP server — exposes ancestral-graph as MCP tools for Claude Code and Cowork.

Wraps TreeStore, GraphEngine, SessionBuilder, and PersonDisplay into
15 MCP tools (12 read + 3 write) over stdio, SSE, or Streamable HTTP transport.

Usage:
    genealogy-mcp                    # stdio (default — for Claude Code child process)
    genealogy-mcp --sse              # SSE on 127.0.0.1:8000
    genealogy-mcp --http             # Streamable HTTP on 127.0.0.1:8000 (/mcp)
    genealogy-mcp --streamable-http  # same as --http
    genealogy-mcp --http 9000        # custom port
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import Context, FastMCP

from ancestral_graph.graph_engine import GraphEngine
from ancestral_graph.models import (
    Confidence,
    Person,
    PersonName,
    Relationship,
    VitalEvent,
)
from ancestral_atlas.person_display import format_person_summary
from ancestral_graph.session_builder import (
    _serialize_person,
    build_context,
    write_context,
)
from ancestral_graph.tree_store import TreeStore

# ---------------------------------------------------------------------------
# Project root resolution
# ---------------------------------------------------------------------------

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_DEFAULT_DB = str(_PROJECT_ROOT / "data" / "tree.db")

# ---------------------------------------------------------------------------
# Lifespan — persistent TreeStore + GraphEngine
# ---------------------------------------------------------------------------


_VALID_CONFIDENCE = {c.value for c in Confidence}
_VALID_REL_TYPES = {"parent_child", "spouse"}
_VALID_PARENT_TYPES = {"biological", "adoptive", "step"}


def _parse_confidence(value: str) -> Confidence:
    """Parse and validate a confidence string, raising ValueError with actionable message."""
    if value not in _VALID_CONFIDENCE:
        raise ValueError(
            f"Invalid confidence '{value}'. "
            f"Must be one of: {', '.join(sorted(_VALID_CONFIDENCE))}"
        )
    return Confidence(value)


@asynccontextmanager
async def _lifespan(server: FastMCP):
    db_path = os.environ.get("GENEALOGY_DB", _DEFAULT_DB)
    store = TreeStore(db_path)
    try:
        engine = GraphEngine(store)
        yield {"store": store, "engine": engine}
    finally:
        store.close()


mcp = FastMCP("genealogy_mcp", lifespan=_lifespan)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _store(ctx: Context) -> TreeStore:
    return ctx.request_context.lifespan_context["store"]


def _engine(ctx: Context) -> GraphEngine:
    return ctx.request_context.lifespan_context["engine"]


def _rebuild_engine(ctx: Context) -> None:
    """Rebuild graph engine after a write mutation."""
    store = _store(ctx)
    state = ctx.request_context.lifespan_context
    state["engine"] = GraphEngine(store)


def _persons_json(persons: list[Person]) -> str:
    results = []
    for p in persons:
        d = _serialize_person(p)
        d["summary"] = format_person_summary(p)
        results.append(d)
    return json.dumps(results, indent=2, ensure_ascii=False)


def _single_person_json(person: Person) -> str:
    d = _serialize_person(person)
    d["summary"] = format_person_summary(person)
    return json.dumps(d, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# READ TOOLS (12)
# ---------------------------------------------------------------------------


@mcp.tool(
    name="genealogy_get_stats",
    annotations={
        "title": "Get Tree Statistics",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_stats(ctx: Context) -> str:
    """Return person and relationship counts for the family tree database."""
    stats = _store(ctx).get_stats()
    return json.dumps(stats, indent=2)


@mcp.tool(
    name="genealogy_find_persons",
    annotations={
        "title": "Search Persons",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_find_persons(
    ctx: Context,
    surname: Optional[str] = None,
    lineage: Optional[str] = None,
    generation_min: Optional[int] = None,
    generation_max: Optional[int] = None,
    name_search: Optional[str] = None,
) -> str:
    """Search persons in the tree by surname, lineage, generation range, or name fragment.

    Args:
        surname: Filter by surname (exact match).
        lineage: Filter by lineage tag (e.g. 'line1_testerman').
        generation_min: Minimum generation number (inclusive).
        generation_max: Maximum generation number (inclusive).
        name_search: Partial name match (case-insensitive).

    Returns:
        JSON array of matching persons with summary lines.
    """
    gen_range = None
    if generation_min is not None and generation_max is not None:
        gen_range = (generation_min, generation_max)

    persons = _store(ctx).find_persons(
        surname=surname,
        lineage=lineage,
        generation_range=gen_range,
        name_search=name_search,
    )
    if not persons:
        return json.dumps({"message": "No persons found matching the criteria."})
    return _persons_json(persons)


@mcp.tool(
    name="genealogy_get_person",
    annotations={
        "title": "Get Person by ID",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_person(ctx: Context, person_id: str) -> str:
    """Get a single person by their UUID.

    Args:
        person_id: The UUID of the person to retrieve.

    Returns:
        JSON object with full person details and summary line, or error if not found.
    """
    person = _store(ctx).get_person(person_id)
    if person is None:
        return json.dumps({"error": f"Person not found: {person_id}"})
    return _single_person_json(person)


@mcp.tool(
    name="genealogy_get_family_group",
    annotations={
        "title": "Get Family Group",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_family_group(ctx: Context, person_id: str) -> str:
    """Get a person with their immediate family: parents, spouses, and children.

    Args:
        person_id: The UUID of the focal person.

    Returns:
        JSON object with person, father, mother, spouses[], and children[].
    """
    fg = _store(ctx).get_family_group(person_id)
    if fg is None:
        return json.dumps({"error": f"Person not found: {person_id}"})

    result: dict = {"person": _serialize_person(fg.person)}
    result["person"]["summary"] = format_person_summary(fg.person)

    if fg.father:
        result["father"] = _serialize_person(fg.father)
        result["father"]["summary"] = format_person_summary(fg.father)
    if fg.mother:
        result["mother"] = _serialize_person(fg.mother)
        result["mother"]["summary"] = format_person_summary(fg.mother)

    if fg.spouses:
        result["spouses"] = []
        for s in fg.spouses:
            d = _serialize_person(s)
            d["summary"] = format_person_summary(s)
            result["spouses"].append(d)

    if fg.children:
        result["children"] = []
        for c in fg.children:
            d = _serialize_person(c)
            d["summary"] = format_person_summary(c)
            result["children"].append(d)

    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool(
    name="genealogy_get_ancestors",
    annotations={
        "title": "Get Ancestors",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_ancestors(
    ctx: Context,
    person_id: str,
    max_generations: Optional[int] = None,
) -> str:
    """Traverse upward from a person to find all ancestors (BFS).

    Args:
        person_id: The UUID of the starting person.
        max_generations: Maximum generations to traverse (None = unlimited).

    Returns:
        JSON array of ancestor persons with summary lines.
    """
    ancestors = _engine(ctx).get_ancestors(person_id, max_gen=max_generations)
    if not ancestors:
        return json.dumps({"message": "No ancestors found.", "person_id": person_id})
    return _persons_json(ancestors)


@mcp.tool(
    name="genealogy_get_descendants",
    annotations={
        "title": "Get Descendants by Generation",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_descendants(
    ctx: Context,
    person_id: str,
    max_generations: Optional[int] = None,
) -> str:
    """Traverse downward from a person to find descendants, grouped by generation.

    Args:
        person_id: The UUID of the starting person.
        max_generations: Maximum generations to traverse (None = unlimited).

    Returns:
        JSON object with generation numbers as keys mapping to person arrays.
    """
    by_gen = _engine(ctx).get_descendants_by_generation(
        person_id, max_gen=max_generations
    )
    if not by_gen:
        return json.dumps({"message": "No descendants found.", "person_id": person_id})

    result = {}
    for gen_num, persons in sorted(by_gen.items()):
        gen_list = []
        for p in persons:
            d = _serialize_person(p)
            d["summary"] = format_person_summary(p)
            gen_list.append(d)
        result[str(gen_num)] = gen_list
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool(
    name="genealogy_get_paternal_line",
    annotations={
        "title": "Get Paternal Line",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_paternal_line(
    ctx: Context,
    person_id: str,
    max_generations: Optional[int] = None,
) -> str:
    """Walk the paternal line (father, grandfather, great-grandfather, ...).

    Args:
        person_id: The UUID of the starting person.
        max_generations: Maximum generations to traverse.

    Returns:
        JSON array of persons along the paternal line.
    """
    line = _engine(ctx).get_paternal_line(person_id, max_gen=max_generations)
    if not line:
        return json.dumps(
            {"message": "No paternal line found.", "person_id": person_id}
        )
    return _persons_json(line)


@mcp.tool(
    name="genealogy_get_maternal_line",
    annotations={
        "title": "Get Maternal Line",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_get_maternal_line(
    ctx: Context,
    person_id: str,
    max_generations: Optional[int] = None,
) -> str:
    """Walk the maternal line (mother, grandmother, great-grandmother, ...).

    Args:
        person_id: The UUID of the starting person.
        max_generations: Maximum generations to traverse.

    Returns:
        JSON array of persons along the maternal line.
    """
    line = _engine(ctx).get_maternal_line(person_id, max_gen=max_generations)
    if not line:
        return json.dumps(
            {"message": "No maternal line found.", "person_id": person_id}
        )
    return _persons_json(line)


@mcp.tool(
    name="genealogy_find_relationship",
    annotations={
        "title": "Find Relationship",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_find_relationship(
    ctx: Context,
    person1_id: str,
    person2_id: str,
) -> str:
    """Compute the human-readable relationship between two persons.

    Args:
        person1_id: UUID of the first person.
        person2_id: UUID of the second person.

    Returns:
        JSON object with the relationship description (e.g. 'First cousin once removed').
    """
    description = _engine(ctx).find_relationship(person1_id, person2_id)
    return json.dumps(
        {
            "person1_id": person1_id,
            "person2_id": person2_id,
            "relationship": description,
        },
        indent=2,
    )


@mcp.tool(
    name="genealogy_compute_cousinship",
    annotations={
        "title": "Compute Cousinship",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_compute_cousinship(
    ctx: Context,
    person1_id: str,
    person2_id: str,
) -> str:
    """Compute detailed cousinship (degree, removal, common ancestors) between two persons.

    Args:
        person1_id: UUID of the first person.
        person2_id: UUID of the second person.

    Returns:
        JSON object with degree, removal, description, and common_ancestors[].
    """
    result = _engine(ctx).compute_cousinship(person1_id, person2_id)
    if result is None:
        return json.dumps(
            {
                "message": "No cousinship found between these persons.",
                "person1_id": person1_id,
                "person2_id": person2_id,
            }
        )
    return json.dumps(
        {
            "degree": result.degree,
            "removal": result.removal,
            "description": result.description,
            "common_ancestors": [
                {
                    "id": a.id,
                    "name": a.name.display,
                    "summary": format_person_summary(a),
                }
                for a in result.common_ancestors
            ],
        },
        indent=2,
        ensure_ascii=False,
    )


@mcp.tool(
    name="genealogy_find_common_ancestors",
    annotations={
        "title": "Find Common Ancestors",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_find_common_ancestors(
    ctx: Context,
    person1_id: str,
    person2_id: str,
) -> str:
    """Find all common ancestors shared by two persons.

    Args:
        person1_id: UUID of the first person.
        person2_id: UUID of the second person.

    Returns:
        JSON array of shared ancestor persons.
    """
    ancestors = _engine(ctx).find_common_ancestors(person1_id, person2_id)
    if not ancestors:
        return json.dumps(
            {
                "message": "No common ancestors found.",
                "person1_id": person1_id,
                "person2_id": person2_id,
            }
        )
    return _persons_json(ancestors)


@mcp.tool(
    name="genealogy_build_context",
    annotations={
        "title": "Build Session Context",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def genealogy_build_context(
    ctx: Context,
    focus: str,
    lineages: Optional[list[str]] = None,
    generation_min: Optional[int] = None,
    generation_max: Optional[int] = None,
    since: Optional[str] = None,
    open_questions: Optional[list[str]] = None,
    write_file: bool = False,
) -> str:
    """Build a token-optimized context payload for a Cowork research session.

    Args:
        focus: Description of the research focus (e.g. 'Testerman immigration research').
        lineages: Filter to persons in these lineage tags.
        generation_min: Minimum generation (inclusive).
        generation_max: Maximum generation (inclusive).
        since: ISO timestamp for delta computation (include persons modified after this time).
        open_questions: Research questions to embed in the context.
        write_file: If True, also write the context to session_contexts/ directory.

    Returns:
        JSON context payload with stats, filtered persons, relationships, and optional delta.
    """
    store = _store(ctx)
    engine = _engine(ctx)

    gen_range = None
    if generation_min is not None and generation_max is not None:
        gen_range = (generation_min, generation_max)

    payload = build_context(
        store,
        engine,
        focus_description=focus,
        lineages=lineages,
        generation_range=gen_range,
        since=since,
        open_questions=open_questions,
    )

    if write_file:
        output_dir = str(_PROJECT_ROOT / "session_contexts")
        path = write_context(payload, output_dir)
        payload["_written_to"] = str(path)

    return json.dumps(payload, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# WRITE TOOLS (3)
# ---------------------------------------------------------------------------


@mcp.tool(
    name="genealogy_add_person",
    annotations={
        "title": "Add Person",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def genealogy_add_person(
    ctx: Context,
    display_name: str,
    given_name: Optional[str] = None,
    surname: Optional[str] = None,
    suffix: Optional[str] = None,
    gender: Optional[str] = None,
    ancestry_person_id: Optional[str] = None,
    family_search_id: Optional[str] = None,
    birth_date: Optional[str] = None,
    birth_location: Optional[str] = None,
    death_date: Optional[str] = None,
    death_location: Optional[str] = None,
    is_living: bool = False,
    lineages: Optional[list[str]] = None,
    confidence: str = "probable",
    notes: Optional[str] = None,
) -> str:
    """Add a new person to the family tree.

    Args:
        display_name: Full display name (e.g. 'Johann Friedrich Fiscus').
        given_name: First/given name.
        surname: Family name / surname.
        suffix: Name suffix (Jr., Sr., III, etc.).
        gender: 'male' or 'female'.
        ancestry_person_id: Ancestry.com person ID.
        family_search_id: FamilySearch.org person ID.
        birth_date: Birth date (normalized, e.g. '1707-01-14').
        birth_location: Birth location string.
        death_date: Death date (normalized).
        death_location: Death location string.
        is_living: Whether the person is living.
        lineages: Lineage tags (e.g. ['line9_fiscus']).
        confidence: Confidence level: certain, probable, possible, uncertain.
        notes: Free-text notes.

    Returns:
        JSON object with the new person's ID and summary.
    """
    try:
        conf = _parse_confidence(confidence)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    name = PersonName(
        display=display_name,
        given=given_name,
        surname=surname,
        suffix=suffix,
    )

    birth = None
    if birth_date or birth_location:
        birth = VitalEvent(date=birth_date, location=birth_location)

    death = None
    if death_date or death_location:
        death = VitalEvent(date=death_date, location=death_location)

    person = Person(
        name=name,
        gender=gender,
        ancestry_person_id=ancestry_person_id,
        family_search_id=family_search_id,
        birth=birth,
        death=death,
        is_living=is_living,
        lineages=lineages or [],
        confidence=conf,
        notes=notes,
    )

    try:
        _store(ctx).add_person(person)
        _rebuild_engine(ctx)
    except Exception as e:
        return json.dumps({"error": str(e)})

    return json.dumps(
        {
            "id": person.id,
            "summary": format_person_summary(person),
            "message": "Person added successfully.",
        },
        indent=2,
    )


@mcp.tool(
    name="genealogy_update_person",
    annotations={
        "title": "Update Person",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def genealogy_update_person(
    ctx: Context,
    person_id: str,
    display_name: Optional[str] = None,
    given_name: Optional[str] = None,
    surname: Optional[str] = None,
    suffix: Optional[str] = None,
    gender: Optional[str] = None,
    ancestry_person_id: Optional[str] = None,
    family_search_id: Optional[str] = None,
    birth_date: Optional[str] = None,
    birth_location: Optional[str] = None,
    death_date: Optional[str] = None,
    death_location: Optional[str] = None,
    is_living: Optional[bool] = None,
    lineages: Optional[list[str]] = None,
    confidence: Optional[str] = None,
    notes: Optional[str] = None,
) -> str:
    """Update an existing person's fields. Only provided fields are changed.

    Args:
        person_id: UUID of the person to update.
        display_name: New display name.
        given_name: New given name.
        surname: New surname.
        suffix: New suffix.
        gender: New gender ('male'/'female').
        ancestry_person_id: New Ancestry.com person ID.
        family_search_id: New FamilySearch.org person ID.
        birth_date: New birth date.
        birth_location: New birth location.
        death_date: New death date.
        death_location: New death location.
        is_living: Whether the person is living.
        lineages: Replace lineages list.
        confidence: New confidence level.
        notes: New notes text.

    Returns:
        JSON object with updated person summary.
    """
    store = _store(ctx)
    person = store.get_person(person_id)
    if person is None:
        return json.dumps({"error": f"Person not found: {person_id}"})

    # Update name if any name field provided
    if any(v is not None for v in [display_name, given_name, surname, suffix]):
        person.name = PersonName(
            display=display_name if display_name is not None else person.name.display,
            given=given_name if given_name is not None else person.name.given,
            surname=surname if surname is not None else person.name.surname,
            suffix=suffix if suffix is not None else person.name.suffix,
            alternate_names=person.name.alternate_names,
        )

    if gender is not None:
        person.gender = gender
    if ancestry_person_id is not None:
        person.ancestry_person_id = ancestry_person_id
    if family_search_id is not None:
        person.family_search_id = family_search_id

    if birth_date is not None or birth_location is not None:
        existing = person.birth or VitalEvent()
        person.birth = VitalEvent(
            date=birth_date if birth_date is not None else existing.date,
            date_raw=existing.date_raw,
            location=birth_location
            if birth_location is not None
            else existing.location,
            city=existing.city,
            county=existing.county,
            state=existing.state,
            country=existing.country,
        )

    if death_date is not None or death_location is not None:
        existing = person.death or VitalEvent()
        person.death = VitalEvent(
            date=death_date if death_date is not None else existing.date,
            date_raw=existing.date_raw,
            location=death_location
            if death_location is not None
            else existing.location,
            city=existing.city,
            county=existing.county,
            state=existing.state,
            country=existing.country,
        )

    if is_living is not None:
        person.is_living = is_living
    if lineages is not None:
        person.lineages = lineages
    if confidence is not None:
        try:
            person.confidence = _parse_confidence(confidence)
        except ValueError as e:
            return json.dumps({"error": str(e)})
    if notes is not None:
        person.notes = notes

    try:
        store.update_person(person)
        _rebuild_engine(ctx)
    except Exception as e:
        return json.dumps({"error": str(e)})

    return json.dumps(
        {
            "id": person.id,
            "summary": format_person_summary(person),
            "message": "Person updated successfully.",
        },
        indent=2,
    )


@mcp.tool(
    name="genealogy_add_relationship",
    annotations={
        "title": "Add Relationship",
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": False,
        "openWorldHint": False,
    },
)
async def genealogy_add_relationship(
    ctx: Context,
    rel_type: str,
    person1_id: str,
    person2_id: str,
    parent_type: Optional[str] = None,
    marriage_date: Optional[str] = None,
    marriage_location: Optional[str] = None,
    confidence: str = "probable",
) -> str:
    """Add a relationship between two persons.

    Args:
        rel_type: 'parent_child' or 'spouse'. For parent_child, person1 is the parent.
        person1_id: UUID of the first person (parent for parent_child relationships).
        person2_id: UUID of the second person (child for parent_child relationships).
        parent_type: For parent_child: 'biological', 'adoptive', or 'step'.
        marriage_date: For spouse relationships: marriage date.
        marriage_location: For spouse relationships: marriage location.
        confidence: Confidence level: certain, probable, possible, uncertain.

    Returns:
        JSON object with the new relationship ID and details.
    """
    # Validate inputs
    if rel_type not in _VALID_REL_TYPES:
        return json.dumps(
            {
                "error": f"Invalid rel_type '{rel_type}'. "
                f"Must be one of: {', '.join(sorted(_VALID_REL_TYPES))}"
            }
        )
    if person1_id == person2_id:
        return json.dumps({"error": "person1_id and person2_id must be different."})
    if parent_type is not None and parent_type not in _VALID_PARENT_TYPES:
        return json.dumps(
            {
                "error": f"Invalid parent_type '{parent_type}'. "
                f"Must be one of: {', '.join(sorted(_VALID_PARENT_TYPES))}"
            }
        )

    try:
        conf = _parse_confidence(confidence)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    rel = Relationship(
        type=rel_type,
        person1_id=person1_id,
        person2_id=person2_id,
        parent_type=parent_type,
        marriage_date=marriage_date,
        marriage_location=marriage_location,
        confidence=conf,
    )

    try:
        _store(ctx).add_relationship(rel)
        _rebuild_engine(ctx)
    except Exception as e:
        return json.dumps({"error": str(e)})

    return json.dumps(
        {
            "id": rel.id,
            "type": rel.type,
            "person1_id": rel.person1_id,
            "person2_id": rel.person2_id,
            "message": "Relationship added successfully.",
        },
        indent=2,
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _parse_transport_args() -> tuple[str, int]:
    """Parse transport flag and optional port from sys.argv.

    Returns:
        (transport, port) where transport is "stdio", "sse", or "streamable-http".
    """
    for flag, transport in (
        ("--streamable-http", "streamable-http"),
        ("--http", "streamable-http"),
        ("--sse", "sse"),
    ):
        if flag in sys.argv:
            idx = sys.argv.index(flag)
            port = 8000
            if idx + 1 < len(sys.argv):
                try:
                    port = int(sys.argv[idx + 1])
                except ValueError:
                    pass
            return transport, port
    return "stdio", 8000


def main():
    """Run the MCP server over stdio, SSE, or Streamable HTTP transport.

    Usage:
        genealogy-mcp                      # stdio for Claude Code
        genealogy-mcp --sse                # SSE on port 8000
        genealogy-mcp --sse 9000           # SSE on custom port
        genealogy-mcp --http               # Streamable HTTP on port 8000 (/mcp)
        genealogy-mcp --streamable-http    # same as --http
    """
    transport, port = _parse_transport_args()
    if transport != "stdio":
        mcp.settings.port = port
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
