# Migration Viewer Pipeline — Design Document

**Status:** Draft v1
**Author:** Darrell Testerman, with Claude
**Date:** 2026-04-18
**Scope:** v1 of the migration-viewer build system
**Golden fixture:** `Testerman-Migration-Interactive_47.html`

---

## §1 — Purpose & Scope

### Purpose

Build a repeatable, rule-driven system for producing interactive migration-viewer HTML artifacts from the genealogy middleware. Today, each viewer is hand-authored: a human places every waypoint, writes every era description, tunes every tour stop, and hand-edits the HTML every time the underlying GEDCOM is corrected. The rapid v43→v47 sequence on 2026-04-18 (five revisions in 29 minutes) is representative of the churn — every correction triggers another hand-pass. This system retires that churn by promoting the hand-authoring work into a deterministic compiler that regenerates the viewer from a small, versioned manifest plus the current state of the middleware.

### Primary use cases

1. **Research workflow.** Darrell iterates on his own ancestry. Build modes emphasize speed and correctness over polish. Regenerate frequently.
2. **Giftable outputs.** Build a viewer for Beth, a child, a cousin, or a grandchild. Root rotates. Line selection, title, theme, and dedication personalize the output. Viewer is shareable as a self-contained HTML file.

Both modes share the same compiler and the same rule engine; they differ only in presentation flags on the manifest.

### Explicit non-goals for v1

This system does not edit the GEDCOM; corrections must still be made via the middleware's existing APIs. It does not support dual-root viewers (Darrell+Beth convergence) — that is a deferred v2 feature. It does not embed photographs, audio, or video. It does not host viewers on the web; outputs are local HTML files. It does not support multiple users working concurrently on the same manifest. And it does not generate narrative content about people who are not on a selected descent chain — collateral relatives are visible only insofar as the middleware's current APIs expose them.

### What "done" looks like for v1

A contributor runs `/migration-viewer new`, answers the wizard's questions, and receives a validated HTML file in roughly the time it takes to read the candidate-line options and check boxes. The same contributor, a week later after the GEDCOM has been corrected, runs `/migration-viewer refresh` against the same manifest and gets an updated HTML that reflects the corrections without losing the hand-authored narrative prose. A third contributor runs `/migration-viewer validate` against any existing viewer and gets a clean audit or a list of failed invariants. The R1–R6 rules (defined normatively in §4.7) are enforced as compile-time invariants with unit tests.

---

## §2 — Architecture Overview

### 2.1 The three layers

The system is cleanly separable into three layers with a unidirectional dependency graph.

**Layer 1 — The data tier (`ancestral-graph`).** The data-tier package at `D:\ancestral-labs\ancestral-graph\` is a Python 3.12 project using `networkx` for the graph and `python-gedcom` for GEDCOM parsing. It is tested with `pytest` and linted with `ruff`. Source lives at `ancestral-graph/src/ancestral_graph/`. The R1–R6 rule engine, migration-corridor lookup table, and candidate-line discovery algorithm live one layer above in the **`ancestral-atlas`** package (`ancestral-atlas/src/ancestral_atlas/waypoint_pipeline/`), which depends on `ancestral-graph` and additionally hosts the unified MCP server (`python -m ancestral_atlas.mcp_server`). Everything in Layers 1 and 2 is testable independently of any skill, prompt, or LLM invocation.

**Authoritative API reference.** The definitive surface this design depends on is `docs/llm-usage-guide.md` — the data tier's LLM-oriented API reference. Every Python function, MCP tool name, Person/VitalEvent/NotableDetail field, and query pattern cited in this design (e.g., `store.get_person_by_ancestry_id`, `engine.get_paternal_line`, `person.birth.location`, `person.notable_details[].category`) must be cross-checked against `docs/llm-usage-guide.md` before M1 implementation begins. If the design and the guide disagree, the guide wins and this design is updated. The `Person` and `VitalEvent` shapes this design assumes (see §4.6) are sourced from that document plus `ancestral-graph/src/ancestral_graph/models.py`.

**Layer 2 — The compiler (transform tier).** A set of skills and supporting scripts that orchestrate the build pipeline. The compiler reads from Layer 1 (via MCP tool calls to the middleware), writes sidecar artifacts to disk, and stitches a final HTML by combining those sidecars with the base template. No genealogical logic lives in Layer 2 — all rule evaluation happens in Layer 1. Layer 2 is about orchestration, user interaction, and narrative authoring.

**Layer 3 — The template (render tier).** `Interactive-Migration-Viewer-Base.html` is a pure, data-driven renderer. The CONFIG block at line 715 is the integration point; the engine below is opaque and untouched. The template is read-only from the compiler's perspective: it is never modified, only copied-and-stitched at Stage 6 of the pipeline.

Dependency direction is strict: Layer 3 depends on nothing. Layer 1 depends on nothing (above itself). Layer 2 depends on Layer 1 and Layer 3. This means the rule engine can be built and tested before the compiler exists, and the compiler can be built and tested before the skills exist.

### 2.2 Determinism boundary

Most of the pipeline is deterministic: given the same manifest, the same middleware state, and the same base template, it produces the same HTML. The single non-deterministic stage is **Stage 5 (narrative synthesis)**, where Claude authors era descriptions and tour-stop prose. This is non-determinism by choice — fresh prose per first-run is a feature, not a bug. However, once a narrative has been authored and persisted to `Narrative.json`, it is frozen. Refresh runs do not re-roll the prose unless the user explicitly requests it (or unless the waypoint a narrative cites has been dropped, invalidating the prose).

### 2.3 Context discipline

Because long research sessions rapidly exhaust the context window and degrade output quality, the architecture treats context as a first-class budget. Five disciplines are load-bearing:

1. **Middleware returns summaries, not data.** Every new middleware function returns a status object and a path to a sidecar file, not the raw bytes. The skill reads the file only when a downstream stage genuinely needs it.

2. **The base HTML template is never read by Claude.** CONFIG assembly is a middleware function that reads base HTML + sidecars from disk and writes output HTML to disk. The 1 MB engine stays a black box.

3. **Sub-agents as context firewalls.** Stages that inherently need to hold large inputs (narrative synthesis, gift-mode enrichment, visual QA) run in Agent subagents. The main session sees only the subagent's compact return.

4. **Stages are stateless and resumable.** Every stage reads inputs from sidecars and writes outputs to sidecars. If Stage 7 fails, rerunning it doesn't require Stages 1–6 to execute again. The conversation's working memory is the filesystem, not the context window.

5. **Progressive disclosure in the wizard.** Candidate-line cards are capped at roughly 120 characters per option. Deeper detail is fetched on demand by a subagent when the user asks.

These disciplines are not optimizations. They are architectural constraints that appear in the contract of every new function and the design of every new prompt.

---

## §3 — Data Contracts

The pipeline is held together by four sidecar schemas. Each has a versioned shape so that the same manifest can be regenerated years from now against whatever the middleware looks like at that point.

### 3.1 Manifest — `<Root>-Migration-Manifest.json`

The source of truth. This is the one file a contributor should version-control. Everything else is derived.

```json
{
  "schemaVersion": "1.0.0",
  "rootXref": "@I292540783685@",
  "rootLabel": "James Darrell Testerman",
  "projectTitle": "The Five Lines West — A Migration Story",
  "mode": "research",
  "selectedLines": [
    { "key": "testerman", "label": "Testerman Patriline" },
    { "key": "doty-mayflower", "label": "Doty / Mayflower" },
    { "key": "gilbert", "label": "Gilbert" },
    {
      "key": "allen_langston",
      "label": "Allen × Langston (joint)",
      "kind": "joint",
      "componentLines": ["allen", "langston"],
      "convergenceEvent": {
        "marriageXref": "@F54321@",
        "year": 1892,
        "location": "Sebastian, AR"
      }
    }
  ],
  "convergenceCentroid": { "lon": -97.5, "lat": 35.5, "label": "Owasso, OK" },
  "convergenceStartYear": 1870,
  "yearRange": { "min": 1600, "max": 2000, "start": 1700 },
  "theme": "heritage-gold",
  "dedication": null,
  "narrativeOverrides": {},
  "waypointOverrides": [
    {
      "id": "te-ok-42dominoes",
      "familyKey": "testerman",
      "insertAfter": "te-ok-owasso",
      "name": "Owasso, OK — 42 domino tradition",
      "lat": 36.269,
      "lon": -95.854,
      "year": 1950,
      "type": "heritage",
      "desc": "NON-GEDCOM OVERRIDE: Foy and Odela Testerman's living room; four-generation passage of the 42 domino tradition (originated Palo Pinto TX, 1887).",
      "source": "family-memoir-2026-04-12"
    }
  ]
}
```

Every field has a deliberate role. `schemaVersion` gates compatibility; the compiler refuses to build against a manifest whose major version it does not understand. `rootXref` is the middleware identity; `rootLabel` is the display form. `mode` is either `research` or `gift` and gates presentation features. `selectedLines[]` is the output of the interactive wizard — each entry has a stable `key` (used as the FAMILIES key in the CONFIG block) and a `label`. `narrativeOverrides` is an escape hatch: hand-authored era or tour-stop text that the compiler must preserve even when regenerating from scratch.

**Precedence: `narrativeOverrides` (Manifest) wins over `Narrative.json` (synthesized).** On every build and refresh, Stage 6 assembles the final CONFIG by starting from the synthesized `Narrative.json` entries, then applying `narrativeOverrides` as a keyed last-write: any ERAS entry or TOUR_STOPS entry whose key appears in `narrativeOverrides` is replaced wholesale. The override is never merged field-by-field. Rationale: overrides are how a human says "ignore the LLM's prose here, use mine" — partial merges create silent surprises. Stage 7 validation surfaces any override whose key does not appear in the synthesized output (e.g., user overrode `era-1775-rev-war` but the current waypoints no longer cover that era) as a soft warning, since an override keyed to nothing is probably stale.

**Joint lines are user-declared, never auto-discovered.** An entry with `"kind": "joint"` represents two (or more, in theory) patrilines that converged via marriage and are rendered as a shared third family in the viewer. v47's `allen_langston` family is the canonical example. The compiler never auto-creates a joint line from a detected marriage between two selected patrilines — that would surprise the user. Stage 3 (the interactive wizard) does detect candidate joint lines: when two or more `selectedLines[]` patrilines share a marriage event in the middleware, the wizard surfaces the candidacy as an optional follow-up prompt ("Allen patriline and Langston patriline converge at the 1892 Sebastian AR marriage of X and Y — would you like to render a joint Allen × Langston line?"). If the user answers yes, the wizard appends a `"kind": "joint"` entry to `selectedLines[]` with `componentLines` naming the source patrilines and `convergenceEvent` pointing at the marriage record. The user can also hand-add joint entries before running build, and can remove them to suppress rendering even if the component patrilines remain selected. Stage 4 extracts waypoints for a joint line starting from `convergenceEvent.year` and walking the combined descent forward; no pre-convergence waypoints are emitted under the joint key (those already exist under the component patriline keys).

**Non-GEDCOM waypoint overrides are first-class in the manifest.** v47's Owasso 42-domino marker is the motivating case — a family-memoir fact that belongs in the viewer but has no corresponding GEDCOM event. Rather than hand-editing the HTML after every build (the old workflow, which created the v43→v47 churn this whole system is designed to retire), the manifest carries a `waypointOverrides[]` array. Each entry specifies a synthetic waypoint with an `id`, the target `familyKey`, an anchoring instruction (`insertAfter: <existing-waypoint-id>` or `insertAt: <year>`), and the full payload (name/lat/lon/year/type/desc/source). The `source` field is a human-readable citation string — where did this fact come from? `family-memoir-2026-04-12`, `headstone-photo-oct-2024`, `bible-record-Foy-Testerman`. Stage 4 runs R1–R6 against both extracted and overridden waypoints, but overrides bypass R1 (descent membership is waived for overrides by definition — that's why they need overrides) while R2–R6 still apply. An override that violates R3 (locational continuity) emits a soft warning. An override whose `insertAfter` target does not exist is a hard failure. Validation notes: overrides are the *only* mechanism for non-GEDCOM waypoints — Stage 5 narrative cannot invent waypoints; Stage 6 cannot splice them in at emit time. This concentrates the "where did this come from?" question in one schema location and makes M2's v47 reconstruction possible without grandfather clauses.

### 3.2 Waypoints — `<Root>-Migration-Waypoints.json`

Derived. Regenerated every refresh. Never hand-edited.

```json
{
  "schemaVersion": "1.0.0",
  "builtAt": "2026-04-18T22:15:00Z",
  "middlewareStateHash": "sha256:...",
  "families": {
    "testerman": {
      "label": "Testerman Patriline",
      "color": "#c8952a",
      "waypoints": [
        {
          "id": "te-hessen-origin",
          "ancestorXref": "@I12345@",
          "ancestor": "Johann Georg Testerman",
          "name": "Hessen-Kassel, Germany",
          "lat": 51.3,
          "lon": 9.5,
          "year": 1755,
          "type": "origin",
          "desc": "DB VERIFIED: ...",
          "ruleOrigin": "R1-anchor-birth",
          "fadeStart": null,
          "fadeEnd": null
        }
      ]
    }
  }
}
```

Every waypoint carries its `ancestorXref` back to the middleware, so refresh can detect when the underlying person record has changed. Every waypoint carries its `ruleOrigin`, the rule identifier that emitted it — making the build log self-documenting. Fade fields are first-class (see finding from the v43→v47 diff).

### 3.3 Narrative — `<Root>-Migration-Narrative.json`

Preserved across refresh. Hand-authored by Claude in Stage 5.

```json
{
  "schemaVersion": "1.0.0",
  "authoredAt": "2026-04-18T22:18:00Z",
  "waypointHashAtAuthoring": "sha256:...",
  "eras": [
    { "from": 1600, "to": 1680, "name": "Colonial Establishment", "desc": "..." }
  ],
  "tourStops": [
    { "year": 1620, "lon": -71.5, "lat": 42.5, "k": 5.5,
      "title": "Mayflower Lands at Plymouth",
      "body": "...",
      "focus": "doty-mayflower",
      "citesWaypointIds": ["dt-plymouth"]
    }
  ]
}
```

The `waypointHashAtAuthoring` field is the key to refresh correctness: on refresh, the compiler recomputes the waypoint hash and compares. If a narrative cites `dt-plymouth` but that waypoint has been dropped, that specific narrative entry is invalidated and regenerated; all other narrative entries are preserved.

### 3.4 Audit — `<Root>-Migration-Audit.md`

Human-readable build log. Write-only from Claude's perspective: the compiler writes it, the user reads it. Claude never reads the full audit into context — if a gate failure needs diagnosis, the failure is grepped by tag (`FAIL:`, `WARN:`).

Format is markdown with a fixed structure: a summary table at the top (per-line waypoint counts, rule-fire counts, hard/soft failures), followed by a section per fired rule with specific event IDs and diagnoses, followed by a section for the smoke test result.

### 3.5 Return-shape conventions

Every new middleware function exposed for the pipeline returns a `PipelineResult` — a `dataclass` with a uniform shape:

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class PipelineResult:
    ok: bool
    summary: dict[str, int | str | list[str]] = field(default_factory=dict)
    path: Optional[str] = None         # sidecar output file path, if any
    errors: list[str] = field(default_factory=list)
```

