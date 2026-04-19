# LLM Instructions — Interactive Migration Viewer Base Template

This file is a reference for an LLM (Claude, ChatGPT, etc.) that has been handed [Interactive-Migration-Viewer-Base.html](Interactive-Migration-Viewer-Base.html) and asked to fill it in for a user's family line(s). If you are such an LLM, read this file in full before writing any CONFIG.

---

## 1. What this file is

`Interactive-Migration-Viewer-Base.html` is a single-file, zero-dependency, static HTML visualization. It renders migration lines for one or more family surnames across a D3-projected map of the United States (Albers composite), time-gated by a timeline slider. The engine, all data libraries (d3, topojson, US atlas), all US-history context (historical corridors, railroads, land grants, state/colony/territory boundaries, capitals, rivers, Proclamation Line, Revolutionary War markers), and all interactive behaviors (zoom, focus mode, tour, tooltips, ancestor cards) are already implemented.

**Your job:** populate the `CONFIG` object near the top of the `<script>` tag. The block starts at approximately line 715 with `const CONFIG = {` and ends with `};` at approximately line 795.

**Do not edit anything below the section banner starting with `§0b  INIT`** (approximately line 798). Everything past that is engine code. Editing it will break the viewer.

---

## 2. Information to gather from the user before writing CONFIG

Before producing a CONFIG, ask the user for whichever of these you don't already have:

- **Surname(s) and display names** — one entry per migration line. A single family may have multiple co-existing lines (paternal, maternal, joint after marriage).
- **Origin** — for each line, the earliest documented ancestor, their birthplace (country/region/town), and approximate year.
- **Waypoints per line** — chronological sequence of place → year → ancestor → brief narrative. Each waypoint represents a documented event (birth, settlement, death) or a route point along the migration.
- **Convergence point** (optional) — if all lines eventually merge at one geographic location (e.g., a town where two families intermarried), the lon/lat of that centroid.
- **Key tour stops** (optional) — 5–16 narrative beats the user wants a guided tour to walk through.
- **Eras** (optional) — historical period divisions the user wants shown as the slider scrubs (e.g., "Colonial Establishment 1600–1680").
- **Year range** — earliest year of the earliest ancestor, latest year of the latest event. This sets the slider bounds.

If any of these are ambiguous or incomplete, ask before writing. Do not invent waypoints, dates, or ancestors.

---

## 3. CONFIG reference — complete field list

The `CONFIG` object in the HTML has these top-level fields:

| Field | Type | Default | Purpose |
|---|---|---|---|
| `PROJECT_TITLE` | string | `'Interactive Migration Viewer'` | Shown in `<title>` and `<h1>`. HTML-escaped at render. |
| `YEAR_MIN` | integer | `1600` | Slider lower bound. |
| `YEAR_MAX` | integer | `2000` | Slider upper bound. |
| `YEAR_START` | integer | `1700` | Slider initial position on load. Clamped into `[YEAR_MIN, YEAR_MAX]`. |
| `PLAY_STEP_MS` | integer | `100` | Milliseconds between auto-advance ticks when the play button is active. |
| `CONVERGENCE_CENTROID` | `[lon, lat]` or `null` | `null` | If set, a pulsing ring appears at this coordinate. Convergence score is computed from each family's current frontier distance to this point. `null` disables the feature entirely. |
| `CONVERGENCE_START_YEAR` | integer or `null` | `null` (= `YEAR_MIN`) | Year the convergence score starts computing. Before this year, the score reads `—`. |
| `CONVERGENCE_LABEL_YEAR` | integer or `null` | `null` (= `CONVERGENCE_START_YEAR`) | Year the "Lines Converge" label fades in at the centroid. |
| `REGION_BUTTONS` | array of `{id, label, cx, cy, k}` | 5 broad US regions (NE/SE/MW/SW/W) | Shortcut buttons in the zoom-control panel. `cx`/`cy` are lon/lat; `k` is the zoom scale. |
| `TOUR_DURATION_MS` | integer | `9000` | Milliseconds per tour stop during auto-advance. |
| `TIMELINE_TICKS` | array of `{year, label}` | `[]` | Optional labeled tick marks under the slider (e.g., `{year:1620, label:'Mayflower'}`). |
| `FAMILIES` | object | `{}` | Keyed by short identifier; see §4. |
| `ERAS` | array | `[]` | Historical period divisions; see §8. |
| `TOUR_STOPS` | array | `[]` | Guided tour sequence; see §9. |

---

## 4. FAMILIES schema

