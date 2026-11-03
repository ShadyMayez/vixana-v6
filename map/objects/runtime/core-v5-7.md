---
type: object
universe: live
status: verified
verified: 2026-11-03
branch: main
---

# Core V5.7 in the app — `VixanaCoreV57Model`

Vixana Core V5.7 (RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED) is the default AutoML architecture `core_v5_7`.

## Why this shape

The frozen research cores predict their evaluation rows inside training and keep no models. The app needs a
model it can save, load and use later, so `backend/automl/v6/app_core_v5_7.py` runs the same algorithm and keeps
the fitted models; `tests/backend/test_core_v5_7_app.py` checks equal predictions against the frozen cores.

## Shape

- Frozen sources (sha256 in `docs/research/core_v5_7_freeze.json`): `backend/automl/v6/research_core_v2/v3/v4/v5/v5_1/v5_5_1/v5_7.py`, `research_prep_v5_6.py`; options in `docs/research/amlb_unseen_options.json`.
- `backend/automl/vixana_core_v5_7.py`: prep + routing (V5.7 regression, V5.5.1 classification), metrics, save/load.
- `backend/automl/vixana_core_v5_7_outputs.py`: job outputs and the setup notebook.
- Gate 5 registration: `core_v5_7` in `MigrationPolicy.known_architectures` and `_get_gate5_adapter_registry`.

## If you change this

- Hits: the equivalence tests, the freeze record, `backend/studio_api.py` job payloads.
- Never edit the frozen `research_*` files; build new behaviour in the app modules.
