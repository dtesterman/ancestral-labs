# ancestral-labs

A three-package Python monorepo for ancestral genealogy research, narrative synthesis, and interactive migration-viewer publication.

## The three packages

| Package | Layer | Purpose | Depends on |
|---|---|---|---|
| [`ancestral-graph/`](ancestral-graph/) | Data tier | GEDCOM ingest, SQLite store, graph traversal, relationship computation | (none) |
| [`ancestral-atlas/`](ancestral-atlas/) | Compiler / pipeline | R1–R6 waypoint rule engine, migration-corridor lookup, MCP server exposure | `ancestral-graph` |
| [`ancestral-voyager/`](ancestral-voyager/) | HTML artifact | Self-contained D3 viewer template, CONFIG stitcher, headless smoke test | (none) |

Strict layer separation is enforced by `import-linter` (configured in the top-level [`pyproject.toml`](pyproject.toml)). The orchestration that combines all three lives in [`.claude/skills/`](.claude/skills/), not in any package.

See [`docs/DESIGN.md`](docs/DESIGN.md) for the full architecture, data contracts, R1–R6 normative rule text, compiler-pipeline stages, and milestone plan.

## Install

Each package is independently installable in editable mode:

```bash
python -m venv .venv
.venv\Scripts\activate                # Windows
# source .venv/bin/activate            # macOS/Linux

pip install -e ancestral-graph/.[dev]
pip install -e ancestral-atlas/.[dev]
pip install -e ancestral-voyager/.[dev]
```

## Run the MCP server

The `ancestral_atlas.mcp_server` exposes 15 `genealogy_*` MCP tools (person lookup, family-group queries, ancestor/descendant traversal, line walks, relationship and cousinship computation) plus the new waypoint-pipeline tools as they land in M1+.

```bash
python -m ancestral_atlas.mcp_server
```

The `.mcp.json` at the repo root registers this server for Claude Code. Claude Desktop users need to point their `claude_desktop_config.json` at the same `python -m ancestral_atlas.mcp_server` invocation with the appropriate `PYTHONPATH`.

## Run the tests

```bash
pytest ancestral-graph/tests/
pytest ancestral-atlas/tests/
```

The data-tier test suite uses 100% synthetic in-memory SQLite fixtures — it does not depend on the real `ancestral-graph/data/tree.db` (which is gitignored).

## Development discipline

This repo follows CCAF (the Claude Code Agent Framework). The dispatch file is [`CLAUDE.md`](CLAUDE.md); the auto-loaded standards live under [`.claude/rules/`](.claude/rules/); the work backlog is tracked in [`.agent/feature_list.json`](.agent/feature_list.json). Features F001–F016 (the data tier) are complete; F017+ build the waypoint pipeline per `docs/DESIGN.md` §4.

## Layout overview

```
ancestral-labs/
├── ancestral-graph/         # Layer 1 — data tier
├── ancestral-atlas/         # Layer 2 — compiler/pipeline + MCP
├── ancestral-voyager/       # Layer 3 — HTML artifact
├── docs/                    # cross-cutting docs (DESIGN.md, persona, LLM guides)
├── research/                # narrative research outputs
├── archive/viewers/         # historical Testerman-Migration-Interactive HTMLs (v14–v46)
├── outputs/                 # personal viewer builds (gitignored by default)
├── .agent/                  # CCAF state
├── .claude/                 # auto-loaded rules + skills
├── .mcp.json                # MCP server registration for Claude Code
├── CLAUDE.md                # CCAF dispatch + persona reference
└── pyproject.toml           # top-level dev-tooling config (ruff, pytest, import-linter)
```

## License

(To be added.)