When serialized over MCP, this flattens to a JSON object of the same shape. The `summary` never exceeds a few hundred tokens. Full payloads live on disk.

---

## §4 — The R1–R6 Rule Engine

### 4.1 Location and module layout

The rule engine lives at `D:\ancestral-labs\ancestral-atlas\src\ancestral_atlas\waypoint_pipeline\`, organized as the `waypoint_pipeline` sub-package of the `ancestral-atlas` package:

```
ancestral-atlas/src/ancestral_atlas/waypoint_pipeline/
  __init__.py               # public API surface (re-exports)
  rules/
    __init__.py
    r1_descent_membership.py
    r2_monotonicity.py
    r3_locational_continuity.py
    r4_no_round_trips.py
    r5_narrative_relevance.py
    r6_parental_exclusion.py
  corridors.py              # migration corridor lookup table
  events.py                 # event-semantic classification (see §4.4)
  extractor.py              # the walk + classify + emit pipeline
  scoring.py                # candidate-line scoring (used by wizard stage)
  types.py                  # PipelineResult, DescentChain, LifeEvent, RuleResult

ancestral-atlas/tests/waypoint_pipeline/    # under the atlas package's tests/
  test_r1_descent_membership.py
  ...
  test_corridors.py
  test_events.py
  fixtures/
    v47/                    # the golden fixture (see §13, §8.3)
```

The public API (re-exported from `__init__.py`) exposes four functions, each returning a `PipelineResult`:

- `extract_waypoints(root_xref: str, selected_lines: list[LineSelection], output_path: Path) -> PipelineResult`
- `discover_candidate_lines(root_xref: str, max_generations: int = 15) -> PipelineResult`
- `validate_waypoints(waypoints_path: Path, strict: bool = False) -> PipelineResult`
- `compute_corridor(from_latlon: tuple[float, float], to_latlon: tuple[float, float], era: int) -> PipelineResult`

Each of these is additionally wired as an MCP tool on the existing `ancestral_atlas.mcp_server` surface (e.g., `genealogy_extract_waypoints`, `genealogy_discover_candidate_lines`) so Claude can invoke them exactly as it invokes the existing `genealogy_*` tools today.

### 4.2 Rule signature

Every rule is a pure function with the same signature, declared via a `Protocol` so rules can be registered generically:

```python
from typing import Literal, Protocol, Optional
from dataclasses import dataclass

@dataclass
class RuleResult:
    passed: bool
    severity: Literal["hard", "soft"]
    diagnosis: Optional[str] = None

class Rule(Protocol):
    rule_id: str                # e.g. "R5"
    def __call__(
        self,
        chain: DescentChain,
        event: LifeEvent,
        ctx: RuleContext,
    ) -> RuleResult: ...
