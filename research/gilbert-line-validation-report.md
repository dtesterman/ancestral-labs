# Gilbert Family Line Validation Report

**Generated:** 2026-04-17
**Source of truth:** Genealogy middleware MCP (13,525 persons, 22,161 relationships)
**Viewer under test:** `Testerman-Migration-Interactive_27.html` — `FAMILIES.gilbert.waypoints`

---

## 1. Confirmed DB Descent Chain (Darrell → Thomas Gilbert Sr 1582)

Each row below was verified by a `genealogy_get_family_group` call on the child, confirming the named parent edge in the live graph.

| Gen | Person | UUID | Birth | Death | In viewer? |
|-----|--------|------|-------|-------|------------|
| 0 | **Darrell Testerman** | 76840725-… | 1967-03-30 Tulsa OK | living | root |
| 1 | **Carolyn LaRue Gilbert** | c2ab14f7-… | 1943-07-13 Okmulgee OK | 2024-04-20 | ✅ `gi-okc` |
| 2 | **Clarence Lawrence Gilbert** | f5ebfd06-… | 1903-12-29 Nocona TX | 1986-01-07 Claremore OK | ✅ `gi-tx2` |
| 3 | **Lewis Calvin Gilbert** | c642da18-… | Nov 1854 Alabama | 1921-05-03 Drake, Murray OK | ✅ `gi-al` / `gi-ok1` |
| 4 | **Thomas Henry "Harry" Gilbert** | bd13c1fe-… | 1823-03-20 Newberry Co SC | 1893-04-18 Texas | ✅ `gi-scn` |
| 5 | **Cary Gilbert Sr** | a4be3542-… | 1793-08-10 Giles TN | 1855-04-23 Bethel TN | ✅ `gi-tn0` |
| **6** | **Thomas Gilbert** | **de3c373d-…** | **1773 Bethel TN** | **1835-01-29 Gourdsville, Limestone Co AL** | ❌ **MISSING** |
| 7 | **Caleb C. Gilbert (War of 1812)** | 2ac2d003-… | 1740-01-14 Buckingham, Bucks Co PA | 1806 Newberry Co SC | ✅ `gi-pa` |
| 8 | **Thomas Gilbert Sr** | 5ffb51f5-… | 1709-09-27 "Edinburgh, Scotland" ⚠ | 1783-02-08 Buckingham, Bucks Co PA | ✅ `gi-sc0` |
| **9** | **Joseph Gilbert** | **5f4b7825-…** | **1666-04-03 Hartford CT** | **1751-06-06 Hartford CT** | ❌ **MISSING** |
| 10 | **Corporal John Gilbert** | ddb406d1-… | 1620-01-09 Worcestershire, England | 1690-12-29 Hartford CT | ✅ `gi-ct0` |
| 11 | **Thomas Gilbert (Gilbert) Sr** | 0c000054-… | 1582-04-25 Yardley, Worcestershire, England | 1659-09-05 Wethersfield, Hartford CT ⚠ | ✅ `gi-en` (birth only) |

Bottom line: The viewer **matches on 9 of 11 generations** but is **missing two direct ancestor generations** (Gen 6 Thomas 1773 and Gen 9 Joseph 1666), and silently **omits Thomas Sr 1582's own emigration death in Wethersfield CT**.

---

## 2. Findings

### Finding A — Gen 6 Thomas Gilbert (1773–1835) is missing. **HIGH IMPACT.**

The viewer jumps from `gi-pa` (Caleb, Bucks PA → Newberry SC, 1740–1806) directly to `gi-tn0` (Cary Sr, Giles TN 1793). That's a parent→child link in the viewer's graph, but in the database Caleb's son is **Thomas Gilbert (1773 Bethel TN – 1835 Gourdsville, Limestone Co AL)**, and Thomas is Cary Sr's father.

Why this matters:

