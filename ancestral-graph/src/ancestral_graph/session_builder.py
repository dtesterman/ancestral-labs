"""Session builder — generates token-optimized context payloads for Cowork LLM sessions.

Filters persons by lineage and generation range, includes only relationships
where both endpoints are in the payload, pre-computes human-readable
relationships, and omits null/empty fields for token efficiency.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ancestral_graph.graph_engine import GraphEngine
from ancestral_graph.models import Person, Relationship
from ancestral_graph.tree_store import TreeStore


def build_context(
    store: TreeStore,
    engine: GraphEngine,
    focus_description: str,
    *,
    lineages: Optional[list[str]] = None,
    generation_range: Optional[tuple[int, int]] = None,
    since: Optional[str] = None,
    open_questions: Optional[list[str]] = None,
) -> dict:
    """Build a token-optimized session context payload.

    Args:
        store: The tree store to query.
        engine: The graph engine for relationship computation.
        focus_description: Description of the research focus.
        lineages: Filter to persons in these lineages.
        generation_range: Filter to persons in this generation range (min, max).
        since: ISO timestamp — if provided, include a delta section with
               persons added/modified after this time.
        open_questions: List of research questions to include.

    Returns:
        Dict representing the session context payload.
    """
    # -- Gather filtered persons -------------------------------------------
    all_persons = store.get_all_persons()
    all_rels = store.get_all_relationships()

    filtered = _filter_persons(all_persons, lineages, generation_range)
    filtered_ids = {p.id for p in filtered}

    # -- Filter relationships: both endpoints must be in payload -----------
    filtered_rels = [
        r
        for r in all_rels
        if r.person1_id in filtered_ids and r.person2_id in filtered_ids
    ]

    # -- Serialize persons (omit nulls/empties) ----------------------------
    person_dicts = [_serialize_person(p) for p in filtered]

    # -- Serialize relationships -------------------------------------------
    rel_dicts = [_serialize_relationship(r) for r in filtered_rels]

    # -- Stats -------------------------------------------------------------
    stats = {
        "total_persons_in_tree": len(all_persons),
        "total_relationships_in_tree": len(all_rels),
        "persons_in_payload": len(filtered),
        "relationships_in_payload": len(filtered_rels),
    }

    # -- Build context -----------------------------------------------------
    ctx: dict = {
        "focus": focus_description,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stats": stats,
        "persons": person_dicts,
        "relationships": rel_dicts,
    }

    # -- Delta (optional) --------------------------------------------------
    if since:
        delta_persons = [
            _serialize_person(p)
            for p in filtered
            if p.updated_at and p.updated_at >= since
        ]
        if delta_persons:
            ctx["delta"] = {"persons": delta_persons, "since": since}

    # -- Open questions (optional) -----------------------------------------
    if open_questions:
        ctx["open_questions"] = open_questions

    return ctx


def write_context(context: dict, output_dir: str) -> Path:
    """Write a context payload to a JSON file.

    Args:
        context: The session context dict from build_context.
        output_dir: Directory to write the file to.

    Returns:
        Path to the written file.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    focus = context.get("focus", "session")
    sanitized = _sanitize_filename(focus)
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    filename = f"context_{date_str}_{sanitized}.json"

    path = out_dir / filename
    with open(path, "w", encoding="utf-8") as f:
        json.dump(context, f, indent=2, ensure_ascii=False)

    return path


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _filter_persons(
    persons: list[Person],
    lineages: Optional[list[str]],
    generation_range: Optional[tuple[int, int]],
) -> list[Person]:
    """Filter persons by lineage and/or generation range."""
    result = persons

    if lineages:
        lineage_set = set(lineages)
        result = [p for p in result if any(lin in lineage_set for lin in p.lineages)]

    if generation_range is not None:
        min_gen, max_gen = generation_range
        result = [
            p
            for p in result
            if p.generation_from_self is not None
            and min_gen <= p.generation_from_self <= max_gen
        ]

    return result


