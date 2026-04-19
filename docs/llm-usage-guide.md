# Ancestral Graph — LLM Usage Guide

## Overview

Python CLI and library that stores genealogy data in SQLite and provides graph traversal for family tree research. Data enters via GEDCOM 5.5.1 import, lands in a SQLite database, and is queried through Python API calls. Supports multi-root generation computation for couples — each partner's ancestor distances are stored independently, enabling shared ancestor detection.

**Working directory**: `D:\ancestral-labs`
**Python**: `.venv/Scripts/python.exe` (virtual environment)
**Database**: `data/tree.db` (SQLite)
**Windows encoding**: Prefix commands with `PYTHONIOENCODING=utf-8` when outputting Unicode characters (box-drawing, emoji, accented names).

---

## 1. CLI Commands

### Import a GEDCOM file

```bash
.venv/Scripts/python.exe -m ancestral_graph gedcom "<path_to_file>.ged" --db data/tree.db --root-id @I292540783685@ --root-id @I292540784472@
```

| Argument | Required | Description |
|---|---|---|
| `file` | Yes | Path to the `.ged` file. Quote paths with spaces. |
| `--db` | No | SQLite database path (default: `data/tree.db`). Directory must exist. |
| `--root-id` | No | GEDCOM XREF of a root person. **Repeatable** for couples. Each root = gen 0. |

**What `--root-id` does:**
- Triggers BFS generation computation from each root independently
- Each root gets its own generation numbers stored in `person_generations` table
- `person.generation_from_self` is set to the **minimum** across all roots
- Persons reachable from multiple roots are **shared ancestors**
- Without `--root-id`, all `generation_from_self` values are `None`

**Re-importing**: Importing the same GEDCOM twice **merges** on XREF ID (stored in `ancestry_person_id`). Person data is updated, not duplicated. Generation data is recomputed from scratch on each import.

**Current database**: Darrell (`@I292540783685@`) and Beth (`@I292540784472@`) are the two roots. 13,505 persons, 22,144 relationships.

### Process extraction inbox

```bash
.venv/Scripts/python.exe -m ancestral_graph ingest --inbox extraction_inbox --db data/tree.db
```

| Argument | Required | Description |
|---|---|---|
| `--inbox` | Yes | Path to the extraction inbox directory containing batch JSON files. |
| `--db` | No | SQLite database path (default: `data/tree.db`). |
| `--verbose` / `-v` | No | Enable debug logging. |

Processes all `*.json` batch files in the inbox. Valid batches are moved to `processed/`, invalid to `failed/`. Uses two-pass resolution: persons first, then relationships (so cross-file references resolve).

### Help

```bash
.venv/Scripts/python.exe -m ancestral_graph --help
.venv/Scripts/python.exe -m ancestral_graph gedcom --help
.venv/Scripts/python.exe -m ancestral_graph ingest --help
```

---

## 2. Python Query Pattern

Every query follows this template:

```python
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "
from ancestral_graph.tree_store import TreeStore
from ancestral_graph.graph_engine import GraphEngine
from ancestral_atlas.person_display import format_person_summary, format_lineage_table  # optional

with TreeStore('data/tree.db') as store:
    engine = GraphEngine(store)

    # ... your queries here ...
"
```

**Critical rules:**
- `with TreeStore(...) as store:` handles connection cleanup — no `try`/`finally`/`close()` needed
- Use `PYTHONIOENCODING=utf-8` prefix on Windows for Unicode output
- `GraphEngine(store)` loads the entire graph into memory — only create once per script
- If you only need `TreeStore` methods (no graph traversal), skip `GraphEngine` and `person_display` imports

---

## 3. ID System

There are **two ID spaces**. Every API method uses the internal UUID.

| ID Type | Example | Field | Purpose |
|---|---|---|---|
| Internal UUID | `"a3f1b2c4-5d6e-7f8a-..."` | `person.id` | All API calls, all FK references |
| GEDCOM XREF | `"@I292540784472@"` | `person.ancestry_person_id` | Lookup bridge only |

