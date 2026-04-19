# Multi-Line Plausibility Audit Report

**Date:** 2026-04-17
**Scope:** All 12 of Darrell Testerman's direct-ancestor family lines
**Method:** Gilbert-style plausibility pass — county-organization dates, parental residence continuity, frontier-settlement chronology, life-span sanity, Ancestry merge-signature detection
**Precedent:** `project_gilbert_db_corrections.md` (2026-04-17) — 3 Gilbert birthplaces corrected as community-tree merge errors

---

## Executive Summary

Nine lines audited after Gilbert (already complete). Three **CRITICAL** DB impossibilities found — all with the Ancestry community-tree merge signature (later-life residence or unrelated family leaking into the record). Two **SECONDARY** anachronisms found (county-name-precedes-county-organization pattern). The remaining lines sampled clean.

| Severity | Count | Action |
|---|---|---|
| CRITICAL (impossibilities) | 3 | DB correction via `genealogy_update_person`, same pattern as Gilbert precedent |
| SECONDARY (county anachronisms) | 2 | Notes-field annotation; birthplaces likely correct in region if not in named county |
| CLEAN | 6 | No action |

The Allen-line **viewer** errors (separate from DB) were fixed in `Testerman-Migration-Interactive_31.html` earlier this session.

---

## Per-Line Findings

| # | Line | Status | Headline Finding |
|---|---|---|---|
| 1 | Gilbert | ✅ DONE (2026-04-17) | 3 DB corrections applied previously (Cary, Thomas 1773, Thomas Sr 1709) |
| 2 | Allen | ✅ VIEWER FIXED (v31) | 4 viewer waypoints corrected + 1 new R5 death waypoint. DB itself clean. |
| 3 | Testerman | ⚠️ ALREADY FLAGGED | Gens 8–10 Neuruppin/Brandenburg UNVERIFIED per prior memory; no new action |
| 4 | Doty | ✅ CLEAN | Mayflower chain intact; 1716–1775 intermediate gens sample plausible |
| 5 | Fiscus | 🔴 **CRITICAL** | **Johan Gerhardt Fiscus 1642–1797 = 155-year span, impossible merge** |
| 6 | Langston | 🔴 **CRITICAL** + SECONDARY | **James Copeland Langston b. 1803 Tuscaloosa AL — impossible**; Asa 1775 Pendleton SC secondary |
| 7 | Tipton | ✅ FAMILY STRUCTURE ONLY | Prior session corrected Louisa (wife, not mother); nothing new to fix |
| 8 | Howland | ✅ CLEAN | Mayflower chain (John Howland → John Jr → Elizabeth → Sharp → Antrim → Fiscus) plausible |
| 9 | Poyner/Poynor | ✅ CLEAN | Rev. David Leroy Poynor Sr b. 1820 Caswell NC plausible |
| 10 | Adams | ⚠️ SECONDARY | Abednego Adams d. 1785 "Cleveland NC" — Cleveland Co NC not organized until 1841 |
| 11 | Black/Craig | 🔴 **CRITICAL** | **SGT John James Black d. 1781 Aurora, Dearborn Co IN — impossible** (Dearborn Co IN est. 1803; Aurora founded 1819) |
| 12 | Knoedler/Konder | ✅ CLEAN (subsidiary of Fiscus) | Virtuous Grace 1737 arrival intact; no new issues beyond the Fiscus item |

---

## CRITICAL Corrections Needed

### 1. Fiscus — Johan Gerhardt Fiscus (155-year span)