def _serialize_person(person: Person) -> dict:
    """Serialize a Person to a dict, omitting null/empty fields."""
    d: dict = {"id": person.id}

    # Name
    d["name"] = person.name.display
    if person.name.given:
        d["given"] = person.name.given
    if person.name.surname:
        d["surname"] = person.name.surname
    if person.name.suffix:
        d["suffix"] = person.name.suffix
    if person.name.alternate_names:
        d["alternate_names"] = list(person.name.alternate_names)

    # IDs
    if person.ancestry_person_id:
        d["ancestry_person_id"] = person.ancestry_person_id
    if person.family_search_id:
        d["family_search_id"] = person.family_search_id

    # Vitals
    if person.birth:
        birth = _serialize_vital_event(person.birth)
        if birth:
            d["birth"] = birth
    if person.death:
        death = _serialize_vital_event(person.death)
        if death:
            d["death"] = death

    if person.is_living:
        d["is_living"] = True
    if person.gender:
        d["gender"] = person.gender

    # Lineages always included (even if empty — needed for context)
    d["lineages"] = person.lineages

    if person.generation_from_self is not None:
        d["generation"] = person.generation_from_self

    # Collections
    if person.notable_details:
        d["notable_details"] = [
            _strip_nulls(
                {"text": nd.text, "category": nd.category, "date_range": nd.date_range}
            )
            for nd in person.notable_details
        ]
    if person.sources:
        d["sources"] = [
            _strip_nulls({"title": s.title, "url": s.url, "type": s.type})
            for s in person.sources
        ]

    if person.confidence.value != "probable":
        d["confidence"] = person.confidence.value
    if person.notes:
        d["notes"] = person.notes

    return d


def _serialize_vital_event(event) -> Optional[dict]:
    """Serialize a VitalEvent, omitting null fields."""
    d = {}
    if event.date:
        d["date"] = event.date
    if event.date_raw and event.date_raw != event.date:
        d["date_raw"] = event.date_raw
    if event.location:
        d["location"] = event.location
    elif any([event.city, event.county, event.state, event.country]):
        parts = []
        if event.city:
            parts.append(event.city)
        if event.county:
            parts.append(f"{event.county} County")
        if event.state:
            parts.append(event.state)
        if event.country:
            parts.append(event.country)
        d["location"] = ", ".join(parts)
    return d if d else None


def _serialize_relationship(rel: Relationship) -> dict:
    """Serialize a Relationship, omitting null fields."""
    d: dict = {
        "type": rel.type,
        "person1_id": rel.person1_id,
        "person2_id": rel.person2_id,
    }
    if rel.marriage_date:
        d["marriage_date"] = rel.marriage_date
    if rel.marriage_location:
        d["marriage_location"] = rel.marriage_location
    if rel.divorce_date:
        d["divorce_date"] = rel.divorce_date
    if rel.parent_type:
        d["parent_type"] = rel.parent_type
    if rel.confidence.value != "probable":
        d["confidence"] = rel.confidence.value
    return d


def _strip_nulls(d: dict) -> dict:
    """Remove keys with None values from a dict."""
    return {k: v for k, v in d.items() if v is not None}


def _sanitize_filename(text: str) -> str:
    """Sanitize a string for use in a filename."""
    sanitized = re.sub(r"[^\w\s-]", "", text.lower())
    sanitized = re.sub(r"[\s]+", "_", sanitized).strip("_")
    return sanitized[:50]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a token-optimized session context payload.",
    )
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--focus", required=True, help="Research focus description")
    parser.add_argument(
        "--lineage", action="append", help="Filter by lineage (repeatable)"
    )
    parser.add_argument("--gen-min", type=int, help="Minimum generation")
    parser.add_argument("--gen-max", type=int, help="Maximum generation")
    parser.add_argument("--since", help="ISO timestamp for delta computation")
    parser.add_argument(
        "--output-dir", default="session_contexts", help="Output directory"
    )
    args = parser.parse_args()

    gen_range = None
    if args.gen_min is not None and args.gen_max is not None:
        gen_range = (args.gen_min, args.gen_max)

    store = TreeStore(args.db)
    engine = GraphEngine(store)

    ctx = build_context(
        store,
        engine,
        focus_description=args.focus,
        lineages=args.lineage,
        generation_range=gen_range,
        since=args.since,
    )

    path = write_context(ctx, args.output_dir)
    store.close()

    print(f"Context written to: {path}")
    print(f"  Persons: {ctx['stats']['persons_in_payload']}")
    print(f"  Relationships: {ctx['stats']['relationships_in_payload']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
