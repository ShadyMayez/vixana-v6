# Vixana system map

This catalog answers where to look before changing Vixana. The source tree remains authoritative; cards only route and describe first-order impact.

## Route by noun

| Noun | Card |
|---|---|
| HTTP API and runtime coordinator | `objects/runtime/backend-service.md` |
| V5 tabular AutoML pipeline | `objects/runtime/v5-pipeline.md` |
| Core V5.7 AutoML (default in the app) | `objects/runtime/core-v5-7.md` |
| Canonical React workspace | `objects/interfaces/workspace-ui.md` |
| Per-run artifacts and local state | `objects/data/run-artifacts.md` |
| Test and build gates | `objects/development/validation-suite.md` |

## Route by movement

| Movement | Card |
|---|---|
| Start a dataset run and collect results | `processes/run-automl-workflow.md` |
| Validate a source change | `processes/validate-change.md` |
| Plan what a change touches | `effects/CONTEXT.md` |

## Name collisions

- **Vixana UI** means Vixana Studio in `vixana/`; the old `frontend/` scaffold and the Electron/desktop shell were removed on 2026-11-03.
- **V5 pipeline** means `backend/brain/v5/v5_pipeline.py`; older pipeline packages remain source but are not the default map target.
- **Run artifacts** are generated files under runtime output roots, never durable source.