**The bridge call** — use this to go from a GEDCOM XREF to any API method:

```python
person = store.get_person_by_ancestry_id('@I292540784472@')
# person.id is the UUID used by ALL other methods
```

**Key XREFs in this database:**
- Darrell: `@I292540783685@`
- Beth: `@I292540784472@`

---

## 4. TreeStore API

`TreeStore` is the SQLite access layer.

### Person Lookup

```python
person = store.get_person(uuid_string)                          # By UUID -> Person or None
person = store.get_person_by_ancestry_id('@I292540784472@')     # By XREF -> Person or None
results = store.find_persons(name_search='Testerman')           # Name LIKE -> list[Person]
results = store.find_persons(surname='Smith')                   # Exact surname -> list[Person]
results = store.find_persons(generation_range=(2, 6))           # Gen range (inclusive) -> list[Person]
results = store.find_persons(lineage='line1_testerman')         # Lineage tag -> list[Person]
results = store.find_persons(surname='Smith', generation_range=(1, 3))  # Combine (AND)
all_persons = store.get_all_persons()                           # Everything -> list[Person]
```

### Family Traversal

```python
parents  = store.get_parents(person.id)     # -> list[Person]
children = store.get_children(person.id)    # -> list[Person]
spouses  = store.get_spouses(person.id)     # -> list[Person]
rels     = store.get_relationships_for_person(person.id)  # -> list[Relationship]

father   = store.get_father(person.id)      # -> Person | None (biological > adoptive > step)
mother   = store.get_mother(person.id)      # -> Person | None (same precedence)
```

When multiple same-gender parents exist, `get_father`/`get_mother` prefer biological over adoptive over step. Returns `None` if no parent of that gender exists **or** if the parent's `gender` field is `None`.

### Brick-Wall Detection

```python
if not store.has_parents(person.id):
    print('Dead end — no parents recorded')
```

`has_parents()` runs an EXISTS query — does not materialize Person objects. Use this instead of `len(store.get_parents(id)) == 0`. Also use this instead of checking `get_father()` / `get_mother()`, which return `None` both when no parent exists and when a parent's gender is unknown.

### Family Group (single-call snapshot)

```python
fg = store.get_family_group(person.id)  # -> FamilyGroup | None (None if person not found)
fg.person    # Person — the focal person
fg.father    # Person | None
fg.mother    # Person | None
fg.spouses   # tuple[Person, ...] (may be empty)
fg.children  # tuple[Person, ...] (may be empty)
```

`FamilyGroup` is a frozen dataclass from `ancestral_graph.models`. Combines `get_father` + `get_mother` + `get_spouses` + `get_children` in one call.

### Per-Root Generation Data

```python
# Get generation distances from ALL roots for a person
gens = store.get_generations(person.id)
# Returns: {'<darrell_uuid>': 6, '<beth_uuid>': 7}

# Find shared ancestors between two roots
shared = store.get_shared_ancestors(darrell.id, beth.id)
# Returns: list of (Person, gen_from_root1, gen_from_root2)

# Clear generation entries for one root (recomputes generation_from_self)
store.clear_generations_for_root(root_id)

# Clear ALL generation data (person_generations table + generation_from_self)
store.clear_all_generations()
```

### Stats

```python
stats = store.get_stats()  # -> {'person_count': 13505, 'relationship_count': 22144}
```

### Cleanup

```python
store.close()  # Only needed if NOT using the context manager
```

Prefer `with TreeStore(...) as store:` — see Section 2.

---

## 5. GraphEngine API

`GraphEngine` builds a NetworkX in-memory directed graph from the store. Parent-to-child edges are directed; spouse edges are undirected.

```python
engine = GraphEngine(store)
```

### Ancestor / Descendant Traversal

