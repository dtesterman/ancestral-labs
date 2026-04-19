---
paths: ["tests/**/*.py", "tests/**/test_*.py"]
---
# Test Standards

## Workflow
- TDD is the default: protocol/ABC first, tests second, implementation third
- Do not write implementation until the public API and test suite are approved
- Do not proceed to the next module until the current one is
  fully implemented and all tests pass
- After writing tests, run the suite and confirm RED output. Every test
  must fail against the stub. If any test passes, it is testing the wrong
  thing — fix the test before implementing.

## Isolation
- Unit tests must be isolated — no filesystem, network, or external
  dependencies without explicit mocking
- Dependencies on incomplete modules are always mocked via unittest.mock;
  never block module A's test suite on module B's implementation
- Exception: tree_store tests use an in-memory SQLite database (":memory:")
  — this is acceptable since sqlite3 is stdlib and deterministic

## Naming and Structure
- Test method naming: test_method_name__state_under_test__expected_behavior
- One test file per production module (test_models.py, test_tree_store.py, etc.)
- Use pytest as the test framework; use unittest.mock for mocking

## Coverage
- Every public function and class has corresponding tests
- Edge cases and error paths are tested — not happy-path only
- Tests are first-class artifacts: review them with the same
  rigor as production code
