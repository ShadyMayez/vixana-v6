---
type: process
universe: live
status: verified
verified: 2026-11-03
branch: main
---

# Run an AutoML workflow

## Input

A dataset upload plus target, task, budget, and architecture choices submitted to the backend run endpoint.

## Movement

1. The backend accepts the run at `backend/main.py:4631` and initializes live state and an output directory.
2. Gate 5 admits the requested architecture; the Studio requests `core_v5_7` (`_run_core_v5_7_pipeline` in `backend/main.py`), V5 stays selectable (`_run_v5_pipeline`).
3. Core V5.7 fits through `backend/automl/vixana_core_v5_7.py`; V5 through `V5Pipeline.run` in `backend/brain/v5/v5_pipeline.py`.
4. The backend writes run artifacts (Core V5.7: model, bundle, leaderboard, metrics, setup notebook) and registers the model.
5. The Studio polls `GET /studio/jobs/{run_id}` from `vixana/src/pages/JobDetail.tsx`.

## Output

An inspectable run directory containing metrics, reports, traces, reproducibility material, and model products, plus status/results payloads for the UI.

## Connected to

- Consumes: `objects/runtime/backend-service.md`, `objects/runtime/v5-pipeline.md`.
- Produces: `objects/data/run-artifacts.md`; displayed by `objects/interfaces/workspace-ui.md`.

## If you change this

- Hits: API payload contracts, pipeline dispatch, run-state transitions, artifact schema, polling, and end-to-end tests.
- Does not hit: archived plans under `docs/legacy/`.

## See

- `backend/main.py:1919`
- `backend/main.py:4631`
- `backend/brain/v5/v5_pipeline.py:712`
- `backend/automl/vixana_core_v5_7.py`
- `vixana/src/pages/JobDetail.tsx`
