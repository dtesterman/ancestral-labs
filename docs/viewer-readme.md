# Interactive Migration Viewer

A single-file, interactive web visualization for exploring a family's migration across U.S. history. Built on D3 with a pre-populated backdrop of historical corridors (Great Wagon Road, Wilderness Road, Natchez Trace), railroads (MKT, Katy, Frisco, ATSF, Rock Island), land grants (Louisiana Purchase, Transylvania, Peters Colony, Cherokee Outlet), evolving state and colony boundaries, and Revolutionary War battle markers — all time-gated against a scrubable timeline.

The main file is [Interactive-Migration-Viewer-Base.html](Interactive-Migration-Viewer-Base.html). Open it in any modern browser (double-click works; no server required) and you'll see an empty-state map of the United States with animated history playing against the timeline. To populate it with your own family, edit the `CONFIG` block near the top of the `<script>` tag.

---

## Quick start: the empty load

Double-click [Interactive-Migration-Viewer-Base.html](Interactive-Migration-Viewer-Base.html). You should see:

- A dark-navy US map with state boundaries, rivers, capitals, and state-capitol labels
- A sidebar on the right with the message **"Add a family to CONFIG.FAMILIES at the top of this file to populate the legend and map"**
- A timeline slider at the bottom ranging from 1600 to 2000
- A dimmed TOUR button in the header (disabled until you add tour stops)

Drag the slider — historical corridors, railroads, and land grants fade in and out at their correct dates. State territory boundaries evolve from colony → territory → state. This backdrop is ready-made; you don't need to configure any of it.

---

## Your first family in five minutes

1. **Open [Interactive-Migration-Viewer-Base.html](Interactive-Migration-Viewer-Base.html)** in a text editor (VS Code, Notepad++, Sublime, anything that does syntax highlighting for JavaScript).

2. **Find the `const CONFIG = {` block** — it's near the top of the `<script>` tag, roughly 100 lines into the file.