- **UUID:** `c43cfde5-6387-4ba2-a0dc-f57ef9c04008`
- **Current DB:** b. 1642 Siefersheim, Hessen; d. 1797 Somerset, PA
- **Impossibility:** 155-year lifespan
- **Signature:** Classic Ancestry merge — two different men (a Hessen-born progenitor + a Somerset PA decedent of the same name) conflated into one record
- **Recommended action:** Preserve the Hessen birth (matches family's Palatine origin via Virtuous Grace 1737), null the 1797 Somerset PA death, set `confidence='probable'`, document in `notes` that the 1797 Somerset PA death belongs to a descendant of the same name who needs to be split into a separate person record

### 2. Langston — James (Jesse) Copeland Langston (Tuscaloosa AL 1803)

- **UUID:** `4d22963f-cd4d-4f5b-9d43-28245ea6528d`
- **Current DB:** b. 1803 Tuscaloosa, AL
- **Impossibility:** Tuscaloosa County, AL was not organized until 1818 (Alabama statehood 1819). In 1803 the area was Creek Nation territory, unavailable to white settlement.
- **Signature:** Later-life residence (or descendant residence in AL) leaking backward into the birthplace field
- **Recommended action:** Set `birth_location='South Carolina or Georgia (pre-AL frontier, inferred)'`, `confidence='probable'`, document in `notes` that Tuscaloosa AL is chronologically impossible, that the family's documented migration was AL→MS→AR by the 1850s (per son John M Langston b. 1826 Tuscaloosa AL, which is itself plausible post-1818), and that James's birth belongs to a pre-Alabama-territory location — SC or GA backcountry is the likely origin given the Langston-line's documented eastern seaboard roots

### 3. Black/Craig — SGT John James Black (Aurora Dearborn IN 1781)

- **UUID:** `1bd903c4-04d3-4a50-b985-f0ee54c8674e`
- **Current DB:** b. 1740 Lewes, DE; d. 1781 Aurora, Dearborn Co, IN
- **Impossibility:** Dearborn County, IN was not organized until 1803; the town of Aurora, IN was founded 1819; and Indiana was not US territory until 1800. A 1781 death in "Aurora, Dearborn, IN" is impossible on three independent counts.
- **Signature:** A later Black descendant with an Aurora IN death (mid-to-late 1800s) merged into the Revolutionary-War ancestor's record
- **Context:** John James Black is documented as a Revolutionary War sergeant. His 1781 death almost certainly occurred in Continental or state-militia service — most plausibly in the PA/DE/VA theater or in the southern campaign (Cowpens/Guilford Courthouse era). The 1740 Lewes, DE birth is consistent with the family's Delaware Scottish-colonial presence.
- **Recommended action:** Set `death_location='Revolutionary War service, exact location unverified (inferred PA/DE/VA or southern campaign 1781)'`, `confidence='probable'`, document the impossibility chain in `notes`, preserve death year 1781 (well-attested) and preserve the Lewes DE birth

---

## SECONDARY Anachronisms (Notes-Only)

### Langston — Asa Langston b. 1775 "Pendleton, Anderson SC"

- Pendleton District SC was not organized until 1789. In 1775 the area was Cherokee Nation and briefly the Ninety-Six District. The birthplace is almost certainly correct in **region** (upstate SC), but the specific county name is anachronistic. Add `notes` annotation; no birth_location change needed beyond softening to "upstate South Carolina (later Pendleton District/Anderson Co)".

### Adams — Abednego Adams d. 1785 "Cleveland NC"

- Cleveland County, NC was not organized until 1841. In 1785 the area was part of Rutherford or Lincoln County. The death in **region** (western NC Piedmont) is consistent with the family's documented westward movement, but the specific county name is anachronistic. Add `notes` annotation; optionally soften `death_location` to "Rutherford or Lincoln County, NC (later Cleveland Co)".

---

## Plausibility Rules Applied

1. **County-organization-date test:** A birth or death attributed to a county before that county was organized is prima facie implausible. The birthplace is typically correct in region — only the county name is anachronistic — but classic merge errors (item 2 above) can also present this way.
2. **Indian Country test:** A birth or death attributed to Indian territory (pre-cession) to a white settler is impossible.
3. **Parental-residence continuity:** Children are born where their parents live at the time of birth. A birthplace that is inconsistent with both parents' documented residence during the birth year is suspect.
4. **Life-span sanity:** Spans over ~105 years flag a merge; spans over ~115 years are impossible.
5. **Ancestry community-tree merge signature:** Later-life residence (or descendant residence) leaking into earlier life fields, or two people of the same name in different generations collapsed into one record.

---

## Immediate Next Steps

1. Apply the 3 CRITICAL DB corrections via `genealogy_update_person` (this session).
2. Write a project memory file analogous to `project_gilbert_db_corrections.md` capturing the corrections and the reasoning trail.
3. Update `MEMORY.md` index with a pointer to the new memory.
4. The v31 viewer (Allen-line fixes) is already deployed; no further viewer work needed for this sweep. Future viewer regeneration should pick up the corrected DB values automatically.
