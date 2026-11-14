# Vixana engine consolidation plan (draft for the owner)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-05 ~20:40, while `vixana-final` runs the reserve.

## Goal

Turn the frozen research path into one product engine with an AutoGluon-style interface, **with the same
predictions**, so that the final evaluation's result applies to the clean engine.

## What the frozen arms run today (derived from `tools/research/systems.py` and the module imports)

- **G-final**: `run_vixana_g1_2` → `g1_1` (small-data guard) → `g1`.
  - `g1` runs `PrepV56`, then `research_core_g1_classification` or `research_core_g1_regression`, plus `research_gpu_lane`.
  - The two cores build on `research_core_v5_5_1` and `research_core_v5_7`.
  - Those two import from `research_core_v2`, `v4`, `v5` and `v5_1`.
- **V5.7.1**: `run_vixana_core_v5_7_1` → `v5_7`, which runs `PrepV56`, then `research_core_v5_7` (regression) or
  `research_core_v5_5_1` (classification).
- **Guards that live in the harness, not the engine**:
  - small-data guard: `systems.py`;
  - lane guard: `systems._lane_guard`;
  - process, memory and cleanup handling: `run_fold` and `final_eval`.
- **Not derived yet**: the import chain shows what *can* run, not what does. P0 derives the live set by running.

## Hard constraints

- **No file the final evaluation imports is edited until it ends**, because their sha256 sums are in the freeze
  files. That covers `backend/automl/v6/research_*`, `tools/research/*` and the docs freeze files.
- **XL runs the frozen code.** Changing what XL tests would void the one-shot evaluation and the
  pre-registration.
- **Nothing heavy runs during the benchmark**: no GPU, no torch, no real tables. Memory use would trigger the
  9 GiB gate or swap, which would invalidate cells. Only code writing and small pure-Python unit tests run while
  it's going.
- Codex implements and Claude verifies (vixana-loop). No commits unless the owner asks.

## Packages

| # | Package | During the run? | Done when |
|---|---|---|---|
| P0 | Live-code trace: run both frozen arms with coverage on 2 small dev tables (CPU + GPU lane) | after the benchmark | list of live functions and options per arm; dead options listed |
| P1 | New package `backend/vixana_engine/`: one module per concern, built only from the live set | yes (code only) | no import of `research_core_v*` |
| | ├ `api.py` | | `VixanaPredictor(label, eval_metric, problem_type, path)`: `.fit(train_df, time_limit, presets)`, `.predict`, `.predict_proba`, `.leaderboard`, `.fit_summary`, `.save` / `.load` |
| | ├ `presets.py` | | `best_gpu` = G-final options; `best_cpu` = V5.7.1 options, as data, not code patches |
| | ├ `prep.py` | | `PrepV56` behaviour |
| | ├ `models/` | | one registry, one interface per family (LightGBM, XGBoost, CatBoost, HGB, ExtraTrees, kNN, MLP, linear) |
| | ├ `lanes/` | | GPU foundation-model worker (Kumo, TabICLv2, TabDPT, Nori), with timeout, OOM retry and kill |
| | ├ `schedule.py` | | budget, screening, focus CV, deadlines |
| | ├ `ensemble.py` | | Caruana selection, stacking, temperature |
| | └ `guards.py` / `resources.py` | | small-data guard, lane guard, child-process cleanup, memory estimate (moved in from the harness) |
| P2 | Separate fit from predict: keep fitted members (and foundation-model context) so a saved model predicts new data without refitting | yes (code only) | save → load → predict round trip in a unit test |
| P3 | Equivalence gate: same seeds, budget large enough that no deadline binds, dev tables only (never reserve/XL/held-out) | after the benchmark | new engine predictions == frozen arm predictions (exact; tolerance 1e-12 only where float order differs, stated per table) |
| P4 | Product checks: input validation, problem-type and metric inference, clear errors, docs | yes | tests green |

**Out of scope here (next pre-registered cycle, after the final result):** accuracy changes such as large-table
selection (full CV / bagging above 30k rows), budget use and feature generation. Each needs its own evidence
under the "fixes must be general" rule. After P1 they become plugins rather than new copy-per-version files.

## Stop conditions

- P3 finds any table where predictions differ beyond the stated tolerance → stop, and derive the cause before
  going further.
- P0 shows the live set is materially larger than the import map suggests → report the size before P1 grows.
- Any step would need a frozen file edited during the run → stop.