```python
# All ancestors (BFS upward through ALL parent branches)
ancestors = engine.get_ancestors(person.id, max_gen=None)  # -> list[Person]
# max_gen=1 -> parents only, 2 -> +grandparents, None -> entire tree

# All descendants (BFS downward) — flat list
descendants = engine.get_descendants(person.id, max_gen=None)  # -> list[Person]

# Descendants grouped by generation distance
by_gen = engine.get_descendants_by_generation(person.id, max_gen=3)
# -> {1: [children], 2: [grandchildren], 3: [great-grandchildren]}
for gen, persons in sorted(by_gen.items()):
    print(f'Generation {gen}: {len(persons)} persons')
```

**Note**: `get_ancestors()` and `get_descendants()` return **flat lists**, not trees. `get_descendants_by_generation()` groups by depth — each person appears once at its minimum BFS depth (multi-path duplicates are removed).

### Paternal / Maternal Line

```python
# Direct paternal line: father, grandfather, great-grandfather...
paternal = engine.get_paternal_line(person.id, max_gen=None)  # -> list[Person]
# Returns ORDERED: [father, grandfather, great-grandfather, ...]

# Direct maternal line: mother, grandmother, great-grandmother...
maternal = engine.get_maternal_line(person.id, max_gen=None)  # -> list[Person]
```

These are **linear walks** — at each generation, only the parent matching the target gender is followed. The walk stops if:
- No parent of the target gender exists
- The parent's gender is `None` (unknown)
- `max_gen` is reached
- A cycle is detected (visited guard)

### Relationship Computation

```python
# Human-readable relationship description
desc = engine.find_relationship(id1, id2)  # -> str
# Examples: "Parent-child", "Spouse", "Grandparent", "Siblings", "No direct relationship"

# Common ancestors between two people
shared = engine.find_common_ancestors(id1, id2)  # -> list[Person]

# Full cousinship computation
result = engine.compute_cousinship(id1, id2)  # -> CousinshipResult or None
# result.degree          -> int: 0=siblings, 1=first cousins, 2=second cousins...
# result.removal         -> int: generational offset ("once removed" = 1)
# result.description     -> str: "Siblings", "1st cousins", "Uncle/aunt — nephew/niece"
# result.common_ancestors -> list[Person]
```

### Name Search

```python
results = engine.find_by_name('Testerman')  # Case-insensitive partial match -> list[Person]
```

### Counts

```python
engine.person_count()        # -> int (persons in graph)
engine.relationship_count()  # -> int (parent_child + spouse edges)
```

---

## 6. Person Display Formatting

`person_display` provides pure formatting functions — no I/O, no store/engine dependency.

```python
from ancestral_atlas.person_display import (
    format_person_summary, format_lineage_table,
    format_vital_date, format_vital_location,
)
```

### One-Line Person Summary

```python
format_person_summary(person)
# -> 'John William Smith (1850 - 1920)'

format_person_summary(person, include_location=True, include_xref=True)
# -> 'John William Smith (1850 - 1920) born: Virginia, USA XREF: @I123@'

format_person_summary(person, include_generation=True)
# -> 'gen  5: John William Smith (1850 - 1920)'
```

| Keyword Arg | Default | Effect |
|---|---|---|
| `include_birth` | `True` | Show birth date in parenthetical |
| `include_death` | `True` | Show death date in parenthetical |
| `include_location` | `False` | Append `born: <location>` |
| `include_xref` | `False` | Append `XREF: <id>` |
| `include_generation` | `False` | Prepend `gen  N:` |

### Lineage Table

```python
print(format_lineage_table(engine.get_paternal_line(person.id)))
```

Output (two lines per person, 45-char name column):

```
  gen  5: John William Smith                        (1850 - 1920)
         born: Virginia, USA  XREF: @I292540958478@
  gen  6: William Henry Smith                       (1820 - 1890)
         born: North Carolina, USA  XREF: @I292540958479@
```

**Preserves caller order** — does NOT sort. `get_paternal_line`/`get_maternal_line` already return ordered lists.

### Vital-Event Helpers

