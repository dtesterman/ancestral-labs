# Ancestry Web Service — Design Session Status
*Last updated: April 7, 2026*

---

## Project Overview

A web service that accepts a GEDCOM genealogy file and a target person specification, then uses an LLM agent (American History + Genealogy expert) to produce a viewer-ready dataset showing how each family line migrated through American history to produce the target person.

The output feeds an existing interactive viewer (Migration-Viewer.html from Plans A and B) which renders animated family line paths across a US map with historical context overlays.

### Existing Foundation
- **Plan A**: Migration-Viewer.html — generic viewer shell that loads an external dataset file (`window.MIGRATION_DATASET = {...}`)
- **Plan B**: Python dataset pipeline (11 stages, CLI) for building datasets from the middleware SQLite genealogy store
- This web service productizes and extends Plans A and B into a multi-user web application

---

## Current Architecture — v17

### Pipeline Stages (left column)

| # | Stage | Type | Description |
|---|-------|------|-------------|
| S1 | GEDCOM parse | Rule (Purple) | Build raw family graph, minimum link check (no circular refs, no broken parent UUIDs) |
| S2 | Family line discovery | Rule (Purple) | Traverse graph from target person UUID, identify all ancestor lines, scope to relevant persons only |
| S3 | Place geocoding (batch) | LLM (Amber) | Geocode all place strings for scoped persons via the shared geocoding service |
| S4 | Data validation | Rule (Purple) | Rule-based quality scan of scoped persons only — no LLM, reports location quality, date, identity, completeness issues |
| — | **User triage** | User (Coral) | Pass 1 (blocking) + Pass 2 (story quality). Per-correction geocoding calls share the geocoding service. Non-geocoding resolutions write to Family Graph DB. |
| S5 | Historical person analysis | LLM (Amber) | Two prompt templates: origin story (first American ancestor) and descent analysis (all others). Reads scoped person set, Family Graph DB events, geocoding service. |
| S6 | Causal chain filtering | Rule (Purple) | Apply R1–R8 rules. Writes filtered events to causal event store with data_quality_issues array. |
| S7 | Dataset assembly | LLM (Amber) | Query historical context library, fill gaps (LLM generates missing features), R3 geographic audit, assemble and schema-validate viewer dataset. |
| — | **Pass 3** | User (Coral) | Causal integrity review after S6. User reviews flagged chain links, accepts or excludes. Loopback triggers S6 re-run. |

### Storage (right column)

| Store | Written by | Read by |
|-------|-----------|---------|
| Family graph DB | S1, Geocoding service (status flags), User triage (corrections) | S2, S5, S6 |
| Scoped person set | S2 | S5 |
| Geocoding service *(green — shared internal service)* | — | S3 (batch), S4 (location quality), S5 (geo context), User triage (per-correction) |
| Validation report | S4 | User triage |
| Observation store | S5 | S6 |
| Causal event store | S6 | Pass 3, S7 |
| Dataset store | S7 | Migration Viewer |
| Historical context library *(shared, all runs)* | S7 (new entries), Admins/users (manual) | S7 |

### External Interfaces

- **Migration Viewer** — reads `GET /api/datasets/{run_id}.js`, receives `window.MIGRATION_DATASET` JSON compatible with Plan A schema
- **User triage UI** — reads validation report, submits corrections, triggers per-correction geocoding

---

## Key Design Decisions (Locked)

### Scoping
- **Family line discovery runs first**, before any validation or LLM work, to establish which persons matter. Validation only runs on the scoped subset — not every person in the GEDCOM.
- The scoped person set is the gate for all expensive downstream work.