```

`chain` is the ordered list of direct ancestors from immigrant to root. `event` is the candidate life event under evaluation (birth, marriage, death, residence). `ctx` gives the rule access to siblings, the event's parent person, and the corridor table.

A rule returns `passed=True` to allow the event to be emitted as a waypoint. Returning `passed=False` drops it. The `severity` determines whether the failure is a hard build-break (`"hard"`) or a warning surfaced in the audit (`"soft"`). R1 and R2 are always hard; R3–R6 are soft. (Note: the field is named `passed`, not `pass`, because `pass` is a Python keyword.)

**Rules consume only the fields they need.** A `LifeEvent` with missing optional fields (most commonly `lat=None` / `lon=None` from a failed geocode, but also `year=None` when a date string won't parse) must not crash rules that don't reference those fields. R1 (descent membership) and R2 (generational monotonicity) operate purely on chain structure and generation indexes; they must pass cleanly on geography-less events. R3 and R5, which do need coordinates, are responsible for degrading gracefully when coordinates are absent (treat as soft warning, skip the geometric test, continue). Each rule's unit tests must include at least one partial-event fixture to enforce this.

### 4.3 Hard versus soft classification

Hard rules enforce pipeline invariants that, if violated, guarantee a malformed viewer. R1 (descent membership) is hard because a waypoint not on the descent chain is nonsensical. R2 (generational monotonicity) is hard because a violation signals the chain itself is corrupted — multi-branch commingling.

Soft rules encode narrative and geographic judgment. A violation does not mean the viewer is broken; it means a human should review before accepting. The `--strict` flag promotes all soft rules to hard (useful for CI). The `--permit-warnings` flag inverts this — proceed past soft failures but still log them (useful during active development).

### 4.4 Event-semantic classification, not string-tag classification

The v43→v47 diff surfaced the py-il case: a direct-ancestor death waypoint was hand-tagged `type:'settlement'` with `year:1860` but its desc field said "died 1880 in Carbondale." The R5 audit missed it because the audit keyed on `type:'death'`, not on what the event actually was in the GEDCOM.

The design response is `events.py`: a canonical event-classification layer that reads the middleware's Person records directly and emits typed `LifeEvent` values. A Death event is a Death event regardless of whether a downstream consumer labels it a settlement. Rules evaluate against the canonical event type, never against any string the hand-coder wrote. String tags in the final CONFIG block are set by the compiler at emit time, derived from the canonical event type.

This constraint is load-bearing. It is the single clearest argument for why the rule engine must live in the middleware, adjacent to the GEDCOM: no layer above the middleware can be trusted to preserve event semantics through hand-editing.

### 4.5 The migration-corridor table

Transit waypoints are computed, not hand-written. The `instructional_descent_line_waypoint_pipeline.md` memory describes this pipeline and names the corridors the system should know about — Great Wagon Road, Wilderness Road, National Road, Erie Canal, Tennessee River, Mississippi crossings, Trail of Tears removals, Texas Road, Oklahoma Land Run routes — but it **is not itself a corridor table**. It is a prose inventory with era callouts and narrative examples. Turning it into a machine-usable `corridors.py` is **original research work that M1 must include**, not a rote transcription.

The target data structure in `corridors.py`:

```python
from dataclasses import dataclass

@dataclass(frozen=True)
class Corridor:
    corridor_id: str            # e.g., "great-wagon-road"
    name: str                   # human label
    era_start: int              # inclusive
    era_end: int                # inclusive
    endpoints: tuple[tuple[float, float], ...]   # corridor termini — entry and exit points (≥ 2 lat/lons). Used only for bbox derivation and eligibility matching (does a segment A→B even connect to this corridor?). Never snapped to.
    anchor_waypoints: tuple[tuple[float, float, str], ...]  # 2–4 snap-target transit nodes along the route, each with a short label. When R3 selects this corridor, one or two of these become actual waypoints in the viewer.
    bbox: tuple[float, float, float, float]      # (min_lat, min_lon, max_lat, max_lon) for fast prefilter
    context_template: str       # format string w/ {from}, {to}, {year}, {corridor_name}
    sources: tuple[str, ...]    # citation strings — memory §, historian refs, etc.