```python
format_vital_date(person.birth)     # date -> date_raw -> '?'
format_vital_location(person.birth) # location -> city,county,state,country -> '?'
```

**Fallback chains**: `format_vital_date` returns the normalized `date`, falls back to `date_raw` (e.g. "ABT 1855"), then `'?'`. `format_vital_location` returns `location`, falls back to structured fields joined with commas (e.g. "Seneca, Missouri, USA"), then `'?'`. These recover data that the old manual `p.birth.date if p.birth else '?'` pattern would lose.

---

## 7. Person Object Fields

Every `Person` returned by any query has these fields:

```python
# Identity
person.id                    # str — internal UUID (used by ALL API methods)
person.ancestry_person_id    # str or None — GEDCOM XREF like "@I292540784472@"
person.family_search_id      # str or None

# Name
person.name.display          # str — "John William Smith Jr"
person.name.given            # str or None — "John William"
person.name.surname          # str or None — "Smith"
person.name.suffix           # str or None — "Jr"
person.name.alternate_names  # tuple[str, ...] — additional names

# Demographics
person.gender                # "male", "female", or None
person.generation_from_self  # int or None — minimum gen across all roots (0=root, 1=parent...)
person.is_living             # bool

# Birth (person.birth is None if no birth data — ALWAYS check first)
person.birth.date            # str or None — normalized: "1850-01-15", "abt 1850", "bet 1840 and 1850"
person.birth.date_raw        # str or None — original: "15 JAN 1850"
person.birth.location        # str or None — full place string (NOT .place — that does NOT exist)
person.birth.city            # str or None
person.birth.county          # str or None
person.birth.state           # str or None
person.birth.country         # str or None

# Death (same structure as birth — person.death is None if no death data)
person.death.date            # str or None
person.death.date_raw        # str or None
person.death.location        # str or None
person.death.city            # str or None
person.death.county          # str or None
person.death.state           # str or None
person.death.country         # str or None

# Collections
person.notable_details       # list[NotableDetail] — each has .text, .category, .date_range
person.sources               # list[Source] — each has .title, .url, .type
person.lineages              # list[str] — lineage tags (empty for GEDCOM imports)
person.notes                 # str or None

# Metadata
person.confidence            # Confidence enum: CERTAIN, PROBABLE, POSSIBLE, UNCERTAIN
person.created_at            # str — ISO 8601 timestamp
person.updated_at            # str — ISO 8601 timestamp
```

---

## 8. Relationship Object Fields

```python
rel.type              # "parent_child" or "spouse"
rel.person1_id        # str UUID — the PARENT (for parent_child) or spouse 1
rel.person2_id        # str UUID — the CHILD (for parent_child) or spouse 2
rel.marriage_date     # str or None — normalized date (spouse only)
rel.marriage_location # str or None (spouse only)
rel.divorce_date      # str or None (spouse only)
rel.parent_type       # "biological", "adoptive", "step", or None
rel.confidence        # Confidence enum
rel.sources           # list[Source]
```

**Convention**: For `parent_child`, person1 is ALWAYS the parent, person2 is ALWAYS the child.
- `get_parents(id)` queries `WHERE person2_id = id` (finds rows where id is the child)
- `get_children(id)` queries `WHERE person1_id = id` (finds rows where id is the parent)

---

## 9. Common Recipes

### Walk the paternal line from Beth

```python
beth = store.get_person_by_ancestry_id('@I292540784472@')
print(f'Paternal line from {beth.name.display}:\n')
print(format_lineage_table(engine.get_paternal_line(beth.id)))
```

### Walk the maternal line from Darrell

```python
darrell = store.get_person_by_ancestry_id('@I292540783685@')
print(f'Maternal line from {darrell.name.display}:\n')
print(format_lineage_table(engine.get_maternal_line(darrell.id)))
```

### List parents and grandparents of a person