1. **The 1773 Bethel TN birth is the earliest westward foothold of this line in TN** — it establishes that the Gilberts had reached Tennessee a full 20 years before Cary was born there. Without this waypoint, the viewer creates the false impression that the SC→TN move happened between Caleb and Cary.
2. **Thomas Gilbert 1773 is the ancestor who actually migrated from TN to Alabama**, dying in Gourdsville, Limestone County in 1835 — the same Alabama settlement nexus that `gi-al` (Lewis Calvin, b Nov 1854 AL) narratively hangs on. The viewer currently credits the TN→AL leap to Lewis Calvin's birth, but the family arrived in AL two generations earlier via Thomas.
3. Your existing note on `gi-al` already mentions Thomas's 1835 death as historical context — you have the fact, but you haven't promoted him to a waypoint.

**Recommendation:** Insert two waypoints — `gi-tn-thomas1773` (birth Bethel TN 1773) and `gi-al-thomas1835` (death Gourdsville, Limestone Co AL 1835-01-29). Under R5 (direct-ancestor death emission), the Limestone AL death is mandatory. Under R3 (locational continuity) the TN 1773 birth is also required: without it the line's presence in TN starts at Cary's 1793 birth, violating monotonic ancestor-birth chronology.

### Finding B — Gen 9 Joseph Gilbert (1666–1751 Hartford CT) is missing. **MEDIUM IMPACT.**

The viewer jumps from `gi-ct0` (Corporal John, 1620 England → Hartford CT ~1635 → d 1690 Hartford) directly to `gi-sc0` (Thomas Sr, b 1709 Edinburgh). That's an 89-year gap between a parent's death and a child's birth, which is structurally impossible — the DB correctly shows Joseph Gilbert (Corp John's son) as the actual intermediate.

Joseph lived his entire life in Hartford CT (b 1666-04-03, d 1751-06-06), so he doesn't add a new geographic node — but he is a required ancestor **and** his existence is what makes Finding C (the Edinburgh oddity) investigable.

**Recommendation:** Add `gi-ct-joseph1666` as a Hartford CT waypoint spanning 1666–1751. Note Joseph's wife Elizabeth Smith (b 1672 England) — her English birth is one of the few plausible vectors through which a "Scottish/British" association could have entered the line, and is more credible than Thomas Sr being born in Edinburgh.

### Finding C — Edinburgh, Scotland 1709 birth is almost certainly a GEDCOM error. **HIGH IMPACT / already flagged.**

The viewer already carries a "DATA ODDITY" note on `gi-sc0`. The DB confirms the oddity exactly as stated: Thomas Gilbert Sr (gen 8) is recorded as born 1709-09-27 in "Edinburgh, Edinburgh Parish, Midlothian, Lothian, Scotland" with a death 1783-02-08 in Buckingham, Bucks PA. His father Joseph Gilbert was in Hartford CT his entire life (1666–1751), and his mother Elizabeth Smith's only overseas tie is a 1672 English birth (not Scottish). For Thomas to have been born in Edinburgh, Joseph would have had to travel from Hartford to Scotland and back in the 1700s — possible but undocumented, and not supported by any source attached to either Thomas or Joseph.

Corroborating red flag: Thomas's source list includes **"Norfolk, England, Church of England Baptism, Marriages, and Burials, 1535–1812"** — that's an **English** parish record, not a Scottish one. If a genuine overseas baptism exists for this Thomas, it is probably English (Norfolk), not Scottish (Edinburgh). The Edinburgh entry is almost certainly a conflation with another "Thomas Gilbert" in a community tree, a well-known Ancestry.com hazard.

**Recommendation:** Demote `gi-sc0` from a factual "birth in Scotland" waypoint to a conjectural one. Either (a) relabel as "Thomas Gilbert Sr — origin uncertain (Ancestry records read Edinburgh 1709, but disputed; see Norfolk, England baptism source)", or (b) drop the Scotland waypoint entirely and place him at his 1783 Bucks PA death only. Given your `feedback_unverified_ancestry_claims` memory rule — never state Ancestry tree annotations as fact — option (b) is safer.

### Finding D — Gen 11 Thomas Gilbert Sr 1582 also emigrated to Connecticut. **LOW IMPACT.**

