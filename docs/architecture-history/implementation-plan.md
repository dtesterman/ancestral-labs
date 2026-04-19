# Genealogy Middleware Implementation Plan

## Context

Darrell has a comprehensive schema specification (`genealogy-middleware-schemas.md`) defining a Python middleware system that bridges his local Claude Code environment with Cowork LLM sessions for genealogy research. The existing data — 155 individuals across 12 family lines in `family-tree-extraction-phase1.json` (3,691 lines, 168KB) — needs to be migrated into a structured SQLite store with graph traversal capabilities. No implementation code exists yet. Python is not currently installed on the machine.

**Goal:** Build the middleware so Darrell can run focused research sessions with token-optimized context payloads instead of loading the full 3,700-line JSON into every LLM session, and so extracted records from Cowork can flow back into the canonical store.

---

## Phase 0: Environment & Project Scaffold

### 0.1 Install Python
- Download and install Python 3.12+ from python.org (NOT the Microsoft Store stub)
- Check "Add to PATH" and "Disable path length limit" during install
- Verify: `python --version`, `pip --version`

### 0.2 Create Project Structure
**Location:** `c:\Users\darre\OneDrive\Documents\Claude\Projects\American History Expert\genealogy-middleware\`

```
genealogy-middleware/
├── .gitignore
├── pyproject.toml
├── requirements.txt
├── CLAUDE.md
├── src/
│   └── genealogy_middleware/
│       ├── __init__.py
│       ├── __main__.py              # CLI entry point
│       ├── models.py                # Domain dataclasses
│       ├── exceptions.py            # Exception hierarchy
│       ├── tree_store.py            # SQLite persistence
│       ├── graph_engine.py          # networkx computation
│       ├── session_builder.py       # Context payload generation
│       ├── ingest_processor.py      # Extraction inbox processing
│       ├── migrate_json.py          # One-time JSON migration
│       ├── date_parser.py           # Date normalization
│       └── location_parser.py       # Location string parsing
├── schemas/
│   ├── person.schema.json
│   ├── relationship.schema.json
│   ├── session_context.schema.json
│   └── extraction_batch.schema.json
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_tree_store.py
│   ├── test_graph_engine.py
│   ├── test_session_builder.py
│   ├── test_ingest_processor.py
│   ├── test_migrate_json.py
│   ├── test_date_parser.py
│   └── test_location_parser.py
├── data/
│   └── .gitkeep                     # tree.db created at runtime
├── session_contexts/
│   └── .gitkeep
└── extraction_inbox/
    ├── .gitkeep
    ├── processed/
    └── failed/