```python
person = store.get_person_by_ancestry_id('@I292540784472@')
fg = store.get_family_group(person.id)
print(format_person_summary(fg.person))
for parent in (fg.father, fg.mother):
    if parent:
        print(f'  {parent.gender}: {format_person_summary(parent, include_location=True)}')
        for gp in store.get_parents(parent.id):
            print(f'    +-- {gp.gender}: {format_person_summary(gp, include_location=True)}')
```

### List all ancestors with generation and birth data

```python
person = store.get_person_by_ancestry_id('@I292540784472@')
ancestors = engine.get_ancestors(person.id, max_gen=8)
for a in sorted(ancestors, key=lambda p: (p.generation_from_self or 99, p.name.display)):
    gender = a.gender[0].upper() if a.gender else '?'
    print(f'[{gender}] {format_person_summary(a, include_generation=True, include_location=True)}')
```

### Find father and mother

```python
person = store.get_person_by_ancestry_id('@I292540784472@')
father = store.get_father(person.id)
mother = store.get_mother(person.id)
```

### How are two people related?

```python
p1 = store.get_person_by_ancestry_id('@I292540784472@')
p2 = store.get_person_by_ancestry_id('@I292540783685@')
print(engine.find_relationship(p1.id, p2.id))
result = engine.compute_cousinship(p1.id, p2.id)
if result:
    print(f'{result.description} (degree={result.degree}, removal={result.removal})')
```

### Find shared ancestors between Darrell and Beth

```python
darrell = store.get_person_by_ancestry_id('@I292540783685@')
beth = store.get_person_by_ancestry_id('@I292540784472@')
shared = store.get_shared_ancestors(darrell.id, beth.id)
print(f'Shared ancestors: {len(shared)}\n')
for person, gen_d, gen_b in sorted(shared, key=lambda x: x[1]):
    print(f'{person.name.display:<40} Darrell gen {gen_d}, Beth gen {gen_b}')
```

### Check per-root generation for a specific person

```python
person = store.get_person_by_ancestry_id('@I292540997013@')
gens = store.get_generations(person.id)
for root_id, gen in gens.items():
    root = store.get_person(root_id)
    root_name = root.name.display if root else root_id
    print(f'  {gen} generations from {root_name}')
```

### Get database stats

```python
stats = store.get_stats()
print(f"Persons: {stats['person_count']}, Relationships: {stats['relationship_count']}")
```

### Find everyone born in Virginia

```python
for p in store.get_all_persons():
    if p.birth and p.birth.state and 'virginia' in p.birth.state.lower():
        print(f'{p.name.display} -- {p.birth.location}')
```

### Find all occupations

```python
for p in store.get_all_persons():
    for d in p.notable_details:
        if d.category == 'occupation':
            print(f'{p.name.display}: {d.text}')
```

### Walk up the tree manually (no GraphEngine needed)

```python
person = store.get_person_by_ancestry_id('@I292540784472@')
gen = 0
while person:
    print(f'gen {gen}: {format_person_summary(person)}')
    person = store.get_father(person.id)  # follow fathers
    gen += 1
```

### Quick family snapshot

```python
person = store.get_person_by_ancestry_id('@I292540783685@')
fg = store.get_family_group(person.id)
print(f'Person: {format_person_summary(fg.person)}')
print(f'Father: {format_person_summary(fg.father) if fg.father else "unknown"}')
print(f'Mother: {format_person_summary(fg.mother) if fg.mother else "unknown"}')
for sp in fg.spouses:
    print(f'Spouse: {format_person_summary(sp)}')
for ch in fg.children:
    print(f'Child:  {format_person_summary(ch)}')
```

### Walk a spouse's paternal line

```python
fg = store.get_family_group(person.id)
for spouse in fg.spouses:
    print(f'\nPaternal line from {spouse.name.display}:')
    print(format_lineage_table(engine.get_paternal_line(spouse.id)))
```

### List descendants by generation depth

```python
person = store.get_person_by_ancestry_id('@I292540783685@')
by_gen = engine.get_descendants_by_generation(person.id, max_gen=3)
for gen, persons in sorted(by_gen.items()):
    print(f'\nGeneration {gen} ({len(persons)} persons):')
    for p in persons:
        print(f'  {format_person_summary(p)}')
```