Each key in `FAMILIES` is a short identifier (e.g., `'smith'`, `'allen_langston'`) that becomes a `data-fam` attribute on DOM elements. The value is an object:

```javascript
{
  name: 'Smith',                 // display name; shown in legend and card headers
  color: '#e74c3c',              // hex color applied to line, dots, arrowhead, legend swatch, card bar, focus banner
  waypoints: [ /* see §5 */ ]
}
```

**Color guidance.** Pick visually distinct hex colors for multiple families. The legend auto-numbers families with circled numerals `①` through `⑩`. An 11th or 12th family would render as `(11)`, `(12)`, so **10 families is the practical maximum** for a single viewer.

**Identifier guidance.** Keys are user-visible in tour stops' `focus` field (to match a family for focus mode). Use lowercase with underscores; keep them short (3–15 chars).

---

## 5. Waypoint schema and the `type` field

A waypoint represents one point in time and space in a family's migration. Each waypoint object:

```javascript
{
  id:   'unique-id',                   // required; unique within this family's waypoints
  name: 'Place, County, State',        // required; shown in tooltip and ancestor card
  lat:  40.00,                         // required; latitude
  lon:  -80.00,                        // required; longitude
  year: 1750,                          // required; chronological position
  type: 'origin' | 'birth' | ...,      // required; see canonical values below
  ancestor: 'Person Name',             // optional; shown in tooltip and card header
  desc:     'HTML narrative body'      // optional; shown in card; HTML is permitted
}
```

### Canonical `type` values

The `type` field drives rendering and navigation behavior. Use the correct value — this is the most common source of subtle bugs.

| Value | Dot rendering | Card prev/next | Convergence score | When to use |
|---|---|---|---|---|
| `origin` | large (r=7), solid | included | included | Earliest documented ancestor's birthplace (often overseas). |
| `settlement` | large (r=7), solid | included | included | Established long-term residence, often spanning multiple generations. |
| `birth` | medium (r=5) | included | included | Documented birth of a named ancestor in a new location (generation transition). |
| `death` | medium (r=5) | included | included | Documented death of a significant ancestor. Don't use for every death — reserve for patriarchs, war casualties, or line-ending events. |
| `battle` | medium (r=5) | included | included | Military engagement tied to a named ancestor (Rev War, Civil War, etc.). |
| `transit` | small (r=3), 55% opacity | **excluded** | **excluded** | Realistic route geometry (e.g., Shenandoah Valley pass, Ohio River crossing). Typically has a year and location but no `ancestor` field — they're route shape, not named events. Tooltip shows "Transit waypoint" instead of the family name. |
| `route` | **no dot rendered** | **excluded** | **excluded** | Pure line inflection — a shape-only vertex to make the path curve realistically. No narrative significance. Also excluded from the mobile `fitInitialViewToAncestors` auto-fit. |

**Key behavior consequences:**

- `origin` and `settlement` get the biggest dots and draw the viewer's eye — use them for the most important events per generation.
- `transit` and `route` let you draw plausible, historically-accurate curves through mountain passes and river valleys without cluttering the ancestor card's prev/next navigation with route stubs.
- Only `route` is completely invisible; `transit` renders as a faded small dot (hoverable, clickable, but skipped by card navigation).

### Waypoints are sorted by `year` automatically

The engine sorts each family's waypoints by `year` before drawing the path. Source-file order is for human readability only — you can group waypoints by region, by generation, by whatever aids authoring. If a family's drawn line zigzags unexpectedly, look for a typo'd year.

### `id` uniqueness

IDs must be unique **within a family's `waypoints` array**. The engine uses them as keys for D3's dot binding. A common convention: `{surname-prefix}-{state-abbr}{sequence}`, e.g., `t-va1`, `t-va2`, `gi-sc1`, `gi-sc2`.

### HTML escaping

- `name`, `ancestor`, `label`, `id`, `color` fields are HTML-escaped at render time — safe to put anything in them, but HTML tags won't render.
- `desc` and tour-stop `body` and event `desc` fields accept raw HTML — you can use `<b>`, `<i>`, `<br>`, colored `<span style="...">`, etc.

---

## 6. Projection quirks — the overseas "ghost coordinate" trick

The template uses `d3.geoAlbersUsa()`, a **US-only composite projection**. Coordinates outside the US composite (roughly longitude [-170, -65], latitude [18, 50]) cause `projection([lon, lat])` to return `null`, and the engine silently drops those waypoints from the map.

**This is a feature, not a bug**, and it enables the standard convention for overseas ancestors:

### Convention: overseas waypoints use a mid-Atlantic ghost coordinate

