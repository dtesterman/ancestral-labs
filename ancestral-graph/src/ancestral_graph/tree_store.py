"""SQLite persistence layer for the genealogy tree.

Manages persons, relationships, and lineage junction tables.
Convention: for parent_child relationships, person1 is the parent, person2 is the child.
Merge strategy: last-write-wins for scalar fields, append for lineages/details/sources.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from ancestral_graph.exceptions import (
    DuplicatePersonError,
    DuplicateRelationshipError,
    PersonNotFoundError,
)
from ancestral_graph.models import (
    Confidence,
    FamilyGroup,
    NotableDetail,
    Person,
    PersonName,
    Relationship,
    Source,
    VitalEvent,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS persons (
    id TEXT PRIMARY KEY,
    ancestry_person_id TEXT,
    family_search_id TEXT,
    name_display TEXT NOT NULL,
    name_given TEXT,
    name_surname TEXT,
    name_suffix TEXT,
    alternate_names TEXT,
    birth_date TEXT,
    birth_date_raw TEXT,
    birth_location TEXT,
    birth_city TEXT,
    birth_county TEXT,
    birth_state TEXT,
    birth_country TEXT,
    death_date TEXT,
    death_date_raw TEXT,
    death_location TEXT,
    death_city TEXT,
    death_county TEXT,
    death_state TEXT,
    death_country TEXT,
    is_living INTEGER NOT NULL DEFAULT 0,
    gender TEXT CHECK(gender IN ('male','female') OR gender IS NULL),
    lineages TEXT,
    generation_from_self INTEGER,
    notable_details TEXT,
    sources TEXT,
    confidence TEXT NOT NULL DEFAULT 'probable',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_persons_ancestry_id
    ON persons(ancestry_person_id) WHERE ancestry_person_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_persons_surname ON persons(name_surname);
CREATE INDEX IF NOT EXISTS idx_persons_generation ON persons(generation_from_self);

CREATE TABLE IF NOT EXISTS person_lineages (
    person_id TEXT NOT NULL REFERENCES persons(id),
    lineage TEXT NOT NULL,
    PRIMARY KEY (person_id, lineage)
);

CREATE TABLE IF NOT EXISTS relationships (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL CHECK(type IN ('parent_child','spouse')),
    person1_id TEXT NOT NULL REFERENCES persons(id),
    person2_id TEXT NOT NULL REFERENCES persons(id),
    marriage_date TEXT,
    marriage_location TEXT,
    divorce_date TEXT,
    parent_type TEXT CHECK(parent_type IN ('biological','adoptive','step') OR parent_type IS NULL),
    confidence TEXT NOT NULL DEFAULT 'probable',
    sources TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(type, person1_id, person2_id)
);

CREATE INDEX IF NOT EXISTS idx_rel_person1 ON relationships(person1_id);
CREATE INDEX IF NOT EXISTS idx_rel_person2 ON relationships(person2_id);

CREATE TABLE IF NOT EXISTS person_generations (
    person_id TEXT NOT NULL REFERENCES persons(id),
    root_id TEXT NOT NULL REFERENCES persons(id),
    generation INTEGER NOT NULL,
    PRIMARY KEY (person_id, root_id)
);

CREATE INDEX IF NOT EXISTS idx_pgen_root ON person_generations(root_id);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _serialize_alternate_names(names: tuple[str, ...] | list[str]) -> Optional[str]:
    if not names:
        return None
    return json.dumps(list(names))


def _deserialize_alternate_names(raw: Optional[str]) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(json.loads(raw))


def _serialize_notable_details(details: list[NotableDetail]) -> Optional[str]:
    if not details:
        return None
    return json.dumps(
        [
            {"text": d.text, "category": d.category, "date_range": d.date_range}
            for d in details
        ]
    )


def _deserialize_notable_details(raw: Optional[str]) -> list[NotableDetail]:
    if not raw:
        return []
    return [
        NotableDetail(
            text=d["text"], category=d.get("category"), date_range=d.get("date_range")
        )
        for d in json.loads(raw)
    ]


def _serialize_sources(sources: list[Source]) -> Optional[str]:
    if not sources:
        return None
    return json.dumps(
        [
            {
                "title": s.title,
                "url": s.url,
                "type": s.type,
                "extracted_at": s.extracted_at,
            }
            for s in sources
        ]
    )


def _deserialize_sources(raw: Optional[str]) -> list[Source]:
    if not raw:
        return []
    return [
        Source(
            title=s["title"],
            url=s.get("url"),
            type=s.get("type"),
            extracted_at=s.get("extracted_at"),
        )
        for s in json.loads(raw)
    ]


def _serialize_lineages(lineages: list[str]) -> Optional[str]:
    if not lineages:
        return None
    return json.dumps(lineages)


def _deserialize_lineages(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    return json.loads(raw)


class TreeStore:
    """SQLite-backed persistence for persons and relationships."""

    def __init__(self, db_path: str) -> None:
        self._conn = sqlite3.connect(db_path)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.row_factory = sqlite3.Row
        self._in_transaction = False
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(_SCHEMA_SQL)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> TreeStore:
        """Context manager entry — returns self."""
        return self

    def __exit__(
        self, exc_type: type | None, exc_val: BaseException | None, exc_tb: object
    ) -> None:
        """Context manager exit — closes the database connection."""
        self.close()

    def _auto_commit(self) -> None:
        """Commit unless inside an explicit transaction."""
        if not self._in_transaction:
            self._conn.commit()

    # -- Transactions -------------------------------------------------------

    def begin_transaction(self) -> None:
        self._conn.execute("BEGIN")
        self._in_transaction = True

    def commit(self) -> None:
        self._conn.commit()
        self._in_transaction = False

    def rollback(self) -> None:
        self._conn.rollback()
        self._in_transaction = False

    # -- Person CRUD --------------------------------------------------------

    def add_person(self, person: Person) -> None:
        """Insert a person. Raises DuplicatePersonError on conflict."""
        try:
            self._conn.execute(
                """INSERT INTO persons (
                    id, ancestry_person_id, family_search_id,
                    name_display, name_given, name_surname, name_suffix, alternate_names,
                    birth_date, birth_date_raw, birth_location,
                    birth_city, birth_county, birth_state, birth_country,
                    death_date, death_date_raw, death_location,
                    death_city, death_county, death_state, death_country,
                    is_living, gender, lineages, generation_from_self,
                    notable_details, sources, confidence, notes,
                    created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )""",
                self._person_to_row(person),
            )
        except sqlite3.IntegrityError as e:
            raise DuplicatePersonError(
                str(e),
                person_id=person.id,
                ancestry_id=person.ancestry_person_id,
            ) from e

        self._sync_person_lineages(person.id, person.lineages)
        self._auto_commit()

    def get_person(self, person_id: str) -> Optional[Person]:
        """Retrieve a person by UUID. Returns None if not found."""
        row = self._conn.execute(
            "SELECT * FROM persons WHERE id = ?", (person_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_person(row)

    def get_person_by_ancestry_id(self, ancestry_id: str) -> Optional[Person]:
        """Retrieve a person by ancestry_person_id. Returns None if not found."""
        row = self._conn.execute(
            "SELECT * FROM persons WHERE ancestry_person_id = ?", (ancestry_id,)
        ).fetchone()
        if row is None:
            return None
        return self._row_to_person(row)

    def update_person(self, person: Person) -> None:
        """Update an existing person. Raises PersonNotFoundError if not found."""
        existing = self.get_person(person.id)
        if existing is None:
            raise PersonNotFoundError(
                f"Person {person.id} not found", person_id=person.id
            )

        person.updated_at = _now_iso()
        self._conn.execute(
            """UPDATE persons SET
                ancestry_person_id=?, family_search_id=?,
                name_display=?, name_given=?, name_surname=?, name_suffix=?,
                alternate_names=?,
                birth_date=?, birth_date_raw=?, birth_location=?,
                birth_city=?, birth_county=?, birth_state=?, birth_country=?,
                death_date=?, death_date_raw=?, death_location=?,
                death_city=?, death_county=?, death_state=?, death_country=?,
                is_living=?, gender=?, lineages=?, generation_from_self=?,
                notable_details=?, sources=?, confidence=?, notes=?,
                created_at=?, updated_at=?
            WHERE id=?""",
            self._person_to_row_for_update(person),
        )
        self._sync_person_lineages(person.id, person.lineages)
        self._auto_commit()

    def merge_person(self, existing_id: str, new_data: Person) -> None:
        """Merge new_data into the existing person record.

        Strategy:
        - Scalar fields: last-write-wins (new non-None overwrites existing)
        - Lineages: union (append new, deduplicate)
        - Notable details: append new entries
        - Sources: append new entries
        """
        existing = self.get_person(existing_id)
        if existing is None:
            raise PersonNotFoundError(
                f"Person {existing_id} not found", person_id=existing_id
            )

        # Last-write-wins for name if new_data provides one
        if new_data.name and new_data.name.display:
            existing.name = new_data.name

        # Scalar fields: overwrite if new_data has a non-None value
        if new_data.ancestry_person_id is not None:
            existing.ancestry_person_id = new_data.ancestry_person_id
        if new_data.family_search_id is not None:
            existing.family_search_id = new_data.family_search_id
        if new_data.birth is not None:
            existing.birth = new_data.birth
        if new_data.death is not None:
            existing.death = new_data.death
        if new_data.gender is not None:
            existing.gender = new_data.gender
        if new_data.generation_from_self is not None:
            existing.generation_from_self = new_data.generation_from_self
        if new_data.notes is not None:
            existing.notes = new_data.notes
        if new_data.confidence != Confidence.PROBABLE:
            existing.confidence = new_data.confidence

        # Append collections (deduplicate lineages)
        merged_lineages = list(dict.fromkeys(existing.lineages + new_data.lineages))
        existing.lineages = merged_lineages

        # Append notable_details (avoid exact duplicates by text)
        existing_texts = {d.text for d in existing.notable_details}
        for d in new_data.notable_details:
            if d.text not in existing_texts:
                existing.notable_details.append(d)
                existing_texts.add(d.text)

        # Append sources (avoid exact duplicates by title)
        existing_titles = {s.title for s in existing.sources}
        for s in new_data.sources:
            if s.title not in existing_titles:
                existing.sources.append(s)
                existing_titles.add(s.title)

        self.update_person(existing)

    # -- Find queries -------------------------------------------------------

    def find_persons(
        self,
        *,
        surname: Optional[str] = None,
        lineage: Optional[str] = None,
        generation_range: Optional[tuple[int, int]] = None,
        name_search: Optional[str] = None,
    ) -> list[Person]:
        """Find persons matching filter criteria."""
        conditions: list[str] = []
        params: list = []

        if surname is not None:
            conditions.append("p.name_surname = ?")
            params.append(surname)

        if lineage is not None:
            conditions.append(
                "p.id IN (SELECT person_id FROM person_lineages WHERE lineage = ?)"
            )
            params.append(lineage)

        if generation_range is not None:
            conditions.append("p.generation_from_self BETWEEN ? AND ?")
            params.extend(generation_range)

        if name_search is not None:
            conditions.append(
                "(p.name_display LIKE ? OR p.name_given LIKE ? OR p.name_surname LIKE ?)"
            )
            pattern = f"%{name_search}%"
            params.extend([pattern, pattern, pattern])

        where = " AND ".join(conditions) if conditions else "1=1"
        sql = f"SELECT * FROM persons p WHERE {where} ORDER BY p.name_surname, p.name_given"

        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_person(r) for r in rows]

    def get_all_persons(self) -> list[Person]:
        """Retrieve all persons."""
        rows = self._conn.execute(
            "SELECT * FROM persons ORDER BY name_surname, name_given"
        ).fetchall()
        return [self._row_to_person(r) for r in rows]

    # -- Relationship CRUD --------------------------------------------------

    def add_relationship(self, rel: Relationship) -> None:
        """Insert a relationship. Validates foreign keys and uniqueness."""
        # Check both persons exist
        for pid, label in [(rel.person1_id, "person1"), (rel.person2_id, "person2")]:
            if self.get_person(pid) is None:
                raise PersonNotFoundError(f"{label} {pid} not found", person_id=pid)

        try:
            self._conn.execute(
                """INSERT INTO relationships (
                    id, type, person1_id, person2_id,
                    marriage_date, marriage_location, divorce_date,
                    parent_type, confidence, sources,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rel.id,
                    rel.type,
                    rel.person1_id,
                    rel.person2_id,
                    rel.marriage_date,
                    rel.marriage_location,
                    rel.divorce_date,
                    rel.parent_type,
                    rel.confidence.value,
                    _serialize_sources(rel.sources),
                    rel.created_at,
                    rel.updated_at,
                ),
            )
        except sqlite3.IntegrityError as e:
            raise DuplicateRelationshipError(
                str(e),
                rel_type=rel.type,
                person1_id=rel.person1_id,
                person2_id=rel.person2_id,
            ) from e

        self._auto_commit()

    def get_relationships_for_person(self, person_id: str) -> list[Relationship]:
        """Get all relationships involving a person (either side)."""
        rows = self._conn.execute(
            "SELECT * FROM relationships WHERE person1_id = ? OR person2_id = ?",
            (person_id, person_id),
        ).fetchall()
        return [self._row_to_relationship(r) for r in rows]

    def get_parents(self, person_id: str) -> list[Person]:
        """Get parents of a person (person1 in parent_child where person2 = this)."""
        rows = self._conn.execute(
            """SELECT p.* FROM persons p
               JOIN relationships r ON p.id = r.person1_id
               WHERE r.type = 'parent_child' AND r.person2_id = ?""",
            (person_id,),
        ).fetchall()
        return [self._row_to_person(r) for r in rows]

    def get_children(self, person_id: str) -> list[Person]:
        """Get children of a person (person2 in parent_child where person1 = this)."""
        rows = self._conn.execute(
            """SELECT p.* FROM persons p
               JOIN relationships r ON p.id = r.person2_id
               WHERE r.type = 'parent_child' AND r.person1_id = ?""",
            (person_id,),
        ).fetchall()
        return [self._row_to_person(r) for r in rows]

    def get_spouses(self, person_id: str) -> list[Person]:
        """Get spouses of a person (either side of spouse relationship)."""
        rows = self._conn.execute(
            """SELECT p.* FROM persons p
               JOIN relationships r ON (
                   (r.person1_id = ? AND p.id = r.person2_id) OR
                   (r.person2_id = ? AND p.id = r.person1_id)
               )
               WHERE r.type = 'spouse'""",
            (person_id, person_id),
        ).fetchall()
        return [self._row_to_person(r) for r in rows]

    # -- Convenience queries -------------------------------------------------

    _PARENT_TYPE_ORDER = """CASE r.parent_type
        WHEN 'biological' THEN 0
        WHEN 'adoptive' THEN 1
        WHEN 'step' THEN 2
        ELSE 3
    END"""

    def get_father(self, person_id: str) -> Optional[Person]:
        """Get the male parent of a person. Returns None if not found.

        When multiple male parents exist (biological + step, etc.),
        prefers biological over adoptive over step.
        """
        row = self._conn.execute(
            f"""SELECT p.* FROM persons p
               JOIN relationships r ON p.id = r.person1_id
               WHERE r.type = 'parent_child' AND r.person2_id = ?
                 AND p.gender = 'male'
               ORDER BY {self._PARENT_TYPE_ORDER}
               LIMIT 1""",
            (person_id,),
        ).fetchone()
        return self._row_to_person(row) if row else None

    def get_mother(self, person_id: str) -> Optional[Person]:
        """Get the female parent of a person. Returns None if not found.

        When multiple female parents exist (biological + step, etc.),
        prefers biological over adoptive over step.
        """
        row = self._conn.execute(
            f"""SELECT p.* FROM persons p
               JOIN relationships r ON p.id = r.person1_id
               WHERE r.type = 'parent_child' AND r.person2_id = ?
                 AND p.gender = 'female'
               ORDER BY {self._PARENT_TYPE_ORDER}
               LIMIT 1""",
            (person_id,),
        ).fetchone()
        return self._row_to_person(row) if row else None

    def has_parents(self, person_id: str) -> bool:
        """Check if a person has any parents. Efficient for brick-wall detection."""
        row = self._conn.execute(
            "SELECT 1 FROM relationships WHERE type='parent_child' AND person2_id=? LIMIT 1",
            (person_id,),
        ).fetchone()
        return row is not None

    def get_family_group(self, person_id: str) -> Optional[FamilyGroup]:
        """Fetch parents, spouses, and children for a person in one call."""
        person = self.get_person(person_id)
        if person is None:
            return None
        return FamilyGroup(
            person=person,
            father=self.get_father(person_id),
            mother=self.get_mother(person_id),
            spouses=tuple(self.get_spouses(person_id)),
            children=tuple(self.get_children(person_id)),
        )

    def get_all_relationships(self) -> list[Relationship]:
        """Retrieve all relationships."""
        rows = self._conn.execute("SELECT * FROM relationships").fetchall()
        return [self._row_to_relationship(r) for r in rows]

    # -- Stats --------------------------------------------------------------

    def get_stats(self) -> dict:
        """Return summary statistics."""
        pc = self._conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
        rc = self._conn.execute("SELECT COUNT(*) FROM relationships").fetchone()[0]
        return {"person_count": pc, "relationship_count": rc}

    def clear_all_generations(self) -> int:
        """Clear person_generations table AND set generation_from_self to NULL."""
        self._conn.execute("DELETE FROM person_generations")
        cursor = self._conn.execute(
            "UPDATE persons SET generation_from_self = NULL "
            "WHERE generation_from_self IS NOT NULL"
        )
        self._auto_commit()
        return cursor.rowcount

    def clear_generations_for_root(self, root_id: str) -> int:
        """Remove all generation entries for a specific root.

        Recomputes generation_from_self for affected persons from remaining
        roots. Persons with no remaining root entries get NULL.
        """
        # Find affected persons before deleting
        affected = self._conn.execute(
            "SELECT person_id FROM person_generations WHERE root_id = ?",
            (root_id,),
        ).fetchall()

        cursor = self._conn.execute(
            "DELETE FROM person_generations WHERE root_id = ?", (root_id,)
        )
        deleted = cursor.rowcount

        # Recompute generation_from_self for affected persons
        for (person_id,) in affected:
            row = self._conn.execute(
                "SELECT MIN(generation) FROM person_generations WHERE person_id = ?",
                (person_id,),
            ).fetchone()
            min_gen = row[0] if row else None
            self._conn.execute(
                "UPDATE persons SET generation_from_self = ? WHERE id = ?",
                (min_gen, person_id),
            )

        self._auto_commit()
        return deleted

    def set_generation(self, person_id: str, root_id: str, generation: int) -> None:
        """Set generation for a person relative to a specific root. Upserts."""
        self._conn.execute(
            "INSERT INTO person_generations (person_id, root_id, generation) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(person_id, root_id) DO UPDATE SET generation = ?",
            (person_id, root_id, generation, generation),
        )
        self._auto_commit()

    def get_generations(self, person_id: str) -> dict[str, int]:
        """Get all generation entries for a person. Returns {root_id: generation}."""
        rows = self._conn.execute(
            "SELECT root_id, generation FROM person_generations WHERE person_id = ?",
            (person_id,),
        ).fetchall()
        return {row[0]: row[1] for row in rows}

    def get_shared_ancestors(
        self, root_id_1: str, root_id_2: str
    ) -> list[tuple[Person, int, int]]:
        """Find persons who appear in both roots' generation tables."""
        rows = self._conn.execute(
            """SELECT g1.person_id, g1.generation, g2.generation
               FROM person_generations g1
               JOIN person_generations g2 ON g1.person_id = g2.person_id
               WHERE g1.root_id = ? AND g2.root_id = ?""",
            (root_id_1, root_id_2),
        ).fetchall()
        result = []
        for person_id, gen1, gen2 in rows:
            person = self.get_person(person_id)
            if person:
                result.append((person, gen1, gen2))
        return result

    # -- Internal helpers ---------------------------------------------------

    def _person_to_row(self, p: Person) -> tuple:
        birth = p.birth or VitalEvent()
        death = p.death or VitalEvent()
        return (
            p.id,
            p.ancestry_person_id,
            p.family_search_id,
            p.name.display,
            p.name.given,
            p.name.surname,
            p.name.suffix,
            _serialize_alternate_names(p.name.alternate_names),
            birth.date,
            birth.date_raw,
            birth.location,
            birth.city,
            birth.county,
            birth.state,
            birth.country,
            death.date,
            death.date_raw,
            death.location,
            death.city,
            death.county,
            death.state,
            death.country,
            1 if p.is_living else 0,
            p.gender,
            _serialize_lineages(p.lineages),
            p.generation_from_self,
            _serialize_notable_details(p.notable_details),
            _serialize_sources(p.sources),
            p.confidence.value,
            p.notes,
            p.created_at,
            p.updated_at,
        )

    def _person_to_row_for_update(self, p: Person) -> tuple:
        """Same as _person_to_row but with id at end for UPDATE WHERE."""
        birth = p.birth or VitalEvent()
        death = p.death or VitalEvent()
        return (
            p.ancestry_person_id,
            p.family_search_id,
            p.name.display,
            p.name.given,
            p.name.surname,
            p.name.suffix,
            _serialize_alternate_names(p.name.alternate_names),
            birth.date,
            birth.date_raw,
            birth.location,
            birth.city,
            birth.county,
            birth.state,
            birth.country,
            death.date,
            death.date_raw,
            death.location,
            death.city,
            death.county,
            death.state,
            death.country,
            1 if p.is_living else 0,
            p.gender,
            _serialize_lineages(p.lineages),
            p.generation_from_self,
            _serialize_notable_details(p.notable_details),
            _serialize_sources(p.sources),
            p.confidence.value,
            p.notes,
            p.created_at,
            p.updated_at,
            p.id,
        )

    def _row_to_person(self, row: sqlite3.Row) -> Person:
        birth = VitalEvent(
            date=row["birth_date"],
            date_raw=row["birth_date_raw"],
            location=row["birth_location"],
            city=row["birth_city"],
            county=row["birth_county"],
            state=row["birth_state"],
            country=row["birth_country"],
        )
        death = VitalEvent(
            date=row["death_date"],
            date_raw=row["death_date_raw"],
            location=row["death_location"],
            city=row["death_city"],
            county=row["death_county"],
            state=row["death_state"],
            country=row["death_country"],
        )
        # Normalize empty VitalEvents to None
        if birth == VitalEvent():
            birth = None
        if death == VitalEvent():
            death = None

        return Person(
            id=row["id"],
            name=PersonName(
                display=row["name_display"],
                given=row["name_given"],
                surname=row["name_surname"],
                suffix=row["name_suffix"],
                alternate_names=_deserialize_alternate_names(row["alternate_names"]),
            ),
            ancestry_person_id=row["ancestry_person_id"],
            family_search_id=row["family_search_id"],
            birth=birth,
            death=death,
            is_living=bool(row["is_living"]),
            gender=row["gender"],
            lineages=_deserialize_lineages(row["lineages"]),
            generation_from_self=row["generation_from_self"],
            notable_details=_deserialize_notable_details(row["notable_details"]),
            sources=_deserialize_sources(row["sources"]),
            confidence=Confidence(row["confidence"]),
            notes=row["notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _row_to_relationship(self, row: sqlite3.Row) -> Relationship:
        return Relationship(
            id=row["id"],
            type=row["type"],
            person1_id=row["person1_id"],
            person2_id=row["person2_id"],
            marriage_date=row["marriage_date"],
            marriage_location=row["marriage_location"],
            divorce_date=row["divorce_date"],
            parent_type=row["parent_type"],
            confidence=Confidence(row["confidence"]),
            sources=_deserialize_sources(row["sources"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _sync_person_lineages(self, person_id: str, lineages: list[str]) -> None:
        """Sync the person_lineages junction table for a person."""
        self._conn.execute(
            "DELETE FROM person_lineages WHERE person_id = ?", (person_id,)
        )
        for lineage in lineages:
            self._conn.execute(
                "INSERT OR IGNORE INTO person_lineages (person_id, lineage) VALUES (?, ?)",
                (person_id, lineage),
            )