### Geocoding
- **LLM-based geocoding only** — no geocoding API. Historical place strings (Prussian counties, colonial-era settlements, Indian Territory) require the LLM's historical geographic knowledge. Modern geocoding APIs fail on this data.
- **Geocoding runs before data validation** — validation needs geocoding results to report location quality (not just "place string exists").
- **Geocoding runs before historical person analysis** — S5 needs geographic context (resolution level, coordinates, region) to calibrate narrative confidence.
- **Geocoding runs before causal chain filtering** — R3 (triangle inequality) and R4 (round-trip detection) need coordinates.
- **Shared geocoding service** — a single internal service used by batch geocoding (S3), data validation (S4), historical analysis (S5), and per-correction calls during user triage. Cache-first; LLM only on cache miss. Writes geocoding status flags back to Family Graph DB.
- **Geocoding service is cache + LLM logic combined** — the cache is an implementation detail of the service, not a separate architectural concern.
- **Geocoding cache is clean** — only resolved and inferred entries. No unresolved entries in the cache.

### Three-tier geocoding resolution
| Tier | Meaning | Path behavior | Viewer rendering |
|------|---------|---------------|-----------------|
| `resolved` | City-level, confident coordinates | Exact waypoint | Filled circle |
| `inferred` | County/state, reasonable guess | Closest point in bbox to existing path | Smaller circle, dashed ring |
| `unknown` | Cannot identify place | Event excluded from dataset, flagged for user | — |

### Data quality
- **Place override model** — `place_raw` is immutable (preserves GEDCOM original). `place_override` holds user corrections. `geocoding_status` reflects current best answer.
- **`data_quality_issues` array on each event** — multiple issues per event, each with severity, category, suggested resolution, downstream impact description.
- **Unresolved geocoding flags travel with events** through S5 and S6 into the causal event store. They are not a separate store.
- **Per-correction geocoding gives immediate feedback** — user submits corrected place string, sees resolution result before moving to next issue. Same geocoding service as batch.
- **If two events share the same raw place string**, correcting one benefits both automatically. UI should surface this.

### User triage
- **Three-pass structure**:
  - Pass 1: Blocking issues — must resolve before LLM stages run
  - Pass 2: Story quality — grouped by family line → person → event; bulk accept-all-inferences available
  - Pass 3: Causal integrity — after S6, shows flagged chain links with visual chain preview; triggers S6 re-run on resolution
- **Triage is an explicit pipeline stage**, not error handling. Dispositions are stored alongside the data.

### Historical context overlays
- All overlay layers (battle locations, trails, railroads, political boundaries, land grants, corridors, etc.) live in the **shared historical context library**, not hard-coded in the viewer.
- Library is pre-populated with a curated baseline, grows organically as runs need features not yet present.
- **Two contribution tiers**: admin-curated (used by all runs without review), user-contributed (pending admin review).
- When S7 needs a feature not in the library: if LLM can generate it confidently → add to library and use; if not confident → flag as a gap.

### Causal chain rules (R1–R8)

| Rule | Needs coordinates | Description |
|------|------------------|-------------|
| R1 | No | Descent membership — drop collateral siblings and non-ancestors |
| R2 | No | Chronological monotonicity — child birth year >= parent birth year + 14 |
| R3 | Yes | Triangle inequality — (AB + BC) / AC > threshold implies zigzag |
| R4 | Yes | Round-trip detection — A→B→A without biographical reason |
| R5 | No | Direct ancestor deaths only — drop deaths of non-descent-line persons |
| R6 | No | Parental death exclusion — drop parent death if child already relocated |
| R7 | No | Narrative causal fence — filter events after descent line separates from siblings |
| R8 | No | LLM fence validation — narrative coherence check on filtered sequence |

R3 is validated in S7 (dataset assembly) after geocoding, not in S6. R1/R2/R4–R8 run in S6.

### Dataset + viewer integration
- The viewer loads datasets via `fetch("/api/datasets/{run_id}.js")` replacing the static `<script src>` model from Plan A.
- Dataset schema is byte-compatible with Plan A's `window.MIGRATION_DATASET` format.
- Waypoints carry `resolution` and optionally `bbox` so the viewer can render uncertain locations differently.
- The `data_quality_issues` array flows through to the dataset so the viewer can indicate uncertain waypoints visually.