```

### 0.3 Dependencies
```
# requirements.txt
networkx>=3.2
pytest>=8.0
pytest-cov>=5.0
```
- Phase 1 uses only stdlib (`sqlite3`, `uuid`, `json`, `dataclasses`, `datetime`, `re`, `pathlib`, `logging`)
- `networkx` needed starting Phase 2

### 0.4 Git init, venv setup, pip install

---

## Phase 1: Core Store & Migration (MVP)

Build order: `models.py` -> `exceptions.py` -> `date_parser.py` -> `location_parser.py` -> `tree_store.py` -> `migrate_json.py`

### 1.1 `models.py` — Domain Dataclasses

Frozen value objects for names, events, details; mutable entities for Person and Relationship:

- `PersonName(display, given, surname, suffix, alternate_names[])`
- `VitalEvent(date, date_raw, location, city, county, state, country)`
- `NotableDetail(text, category, date_range)` — category auto-inferred from keywords (military, migration, occupation, etc.)
- `Source(title, url, type, extracted_at)` — type auto-inferred from title patterns
- `Person(id, name, ancestry_person_id, family_search_id, birth, death, is_living, gender, lineages[], generation_from_self, notable_details[], sources[], confidence, notes, created_at, updated_at)`
- `Relationship(id, type, person1_id, person2_id, marriage_date, marriage_location, divorce_date, parent_type, confidence, sources[], created_at, updated_at)`
- `MigrationReport(total_persons_in_json, unique_persons_created, duplicates_merged, relationships_created, null_person_id_count, warnings[], line_summaries{})`

### 1.2 `exceptions.py`

```
TreeStoreError
├── DuplicatePersonError
├── DuplicateRelationshipError
├── PersonNotFoundError
└── ValidationError
```

### 1.3 `date_parser.py`

Handles all date formats found in the data:
- Full dates: `"3 June 1911"` -> `("1911-06-03", "3 June 1911")`
- Year only: `"1818"` -> `("1818", "1818")`
- Approximate: `"abt 1790"` -> `("abt 1790", "abt 1790")`
- Month-year: `"February 1880"` -> `("1880-02", "February 1880")`
- Living: `"Living"` -> `(None, "Living")` + sets `is_living` flag
- Compound: `"12 Sep 1845"` -> `("1845-09-12", "12 Sep 1845")`
- Month abbreviations: Sep, Jun, Jul, Aug, Jan, Mar, Nov, etc.

### 1.4 `location_parser.py`

Parses comma-separated location strings into `{city, county, state, country}`:
- `"Marietta, Love County, Oklahoma, USA"` -> city=Marietta, county=Love, state=Oklahoma, country=USA
- `"Newton County, Missouri, USA"` -> county=Newton, state=Missouri, country=USA (no city)
- `"North Carolina"` -> state=North Carolina
- `"Wittenberg, Saxony-Anhalt, Germany"` -> city=Wittenberg, state=Saxony-Anhalt, country=Germany
- Detects "County" keyword; maintains US state list; recognizes known countries

### 1.5 `tree_store.py` — SQLite Persistence

**Tables:**

```sql
-- persons: flattened name/birth/death columns for efficient querying
-- notable_details and sources stored as JSON text columns (variable-length, rarely queried by field)
CREATE TABLE persons (
    id TEXT PRIMARY KEY,
    ancestry_person_id TEXT,
    family_search_id TEXT,
    name_display TEXT NOT NULL,
    name_given TEXT, name_surname TEXT, name_suffix TEXT,
    alternate_names TEXT,           -- JSON array
    birth_date TEXT, birth_date_raw TEXT, birth_location TEXT,
    birth_city TEXT, birth_county TEXT, birth_state TEXT, birth_country TEXT,
    death_date TEXT, death_date_raw TEXT, death_location TEXT,
    death_city TEXT, death_county TEXT, death_state TEXT, death_country TEXT,
    is_living INTEGER NOT NULL DEFAULT 0,
    gender TEXT CHECK(gender IN ('male','female') OR gender IS NULL),
    lineages TEXT,                  -- JSON array (denormalized convenience)
    generation_from_self INTEGER,
    notable_details TEXT,           -- JSON array of {text, category, dateRange}
    sources TEXT,                   -- JSON array of {title, url, type, extractedAt}
    confidence TEXT NOT NULL DEFAULT 'probable',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_persons_ancestry_id ON persons(ancestry_person_id) WHERE ancestry_person_id IS NOT NULL;
CREATE INDEX idx_persons_surname ON persons(name_surname);
CREATE INDEX idx_persons_generation ON persons(generation_from_self);

-- person_lineages: normalized junction table for lineage queries
CREATE TABLE person_lineages (
    person_id TEXT NOT NULL REFERENCES persons(id),
    lineage TEXT NOT NULL,
    PRIMARY KEY (person_id, lineage)
);

-- relationships: edges connecting person nodes
CREATE TABLE relationships (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL CHECK(type IN ('parent_child','spouse')),
    person1_id TEXT NOT NULL REFERENCES persons(id),
    person2_id TEXT NOT NULL REFERENCES persons(id),
    marriage_date TEXT, marriage_location TEXT, divorce_date TEXT,
    parent_type TEXT CHECK(parent_type IN ('biological','adoptive','step') OR parent_type IS NULL),
    confidence TEXT NOT NULL DEFAULT 'probable',
    sources TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(type, person1_id, person2_id)
);
CREATE INDEX idx_rel_person1 ON relationships(person1_id);
CREATE INDEX idx_rel_person2 ON relationships(person2_id);
```

**Key interface methods:**
- `add_person(person)` / `get_person(id)` / `get_person_by_ancestry_id(aid)`
- `update_person(person)` / `merge_person(existing_id, new_data)` — merge appends lineages/details/sources, preserves non-null existing fields
- `find_persons(surname=, lineage=, generation_range=, name_search=)`
- `add_relationship(rel)` / `get_relationships_for_person(id)`
- `get_parents(id)` / `get_children(id)` / `get_spouses(id)`
- `get_all_persons()` / `get_all_relationships()` / `get_stats()`
- Transaction support: `begin_transaction()`, `commit()`, `rollback()`
- `PRAGMA foreign_keys = ON` enforced on connection

### 1.6 `migrate_json.py` — The Critical Module

Handles **5 distinct JSON shape variants** across 12 lines:

| Shape | Lines | Key Differences |
|-------|-------|-----------------|
| `people[]` with `generation` | 1, 3, 5, 6, 7, 8, 9 | Simple array, generation key |
| Sub-sides (`allen_side[]`, `langston_side[]`) | 2, 4 | Nested arrays under named sides |
| `generations[]` with `gen` + `parents` + `marriage` + `burial` + `residences` | 10, 11 | Rich schema, explicit parents/marriage objects |
| `generations[]` with `generation` + `parents` (string format) + `spouse` | 12 | Mixed: uses `generation` not `gen`, parents as formatted strings |

**Critical Algorithms:**

**A. Deduplication** (by `ancestryPersonId`, fallback by name+birth year):
1. If `personId` is not null -> check `ancestry_id_to_uuid` map -> MERGE if exists, CREATE if not
2. If `personId` is null -> check `name_to_uuid` by normalized name + birth year match -> MERGE or CREATE
3. Log every null-ID person and every merge for audit

Known duplicates to handle:
- Matilda Fiscus (`292540977216`) — line4.fiscus_side and line9
- Soloman Sharp (`292549429534`) — line10 and line11
- Mary "Dolly" Sharp (`292541016455`) — appears twice in line10
- James D Testerman (null ID) — line1 only, but is the root for all lines

**B. Generation resolution** — parse `relationship` text field, NOT generation numbers:
- `"Self"` -> 0
- `"Paternal Grandfather"` / `"Maternal Grandmother"` -> 2
- `"Great-grandfather"` -> 3
- `"2nd Great-grandmother"` -> 4 (N + 2)
- `"3rd Great-grandfather"` -> 5 (N + 2)
- Count `"great"` occurrences + 2 for `"Great-great-great-grandfather"` patterns
- Strip parenthetical suffixes like `"(also in line9...)"` before parsing

**C. Relationship inference:**
- Lines 1-9: parent-child from consecutive generation numbers within each side. person at gen N+1 is parent of person at gen N.
- Lines 10-11: explicit `parents` objects with `personId` — deterministic extraction. Create parent persons if not already in store.
- Line 12: `parents` as formatted strings like `"Joseph Samuel McAdoo (292621966798, 1805-1865)"` — parse personId from parens.
- Spouse relationships from explicit `marriage`/`spouse` fields (lines 10-12) only. NotableDetails spouse extraction deferred.

**D. Special cases:**
- Line 1 skips the father generation (Darrell gen 0 -> grandfather Foy gen 1). Relationship text confirms Foy is grandfather, not father. No fake gap-filling — Jimmy can be added later via extraction inbox.
- Lines 2 and 4 have multiple sub-sides that must each be processed independently.
- Parents referenced only in `parents` sub-objects (lines 10-12) may not have their own top-level entry — create them as stub persons from the parent data.

### 1.7 Phase 1 Tests

**test_tree_store.py:** CRUD round-trips, unique constraint enforcement, merge behavior (appends lineages/details), find queries, relationship traversal, schema idempotency

**test_migrate_json.py:** 
- Unit tests for each parsing function (relationship text -> generation, date normalization, location parsing, name splitting)
- Deduplication by ancestry ID / by name
- Per-line-shape handler tests (simple array, sub-sides, generations with parents)
- Full integration test against real JSON — verify final counts match expectations (~135-140 unique persons after dedup, relationship count)

**test_date_parser.py / test_location_parser.py:** Edge cases for all observed formats

### 1.8 Phase 1 Verification
```bash
python -m pytest tests/ -v --tb=short
python -m genealogy_middleware.migrate_json --source ../family-tree-extraction-phase1.json --db data/tree.db
# Expect: MigrationReport printed with counts, warnings for null-ID persons, zero errors
# Verify: sqlite3 data/tree.db "SELECT COUNT(*) FROM persons; SELECT COUNT(*) FROM relationships;"
```

---

## Phase 2: Graph Engine

### 2.1 `graph_engine.py`

Uses `networkx.DiGraph` (parent->child directed edges) + `networkx.Graph` (spouse undirected edges). Loads from TreeStore.

**Key interface:**
- `find_relationship(person1_id, person2_id)` -> human-readable string
- `compute_cousinship(person1_id, person2_id)` -> `CousinshipResult(degree, removal, common_ancestors, description, path)`
- `find_common_ancestors(id1, id2)` -> list of Person
- `get_ancestors(id, max_gen)` / `get_descendants(id, max_gen)`
- `find_by_name(name)` -> list of Person (CLI convenience)

**Cousinship algorithm:**
1. BFS upward from both persons to build `{ancestor_id: depth}` maps
2. Intersect ancestor sets -> common ancestors
3. For closest common ancestor: `degree = min(d_A, d_B) - 1`, `removal = |d_A - d_B|`
4. Special cases: direct ancestor (not cousin), siblings (degree 0), uncle/aunt

**CLI:**
```bash
python -m genealogy_middleware.graph_engine --cousinship "Beth Ann Johnson" "James D Testerman"
# Expected: "6th cousin 3x removed (via Pennsylvania German ancestors)"
```

### 2.2 Phase 2 Tests
- Cousinship: siblings, first cousins, with removal, direct ancestors, no common ancestor
- Integration: Beth-Darrell cousinship against real migrated data
- Ancestor/descendant traversal with depth limits

---

## Phase 3: Session Builder

### 3.1 `session_builder.py`

Generates token-optimized `SessionContext` JSON payloads per the schema spec.

**Key interface:**
- `build_context(focus_description, lineages=, generation_range=, since=, open_questions=)` -> SessionContext
- `write_context(context, output_dir)` -> writes `context_YYYY-MM-DD_<focus>.json`

**Token optimization:**
- Filter to only people matching focus (lineage, generation range)
- Include only relationships where both endpoints are in payload
- Pre-compute human-readable relationships (via graph_engine) so LLM doesn't calculate them
- Omit null/empty fields
- Include delta (added/modified since timestamp) and tree-wide stats

**CLI:**
```bash
python -m genealogy_middleware.session_builder --focus "fiscus" --since "2026-03-28"
# Writes: session_contexts/context_2026-04-01_fiscus.json
```

### 3.2 Phase 3 Tests
- Filter accuracy (lineage, generation range)
- No dangling relationship edges in payload
- Delta computation correctness
- Output validates against session_context.schema.json

---

## Phase 4: Ingest Processor

### 4.1 `ingest_processor.py`

Processes `extraction_inbox/*.json` files written by Cowork's Ancestry Navigator skill. Validates against ExtractionBatch schema, deduplicates, merges into TreeStore.

**Key interface:**
- `process_inbox()` -> IngestReport
- `process_file(path)` -> IngestReport
- File lifecycle: `extraction_inbox/` -> `extraction_inbox/processed/` (success) or `extraction_inbox/failed/` (error)

**Record type handlers:** person, relationship, source_document, census_record, vital_record, military_record, immigration_record

### 4.2 Phase 4 Tests
- Valid record processing (create/merge)
- Invalid batch rejection
- File lifecycle (moved to processed/failed)
- Missing person references in relationships -> warning, not crash

---

## Deferred (Phase 5+)
- `doc_processor.py` — Tesseract OCR + regex extraction
- `api_client.py` — FamilySearch/Ancestry API integration
- Spouse extraction from notableDetails text (regex-based)
- JSON Schema validation files in `schemas/`

---

## Critical Files

| File | Purpose |
|------|---------|
| `family-tree-extraction-phase1.json` | Source data for migration — 155 people, 12 lines, 5 schema variants |
| `genealogy-middleware-schemas.md` | Canonical schema spec — all 4 contract types |
| `CLAUDE.md` (project) | Research context, family details, conventions |
| `src/genealogy_middleware/tree_store.py` | SQLite persistence — everything depends on this |
| `src/genealogy_middleware/migrate_json.py` | Most complex module — 5 JSON shapes, dedup, generation resolution |
| `src/genealogy_middleware/graph_engine.py` | Relationship computation — the "zero token" query path |
