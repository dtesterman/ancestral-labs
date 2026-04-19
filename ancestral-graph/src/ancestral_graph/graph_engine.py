"""Graph engine — networkx-based relationship computation and cousinship.

Loads persons and relationships from TreeStore into a networkx DiGraph
(parent->child directed edges) for traversal and relationship computation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import networkx as nx

from ancestral_graph.models import Person
from ancestral_graph.tree_store import TreeStore


@dataclass
class CousinshipResult:
    """Result of a cousinship computation."""

    degree: int  # 0 = sibling, 1 = first cousin, etc.
    removal: int  # 0 = same generation, 1 = once removed, etc.
    common_ancestors: list[Person]
    description: str
    path: list[str] = field(default_factory=list)


class GraphEngine:
    """Computes relationships and traversals over the family tree graph."""

    def __init__(self, store: TreeStore) -> None:
        self._store = store
        self._graph = nx.DiGraph()  # parent -> child directed edges
        self._spouse_graph = nx.Graph()  # undirected spouse edges
        self._persons: dict[str, Person] = {}
        self._load()

    def _load(self) -> None:
        """Load all persons and relationships from the store."""
        for person in self._store.get_all_persons():
            self._persons[person.id] = person
            self._graph.add_node(person.id)
            self._spouse_graph.add_node(person.id)

        for rel in self._store.get_all_relationships():
            if rel.type == "parent_child":
                # Directed: parent -> child
                self._graph.add_edge(rel.person1_id, rel.person2_id)
            elif rel.type == "spouse":
                self._spouse_graph.add_edge(rel.person1_id, rel.person2_id)

    def _get_person(self, person_id: str) -> Optional[Person]:
        return self._persons.get(person_id)

    def person_count(self) -> int:
        return len(self._persons)

    def relationship_count(self) -> int:
        return self._graph.number_of_edges() + self._spouse_graph.number_of_edges()

    # -- Ancestor / Descendant traversal ------------------------------------

    def get_ancestors(
        self, person_id: str, max_gen: Optional[int] = None
    ) -> list[Person]:
        """Get all ancestors of a person via BFS upward through parent edges.

        Args:
            person_id: The person to find ancestors of.
            max_gen: Maximum generations to traverse (1=parents, 2=grandparents, etc.)
        """
        if person_id not in self._graph:
            return []

        ancestors: list[Person] = []
        visited: set[str] = set()
        # BFS: (node_id, depth)
        queue: list[tuple[str, int]] = [(person_id, 0)]

        while queue:
            current, depth = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            if current != person_id:
                person = self._get_person(current)
                if person:
                    ancestors.append(person)

            if max_gen is not None and depth >= max_gen:
                continue

            # Parents are predecessors in the directed graph (parent -> child)
            for parent_id in self._graph.predecessors(current):
                if parent_id not in visited:
                    queue.append((parent_id, depth + 1))

        return ancestors

    def get_descendants(
        self, person_id: str, max_gen: Optional[int] = None
    ) -> list[Person]:
        """Get all descendants of a person via BFS downward through child edges.

        Args:
            person_id: The person to find descendants of.
            max_gen: Maximum generations to traverse (1=children, 2=grandchildren, etc.)
        """
        if person_id not in self._graph:
            return []

        descendants: list[Person] = []
        visited: set[str] = set()
        queue: list[tuple[str, int]] = [(person_id, 0)]

        while queue:
            current, depth = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            if current != person_id:
                person = self._get_person(current)
                if person:
                    descendants.append(person)

            if max_gen is not None and depth >= max_gen:
                continue

            for child_id in self._graph.successors(current):
                if child_id not in visited:
                    queue.append((child_id, depth + 1))

        return descendants

    def get_descendants_by_generation(
        self, person_id: str, max_gen: Optional[int] = None
    ) -> dict[int, list[Person]]:
        """Get descendants grouped by generation distance.

        Args:
            person_id: The person to find descendants of.
            max_gen: Maximum generations to traverse. None = unlimited.
                     0 returns empty (no descendants at depth 0).

        Returns:
            Dict mapping generation distance to list of persons:
            {1: [children], 2: [grandchildren], ...}
            Order within each bucket is unspecified. Each person appears
            once at its minimum BFS depth (visited guard).
        """
        if person_id not in self._graph:
            return {}

        result: dict[int, list[Person]] = {}
        visited: set[str] = set()
        queue: list[tuple[str, int]] = [(person_id, 0)]

        while queue:
            current, depth = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            if current != person_id:
                person = self._get_person(current)
                if person:
                    result.setdefault(depth, []).append(person)

            if max_gen is not None and depth >= max_gen:
                continue

            for child_id in self._graph.successors(current):
                if child_id not in visited:
                    queue.append((child_id, depth + 1))

        return result

    # -- Common ancestors ---------------------------------------------------

    def _ancestor_depth_map(self, person_id: str) -> dict[str, int]:
        """BFS upward to build {ancestor_id: depth} map."""
        depths: dict[str, int] = {person_id: 0}
        queue: list[tuple[str, int]] = [(person_id, 0)]

        while queue:
            current, depth = queue.pop(0)
            for parent_id in self._graph.predecessors(current):
                if parent_id not in depths:
                    depths[parent_id] = depth + 1
                    queue.append((parent_id, depth + 1))

        return depths

    def find_common_ancestors(self, id1: str, id2: str) -> list[Person]:
        """Find all common ancestors of two persons."""
        depths1 = self._ancestor_depth_map(id1)
        depths2 = self._ancestor_depth_map(id2)

        common_ids = set(depths1.keys()) & set(depths2.keys())
        # Remove the persons themselves
        common_ids.discard(id1)
        common_ids.discard(id2)

        # If one is an ancestor of the other, include them
        if id1 in depths2:
            common_ids.add(id1)
        if id2 in depths1:
            common_ids.add(id2)

        return [self._get_person(pid) for pid in common_ids if self._get_person(pid)]

    # -- Cousinship ---------------------------------------------------------

    def compute_cousinship(self, id1: str, id2: str) -> Optional[CousinshipResult]:
        """Compute the cousinship between two persons.

        Algorithm:
        1. BFS upward from both to build ancestor depth maps
        2. Find common ancestors
        3. For closest common ancestor: degree = min(d1, d2) - 1, removal = |d1 - d2|
        4. Special cases: direct ancestor, siblings, uncle/aunt
        """
        if id1 == id2:
            return CousinshipResult(
                degree=0,
                removal=0,
                common_ancestors=[],
                description="Same person",
            )

        depths1 = self._ancestor_depth_map(id1)
        depths2 = self._ancestor_depth_map(id2)

        common_ids = set(depths1.keys()) & set(depths2.keys())
        common_ids.discard(id1)
        common_ids.discard(id2)

        # Check direct ancestor relationship
        if id2 in depths1:
            d = depths1[id2]
            p2 = self._get_person(id2)
            return CousinshipResult(
                degree=0,
                removal=0,
                common_ancestors=[p2] if p2 else [],
                description=f"Direct ancestor ({d} generation{'s' if d != 1 else ''} up)",
            )
        if id1 in depths2:
            d = depths2[id1]
            p1 = self._get_person(id1)
            return CousinshipResult(
                degree=0,
                removal=0,
                common_ancestors=[p1] if p1 else [],
                description=f"Direct ancestor ({d} generation{'s' if d != 1 else ''} up)",
            )

        if not common_ids:
            return CousinshipResult(
                degree=-1,
                removal=0,
                common_ancestors=[],
                description="No common ancestor found",
            )

        # Find the closest common ancestor (minimum total distance)
        best_d1 = 0
        best_d2 = 0
        best_total = float("inf")

        for cid in common_ids:
            d1 = depths1[cid]
            d2 = depths2[cid]
            total = d1 + d2
            if total < best_total:
                best_total = total
                best_d1 = d1
                best_d2 = d2

        common_persons = [
            self._get_person(pid) for pid in common_ids if self._get_person(pid)
        ]

        # Siblings: share a parent (d1=1, d2=1)
        if best_d1 == 1 and best_d2 == 1:
            return CousinshipResult(
                degree=0,
                removal=0,
                common_ancestors=common_persons,
                description="Siblings",
            )

        # Uncle/aunt: one is 1 from parent, other is 2
        if min(best_d1, best_d2) == 1 and max(best_d1, best_d2) == 2:
            return CousinshipResult(
                degree=0,
                removal=1,
                common_ancestors=common_persons,
                description="Uncle/aunt — nephew/niece",
            )

        # General cousinship
        degree = min(best_d1, best_d2) - 1
        removal = abs(best_d1 - best_d2)

        description = _format_cousinship(degree, removal)

        return CousinshipResult(
            degree=degree,
            removal=removal,
            common_ancestors=common_persons,
            description=description,
        )

    # -- Human-readable relationship ----------------------------------------

    def find_relationship(self, id1: str, id2: str) -> str:
        """Find a human-readable relationship description between two persons."""
        if id1 == id2:
            return "Same person"

        # Check spouse
        if self._spouse_graph.has_edge(id1, id2):
            return "Spouse"

        # Check direct parent-child
        if self._graph.has_edge(id1, id2):
            return "Parent — child"
        if self._graph.has_edge(id2, id1):
            return "Child — parent"

        # Check siblings (share a parent)
        parents1 = set(self._graph.predecessors(id1))
        parents2 = set(self._graph.predecessors(id2))
        if parents1 & parents2:
            return "Siblings"

        # Check grandparent
        depths1 = self._ancestor_depth_map(id1)
        if id2 in depths1:
            d = depths1[id2]
            if d == 2:
                return "Grandparent — grandchild"
            if d == 3:
                return "Great-grandparent — great-grandchild"
            return f"Direct ancestor ({d} generations up)"

        depths2 = self._ancestor_depth_map(id2)
        if id1 in depths2:
            d = depths2[id1]
            if d == 2:
                return "Grandchild — grandparent"
            if d == 3:
                return "Great-grandchild — great-grandparent"
            return f"Direct ancestor ({d} generations up)"

        # Use cousinship
        result = self.compute_cousinship(id1, id2)
        if result and result.degree >= 0:
            return result.description

        return "No known relationship"

    # -- Name search --------------------------------------------------------

    def find_by_name(self, name: str) -> list[Person]:
        """Search for persons by name (case-insensitive partial match)."""
        return self._store.find_persons(name_search=name)

    # -- Paternal / Maternal line traversal --------------------------------

    def get_paternal_line(
        self, person_id: str, max_gen: Optional[int] = None
    ) -> list[Person]:
        """Walk the direct paternal line (father's father's father...).

        Args:
            person_id: The person to start from.
            max_gen: Maximum generations to traverse. None = unlimited.

        Returns:
            Ordered list: [father, grandfather, great-grandfather, ...].
        """
        return self._walk_line(person_id, "male", max_gen)

    def get_maternal_line(
        self, person_id: str, max_gen: Optional[int] = None
    ) -> list[Person]:
        """Walk the direct maternal line (mother's mother's mother...).

        Args:
            person_id: The person to start from.
            max_gen: Maximum generations to traverse. None = unlimited.

        Returns:
            Ordered list: [mother, grandmother, great-grandmother, ...].
        """
        return self._walk_line(person_id, "female", max_gen)

    def _walk_line(
        self, person_id: str, gender: str, max_gen: Optional[int]
    ) -> list[Person]:
        """Walk a direct ancestor line following one gender at each generation."""
        if person_id not in self._graph:
            return []

        line: list[Person] = []
        visited: set[str] = {person_id}
        current = person_id
        depth = 0

        while True:
            if max_gen is not None and depth >= max_gen:
                break
            parent = None
            for pid in self._graph.predecessors(current):
                if pid in visited:
                    continue
                p = self._get_person(pid)
                if p and p.gender == gender:
                    parent = p
                    break
            if not parent:
                break
            visited.add(parent.id)
            line.append(parent)
            current = parent.id
            depth += 1

        return line


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _ordinal(n: int) -> str:
    """Convert integer to ordinal string: 1 -> '1st', 2 -> '2nd', etc."""
    if 11 <= (n % 100) <= 13:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _format_cousinship(degree: int, removal: int) -> str:
    """Format a cousinship as a human-readable string."""
    if degree <= 0:
        return "Not cousins"

    cousin_str = f"{_ordinal(degree)} cousin"

    if removal == 0:
        return cousin_str
    elif removal == 1:
        return f"{cousin_str} once removed"
    elif removal == 2:
        return f"{cousin_str} twice removed"
    else:
        return f"{cousin_str} {removal}x removed"