```

M1 constructs this table by taking each corridor named in the memory and researching: the era bounds, the canonical endpoints in lat/lon, the two-to-four anchor waypoints that define the route (snap-target candidates for R3), and a prose template for the auto-generated historical-context blurb. Each entry cites its source — the memory paragraph, a named historian's work, or a primary-source document. A first pass of **≥ 8 corridors** is the M1 deliverable (the memory enumerates nine-plus by name — Great Wagon Road, Wilderness Road, National Road, Erie Canal, plus the Ohio/Mississippi/Tennessee/Cumberland/Red/Arkansas river corridors — so eight is a floor, not a ceiling). Additions are diffs against the file thereafter.

When R3 fires on an A→B segment, the extractor filters corridors by era and bbox intersection, scores the match, and snaps one or two transit waypoints onto the winning corridor's `anchor_waypoints`. The context blurb is generated from `context_template`. If no corridor matches, R3 passes with a soft warning and the transit is drawn as a direct line (no intermediate waypoint).

The corridor table is a versioned data file. Corrections and additions are diffs against it, not code changes.

### 4.6 `LifeEvent` mapping to existing middleware types

`LifeEvent` is **not a new storage type** — it is a unified read-only view synthesized in `events.py` from the shapes that already exist in `ancestral-graph/src/ancestral_graph/models.py`. This is deliberate: the rule engine consumes a narrow, canonical event record regardless of whether the source is a birth, death, marriage, residence, migration, or hand-annotated notable detail. Writing it as a view avoids schema churn in `models.py` and lets the rule engine be developed without touching the ingest pipeline.

Mapping from existing middleware types (cross-check against `LLM_USAGE_GUIDE.md` and `models.py` at M1 kickoff; update this table if the upstream shapes have changed since the reference memory was written):

| `LifeEvent` field | Source on `Person` | Notes |
|---|---|---|
| `ancestor_xref` | `person.ancestry_person_id` | GEDCOM XREF, primary key for round-tripping to middleware |
| `ancestor_uuid` | `person.id` | Internal UUID, used for graph traversal |
| `event_type` | derived | One of `Literal["birth", "death", "marriage", "residence", "migration", "military", "land_grant"]`. For `birth`/`death` the type is trivial. For the rest it is inferred from `notable_detail.category`. |
| `year` | `.birth.date` / `.death.date` / `.marriage_date` / `notable_detail.date_range` start | Normalized to int; rules that need sub-year precision get the raw value via `date_raw`. |
| `date_raw` | `.birth.date_raw` / `.death.date_raw` / `notable_detail.date_range` | For audit; never used for comparison. |
| `lat` / `lon` | geocoded from `.birth.location` / `.death.location` / `notable_detail.text` | Geocoding runs once at extraction time. See note below on cache location. |
| `location_admin` | `.birth.city/.county/.state/.country` (or `.death.*`) | The four fields are preserved as a tuple for admin-level matching (R3 corridor selection, R5 coordinate-collision suppression). |
| `source_kind` | enum | `vital_event` for `person.birth` / `person.death`; `notable_detail` for residence/migration/military/land-grant entries. |
| `source_ref` | str | For `vital_event`: `"birth"` or `"death"`. For `notable_detail`: the list index, so diagnostics can point at the exact record. |

Two things this makes explicit:

1. **There is no migration table in the GEDCOM.** The middleware doesn't have a first-class "Migration" event. Migration waypoints come from `notable_details` entries whose category is `residence` / `migration` / `land-grant` — already how Darrell's data is structured today (per the `reference_middleware_api.md` memory, which is a real sibling doc in the memory index, not an aspirational reference). `events.py` is where this information is collected, normalized, and made type-safe for the rule engine.

2. **Geocoding is a real cost.** `person.birth.location` is a free-text string like `"Pendleton, Anderson, SC, USA"`. Turning that into (lat, lon) is the responsibility of `events.py`, not the rule engine. A first implementation can lean on an existing gazetteer (Nominatim local snapshot, GeoNames CSV). Failed geocodes produce a `LifeEvent` with `lat=None, lon=None`, which R3/R5 treat as a soft warning, not a hard failure.

   **Cache location.** Geocode results are cached in a new `geocode_cache` table inside the existing `data/tree.db` SQLite database (schema: `location_string TEXT PRIMARY KEY, lat REAL, lon REAL, source TEXT, geocoded_at TIMESTAMP, confidence TEXT`). The cache lives inside `tree_store.py`'s connection so it participates in the existing backup/restore and lifecycle management, and so the geocoder module takes a `TreeStore` dependency rather than opening its own file. A sibling JSON file was considered and rejected (no transactionality, awkward concurrent-access story during `refresh` runs); an independent cache SQLite was also considered and rejected (two connections to manage, two backup stories, no real upside since the cache is tightly coupled to Person records anyway). The tree_store table is the right place.

If `models.py` turns out to already export a `LifeEvent` (or similar), this design adopts that name and this mapping becomes a compatibility shim. If it exports a differently-named unified event type, the design adopts that type and renames throughout. Whichever way, the code is the source of truth; the design bends to it, not vice versa.

### 4.7 R1–R6 — normative rule text

Earlier drafts referenced R1–R6 as "previously documented heuristics." That was too indirect: M1 requires pytest unit tests against these rules, and a test cannot assert what the design has not written down. This section is the normative specification. It supersedes prose in the `instructional_descent_line_waypoint_pipeline.md` memory for design purposes; the memory remains the historical origin and example archive.

Each rule specifies **severity**, **precondition** (when the rule even fires), **pass/fail condition** (the boolean predicate), **diagnostic message template** (what lands in the audit on failure), and **representative test fixtures** (the minimum cases the pytest suite must cover). All rules operate on a `DescentChain` (ordered list of `Person` from terminal ancestor to root) and a single `LifeEvent` under evaluation. Cross-anchor rules (R3, R4) take the previous anchor(s) from `RuleContext`.

---

**R1 — Descent membership.** Severity: **hard**.

*Precondition:* the rule fires for every candidate Anchor event (events classified as Anchor by `events.py`). Transit and sibling events skip R1 at construction — they cannot reach R1 in a well-formed pipeline.

*Pass condition:* `event.ancestor_uuid` appears as a node in `chain.members`. Equivalently, `engine.find_relationship(event.ancestor_uuid, chain.root_uuid)` returns a direct parent-of-parent-of chain (not a collateral path).

*Fail condition:* the ancestor is not on the chain, or the relationship resolver returns a collateral path (sibling/aunt/uncle/cousin of a chain member).

*Diagnostic:* `R1 FAIL: event {event.source_ref} for {ancestor_name} ({event.ancestor_xref}) — not on descent chain to {chain.root_label}. Dropping waypoint.`

*Test fixtures required:*
1. Pass case: a known direct ancestor (e.g., Captain James Langston → Darrell) with a birth event.
2. Fail case: a sibling of a direct ancestor with the same surname (guards against "same surname = on chain" shortcut).
3. Fail case: a parent's second-spouse (guards against step-relation leakage).

---

**R2 — Generational monotonicity.** Severity: **hard**.

*Precondition:* fires when the chain has ≥ 2 Anchor events total. The rule evaluates across the emitted sequence, not per-event.

*Pass condition:* when anchors are sorted by ancestor generation (descending from terminal ancestor toward root), the sequence of birth years is monotonically non-decreasing. Formally, for all consecutive pairs `(A_i, A_{i+1})` where `A_i.generation > A_{i+1}.generation`, `A_i.birth_year <= A_{i+1}.birth_year`. A ten-year slop tolerance is permitted to absorb the "parent born in same year as child" data-quality edge case; configure via `R2_SLOP_YEARS=10` in the rule module.

*Fail condition:* any consecutive pair violates monotonicity beyond the slop. This almost always indicates the chain itself is corrupted — multi-branch commingling or a swapped parent link in the GEDCOM.

*Diagnostic:* `R2 FAIL: generation {g1} ({ancestor_a}) born {year_a} > generation {g2} ({ancestor_b}) born {year_b}. Chain is likely corrupted — check parent links in GEDCOM.`

*Test fixtures required:*
1. Pass case: monotonically increasing birth years across 5 generations.
2. Pass case (slop): child born 3 years before parent's recorded birth year (absorbs bad data-entry year).
3. Fail case: generation 7 born 1700, generation 6 born 1650 (50-year inversion — real corruption).

---

**R3 — Locational continuity.** Severity: **soft**.

*Precondition:* fires for every consecutive Anchor pair `(A, B)` within a single family line where both anchors have `lat` and `lon`. If either anchor lacks coordinates, the rule degrades to soft-warning-only with diagnostic `R3 SKIP: missing coordinates on {A or B}` and does not block.

*Pass condition:* all three of the following hold (equivalently: none of the three violation checks fires):
1. Great-circle distance `D` between `A.location` and `B.location` is ≤ 600 miles, OR a transit waypoint already exists between them in the emitted sequence. *Self-referential note:* R3 is itself what inserts transits, so this check is trivially false on first evaluation of any raw extract. The intended flow is: R3 evaluates checks 1–3 in order; if check 1 fails AND check 3 finds a matching corridor, R3's own side effect inserts a transit waypoint (or two) from the corridor's `anchor_waypoints`, and the segment is then re-evaluated against check 1, which now passes. R4 sees only the post-insertion sequence, never the raw segment. Check 1's "transit exists" branch covers the re-evaluation case and also the case where a `waypointOverrides[]` entry (§3.1) has pre-seeded a transit.
2. The ratio `D / T`, where `T` = years between `A.last_known_year` (latest residence or death, whichever is last) and `B.birth_year`, is ≤ 100 miles/year.
3. If `D > 600` miles without transit, the corridor lookup (§4.5) can supply at least one candidate corridor whose `(era_start, era_end)` envelope contains `T`'s midpoint year and whose bbox intersects the `A`→`B` great-circle.

*Fail condition:* any of the three checks fails. Resolution options are (a) insert a transit waypoint computed from §4.5, (b) promote one of the anchors to require relocation (GEDCOM data-quality issue), or (c) accept the gap with a logged soft warning.

*Diagnostic:* `R3 WARN: segment {A.ancestor_name} ({A.location_admin}) → {B.ancestor_name} ({B.location_admin}) = {D} mi over {T} yr = {D/T} mi/yr. {suggestion}` where `suggestion` is one of "insert transit via {corridor_id}", "corridor lookup found no match — review anchor locations", or "acceptable under --permit-warnings".

*Test fixtures required:*
1. Pass case: two adjacent-county anchors 30 years apart, D=15 mi. Passes all three checks.
2. Pass case: SC → AL over 30 years, D=450 mi, transit = Great Wagon Road anchor inserted. Check 1 satisfied by existing transit.
3. Fail case (D violation): VA → OK directly, 1200 mi, no transit. Fires suggestion "insert transit via {corridor}".
4. Fail case (ratio violation): NY → CA in 2 years, D=2800 mi, ratio=1400 mi/yr. Fires; corridor lookup would find transcontinental rail if era permits.
5. Missing-coords case: A has coords, B does not. `R3 SKIP` fires; rule does not block; R1/R2 must still pass on the events themselves.

---

**R4 — No round trips.** Severity: **soft**.

*Precondition:* fires for every three consecutive Anchors `(A, B, C)` in the emitted sequence where all three have coordinates. Degrades to skip if any is missing.

*Pass condition:* the perpendicular distance from `B.location` to the great-circle line between `A.location` and `C.location` is ≤ 300 miles. (The `A→C` great-circle is the "straight path"; `B` is on-path if it sits near that line.)

*Fail condition:* `B` is more than 300 miles perpendicular off the `A→C` path. Per the memory's lessons, the near-universal diagnosis is that `B` belongs to a different branch and R1/chain construction has let a collateral through; the secondary diagnosis is that `B` is a death-detour by an ancestor who traveled off-line at end of life (which R5/R6 should have caught).

*Diagnostic:* `R4 WARN: anchor {B.ancestor_name} at {B.location_admin} is {perp_mi} mi perpendicular to the {A.location_admin} → {C.location_admin} path. Likely diagnosis: {B} is on a different branch — verify descent chain.`

*Test fixtures required:*
1. Pass case: straight-path NC → TN → AR (each anchor broadly on a westward line). Perpendicular ≤ 50 mi.
2. Fail case: the memory's cited Allen-line Mecklenburg VA back-step — fabricate a 3-point fixture where B is 400 mi perpendicular.

---

**R5 — Narrative-relevance death emission (revised 2026-04-17).** Severity: **soft**. Default stance: **suppress unless justified**.

*Precondition:* fires for every candidate death event (`event.event_type == "death"`) of a person on the descent chain. Births, marriages, and residences skip R5 entirely.

*Pass condition (emit the waypoint):* at least one of the three clauses (a), (b), (c) holds, AND none of the four suppression rules (1)–(4) fires. All six conditions must be evaluated; first-clause-wins is forbidden because suppression rules can override any clause.

*Clauses — at least one must hold:*

- **Clause (a) — Residence inheritance.** The descent-line child (identified as the `chain.members[i+1]` where `i` is the deceased's chain index) was still in the decedent's household at the time of death, AND the child either stayed at the death location or migrated onward from it. "Still in the household" is operationalized as: the child had not yet married (check `child.marriage_date`) AND had not recorded an independent residence at a different location (check `child.notable_details` for `residence` entries prior to the death year). *Critical subtlety per 2026-04-17 lesson:* test residence status AT the death year, not whether the child ever historically lived there. Cary Gilbert's 1865 Giles TN death failed (a) in v43 because his descent-line son Harry had been in Limestone AL since ~1850, even though Harry had been born in Giles.
- **Clause (b) — Migration terminus.** The death location caps a migration chapter that the descent line itself lived through. The whole descent-line nucleus (decedent + descent-line child + any grandchildren born before the death) was in the same admin region at the time of death, where **admin region is county-level: same `location_admin.state` AND same `location_admin.county`** (the same granularity R5 suppression rule 3 uses for coordinate-collision detection at ~0.2°/12 mi). City-level matches are not required — a decedent and a descent-line child in adjacent cities of the same county satisfy clause (b). `lg-sc2` survives on this clause: Captain James Bennett Langston's 1806 Pendleton SC death capped the Langston SC chapter while son James Copeland Langston was still in the household (both in Pendleton District / Anderson County SC at the time).
- **Clause (c) — Heritage significance.** The death location carries independent narrative weight for the target root's family story — notable burial site, battlefield death, Revolutionary War/Civil War death at a historic site, Mayflower-era Plymouth death. This is a small, curated set. Implemented as a module-level Python constant `HERITAGE_SIGNIFICANT_LOCATIONS: frozenset[tuple[str, ...]]` inside `rules/r5_narrative_relevance.py` — **not** an external data file like `corridors.py`'s table. Entries are code-maintained and reviewed via PR; adds are rare. Keys are `(country, state, county, city)` tuples with explicit `None` for admin levels that don't apply (e.g., `("USA", "MA", "Plymouth", "Plymouth")` for a Mayflower-era death). Treat skeptically; default is to not add an entry.

*Suppression rules — any one firing drops the waypoint:*

1. **Solo late-life detour.** The decedent moved to the death location alone (or just with spouse) late in life, after the descent-line child had formed an independent household elsewhere. Equivalent to clause (a) failing with a specific diagnostic.
2. **Off-path solo detour.** The death location is geographically off the corridor the line was traveling (use §4.5 corridor lookup to check "was any corridor containing this line's A→onward migration passing through the death location?") AND the descent-line child was not there. 
3. **Coordinate collision.** The death's (lat, lon) matches an existing emitted waypoint for the same family line at county-level granularity. "County-level" = lat/lon within 0.2 degrees (~12 mi) AND same state/country. The canonical precedent is `al-in-lewis1860d` (Lewis W. Allen's 1860 French Lick IN death) vs `al-in` (Egbert Jesse Allen's 1825 French Lick IN birth) at 38.55/-86.62.
4. **Terminal collateral event.** The decedent is on the descent chain but died at a place the line never passed through before or after. Operationalized: the death coordinates are not within 150 mi of any other emitted waypoint for the same line.

*Diagnostic (pass):* `R5 EMIT: {ancestor_name} d. {year} {location_admin} — retained under clause ({a|b|c}): {short_justification}`.
*Diagnostic (fail-by-suppression):* `R5 DROP: {ancestor_name} d. {year} {location_admin} — suppression rule {1|2|3|4} fired: {details}`.
*Diagnostic (fail-by-no-clause):* `R5 DROP: {ancestor_name} d. {year} {location_admin} — no clause (a/b/c) holds under default-suppress policy.`

*Test fixtures required:*
1. Pass case (clause (a)): parent dies at a residence where descent-line child still lives, child subsequently migrates onward.
2. Pass case (clause (b)): the exact `lg-sc2` fixture — Captain James Langston d. 1806 Pendleton SC with son still in household.
3. Pass case (clause (c)): Mayflower-era Plymouth death (heritage table lookup).
4. Fail case (suppression 1): the exact `gi-tn-cary1855d` fixture — Cary Gilbert d. 1865 Giles TN, son Harry in Limestone AL since ~1850.
5. Fail case (suppression 2): the exact `lg-ms` fixture — Langston d. 1850 Yalobusha MS.
6. Fail case (suppression 3): the exact `al-in-lewis1860d` fixture at 38.55/-86.62.
7. Fail case (suppression 4): ancestor dies at a single-event location 400 mi from any other line waypoint.
8. Fail case (no-clause): ancestor dies at a place with no narrative role and no suppression trigger — default-suppress engages.

---

**R6 — Parental death exclusion.** Severity: **soft**.

*Precondition:* fires for every candidate death event of a person on the descent chain. Redundant with R5 in most cases but retained as a named shorthand for the common-case test.

*Pass condition:* neither condition (a) nor (b) holds for the descent-line child at the death year:
(a) `child.marriage_date` is known and predates `event.year`, OR
(b) `child.notable_details` contains a `residence` entry with location ≠ `event.location` and `date_range` that predates `event.year`.

*Fail condition:* either (a) or (b) holds. The child was independent before the parent died; the parent-death location does not reflect where the line was living.

*Unparseable inputs default to "don't fire."* If `child.marriage_date` is unparseable or the `date_range` on a candidate `residence` notable_detail won't parse into a comparable year, condition (a) or (b) is evaluated as "unknown, not holding" — R6 does **not** drop the waypoint. This is consistent with §4.2's "rules consume only the fields they need" policy and specifically biased toward preservation: a malformed date is an evidence gap, not evidence of independence. The audit logs an R6 NOTE for each skipped sub-check so the data-quality issue is still surfaced, but the waypoint survives. R5's narrative-relevance pass will still drop the same waypoint under suppression rules 1 or 4 if the death is actually off-line; R6 is not the only safety net.

*Diagnostic:* `R6 DROP: {ancestor_name} d. {year} {location} — descent-line child {child_name} had {married on {date} | established residence at {location} by {year}} before this death. Waypoint does not reflect line's actual residence.`

