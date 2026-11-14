---
type: object
universe: live
status: verified
verified: 2026-11-14
branch: main
---

# Vixana engines in the app — CPU V5.7.1 and GPU G-final

Two RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED engines, both the frozen v2 arms (`docs/research/vs_autogluon_v2_options.json`):
Vixana Core V5.7.1 (`cpu`, architecture `core_v5_7`, the default) and Vixana G-final (`gpu`, architecture `g_final`).
The shared entry point for the Studio and the CLI is `backend/automl/vixana_engines.py` (`get_engine`, `gpu_available`, `load_model`).

## Why this shape

The frozen research cores predict their evaluation rows inside training and keep no models. The app needs a
model it can save, load and use later, so `backend/automl/v6/app_core_v5_7.py` runs the same algorithm and keeps
the fitted models; `tests/backend/test_core_v5_7_app.py` checks equal predictions against the frozen cores.

## Shape

- Frozen sources (sha256 in `docs/research/core_v5_7_freeze.json`): `backend/automl/v6/research_core_v2/v3/v4/v5/v5_1/v5_5_1/v5_7.py`, `research_prep_v5_6.py`; options in `docs/research/amlb_unseen_options.json`.
- `backend/automl/vixana_core_v5_7.py`: prep + routing (V5.7 regression, V5.5.1 classification), metrics, save/load.
- V5.7.1 small-data guard (`docs/research/core_v5_7_1_freeze.json`): classification with fewer than 400 training rows runs with `calibrate=False`, `member_temperature=False`, and probabilities shrunk towards the training class frequencies, p = (n p + pi) / (n + 1). Otherwise the run is V5.7.
- `backend/automl/vixana_core_v5_7_outputs.py`: job outputs and the setup notebook.
- `backend/automl/comparison/`: optional comparison with AutoGluon 1.6.3, H2O, FLAML, LightAutoML, mljar on one seeded 80/20 split (runners copied unchanged from the benchmark harness, one child process per system); the list is bound into the admitted resource identity (`_gate5_resource_policy_identity`).
- G-final (`docs/research/core_g1_final_freeze.json`): `backend/automl/vixana_core_g_final.py` (`VixanaGFinalModel`: the `run_vixana_g1_2` routing with the Kumo row guard and the small-data guard) on the G1 cores through the same `fit_retained`, which starts the GPU lane (`backend/automl/v6/app_gpu_lane.py`) when the config has `gpu_members`. Lane members predict new rows later with every training row as context, so a G-final model needs the GPU to predict.
- G-final runs in the GPU venv: `backend/automl/gpu_engine.py` (system Python side: `fit_gpu`, `GpuModelHandle`, `gpu_available`, one shared predict worker) and `backend/automl/gpu_worker.py` (venv side). Paths: `VIXANA_GPU_PYTHON`, `VIXANA_MODELS_DIR`. A GPU used by another process counts as unavailable.
- Parity: `tests/backend/test_g_final_app.py` runs the app copy and `tools/research/systems.run_vixana_g1_2` on the same tables (non-binding 3,600 s budget; the frozen lane cannot run without one) and requires identical candidates, weights and predictions.
- Gate 5 registration: `core_v5_7` and `g_final` in `MigrationPolicy.known_architectures` (policy 1.2.0) and `_get_gate5_adapter_registry`; `/run` answers 409 with the reason when `g_final` is requested and the GPU is not available.
- Studio: `/studio/engines` lists both engines with availability; the Training method step shows G-final disabled with the reason when it cannot run.

## If you change this

- Hits: the equivalence tests (CPU and GPU), the freeze records, `backend/studio_api.py` job payloads, the CLI (consumes `vixana_engines`).
- Never edit the frozen `research_*` files; build new behaviour in the app modules.
