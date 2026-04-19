---
paths: ["src/**/*.py"]
---
# Architecture Standards

## Module Design
- Decompose the application into focused modules with explicit boundaries
- Each module owns one responsibility — flag scope creep before implementing
- Modules are the unit of work: one module per feature in feature_list.json

## Dependencies
- `__init__` parameter injection or function parameter injection for testability
- Depend on protocols/ABCs, not concrete classes, at module boundaries
- Flag any concrete dependency crossing module boundaries as Critical
- No circular imports — if two modules need each other, extract a shared interface

## Communication
- Direct imports between modules — no event bus or pub/sub needed for this project
- Keep the dependency graph acyclic and shallow

## Layer Discipline
- Identify and name any coupling that crosses layer boundaries
- Surface any decision that will constrain future extensibility
- Prefer composition over inheritance
- Explicit over implicit — no magic, no hidden coupling
- Label deliberate shortcuts: # TECH DEBT: <reason>