*Interaction with R5:* R6 is the common-case dual of R5. The memory's note (2026-04-17) that "R5 subsumes much of R6's function" remains true — R6 is retained for (1) diagnostic clarity when the fail diagnosis is specifically "child had already moved out" rather than a more general suppression, and (2) so a user can run `--disable R5` for an audit pass while keeping R6's sanity check. The rule engine evaluates both; if both fire on the same event, the audit lists both diagnoses but drops the waypoint once.

*Birth waypoints are never excluded by R6* — only deaths. A location's role as a child's birthplace is preserved even if the same location's role as a parent's death-place is excluded.

*Test fixtures required:*
1. Pass case: parent dies 1820 at location X, descent-line child unmarried and still recorded at X.
2. Fail case ((a)): parent dies 1820, child married 1815 — R6 drops.
3. Fail case ((b)): parent dies 1820 at X, child has a recorded residence at Y since 1812 — R6 drops.
4. Birth-preservation case: the same (lat, lon, year) exists as both a parent's R6-dropped death *and* a child's R1-passing birth. The birth waypoint is retained.

---

**Rule evaluation order** inside `extractor.py`: R1 → R2 (on the emitted anchor set) → R5/R6 (on death-class events, in parallel) → R3 → R4 (on the final emitted anchor sequence). R3's transit-insertion side effect means R4 must run after transits are emitted. R5 and R6 are evaluated independently; the audit reports both but suppression is a logical OR.

**Threshold constants are centralized.** The numeric thresholds used above — R2's slop year, R3's distance and velocity cutoffs, R4's perpendicular threshold, R5's suppression thresholds — are magic numbers today, derived from the Testerman-line empirical calibration documented in the 2026-04-17 v43 audit. Gather them into a dedicated `ancestral-atlas/src/ancestral_atlas/waypoint_pipeline/rules/thresholds.py` module as module-level constants:

```python
# rules/thresholds.py
R2_SLOP_YEARS: int = 10                          # parent-child year inversion tolerance
R3_MAX_DISTANCE_MI: float = 600.0                # great-circle distance triggering transit check
R3_MAX_VELOCITY_MI_PER_YR: float = 100.0         # sustained migration velocity cap
R4_MAX_PERPENDICULAR_MI: float = 300.0           # off-path anchor threshold
R5_COLLISION_LAT_LON_DEG: float = 0.2            # ~12 mi county-level match for suppression 3
R5_TERMINAL_ISOLATION_MI: float = 150.0          # distance from any other line waypoint for suppression 4
```