When a waypoint's real location is in Europe (an English origin village, a Hessian conscription town in Brandenburg, an Irish port of departure), use a ghost coordinate like:

```javascript
{ id:'sm-eng', name:'Plymouth, Devon, England', lat:52, lon:-22, year:1620, type:'origin',
  ancestor:'John Smith', desc:'Born 1598 in Plymouth, Devon, England. Sailed on the Mayflower.' }
```

The `lat:52, lon:-22` places the waypoint in the North Atlantic — the projection returns null, no dot renders on the map, but:

- The waypoint still appears in the ancestor card's prev/next list.
- The real location (Plymouth, Devon) appears in the waypoint's `name` field and tooltip.
- The narrative in `desc` tells the reader where the ancestor actually was.
- Tour stops can still pan to the location — but the pan won't show anything meaningful for overseas coordinates, so tour stops referencing overseas origins typically focus on a US-side setup (e.g., the ship's destination port).

### Multiple overseas waypoints

If a family has several European waypoints before an Atlantic crossing, space them out:
- `lat:52, lon:-22` — western Europe (England, France)
- `lat:54, lon:-15` — mid-Atlantic ghost
- `lat:48, lon:-8` — near southern Europe

All three return null from the projection, so the map shows nothing, but the ancestor card can walk through them chronologically.

### Non-US projections

If the user specifically wants visible dots at real European or Canadian coordinates, that requires swapping the projection, which is out of scope for the template. Flag this to the user rather than silently changing the engine.

---

## 7. Other conventions and gotchas

- **Max 10 families** per map (legend numerals run out at ⑩).
- **Waypoints auto-sort by year** — source order is for human readability.
- **`desc` accepts HTML** — feel free to use `<b>`, `<i>`, `<br>`, styled `<span>`, `<i style="color:#aaa">…</i>` for subtle asides.
- **Name fields are HTML-escaped** — a family name with `<`, `>`, or `&` renders as literal text, not markup.
- **Tour button auto-disables** when `TOUR_STOPS` is empty. No alert pops up; the button just dims.
- **Convergence ring is opt-in** — leaving `CONVERGENCE_CENTROID` as `null` is fine and is the right choice unless the user has a clear narrative pinch point.
- **The `focus` field in tour stops must match a `FAMILIES` key exactly** (case-sensitive string match). A typo silently no-ops.
- **Don't edit below the `§0b  INIT` section banner** — everything past that comment in the `<script>` block is engine code.

---

## 8. ERAS schema

```javascript
{
  from: 1600,                          // integer; era start year
  to:   1680,                          // integer; era end year (inclusive)
  name: 'Colonial Establishment',      // shown in the era-badge in the header
  desc: 'Early English colonies...'    // shown in the era-description at the bottom; HTML permitted
}
```

The era lookup uses the slider year: `ERAS.find(e => yr >= e.from && yr <= e.to)`. For clean behavior:

- Make era ranges **contiguous and non-overlapping** (`to` of one era = `from - 1` of the next).
- Cover the full `[YEAR_MIN, YEAR_MAX]` span.
- Keep `desc` to 1–3 sentences — it displays in a small footer row.
- Empty `ERAS` is fine; the engine returns a neutral empty era and the badge shows blank.

---

## 9. TOUR_STOPS schema

```javascript
{
  year:  1620,                         // slider jumps here
  lon:   -71.5,                        // pan center longitude
  lat:   42.5,                         // pan center latitude
  k:     5.5,                          // zoom scale factor
  title: 'The Mayflower Lands',        // heading in caption overlay
  body:  'November 1620...',           // HTML narrative body
  focus: 'smith'                       // FAMILIES key to enter focus mode, or null
}
```

### `k` (zoom scale) reference

- `k = 1` — full CONUS reset (`doReset()` is called)
- `k = 3–4` — multi-state region (e.g., New England, the Mid-Atlantic)
- `k = 5–6` — single-state regional zoom (e.g., Virginia Piedmont)
- `k = 7–8` — county/town-level zoom
- `k = 8+` — very tight; use only for dramatic close-ups

### `focus`

- `'smith'` — enter focus mode for the `smith` family; dim all other lines to 12% opacity, zoom-fit to this family's waypoints.
- `null` — no focus mode; all visible families stay at full opacity.

### Ordering

`TOUR_STOPS` is walked in source-file order (not re-sorted by year). Keep stops chronological for a coherent narrative, but you can break chronology if the story calls for it (e.g., a flashback to an origin after showing a climax).

---