3. **Find the empty `FAMILIES: {` section** inside CONFIG (there's a commented sample showing the schema).

4. **Add your family.** Replace the `FAMILIES: {}` line with:

   ```javascript
   FAMILIES: {
     smith: {
       name: 'Smith',
       color: '#e74c3c',
       waypoints: [
         { id:'sm-pa', name:'Philadelphia, PA', lat:39.95, lon:-75.16, year:1737, type:'origin',
           ancestor:'John Smith', desc:'Arrived from England on the ship <b>Welcome</b>.' },
         { id:'sm-va', name:'Winchester, VA', lat:39.18, lon:-78.16, year:1750, type:'settlement',
           ancestor:'John Smith', desc:'Settled in the Shenandoah Valley after 1750.' },
       ]
     }
   },
   ```

5. **Save and refresh** the browser. The legend now shows "① Smith" with a red swatch. Drag the slider past 1737 and a red dot appears in Philadelphia; past 1750 and a line extends to Winchester. Hover a dot → tooltip. Click it → full ancestor card with prev/next navigation.

That's the whole loop: add a family, add waypoints, save, refresh.

---

## What each CONFIG section controls

The `CONFIG` object has a handful of top-level keys. You edit the ones you need; the defaults for the rest are fine.

- **Project identity** — `PROJECT_TITLE` is what the browser tab and page header say.
- **Timeline** — `YEAR_MIN` / `YEAR_MAX` / `YEAR_START` set the slider bounds and its initial position; `PLAY_STEP_MS` controls how fast the play button scrubs.
- **Map view** — `CONVERGENCE_CENTROID` (optional) is a `[lon, lat]` where you want a pulsing ring to show where your family lines converge; `REGION_BUTTONS` are the shortcut buttons in the zoom panel.
- **Tour** — `TOUR_DURATION_MS` is the pause between auto-advancing tour stops.
- **Families** — the main event. One entry per surname/migration line, with color and a list of waypoints. See the inline schema comment in the HTML.
- **Eras** — optional period divisions that show up as an era-badge in the header as you scrub.
- **Tour stops** — optional guided-story sequence for the TOUR button.

The HTML file has full inline comments describing each field's schema. For a denser schema reference (including the `type` field semantics, the overseas-coordinate convention, and all gotchas), see [LLM-INSTRUCTIONS.md](LLM-INSTRUCTIONS.md).

---

## Troubleshooting

**"I added a family but no dots appear on the map."**
Most likely: your coordinates are outside the US. The map projection (`d3.geoAlbersUsa`) silently drops non-US coordinates. European or overseas ancestors need the ghost-coordinate trick — see the **Overseas ancestors** section below.

**"The family line zigzags on the map."**
Waypoints are auto-sorted by the `year` field before drawing. A zigzag means two waypoints have years in the wrong order. Check for typos.

**"The timeline slider is blank or shows nothing."**
You probably deleted or mistyped `YEAR_MIN` / `YEAR_MAX`. Restore them to integers like `1600` / `2000`.

**"The TOUR button does nothing."**
It's disabled when `TOUR_STOPS` is empty. Add at least one stop and it'll enable.

**"The whole page is blank and the browser console shows an error."**
You probably introduced a JavaScript syntax error in a CONFIG string — the most common culprits are unescaped apostrophes in single-quoted strings (`desc: 'Jack's farm'` — use double quotes, or escape with `\'`), or a missing comma between waypoint objects.

---

## Overseas ancestors

The map only shows US locations — by design. For European origin waypoints (a Mayflower passenger, a Hessian mercenary, an Irish port of departure), use an Atlantic "ghost" coordinate like `lat:52, lon:-22`:

```javascript
{ id:'sm-eng', name:'Plymouth, Devon, England', lat:52, lon:-22, year:1620, type:'origin',
  ancestor:'John Smith', desc:'Born 1598 in Plymouth, Devon, England. Sailed on the <b>Mayflower</b>.' },
```

The dot won't render on the map (the ghost coordinate is in the North Atlantic, outside the US projection), but the waypoint will appear in the ancestor card's prev/next navigation, and the real location ("Plymouth, Devon, England") shows up in the tooltip and card. The `desc` tells the full story.

For multiple European waypoints, space the ghost coordinates: `lat:52, lon:-22` for western Europe, `lat:54, lon:-15` for mid-Atlantic, `lat:48, lon:-8` for southern Europe.

---

## Getting LLM help

If you want an AI assistant (Claude, ChatGPT, etc.) to help convert a pile of census records, ship manifests, and FamilySearch exports into waypoints:

1. Start a fresh session with the LLM.
2. Attach both [Interactive-Migration-Viewer-Base.html](Interactive-Migration-Viewer-Base.html) and [LLM-INSTRUCTIONS.md](LLM-INSTRUCTIONS.md).
3. Give the LLM your source material (records, photos, narrative notes).
4. Ask for a completed CONFIG block for your family.

`LLM-INSTRUCTIONS.md` is the authoritative machine-readable reference — it documents every field, every valid `type` value, the projection quirks, and the verification checklist. The LLM should be able to produce a working CONFIG without trial-and-error.

---

## What NOT to edit

Everything in the HTML file **below the `§0b  INIT` section banner** (roughly line 798) is engine code — D3 setup, rendering functions, event handlers, the baked-in US-atlas geodata, and thousands of lines of d3 library source. Editing any of that will almost certainly break the viewer.

If you need to change behavior the engine doesn't support (custom projections, different tile sources, additional layer types), that's a feature request — clone the file and modify from there rather than trying to patch the engine in-place.

---

## File inventory

- **[Interactive-Migration-Viewer-Base.html](Interactive-Migration-Viewer-Base.html)** — the viewer template. This is what you open in a browser and edit.
- **[LLM-INSTRUCTIONS.md](LLM-INSTRUCTIONS.md)** — dense schema reference for LLM sessions. Humans can read it too, but it's denser than this README.
- **README.md** (this file) — human onboarding.