Each rule imports from `thresholds.py` rather than inlining numbers. A later tuning pass (§12.1's scoring-weights item is analogous for candidate-line scoring) becomes a single-file diff instead of a prose hunt across rule modules. Tests that deliberately exercise boundaries reference the constants too, so threshold changes don't silently break tests that assumed the old value.

---

## §5 — The Compiler Pipeline

Seven stages, each with a typed input and output. Stages are independently re-runnable; `refresh` skips stages whose inputs have not changed.

**Stage 1 — Identify root.** Input: user-provided person identifier (XREF, name, or "me"). Output: `{rootXref, rootLabel}`. Fast single middleware call. Fails cleanly if disambiguation is required.

**Stage 2 — Discover candidate lines.** Input: `rootXref`. Output: `CandidateLines[]` with per-line metadata (depth, terminal ancestor, notable-hook bitmask, geographic span miles, event density). Runs `discoverCandidateLines` against the middleware. Typical output is 6–15 candidate lines for a deeply-researched root.

**Stage 3 — Interactive selection.** Input: `CandidateLines[]`. Output: `Manifest v1.0.0`. Uses AskUserQuestion to present candidates as chips with short hooks. Collects mode, theme, title, dedication, convergence centroid. Writes `Manifest.json` to disk.

**Stage 4 — Waypoint extraction.** Input: `Manifest.json`. Output: `Waypoints.json` plus an appended audit section. Runs `extractWaypoints` against the middleware for each selected line. Hard failures abort; soft warnings accumulate.

**Stage 5 — Narrative synthesis.** Input: `Manifest.json` and `Waypoints.json`. Output: `Narrative.json`. Delegated to an Agent subagent so the main context never holds the full waypoint payload. The subagent receives a tight prompt, the waypoint file path, and returns ERAS + TOUR_STOPS arrays. The main session sees only the subagent's compact summary.

**Stage 6 — CONFIG assembly.** Input: `Manifest.json`, `Waypoints.json`, `Narrative.json`, the base template. Output: `<Root>-Migration-Viewer.html`. A middleware function (not Claude) reads the three sidecars and the base template, builds the CONFIG JavaScript literal, splices it into the template at the marked section, and writes the output HTML. Returns size, hash, and path.

**Stage 7 — Validation gate.** Input: the emitted HTML and the sidecars. Output: updated audit, pass/fail. Runs the R1–R6 compile-time assertions one more time (defensive), then launches a headless browser smoke test. On hard failure, the build is marked failed; on soft failure only, the build succeeds with warnings logged.

`build` runs all seven stages. `refresh` runs 4, 6, 7 (with Stage 5 re-run only for narrative entries whose cited waypoints have changed). `validate` runs only 7.

---

## §6 — The Interactive Wizard

### 6.1 Candidate-line discovery

For Darrell (a known, deeply-researched root), candidate lines are effectively enumerable from the middleware's 12-line catalog. For an unknown root, `discoverCandidateLines` walks up to 15 generations using the paternal-line and maternal-line helpers, branching on each matrilineal switch. Each terminal surname-chain whose depth meets a threshold (default 5 generations) becomes a candidate.

### 6.2 Scoring function

Each candidate is scored for sorting and default pre-selection:

```
score = depthToImmigrant * 1.0
      + notableHookBits.count() * 2.0
      + min(geographicSpanMiles / 500, 5.0)
      + min(eventDensity / 10, 3.0)
```

Top-scored candidates are pre-checked in the wizard; the user can uncheck and add others.

### 6.3 Notable-hook bitmask

A small curated set of flags the middleware can derive per line:

- `hasMayflowerDescent`
- `hasDARPatriot`
- `hasRevolutionaryWarService`
- `hasCivilWarService` (either side)
- `hasPresidentialCousinship`
- `hasForeignImmigrant` (non-English-speaking origin)
- `hasMayflowerSilverBookCertainty`
- `hasColonialArrival` (before 1700)
- `has42DominoTradition` (family-specific)

The catalog is extensible. Each hook is detected by a middleware query against the person graph; results cache per line.

### 6.4 AskUserQuestion sequence

The wizard is four questions maximum:

1. **Root person** — confirm or override the default (`me` → Darrell via configured XREF).
2. **Line selection** (multiSelect) — candidate chips with ≤120-char hooks.
3. **Mode and theme** — research vs. gift; theme palette.
4. **Optional overrides** — title, dedication text, convergence centroid if non-default.

Deeper detail on a candidate line is fetched on demand via a subagent when the user selects "Other → tell me more about line X" rather than loading it up front.

---

## §7 — Narrative Synthesis

### 7.1 Inputs

Stage 5 receives a narrative brief derived from the waypoint set:

- Year range across all selected lines
- Per-line year range and notable hooks
- A compact waypoint roster (id, ancestor, place, year, type — no desc)
- The convergence centroid and its historical context
- The project title, mode (research vs. gift), and dedication text

The full waypoint payload with desc fields lives on disk; the narrative subagent reads it via file path when it needs detail for a specific citation.

### 7.2 Outputs

`Narrative.json` per §3.3, containing 3–6 ERAS entries covering the union of years, and 6–10 TOUR_STOPS entries highlighting narratively pivotal moments across the selected lines. Every TOUR_STOPS entry includes a `citesWaypointIds` array — which waypoints this stop depends on. This is what makes refresh-preservation tractable.

### 7.3 Prompt constraints

No invented events. Every era description must be grounded in waypoints that fall within its year range. Every tour stop must cite at least one waypoint ID that is present in the current Waypoints.json. The subagent is not a research agent; it synthesizes from the provided inputs only.

### 7.4 Persistence rules

On refresh, the compiler computes the current waypoint hash and compares against `waypointHashAtAuthoring` in the existing `Narrative.json`. If they match, the narrative is used as-is. If they differ, each narrative entry is re-evaluated: if all its cited waypoint IDs still exist, the entry is preserved; if any cited waypoint has been dropped, the entry is regenerated. Entries added in this regeneration are tagged with the refresh timestamp.

### 7.5 Sub-agent delegation

Stage 5 always runs in an Agent subagent. The subagent receives the narrative brief, the waypoints file path, and a tight prompt. It returns only the JSON literal for `Narrative.json`. The main session never holds the full prose in context — at most a status line reporting how many eras and tour stops were authored.

---

## §8 — Validation & Testing

### 8.1 R1–R6 at compile time

Stage 7 re-runs all six rules against the emitted waypoint set as a final defensive check. This is redundant with Stage 4's extraction-time enforcement, but it catches any drift introduced by hand-editing the sidecars between stages.

### 8.2 Headless smoke test

A Python module (`waypoint_pipeline.smoke_test`) uses **Playwright for Python** (`pip install playwright && playwright install chromium`) to drive a headless Chromium against the emitted HTML. Playwright's Python port is the chosen option because it shares the upstream Playwright engine with the JavaScript ecosystem (same DevTools Protocol, same browser binaries) but keeps the test harness inside the middleware's existing Python toolchain — no Node dependency, no subprocess shelling. The two rejected alternatives are `pyppeteer` (project effectively unmaintained since 2021) and shelling out to a Node-side Playwright script (adds a second runtime to the middleware for no benefit).

The smoke test asserts:

- `document.title` equals `PROJECT_TITLE`
- Family legend entries match the keys in `CONFIG.FAMILIES`
- Every family has at least one rendered waypoint dot
- Timeline scrubber min/max bounds are non-zero and bracket the waypoint year range
- No JavaScript console errors during load

A minimal skeleton:

```python
from playwright.sync_api import sync_playwright
from pathlib import Path

def run_smoke_test(html_path: Path, manifest: Manifest) -> SmokeTestResult:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        console_errors: list[str] = []
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        page.goto(html_path.resolve().as_uri())  # pathlib converts Windows backslashes to the forward-slash form file:// URIs require
        title = page.title()
        # Selector is tightened to input.fam-tog — initFamilyLegend emits TWO [data-fam] nodes per family
        # (the <input class="fam-tog"> toggle and the <button class="fam-focus-btn"> focus button).
        # A bare "[data-fam]" selector would double-count and silently fail the FAMILIES-count assertion.
        legend_keys = page.eval_on_selector_all(
            "#legend-families input.fam-tog[data-fam]",
            "els => els.map(e => e.getAttribute('data-fam'))",
        )
        # ... assertions ...
        browser.close()
    return SmokeTestResult(passed=..., errors=console_errors)
```

Smoke test output goes to the audit with a pass/fail header and a dump of any console errors.

### 8.3 v47 as regression fixture

`Testerman-Migration-Interactive_47.html` is the golden reference. The M2 milestone (see §11) reconstructs v47 from hand-derived sidecars, and its output is preserved as a permanent regression baseline. Any change to the rule engine, corridor table, or compiler must still reproduce v47's CONFIG block as **semantically equivalent** to the hand-authored original from its sidecars, or the change is rejected until the fixture is deliberately updated.

**Equivalence, not byte-equality.** The v47 HTML was hand-edited — its CONFIG block has human-chosen key ordering, custom wrapping, inline comments, trailing-comma tolerance, and other idiosyncrasies that `json.dumps(..., indent=2, sort_keys=True)` will never reproduce without a bespoke emitter costing days of yak-shaving. The regression gate therefore compares **parsed object trees**, not raw bytes: extract the CONFIG object from both files, `json.loads` (or acorn-parse the JS literal if needed), then deep-compare. Two configs are equivalent if: same keys at every depth, same scalar values, same array contents in the same order (array order is semantically meaningful — timeline ticks and tour stops are sequences), and floating-point coordinates match within 1e-6. Formatting differences are non-events.

### 8.4 Audit format

The audit is a markdown file with a fixed structure: summary table, per-rule firings, smoke test result. Consistent formatting makes it greppable. Claude reads the audit by grepping for `FAIL:` or `WARN:` tags, never by loading the full file.

### 8.5 Flags

`--strict` promotes all soft rules to hard. `--permit-warnings` proceeds past soft rule failures with warnings in the audit. `--dry-run` runs stages 1–5 and 7 but skips Stage 6 (no HTML emitted). `--force-narrative-reroll` regenerates all narrative entries even when cited waypoints are unchanged.

---

## §9 — Skills & Slash Commands

### 9.1 migration-viewer-build

Primary entry point. Runs the full seven-stage pipeline. Interactive by default; `--from-manifest <path>` skips the wizard and reuses an existing manifest. SKILL.md is lean: purpose, trigger phrasings ("build a migration viewer", "create a migration map for X"), and the entry-point script path. Detailed prompts and rule references live in the skill's `scripts/` and `references/` subdirectories, loaded only when the stage that needs them runs.

### 9.2 migration-viewer-refresh

Takes an existing manifest path, reruns stages 4, 6, 7 (with selective Stage 5 per §7.4). Preserves narrative prose where possible. Emits a fresh audit showing what changed.

### 9.3 migration-viewer-validate

Read-only. Takes an existing viewer + manifest, runs Stage 7 only, reports. No sidecar writes except the audit.

### 9.4 Slash command surface

- `/migration-viewer new` → triggers build
- `/migration-viewer refresh <manifest-path>` → triggers refresh
- `/migration-viewer validate <html-path>` → triggers validate

Natural-language triggers ("build a viewer for Beth", "refresh the Testerman viewer") route to the same skills.

---

## §10 — File & Folder Layout

```
D:\ancestral-labs\
  pyproject.toml                        # top-level dev-tooling config (ruff, pytest, import-linter)
  CLAUDE.md                             # CCAF dispatch + persona reference
  .agent/                               # CCAF state (feature_list.json etc.)
  .claude/{rules,skills}/               # auto-loaded rules + skill scaffolding
  .mcp.json                             # registers ancestral_atlas.mcp_server
  ancestral-graph/                      # Layer 1 — data tier
    pyproject.toml
    src/ancestral_graph/{tree_store,graph_engine,models,...}.py
    tests/                              # 13 existing pytest files
    data/{tree.db (gitignored), session_contexts/, family-tree-extraction-phase1.json}
  ancestral-atlas/                      # Layer 2 — compiler/pipeline + MCP
    pyproject.toml                      # depends on ancestral-graph
    src/ancestral_atlas/
      mcp_server.py                     # 15 existing genealogy_* tools + new pipeline tools
      person_display.py
      waypoint_pipeline/                # new sub-package per §4.1
        __init__.py
        rules/
        corridors.py
        events.py
        extractor.py
        scoring.py
        types.py
    tests/
      test_mcp_server.py
      test_person_display.py
      waypoint_pipeline/                # new test directory per §4.1
      fixtures/v47/                     # golden fixture (see §13)
        Testerman-Migration-Manifest.json      # hand-derived
        Testerman-Migration-Waypoints.json     # hand-derived
        Testerman-Migration-Narrative.json     # hand-derived
        Testerman-Migration-Interactive_47.html
  ancestral-voyager/                    # Layer 3 — interactive HTML artifact + smoke test
    pyproject.toml                      # standalone; no internal deps
    src/ancestral_voyager/
      stitcher.py                       # Stage 6 CONFIG-into-template assembly
      smoke.py                          # Playwright headless smoke test (§8.2)
      templates/base.html               # the base D3 viewer template
    tests/
  docs/                                 # cross-cutting docs (DESIGN.md, llm-usage-guide.md, persona, etc.)
  research/                             # narrative research outputs (Gilbert reports etc.)
  archive/viewers/                      # historical Testerman-Migration-Interactive_14.html..._46.html
  outputs/                              # per-root personal builds (gitignored)
    darrell/
      Darrell-Migration-Manifest.json
      Darrell-Migration-Waypoints.json
      Darrell-Migration-Narrative.json
      Darrell-Migration-Audit.md
      Darrell-Migration-Viewer.html
    beth/
      ... (parallel structure)
    kids/
      ... (parallel structure, one subfolder per child)
```

Skills live at `.claude/skills/migration-viewer-build/`, `.claude/skills/migration-viewer-refresh/`, `.claude/skills/migration-viewer-validate/` — co-located with the project so they travel with the repo.

---

## §11 — Build Order & Milestones

**M1 — Atlas rule engine with tests (no skill).** Build `ancestral-atlas/src/ancestral_atlas/waypoint_pipeline/` per §4. Pytest unit tests for every rule against synthetic chains, placed under `ancestral-atlas/tests/waypoint_pipeline/`. Three concrete sub-deliverables that together justify the milestone:

1. **Upstream reconciliation pass (first step, ~half-day).** Cross-check every Person/VitalEvent/NotableDetail field this design references (§4.6) against the current `docs/llm-usage-guide.md` and `ancestral-graph/src/ancestral_graph/models.py`. Update §4.6 and the `LifeEvent` dataclass in `types.py` to match the real types. If `models.py` already exports a unified event type, adopt its name and shape. Also required as part of this step: enumerate the **actual set of `notable_detail.category` values** present in `data/tree.db` (run a `SELECT DISTINCT category FROM notable_details` or equivalent via the store API) and record the full distinct list in the audit note. §4.6 claims `residence` / `migration` / `land-grant` are the categories that map to migration-significant events — if the real data has more (e.g., `military-service`, `land-patent`, `occupation`) or fewer, the event-type inference rules in `events.py` must reflect reality, not this design's guess. Record any drift in a short "upstream audit" note committed alongside the code.
2. **Corridor table construction (~1–2 days, not a port).** Build `corridors.py` as described in §4.5. This is original research work, not transcription — the memory names the corridors but does not encode them. Target **≥ 8 corridors** in the first pass, each with endpoints, anchor waypoints, era bounds, bbox, context template, and cited sources.
3. **Rule engine + events layer.** Implement R1–R6 against synthetic `DescentChain` fixtures plus `events.py` bridging from the real middleware types. Snake-case public API (`extract_waypoints`, `discover_candidate_lines`, `validate_waypoints`, `compute_corridor`).

Deliverable: `pytest ancestral-atlas/tests/waypoint_pipeline/` passes under the project's existing `pyproject.toml` tooling (ruff clean, type hints on all public functions); `extract_waypoints()` can be imported and called directly and returns a valid Waypoints.json payload; corridor table has ≥ 8 entries with citation strings; upstream audit note is checked in.

**M2 — v47 reconstruction (§13).** Hand-derive the three sidecars from v47, run Stage 6 only, diff the emitted HTML against v47 using the semantic-equivalence gate (§8.3, §13.3) — parsed CONFIG object trees are compared, not raw bytes. When the CONFIG objects are semantically equivalent (same keys, same scalar values, same array orderings, coordinates within 1e-6), freeze the sidecars as the fixture. Then run Stages 2 and 4 fresh against the current middleware and diff the freshly-extracted waypoints against the hand-derived fixture. Every divergence is a calibration task for the rule engine.

**M3 — Non-interactive build skill.** A skill that takes a hand-written manifest path and runs Stages 4–7. No wizard yet. Proves the orchestration layer works end-to-end.

**M4 — Interactive wizard.** Add Stages 1–3. This is where AskUserQuestion gets wired up, candidate-line discovery goes live, and the skill becomes usable for a non-Darrell root.

**M5 — Refresh and validate skills.** Build out the two secondary skills. Wire up narrative-preservation logic per §7.4.

**M6 — Gift mode polish.** Theme palettes, dedication rendering, self-contained HTML shareability, convergence-centroid wizard for non-Darrell roots.

Each milestone is shippable in isolation; the user can stop after any of them and have something useful.

---

## §12 — Open Questions & Deferred Decisions

**Dual-root viewers.** Darrell+Beth convergence is a known want but is deferred to v2. Design hook: the Manifest schema could accept `roots: [xref1, xref2]` with `rootXref` as shorthand for the single-root case. Defer until v1 is stable.

**Photo and document embedding.** Gift mode would benefit from per-ancestor photos and scanned documents. Deferred — the base template doesn't support this yet and adding it is a template-layer change with its own review cycle.

**Theme palette catalog.** §9 assumes a `theme` field but doesn't specify palettes. Open: should themes be named presets (`heritage-gold`, `autumn`, `garden`) or a per-family color map in the manifest? Defer until M6.

**Manifest version migration.** When schemaVersion goes from 1.0.0 to 1.1.0, the compiler must either support both or migrate old manifests forward. Defer the migration tooling until we actually ship 1.0.0 and have evidence of what changes.

**Non-Latin ancestor names.** The current GEDCOM is entirely Latin-alphabet. Future German/Huguenot expansion may surface umlauts and accents. The base template's HTML escaping should handle this, but verify in M3.

**Multi-child gift builds.** If Darrell wants to produce viewers for four grandkids, each with their own root but drawing from the same family research, is there batch support? Nominally yes — each is its own manifest. Whether a "bundle build" feature is worth adding is deferred.

**Non-GEDCOM override waypoints.** *Resolved.* The manifest's `waypointOverrides[]` array (§3.1) is the first-class mechanism. The motivating case — v47's Owasso 42-domino marker — is now reproducible through M2.

### 12.1 Tracked polish items (non-blocking, land any time M3–M6)

The following are known imprecisions. None blocks implementation; each gets addressed when the relevant milestone lands.

**`middlewareStateHash` derivation scope.** §3.2 emits a `middlewareStateHash` on the Waypoints sidecar, used by refresh to detect whether upstream data has changed. Open: is the hash over (a) the entire 13,505-person GEDCOM state, (b) only the Person records on the selected descent chains, or (c) every Person *touched* by the extraction (chains plus spouses, parents-of-spouses for marriage dates, etc.)? Option (a) over-triggers refresh; option (b) under-triggers (misses a corrected spouse); option (c) is probably right but requires extraction to declare its Person reads. Resolve during M3 — the answer has measurable refresh-correctness consequences.

**Gift mode spec beyond theme + dedication.** §9 says `mode: "gift"` gates presentation features but doesn't enumerate them beyond theme and dedication. Candidate additions (each M6-scoped): hidden debug affordances (hide rule-origin tooltips, hide audit links), printable layout flag, opening splash-screen with dedication text, watermark/attribution in footer, ancestor-photo carousel toggle. Enumerate and spec in the M6 pre-mortem.

**Privacy / living-person model for giftable outputs.** When building a viewer for a grandchild, the output may surface living people (parents, aunts/uncles, cousins born post-1950). Need: a `visibilityFilter` on the Manifest that suppresses or anonymizes persons whose `death_date` is null AND `birth_date` is within N years of today. Default for gift mode = suppress; research mode = full fidelity. Spec in M6. Crosses the line into a privacy-policy decision, not just a technical one.

**Narrative staleness on waypoint mutation.** §7.4 preserves narrative entries whose cited waypoint IDs still exist (refresh-preservation tracks drops via citation hash). Gap: a cited waypoint may *mutate* — a year shift from 1830 to 1835, a coordinate move after a geocoder correction, a `desc` field rewrite after a GEDCOM source note is added. The narrative prose still references the old year/place and is now silently wrong. Fix candidate: extend `waypointHashAtAuthoring` from a collection-level hash to per-waypoint content hashes, and invalidate a narrative entry if any cited waypoint's content hash changed. Land this in M5 alongside refresh. Until it ships, the `--force-narrative-reroll` flag (§8.5) is the workaround.

**Scoring-function weights (§6.2) are magic numbers.** The candidate-line scoring weights (depth 25%, density 20%, notable-hooks 35%, span 20%) were chosen by feel. Open: tune these against observed Darrell preferences as the wizard sees use. Proposal: log each wizard session's (candidate-lines-shown, user-selections) pair to an on-disk journal; once there are ~20 sessions, fit weights that maximize the observed selection probability. Treat as M4-or-later polish.

**Template/compiler contract versioning.** The compiler depends on base-template internals (CONFIG block location, variable names, splice markers). If the base template is hand-edited and a variable name changes, Stage 6 would silently emit broken HTML. Fix: add a `TEMPLATE_SCHEMA_VERSION = "1.0.0"` constant in the base template's CONFIG header comment, and a compiler-side check that refuses to build against an unrecognized version. Low cost, high correctness yield — land with M3 when Stage 6 becomes testable in isolation.

---

## §13 — v47 Reconstruction Milestone

### 13.1 What reconstruction means

Reconstruction is the proving ground for the entire pipeline. Before we trust this system to produce a viewer for Beth or a grandchild, we prove it can reproduce a viewer we already trust: v47. The exercise is not "build v47 from scratch with the new tools" — it is "decompose v47 into sidecars that, fed back through the new compiler, produce v47."

### 13.2 The decomposition step (hand-work, ~half-day)

Write a one-shot script that reads v47 and extracts each top-level const (`EVENT_MARKERS`, the per-family waypoint arrays, the ERAS array, the TOUR_STOPS array, the timeline ticks, the convergence centroid) into corresponding sidecar JSON files. Hand-author the Manifest. The result is three sidecars that, taken together, represent v47 in the new schema.

### 13.3 The regeneration step

Run Stage 6 only with those sidecars as input and the base template. Compare the emitted HTML against v47 using the **semantic-equivalence gate defined in §8.3** — parse both CONFIG blocks into Python dicts/lists and deep-compare, not raw-byte diff. A plain byte diff against a hand-authored file would drown in cosmetic noise (Python's `json.dumps(sort_keys=True, indent=2)` output differs from human formatting in key order, trailing commas, line wrapping, and inline comments — none of it meaningful). True failures fall into one category only: schema-translation gaps where the new CONFIG structure exposes something v47 had implicit, or vice versa. Those are real and must be fixed in Stage 6. Whitespace and key order are explicitly outside the gate.

### 13.4 The fresh extraction step

Run Stages 2 and 4 against the current middleware, producing freshly-extracted Waypoints.json. Diff it against the hand-derived fixture from §13.2. Each difference is a signal:

- If the rule engine drops a waypoint v47 had, either the rules are too strict or v47 had a waypoint that shouldn't be there.
- If the rule engine emits a waypoint v47 lacks, either the rules found something genuine that was missed, or the rules are too permissive.
- Coordinate differences reveal GEDCOM data-quality questions.

Each difference gets categorized and either resolved (tune a rule, fix a GEDCOM record, add a corridor entry) or documented as an intentional divergence.

### 13.5 Success criteria

The reconstruction milestone is complete when the fresh extraction produces a Waypoints.json that, after running through Stages 5–6, produces an HTML that you would ship as v48. At that point v47 becomes a permanent regression fixture: every future change to the rule engine must still pass the reconstruction, or the change is rejected or the fixture is deliberately updated.

The py-il finding from the 2026-04-18 diff is specifically useful here: it guarantees the reconstruction will *not* be trivial at first run. The rules should drop py-il automatically (because its underlying event is a death, and R5 is a death rule), which means the fresh extraction will differ from v43 in a way that happens to agree with v47. That is a satisfying validation of the event-semantic-not-string-tag design constraint.

---

## §14 — Context Budget & Observability

### 14.1 Per-stage token budget

Approximate ceilings for what Stage N contributes to the main conversation context:

| Stage | Max tokens into main context | Mechanism |
|---|---|---|
| 1 — Identify root | ≤ 100 | Single middleware call, `{xref, label}` return |
| 2 — Candidate discovery | ≤ 1,500 | Chip-shaped summary, one line per candidate |
| 3 — Wizard | ≤ 2,000 | AskUserQuestion options + user answers |
| 4 — Waypoint extraction | ≤ 500 | Status summary; full Waypoints.json on disk |
| 5 — Narrative synthesis | ≤ 300 | Sub-agent return; full Narrative.json on disk |
| 6 — CONFIG assembly | ≤ 200 | Status summary; HTML on disk |
| 7 — Validation gate | ≤ 500 | Pass/fail summary; audit on disk |

Total build budget: roughly 5,000 tokens for a full interactive build. Even a long session with several builds stays well below context-window saturation.

### 14.2 What never enters main context

- The base HTML template (1 MB)
- The fully-populated CONFIG block prior to emission
- Raw Person records from the middleware beyond the ancestor currently being summarized
- The complete waypoint arrays for selected lines
- The complete audit file
- Prior-version viewer HTML (v47 etc.) — only diffs and summaries computed in bash

Any of these entering main context is a design violation worth fixing.

### 14.3 Measurement

Every middleware function exposed for the pipeline logs its result size in bytes to a build-time log. A `--verbose-context` flag makes Stage 7 include a "context breadcrumb" summary per stage in the audit. This lets us track whether any stage is drifting past its budget over time.

### 14.4 Failure modes the discipline protects against

The anti-pattern this design actively prevents is the "research session that started well and got worse." Without context discipline, every stage tends to leak its inputs into the main conversation, compounding until Claude's output quality degrades visibly — vague language, forgotten constraints, inconsistent naming. With the disciplines in place, the main conversation stays small whether the user runs one build or ten in a session. Observability (14.3) lets us detect leaks before they metastasize.

---

## Appendix A — Why the rule engine belongs in the middleware

Three independent arguments converge on the same answer.

**Adjacency.** Validation of waypoints is a pure function of GEDCOM state. Code that operates on GEDCOM belongs next to GEDCOM — same test harness, same dependency, same release cycle.

**Reuse.** The rule engine is valuable well beyond this viewer. A GEDCOM correctness audit, a migration-map book generator, a gap-analysis skill, a future search-for-cousinships skill — anything that needs "what did this ancestor chain look like on the ground" will want the same extraction plus corridor logic.

**Testability.** Compile-time assertions only work if the rules are code with tests. A rule embedded in a skill is code that can only be tested by invoking Claude to run the skill. A rule in the middleware can be unit-tested with `pytest` in isolation from any LLM.

The narrative synthesis pass (Stage 5) does not belong in the middleware — it is inherently an LLM-authoring step and belongs in the skill layer. The separation is clean: middleware owns data-derived artifacts (waypoints, audits); skill layer owns human-authored artifacts (narratives, manifests, final HTML).

---

## Appendix B — Glossary

**Anchor** — A waypoint derived from a direct ancestor's birth, marriage, death, or long-term residence. Renders as a large dot.

**CONFIG block** — The JavaScript literal at line 715 of `Interactive-Migration-Viewer-Base.html` that holds all viewer data.

**Descent chain** — The ordered list of direct ancestors from immigrant to root, per family line.

**Event-semantic classification** — Classifying an event by what it is in the GEDCOM (birth, marriage, death, residence), not by how a downstream hand-coder labeled it.

**Golden fixture** — `Testerman-Migration-Interactive_47.html`, preserved as a permanent regression baseline.

**Narrative** — Hand-authored era descriptions and tour stops. Preserved across refresh.

**Sidecar** — A JSON file alongside the HTML output that holds one layer of the compiled data (Manifest, Waypoints, Narrative, Audit).

**Transit** — A waypoint computed to satisfy R3 locational continuity, snapped onto a historical migration corridor. Renders as a small dot.

**Waypoint** — An entry in `CONFIG.FAMILIES[key].waypoints[]`, either an Anchor or a Transit.

---

*End of design document.*
