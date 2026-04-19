---
paths: ["src/**/*.py"]
---
# Module Development Workflow

## One Module at a Time
- Develop one module at a time
- Do not begin the next module until the current one is
  fully implemented and its pytest suite passes
- Flag any implementation detail that bleeds into another module's
  responsibility as scope creep — resolve it before proceeding

## Pre-Implementation Gate
At the start of each module, confirm with the developer before writing
any implementation code:

  1. Single responsibility statement
       What is the one thing this module does?
       If the answer contains "and", it is two modules.

  2. Public API
       What functions and classes does it export?
       What are the signatures and return types?

  3. Dependency imports
       What stdlib modules does it use?
       What internal project modules does it import?
       No circular dependencies. No hidden coupling.

Do NOT begin implementation until the developer has approved all three.

## Implementation Sequence (per module)
  1. Write stub module (signatures + docstrings + `raise NotImplementedError`).
     Confirm it passes `ruff check`.
  2. Write pytest tests against the public API — all red
  3. Run pytest. Confirm every test FAILS (RED).
     If any test passes against stubs, the test is wrong — fix it.
     Do NOT proceed to implementation until RED output is observed.
  4. Implement until all tests pass — all green
  5. Refactor — improve clarity; tests must stay GREEN throughout
  6. Review for design defects
  7. Run `/codex:review` — address any findings before proceeding.
     Do NOT mark passes:true until the review is clean or findings are resolved.
  8. Update feature_list.json — set passes:true only after verification
  9. Commit
