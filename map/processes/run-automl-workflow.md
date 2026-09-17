---
type: process
universe: live
status: verified
verified: 2026-09-17
branch: main
---

# Run an AutoML workflow

## Input

A dataset upload plus target, task, budget, and architecture choices submitted to the backend run endpoint.

## Movement

1. The backend accepts the run at `backend/main.py:4631` and initializes live state and an output directory.
2. Pipeline dispatch selects the configured architecture; V5 enters through `backend/main.py:1919`.
3. `V5Pipeline.run` processes the dataframe and target at `backend/brain/v5/v5_pipeline.py:712`.
4. The backend writes run artifacts and exposes status/results/files.
5. The UI polls status and results in `vixana/src/app/hooks/useRunPolling.ts:26-51`.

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
- `vixana/src/app/hooks/useRunPolling.ts:26`