`gi-en` treats Thomas Sr 1582 as an England-only waypoint, but the DB records his death 1659-09-05 at **Wethersfield, Hartford, Connecticut**. That means *he* was the original family immigrant, not his son Corp John. Corp John's 1620 birth in Worcestershire + 1690 death in Hartford CT is correct, but the "~1635 immigration" on `gi-ct0` may understate it: if the father Thomas Sr crossed too, he likely brought the family — a 1635–1640 Wethersfield/Hartford arrival is a period-typical Great Migration settlement.

**Recommendation:** Either (a) add a death waypoint for Thomas Sr 1582 at Wethersfield CT (1659), or (b) annotate `gi-en` with "emigrated to CT; d. 1659 Wethersfield" so the viewer doesn't imply he stayed in England. Option (a) is more consistent with R5.

### Finding E — Gen 1 Carolyn's parent edge is biologically correct in the DB, but `get_family_group` surfaces Timbrook. **INFORMATIONAL.**

Unrelated to the viewer itself, but worth recording: the DB holds **dual parent edges for Carolyn** — her adoptive father Henry Marvin Timbrook (non-biological) and her biological father Clarence Lawrence Gilbert. `get_family_group` on Carolyn's UUID returns Timbrook first. Walking up through Clarence's UUID (as I did here) reaches the Gilbert line correctly. Per your `feedback_no_timbrook_lineages` memory, no biological Gilbert-line statement should be derived via Timbrook.

No viewer action needed — `gi-okc` correctly anchors Carolyn to the Gilbert line.

---

## 3. Corrected descent-line waypoint set (proposed)

Minimum set of named-ancestor waypoints the Gilbert family should carry (excluding pure transit/route beads):

1. `gi-en` Thomas Gilbert Sr 1582 — Yardley, Worcestershire, England (birth)
2. **`gi-ct-thomas1582d`** Thomas Gilbert Sr 1582 — Wethersfield, Hartford CT (d 1659) *[new]*
3. `gi-ct0` Corporal John Gilbert 1620–1690 — Hartford CT (immigrant, already present)
4. **`gi-ct-joseph1666`** Joseph Gilbert 1666–1751 — Hartford CT *[new, fills gen 9 gap]*
5. `gi-sc0` Thomas Gilbert Sr 1709–1783 — *reframe as uncertain origin → Buckingham PA death* (see Finding C)
6. `gi-pa` Caleb C. Gilbert 1740–1806 — Bucks PA → Newberry SC (already present)
7. **`gi-tn-thomas1773`** Thomas Gilbert 1773 — Bethel TN (birth) *[new, fills gen 6 gap]*
8. **`gi-al-thomas1835`** Thomas Gilbert d 1835 — Gourdsville, Limestone Co AL *[new, mandatory under R5]*
9. `gi-tn0` Cary Gilbert Sr 1793–1855 — Giles TN → Bethel TN (already present)
10. `gi-scn` Thomas Henry "Harry" Gilbert 1823 — Newberry Co SC (already present; note return to SC from TN — pingpong correctly flagged)
11. `gi-al` Lewis Calvin Gilbert b 1854 Alabama (already present; rewrite note to credit Thomas 1773's earlier AL arrival)
12. `gi-ok1` Lewis Calvin d 1921 Drake, Murray Co OK (already present)
13. `gi-tx2` Clarence Lawrence Gilbert b 1903 Nocona TX (already present)
14. `gi-okc` Carolyn LaRue Gilbert b 1943 Okmulgee OK (already present)

That's **+4 new waypoints, 1 reframe**, and the Gilbert line in the viewer becomes monotonic and locationally continuous end-to-end.

---

## 4. Answer to Darrell's direct question

Is the Gilbert family line shown in the viewer valid?

**Mostly yes, with two structural omissions and one inherited data error.** Every named ancestor currently in the viewer's Gilbert waypoint array is a true direct ancestor per the database. But the viewer is missing two generations — Thomas Gilbert 1773 (Bethel TN → Limestone AL) between Caleb and Cary Sr, and Joseph Gilbert 1666 (Hartford CT) between Corp John and Thomas Sr 1709. The Edinburgh Scotland birth attached to Thomas Sr 1709 is also the same oddity you already flagged — the DB confirms the odd entry is really present in the underlying GEDCOM, but the data shape makes it almost certainly a conflation with another person. Recommend the 4 insertions + 1 reframe listed above.