### Tech stack
- **Web framework**: FastAPI (Python)
- **Async jobs**: Celery + Redis (each pipeline stage is a Celery task; re-entrant)
- **Database**: PostgreSQL (SQLite for dev)
- **LLM**: Anthropic API — Claude Sonnet for all LLM stages
- **GEDCOM parsing**: python-gedcom or equivalent
- **All LLM prompts are versioned production artifacts** — stored in `prompts/stage-N.md`

### API surface (v1)
```
POST   /api/runs                              Upload GEDCOM + target person
GET    /api/runs/{run_id}                     Poll run status + stage progress
GET    /api/runs/{run_id}/geocoding-issues    List unresolved place strings (from causal event store)
PATCH  /api/runs/{run_id}/events/{event_id}/place   Submit corrected place string
POST   /api/geocoding/resolve                 Per-correction geocoding call (shared service)
GET    /api/datasets/{run_id}.js             Serve assembled viewer dataset
```

---

## Data Quality Issues — Taxonomy (Partially Defined)

This drives the `data_quality_issues` array schema and the S4 validation rule set. **Full rule set not yet defined** — this is the primary next step.

### Location
- Place string missing entirely (null field)
- Place string unrecognizable (`"Nr. Germny"`, `"Unk"`, `"America"`)
- Place string ambiguous — multiple valid interpretations (`"Springfield"`, `"Washington County"`)
- Geocoding resolved to state/country only — too coarse for story
- Geographically implausible given adjacent events (born Virginia 1820, buried Oregon 1822)
- Historical jurisdiction mismatch — place name valid but geocoding wrong for era (`"Indian Territory"`, `"Prussian Silesia"`)

### Date
- Date missing entirely
- Date clearly wrong — child born before parent, death before birth
- Date imprecise — year only, `"abt 1850"`, `"bef 1860"` (valid GEDCOM values)
- Conflicting date ranges — two events for same person that are mutually impossible
- Date plausible alone but creates causal chain impossibility

### Person identity
- Same person appears twice under different names (GEDCOM merge artifact)
- Lineage link uncertain — relationship to proband not verified
- Gender recorded inconsistently (matters for line anchoring)
- Person has no events — name only, no birth/death/residence

### Event completeness
- Birth recorded, no death and no other events
- Death recorded, no birth — no origin point
- All events in one location — no movement to analyze
- Key events present but connecting events missing (Virginia 1800 → Oklahoma 1870, nothing in between)

### Causal chain integrity
- Surviving event has inferred coordinates — uncertain causal link
- Adjacent events have no plausible travel path for the era
- Event present but historical significance ambiguous
- First American ancestor cannot be identified — line goes back to colonial record with no immigration event

### Issue severity tiers
- `blocking` — must resolve before pipeline can continue
- `story_quality` — pipeline continues with inference/caveat; user should review
- `causal_integrity` — surfaces in Pass 3 after S6

---

## Open Design Decisions

### High priority (blocks implementation)

1. **Complete S4 validation rule set** — enumerate every rule the validator applies, its input, its output issue record, and its suggested resolution. This defines the `data_quality_issues` schema.

2. **Define `data_quality_issues` schema** on Family Graph DB events:
   ```json
   {
     "issue_id": "DQ-0047",
     "severity": "blocking | story_quality | causal_integrity",
     "category": "location | date | person_identity | event_completeness | causal_chain",
     "description": "...",
     "suggested_resolution": "...",
     "resolution_options": [...],
     "resolution": null,
     "downstream_impact": "..."
   }
   ```

3. **Define S5 LLM prompt contracts** — two prompt templates with explicit input/output schemas:
   - Origin story prompt (first American ancestor): inputs, outputs, confidence calibration for inferred locations
   - Descent analysis prompt (all others): inputs, outputs, handling of gaps