## 10. Minimum viable CONFIG

A working minimal CONFIG with one family and three waypoints (origin, transit, settlement):

```javascript
const CONFIG = {
  PROJECT_TITLE: 'Smith Family Migration',
  YEAR_MIN: 1600,
  YEAR_MAX: 2000,
  YEAR_START: 1700,
  PLAY_STEP_MS: 100,
  CONVERGENCE_CENTROID: null,
  CONVERGENCE_START_YEAR: null,
  CONVERGENCE_LABEL_YEAR: null,
  REGION_BUTTONS: [
    { id:'ne', label:'NE', cx:-74.5,  cy:41.0, k:4.5 },
    { id:'se', label:'SE', cx:-82.0,  cy:33.5, k:4.0 },
    { id:'mw', label:'MW', cx:-90.0,  cy:40.0, k:4.0 },
    { id:'sw', label:'SW', cx:-98.0,  cy:34.0, k:4.0 },
    { id:'w',  label:'W',  cx:-115.0, cy:40.0, k:4.0 },
  ],
  TOUR_DURATION_MS: 9000,
  TIMELINE_TICKS: [],

  FAMILIES: {
    smith: {
      name: 'Smith',
      color: '#e74c3c',
      waypoints: [
        { id:'sm-eng', name:'Plymouth, Devon, England',   lat:52,    lon:-22,    year:1620, type:'origin',
          ancestor:'John Smith', desc:'Born ~1598 in Plymouth, Devon, England. Sailed on the <b>Mayflower</b>.' },
        { id:'sm-r1',  name:'New York Harbor (transit)',  lat:40.68, lon:-74.02, year:1685, type:'transit',
          desc:'Family resettled south through the Hudson corridor after 1685.' },
        { id:'sm-pa',  name:'Philadelphia, PA',           lat:39.95, lon:-75.16, year:1737, type:'settlement',
          ancestor:'Jacob Smith', desc:'Arrived in Philadelphia via the ship <b>Virtuous Grace</b>, 1737.' },
      ]
    }
  },

  ERAS: [
    { from:1600, to:1680, name:'Colonial Establishment',
      desc:'Early English colonies take root along the Atlantic seaboard.' },
    { from:1681, to:1774, name:'Great Migration',
      desc:'Palatine Germans, Scots-Irish, and Quakers flood in through Philadelphia.' },
  ],

  TOUR_STOPS: [
    { year:1620, lon:-71.5, lat:42.5, k:5.5,
      title:'The Mayflower Lands',
      body:'November 1620. John Smith is among the 102 souls aboard the <b>Mayflower</b>.',
      focus:'smith' },
    { year:1737, lon:-75.16, lat:39.95, k:6.0,
      title:'Philadelphia — A New Gateway',
      body:'Jacob Smith arrives in Philadelphia on the <b>Virtuous Grace</b>.',
      focus:'smith' },
  ],
};
```

Pasted over the empty `CONFIG` in the template, this produces a working single-family viewer.

---

## 11. Verification checklist

After writing CONFIG, hand the file back to the user and tell them to verify:

- [ ] Open the HTML in a browser (double-click, or drag onto a browser window — `file://` works; no server needed).
- [ ] The `<title>` and header `<h1>` show the `PROJECT_TITLE`.
- [ ] The family legend shows one row per entry in `FAMILIES` with correct colors.
- [ ] The timeline slider spans `YEAR_MIN` to `YEAR_MAX` and starts at `YEAR_START`.
- [ ] Scrubbing the slider animates family lines chronologically — no zigzags (if zigzag, check `year` values).
- [ ] Hovering over a dot shows the tooltip with ancestor name (if `ancestor` is set) and `desc`.
- [ ] Clicking a dot opens the ancestor card; `◀ Prev stop` / `Next stop ▶` navigate through non-transit/route waypoints.
- [ ] Clicking ⊙ in the legend enters focus mode and dims other families.
- [ ] The TOUR button animates through `TOUR_STOPS` with `TOUR_DURATION_MS` between stops.
- [ ] If `CONVERGENCE_CENTROID` is set, a pulsing ring appears at that point after `CONVERGENCE_START_YEAR` (defaults to `YEAR_MIN`), and the convergence score updates.
- [ ] **Browser DevTools console has no JavaScript errors.** Any error indicates a malformed CONFIG entry (syntax error in a narrative HTML string is the most common cause).

If any check fails, the most frequent root cause is a typo in a waypoint year, a missing comma, an unescaped apostrophe in a single-quoted string, or a `focus` field that doesn't match a `FAMILIES` key.