---

## 10. Gotchas and Common Errors

| Error | Cause | Fix |
|---|---|---|
| `AttributeError: 'VitalEvent' object has no attribute 'place'` | Used `.place` | Use `.location` — the field is `person.birth.location` |
| `TypeError: unsupported format string passed to NoneType.__format__` | `generation_from_self` is `None` with format spec like `{gen:>2}` | Convert first: `gen = str(a.generation_from_self) if a.generation_from_self is not None else '?'` |
| `UnicodeEncodeError: 'charmap' codec can't encode characters` | Windows cp1252 console can't render Unicode | Prefix: `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -c "..."` |
| `gen ?` for all ancestors | `--root-id` not used during import, or BFS from a different root | Re-import with correct `--root-id` flags |
| `person.gender` is `None` | GEDCOM record missing `SEX` tag | Always check: `if a.gender else '?'` |
| `person.birth` is `None` | No birth data in GEDCOM | Always check: `if person.birth and person.birth.date` |
| `get_paternal_line()` stops early | An ancestor in the chain has `gender=None` | The walk stops when gender is unknown — this is by design |
| Duplicate persons after re-import | Should not happen — dedup is on XREF via `ancestry_person_id` | Verify XREF is set: `person.ancestry_person_id` |
| `get_father()` returns `None` but person has parents | Parent exists with `gender=None` | Use `has_parents(id)` for definitive brick-wall detection |
| Multiple same-gender parents: which one wins? | Biological + step father both exist | `get_father()`/`get_mother()` returns biological. Precedence: biological > adoptive > step > unknown |
| `format_vital_date` returns "ABT 1855" instead of `?` | `date` is None but `date_raw` has data | Intentional — `date_raw` fallback preserves approximate dates the old manual pattern lost |
| `format_vital_location` returns "city, state" instead of `?` | `location` is None but structured fields are set | Intentional — structured-field fallback preserves location data the old manual pattern lost |
| `format_lineage_table` output is unordered | Table preserves caller's list order, does not sort | Pass an already-ordered list (`get_paternal_line`/`get_maternal_line` already return ordered) |
| `get_descendants_by_generation` shows person only once | BFS deduplicates at minimum depth | A person reachable via two descendant paths appears at the shallowest generation only |
| `find_persons(surname=...)` matches but date filter misses | Surname match is exact; date filtering is not a query parameter | Filter in Python: `[p for p in results if p.death and p.death.date and '178' in p.death.date]` |

---

## 11. Database Schema (Reference)

### Tables

| Table | Purpose |
|---|---|
| `persons` | All person records with vital data, names, metadata |
| `relationships` | Parent-child and spouse links between persons |
| `person_lineages` | Junction table: person-to-lineage tags (JSON migration only) |
| `person_generations` | Per-root generation distances: (person_id, root_id, generation) |

### Key Indexes

| Index | Column(s) | Purpose |
|---|---|---|
| `idx_persons_ancestry_id` | `ancestry_person_id` (unique) | GEDCOM XREF dedup lookups |
| `idx_persons_surname` | `name_surname` | Surname queries |
| `idx_persons_generation` | `generation_from_self` | Generation range queries |
| `idx_pgen_root` | `root_id` | Per-root generation lookups |
| `idx_rel_person1/2` | `person1_id`, `person2_id` | Relationship traversal |

### person_generations Table

```sql
CREATE TABLE person_generations (
    person_id TEXT NOT NULL REFERENCES persons(id),
    root_id   TEXT NOT NULL REFERENCES persons(id),
    generation INTEGER NOT NULL,
    PRIMARY KEY (person_id, root_id)
);
```

A person with rows for multiple `root_id` values is a **shared ancestor**. The `generation` values may differ — a shared ancestor might be gen 6 from Darrell but gen 7 from Beth.