4. **Define geocoding service API contract** — request/response schema, confidence scoring, bbox generation rules, bbox validation (continental US + European origin bounding boxes)

### Medium priority

5. **Design Pass 2 triage UI** — the high-volume pass. Needs: issue grouping by family line → person, bulk accept-all-inferences, per-correction geocoding with immediate feedback, downstream impact display, "skip for now" / "leave as unknown" options.

6. **Define R3 threshold scaling by resolution** — looser triangle inequality threshold for county/state-level waypoints:
   ```python
   threshold = 1.30 + (0.15 if resolution == "county" else 0.30 if resolution == "state" else 0.0)
   ```

7. **Historical context library seed content** — initial population strategy. Starting point: extract from Plan A's v13 Testerman dataset (eras, corridors, land grants, railroads, rivers, event markers). Define the `category` field on land grants for legend subsection grouping in the viewer.

8. **Define causal event store schema** — full field list including how `data_quality_issues` array is stored and queried for the geocoding issues endpoint and Pass 3 review.

### Lower priority

9. **Geocoding cache deduplication across users** — when two users' GEDCOMs share place strings (e.g., "Stokes County, North Carolina"), the cache should be shared. Decide: global cache keyed by place string, or per-user cache. Global is more efficient; per-user avoids privacy edge cases.

10. **Observation store invalidation** — when user corrects a place string and S5 re-runs for an affected person, should the existing observation be invalidated and regenerated? Cache key is `(person_uuid, analysis_version)`. Define what constitutes a version bump.

11. **Dataset versioning** — when Pass 3 triggers S6 re-run and S7 re-runs, the dataset store gets a new entry. Define whether old dataset versions are kept (for comparison) or overwritten.

12. **Historical context library contribution flow** — when S7 LLM generates a new feature (trail, battle, etc.), what review gate (if any) applies before it becomes available to other users' runs? Admin review vs. automatic for LLM-generated content.

13. **Beth Johnson dataset** — first fresh-build test (7 family lines from Darrell's wife's side). Intent YAML needs to be authored. Validates the pipeline's genericity before productizing.

---

## Relationship to Plans A and B

| Component | Plan A | Plan B | Web Service |
|-----------|--------|--------|-------------|
| Viewer shell | Migration-Viewer.html | — | Same file, loads dataset via fetch() instead of script tag |
| Dataset schema | window.MIGRATION_DATASET | Same | Same, extended with resolution + data_quality_issues per waypoint |
| Pipeline | Manual | Python CLI (11 stages) | FastAPI + Celery (stages map roughly to Plan B stages) |
| Geocoding | Hand-placed coordinates | Route library + transit interpolation | Geocoding service (LLM-based, shared) |
| Historical context | Hand-authored in dataset | AI agent handoff (Stage 7) | S7 queries shared library + LLM fills gaps |
| Data validation | None | Gate checks per stage | Explicit S4 stage with full taxonomy |
| User triage | None | None | Three-pass triage before LLM stages |
| Multi-user | No | No | Yes (scoped by run_id, shared caches) |

---

## Session Notes

- The architecture diagram is at v17 (SVG rendered inline in conversation).
- Color convention in diagrams: Purple = rule/structural stage, Amber = LLM stage, Blue = storage read/write, Green = geocoding service interaction, Coral = user-facing interaction or attention required.
- The causal chain filtering stage (S6) subtitle says "R1–R8 · full geographic + narrative context" — R3 is actually handled in S7 (dataset assembly) since it needs post-geocoding coordinates. This subtlety is not yet reflected in S6's diagram label but is noted in the R1–R8 table above.
- The Migration Viewer's historical context overlay layers (battle locations, trails, political boundaries, etc.) are part of the dataset, not the viewer. The viewer is a generic shell.
- DeepSeek is unsuitable for this project due to content policy risks for Christian material on Chinese-controlled servers.
