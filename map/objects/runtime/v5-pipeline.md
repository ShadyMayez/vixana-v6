---
type: object
universe: live
status: verified
verified: 2026-09-17
branch: main
---

# V5 pipeline — `V5Pipeline`

`V5Pipeline` is the main tabular AutoML execution object that turns a dataframe and target column into evaluated candidates and exported results.

## Why this shape

The pipeline keeps staged data analysis, model council decisions, advanced search, ensemble selection, and untouched-holdout evaluation behind one execution contract while delegating detailed behavior to sibling modules.

## Shape

- The pipeline class begins at `backend/brain/v5/v5_pipeline.py:596`.
- The public run contract accepts `df_raw` and `target_col` at `backend/brain/v5/v5_pipeline.py:712`.
- Holdout evaluation is isolated in `_evaluate_holdout` at `backend/brain/v5/v5_pipeline.py:2459`.

## Connected to

- Called by the backend service's V5 dispatch path.
- Coordinates councils, adapters, transforms, HPO, ensemble selection, audit contracts, and generated artifacts within `backend/brain/v5/`.
- Covered by focused pipeline and stage tests under `tests/backend/`.

## If you change this

- Hits: stage result schemas, ensemble inputs, holdout guarantees, backend result serialization, and V5 tests.
- Does not hit: React layout and visual styling unless the public status/result payload changes.

## Surfaces

Written by ML/backend developers; invoked by the API runtime, scripts, tests, and benchmark tooling.

## See

- `backend/brain/v5/v5_pipeline.py:596`
- `backend/brain/v5/v5_pipeline.py:712`
- `backend/brain/v5/v5_pipeline.py:2459`
