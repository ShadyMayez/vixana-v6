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
8. Work only inside `/home/shady/Vixana-V6-automl`; do not create or modify files in external worktrees or other repositories.

Do not commit or push unless the user explicitly asks. Do not edit the Obsidian memory vault directly.
