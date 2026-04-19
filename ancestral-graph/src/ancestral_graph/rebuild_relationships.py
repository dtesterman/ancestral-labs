"""Rebuild relationships — infer missing parent-child relationships from stored data.

Scans all persons in the store, groups by lineage, and creates parent-child
relationships between consecutive generations. Does not delete existing
relationships — only adds missing ones.
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass, field

from ancestral_graph.exceptions import DuplicateRelationshipError
from ancestral_graph.models import Relationship
from ancestral_graph.tree_store import TreeStore

logger = logging.getLogger(__name__)


@dataclass
class RebuildReport:
    """Summary of a relationship rebuild run."""

    lineages_scanned: int = 0
    relationships_added: int = 0
    relationships_skipped: int = 0
    warnings: list[str] = field(default_factory=list)


def rebuild(store: TreeStore) -> RebuildReport:
    """Infer and create missing parent-child relationships from generation data.

    Algorithm:
    1. Load all persons, build existing relationship edge set
    2. For each unique lineage:
       a. Get persons with generation_from_self set
       b. Sort by generation ascending
       c. Connect consecutive pairs (gap <= 2) as parent-child
       d. Skip if relationship already exists

    Args:
        store: The TreeStore to scan and update.

    Returns:
        RebuildReport with counts.
    """
    report = RebuildReport()

    # Build set of existing edges for fast lookup
    existing_edges: set[tuple[str, str, str]] = set()
    for rel in store.get_all_relationships():
        existing_edges.add((rel.type, rel.person1_id, rel.person2_id))

    # Collect all unique lineages
    all_persons = store.get_all_persons()
    lineages: set[str] = set()
    for person in all_persons:
        for lin in person.lineages:
            lineages.add(lin)

    # Process each lineage independently
    for lineage in sorted(lineages):
        report.lineages_scanned += 1
        persons_in_lineage = store.find_persons(lineage=lineage)

        # Filter to persons with generation data, sort ascending
        with_gen = [p for p in persons_in_lineage if p.generation_from_self is not None]
        with_gen.sort(key=lambda p: p.generation_from_self)

        # Connect consecutive pairs
        for i in range(len(with_gen) - 1):
            child = with_gen[i]
            parent = with_gen[i + 1]

            gap = parent.generation_from_self - child.generation_from_self
            if gap > 2 or gap <= 0:
                continue

            edge = ("parent_child", parent.id, child.id)
            if edge in existing_edges:
                report.relationships_skipped += 1
                continue

            try:
                store.add_relationship(
                    Relationship(
                        type="parent_child",
                        person1_id=parent.id,
                        person2_id=child.id,
                    )
                )
                report.relationships_added += 1
                existing_edges.add(edge)
            except DuplicateRelationshipError:
                report.relationships_skipped += 1

    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild missing parent-child relationships from generation data.",
    )
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    store = TreeStore(args.db)
    report = rebuild(store)
    store.close()

    print("\n=== Rebuild Report ===")
    print(f"Lineages scanned:      {report.lineages_scanned}")
    print(f"Relationships added:   {report.relationships_added}")
    print(f"Relationships skipped: {report.relationships_skipped} (already existed)")

    if report.warnings:
        print("\nWarnings:")
        for w in report.warnings:
            print(f"  - {w}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
