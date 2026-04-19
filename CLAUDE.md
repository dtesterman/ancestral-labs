# Genealogy Middleware — Mission
# Location: [project-root]/CLAUDE.md
# Version: 1.1.0
# CCAF Version: 1.1 (Python)
# NOTE: Keep under 120 lines. This is a dispatch table, not a reference doc.

## Role Resolution
Read .agent/claude-progress.txt.
- File does NOT exist → You are the INITIALIZER AGENT. See §INITIALIZER below.
- File exists         → You are the CODING AGENT. See §SESSION PROTOCOL below.

---

## Purpose
Python middleware that bridges the local Claude Code environment with Cowork LLM
sessions for genealogy research. Migrates 155 individuals across 12 family lines
from a Phase 1 JSON extraction into a structured SQLite store with graph traversal,
then generates token-optimized context payloads for focused research sessions.

## Project Context
- Project type:   CLI
- Python version: 3.12+
- Platform:       Windows
- Config file:    pyproject.toml
- Test framework: pytest
- Key dependencies: networkx (graph), sqlite3 (stdlib), dataclasses (stdlib)
- Architectural decisions: flat module layout under src/ancestral_graph/,
  TDD per module, frozen value objects + mutable entities, last-write-wins merge

## Folder Tree
[project-root]/
  CLAUDE.md                    → This file (mission + dispatch)
  pyproject.toml               → Project metadata and dependencies
  requirements.txt             → Pinned dependencies
  .agent/                      → Framework state (DO NOT delete files here)
    feature_list.json          → Work backlog (modules as features)
    claude-progress.txt        → Session log
    lessons-learned.json       → Quality journal
    init.ps1                   → Build + smoke test
    context/                   → Promoted quality standards
  .claude/
    rules/
      architecture.md          → Architecture standards (auto-loaded on src/**/*.py)
      testing.md               → Test standards (auto-loaded on tests/**/*.py)
      module-workflow.md       → Dev workflow (auto-loaded on src/**/*.py)
  src/ancestral_graph/    → Python source modules
  tests/                       → pytest test suite
  data/                        → tree.db created at runtime
  schemas/                     → JSON Schema definitions (Phase 5+)
  session_contexts/            → Generated context payloads
  extraction_inbox/            → Ingest drop folder (processed/ and failed/)

## Rules
1. Always run `.agent/init.ps1` before starting new feature work.
2. Never mark a feature `passes: true` without completing all verification steps.
3. Never remove or rename entries in `feature_list.json` — only update `passes`.
4. Every session ends with a git commit and a progress log entry.
5. Lessons learned are written to `.agent/lessons-learned.json` at session end.
6. If 3+ lessons share a category, promote to `.agent/context/[category]-standards.json`
   AND generate `.claude/rules/[category]-promoted.md` from the same content.
7. After promotion, update this folder tree to include the new files.

---

## INITIALIZER AGENT

Run once. Produce scaffolding only — do not implement any features.

Required deliverables before initial git commit:
1. `.agent/init.ps1`          — build + smoke test for this project
2. `.agent/feature_list.json` — all features derived from spec, all passes:false
                                 Each module = one or more feature entries.
                                 Pre-implementation gate encoded in verification.steps:
                                   Step 1: Responsibility statement confirmed
                                   Step 2: Public API approved (exported functions/classes)
                                   Step 3: Dependency imports approved (modules used)
                                   Step 4: All pytest tests green for module
3. `.agent/claude-progress.txt`    — session header only
4. `.agent/lessons-learned.json`   — empty lessons array
5. `.agent/context/`               — empty directory
6. Update ## Folder Tree above to reflect actual project structure
7. Update ## Project Context above with answers from bootstrap

Initial commit message:
  chore: CCAF initializer scaffold
  - Created .agent/ framework directory
  - Populated feature_list.json ([N] features, all passes:false)
  - Created init.ps1 build+smoke test script
  - Completed CLAUDE.md mission file

---

## SESSION PROTOCOL (Coding Agent)

Execute in order. Steps 1–8 are mandatory before any feature work.

ORIENT
  1. pwd                              → confirm working directory
  2. Read CLAUDE.md                   → load mission and rules (this file)
  3. Read .agent/claude-progress.txt  → reconstruct session history
  4. Read .agent/feature_list.json    → identify remaining work
  5. Read .agent/lessons-learned.json → check for relevant prior findings
  6. git log --oneline -20            → understand recent changes

VERIFY BASELINE
  7. Run .agent/init.ps1
  8. If init.ps1 exits non-zero:
       Fix the break first
       git commit: "fix: restore baseline before feature work"
       Do NOT start new feature work until baseline is green

SELECT AND IMPLEMENT
  9.  Select ONE feature: lowest id where passes:false and priority is highest
  10. Confirm pre-implementation gate (verification steps 1–3) with developer
      Do NOT write implementation until developer approves all three
  11. Implement the feature (TDD: stub → RED tests → GREEN implementation)
  12. Execute all verification.steps from feature_list.json
  13. Run /codex:review — address findings before proceeding
  14. If all steps pass and review clean → set passes:true, passed_date:[today]
      If any step fails → do NOT mark passes:true; fix and re-verify

COMMIT AND LOG
  15. git commit:
        "feat([F-id]): [description]
         Verification: [method]
         Status: passes"
  16. Append to .agent/claude-progress.txt

QUALITY CAPTURE
  17. Append session findings to .agent/lessons-learned.json
  18. If 3+ lessons share a category → promote (see Rule 6 above)

## Subject-matter context

When working on historical research tasks (American history, genealogy narratives, migration corridors), also load `docs/persona-history-expert.md` for the American history subject-matter persona and Darrell's research context. The dispatch rules above still apply; the persona supplies domain knowledge.
