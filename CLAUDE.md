# Vixana V6 — agent entry

Vixana is a local-first AutoML desktop application. This file is a catalog, not a specification.

## Route by task

| Task | Open first |
|---|---|
| Understand the system or change impact | `map/CLAUDE.md` |
| V6.0 architecture or implementation planning | `docs/architecture/VIXANA_V6_IMPLEMENTATION_BRIEF.md` — approved brief; execution needs explicit authorization |
| Backend/API work | `backend/main.py`, then the relevant `backend/` package |
| V5 AutoML pipeline work | `backend/brain/v5/v5_pipeline.py` |
| Studio UI work (SageMaker-style web app) | `vixana/README.md`, then `vixana/src/` |
| Core V5.7 AutoML in the app | `backend/automl/vixana_core_v5_7.py`, `backend/studio_api.py` |
| Release 6.0: sign-in, desktop app, CLI, Docker server | `docs/release/README.md`, `backend/auth/`, `backend/serve.py`, `desktop/`, `vixana_cli/`, `deploy/server/` |
| Vixana account (website sign-in, `vixana login` through the site) | `docs/release/ACCOUNTS.md`, `deploy/accounts/` (Supabase), `website/account.js`, `vixana_cli/account.py` |
| Product website, CLI install scripts | `website/README.md`, `website/index.html`, `website/install.sh`, `website/install.ps1` |
| Tests and acceptance evidence | `tests/`, `pytest.ini` |
| Architecture and research history | `docs/`; old root material is in `docs/legacy/root-material/` |
| Agent workflow details | `docs/development/agent-workflow.md` |

## Working contract

1. Start a new session with `/remember restore`.
2. Before implementation, use `/architect`, agree on a plan, then build.
3. Preserve unrelated user changes. Never reset or clean the whole worktree.
4. Runtime products belong in ignored output folders; source and durable contracts belong in Git.
5. Run targeted tests first, then the relevant full test/build gate.
6. After implementation use `/review`; after UI work use `/imprint`.
7. End important sessions with `/remember save`.

Do not commit or push unless the user explicitly asks. Do not edit the Obsidian memory vault directly.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
