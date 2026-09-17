---
type: object
universe: live
status: verified
verified: 2026-09-17
branch: main
---

# Backend service — `backend.main`

The FastAPI application is the HTTP boundary and in-process coordinator for Vixana runs.

## Why this shape

One service owns request handling, live run state, pipeline dispatch, artifact access, authentication, and health reporting so the local desktop has one backend boundary.

## Shape

- The application is created in `backend/main.py:114`.
- In-process run state and the default output root are established in `backend/main.py:104-138`.
- Run submission enters at `backend/main.py:4631`; health reporting is at `backend/main.py:5979`.
- V5 dispatch is owned by `_run_v5_pipeline` at `backend/main.py:1919`.

## Connected to

- Owns the HTTP contract consumed by the workspace UI.
- Dispatches the V5 pipeline and exposes generated run artifacts.
- Uses packages under `backend/` for agents, memory, governance, model registry, and orchestration.

## If you change this

- Hits: API adapters and hooks in `vixana/src/app/`, endpoint tests under `tests/backend/`, run-artifact paths, and Electron/Vite proxy behavior.
- Does not hit: model-selection internals inside `backend/brain/v5/` unless the dispatch or result contract changes.

## Surfaces

Written by backend developers; read by the React UI, Electron shell, tests, and local operators.

## See

- `backend/main.py:104`
- `backend/main.py:114`
- `backend/main.py:1919`
- `backend/main.py:4631`
