# Engine consolidation P1 — contract and pre-commitment

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-05, before any code exists. Plan:
`engine_consolidation_plan.md`. Implementer: Codex. Verifier: Claude.

## 1. Goal

Create `backend/vixana_engine/`: **one** package containing the code that the two frozen final-evaluation arms run.
It must reproduce their predictions exactly.
- `best_gpu` = `tools/research/systems.run_vixana_g1_2` with options `vixana_g1_2@final`.
- `best_cpu` = `run_vixana_core_v5_7_1` with options `vixana_core_v5_7_1`.

Options come from `docs/research/final_eval_options.json`. P1 is a **structural** consolidation: behaviour does not
change.

## 2. Facts derived before writing (from bytes, 2026-11-05)

- **best_gpu path:**
  1. `run_vixana_g1_2` applies `_lane_guard`.
  2. `run_vixana_g1_1` applies the small-data guard (< `small_rows`).
  3. `run_vixana_g1` runs `PrepV56` (`research_prep_v5_6`), then `run_core_g1_classification` or
     `run_core_g1_regression`, plus `research_gpu_lane.GpuLane`.
- **best_cpu path:** `run_vixana_core_v5_7_1` applies the small-data guard. Then `run_vixana_core_v5_7` runs
  `PrepV56`, then `run_core_v5_7` for regression, or `run_vixana_core_v5_5_1` → `run_core_v5_5_1` for
  classification.
- `run_core_g1_classification` is `run_core_v5_5_1` plus about 31 lines for the lane. `run_core_g1_regression` is
  `run_core_v5_7` plus about 30 lines. Their docstrings say that with `gpu_members=()` the run is the parent's run
  unchanged.
- Helpers duplicated in `research_core_v5_5_1` and `research_core_v5_7` are **byte-identical**:
  - `_plumb`, `build_estimator`, `_te_columns`, `_te_map`, `prepare`, `target_encode`;
  - `_TorchMLP`, `_tabm_net`, `_member_loss`;
  - `_robust_pre`, `_xgb_frame`, `_fit3`, `_pred3`, `_reserve`.
- Shared base modules: `research_core_v2` (`_caruana`, `_frame`, `_Metric`), `research_core_v4` (`_temperature`,
  `_apply_temperature`), `research_core_v5` (`LEARNERS`, `_estimator`, `_pred`), `research_core_v5_1`
  (`CHEAP_FIRST`, `V51Candidate`, `_fit_capped`), plus whatever those import transitively.
- Portfolio: `tools/research/portfolio.resolve("docs/research/v5_2_portfolio.json", did, lodo=False)`.
- Option glue: `systems._core_options`.

## 3. Hard constraints (stop rather than break any of these)

1. **Do not modify, move, rename or delete any existing file.** Write only inside `backend/vixana_engine/`. A
   benchmark imports the existing files, and their sha256 sums are checked.
2. **No import of the old code** (`backend.automl.v6.research_*`, `tools.*`) from the new package, and no dynamic
   import. Copy what is needed.
3. **Copy function bodies verbatim.** Change only import lines, module-level names and docstrings. Do not
   reformat arithmetic, reorder operations, change dtypes, seeds, random-number call order, or the order of dict
   or list iteration. Exact float equality is the gate.
4. **Light resources.** A benchmark runs on this machine.
   - Allowed: running `tests/vixana_engine/test_parity.py` in the default light profile, plus small tests of your
     own.
   - Not allowed: running anything on real datasets, using the GPU, or setting `VIXANA_PARITY_PROFILE=full`.
   - Use `PYTHONDONTWRITEBYTECODE=1` and `-p no:cacheprovider`.
5. **No accuracy or behaviour changes**, even ones that look like bug fixes. List them as findings instead.

### 3a. Amendment, 21:15, before any engine code was written (owner decision + reviewer items 1-6)

The implementer is an **in-process helper agent**, not Codex. It works in the read-only copy
`/home/shady/vixana-engine-work/repo`, which is writable only in `backend/vixana_engine/`. That replaces rule 1's
location.

While the final evaluation runs:
- **No Python is executed** apart from `python3 -m py_compile` and `ast` parsing. This overrides rule 4: the
  parity tests do not run.
- The §6 prediction "12/12" is therefore tested only after the evaluation ends.
- At that point Codex reviews the package (refusals count as evidence), and the parity gate runs in the light
  profile and then the full profile (P3).

Until then, P1 is **written, not verified**, and no report may call it working.

## 4. Required layout

```
backend/vixana_engine/
  __init__.py          version string, public names
  config.py            the run configuration dataclasses (classification and regression), defaults unchanged
  metrics.py           _Metric
  ensemble.py          Caruana selection, temperature scaling
  encoding.py          frame building, target encoding, prepare/_plumb/_robust_pre/_xgb_frame
  models/              estimator factory + LEARNERS + capped fitting (estimators.py),
                       torch MLP / TabM net (neural.py), CPU TabICL (icl.py)
  prep.py              PrepV56 (data preparation)
  lanes/gpu.py         the GPU lane (worker process, timeouts, OOM step-down)
  core/classification.py   ONE classification run (the G1 run; lane off when gpu_members is empty)
  core/regression.py       ONE regression run (the G1 run; lane off when gpu_members is empty)
  portfolio.py + data/v5_2_portfolio.json
  guards.py            small-data guard, lane guard (moved from tools/research/systems.py)
  presets.py           best_gpu and best_cpu option blocks as data (equal to final_eval_options.json)
  compat.py            run_bundle(preset, bundle) -> dict, reproducing the two frozen arms' routing,
                       outputs and "route" strings exactly
```

**The duplication to remove:**
- Each byte-identical helper exists once.
- The CPU arm runs through the same core functions as the GPU arm, with the lane off. That is the claim in the
  G1 docstrings: if parity fails because of it, **report it, do not paper over it**.
- If some code in the CPU parents differs from the G1 copies beyond the lane, keep the difference behind an
  explicit config field named for what it does, and report it.

## 5. Closed test list (nothing is added later to explain a result)

`tests/vixana_engine/test_parity.py` (written by Claude, not to be edited):
- `test_predictions_match_frozen_arm`: 2 presets × 5 cases. The cases are binary, multiclass and regression at
  600 rows, and binary and multiclass at 200 rows (the small-data guard). Light profile: neural off, CPU TabICL
  off, GPU lane members empty. Predictions must be **exactly equal**, and route strings equal.
- `test_control_seed_changes_predictions`: the frozen arm moves with the seed, so equality can fail.
- `test_engine_does_not_import_research_modules`.

## 6. Prediction (registered before implementation)

- **Before P1:** 11 fail (`ModuleNotFoundError: backend.vixana_engine`, plus the missing package directory) and 1
  passes (the control). Observed at 20:5x: binary-600-best_cpu fails with ModuleNotFoundError, the import check
  fails on the missing directory, and the control passes.
- **After P1:** 12 / 12 pass. The frozen-file sha256 check (22 files, baseline
  `artifacts/research_runs/engine_P1_frozen_baseline.json`) reports all unchanged.

## 7. What each outcome licenses

- **12/12 and frozen files unchanged:** P1 lands as a structural consolidation, **verified on the light profile
  only**. The neural, CPU TabICL and GPU lane paths are copied but unverified until P3 (full profile, after the
  benchmark).
- **Any parity mismatch:** P1 stops at that case, and the cause is derived (which copied function differs). It is
  never "fixed" by importing the old code, loosening equality, or adjusting the test.
- **best_cpu fails only through the shared core:** the G1 "parent unchanged" claim is false. That is a finding,
  and the CPU core stays a separate code path behind a flag until the owner decides.
- **Any frozen-file sha256 changes:** P1 is void. Restore from the baseline, and tell the owner and the reviewer.

## 8. Not covered by P1 (stated before the result)

- The neural, CPU TabICL and GPU lane paths. Tables with text and date columns: the synthetic tables have
  numeric, categorical and missing values only.
- Large tables (>5k rows: focus CV; >30k: holdout).
- The AutoGluon-style API and the fit/predict split: P2.

## 9. P1 written (11-05 ~21:40). Status: written, not verified

**Checked statically by Claude:**
- 20 modules compile.
- The gate's import rule passes.
- `manifest.py diff p1_before p1_after`: no change (797 files).
- `frozen_check.py`: 22 files unchanged.

The helper's report is corroboration only. Two rule slips are recorded: one `ls` of a venv `dist-info` name outside
the copy, and a few static scripts that used `json`/`re`/`os`.

**Amendments registered before any parity run (from the helper's §6 objections, accepted):**
- **A1 — repeatability control first.** Before any parity case counts, the frozen arm runs **twice** on that
  case.
  - Frozen ≠ frozen: the case cannot test exact equality. It is reported as "timing-dependent", and the gate for
    that case becomes the same route, the same members and |Δ prediction| reported. It is never counted as a pass.
  - Frozen = frozen and engine ≠ frozen: an engine defect, so the package stops.
- **A2 — exact equality covers predictions and routes, not the whole record.** `core_identity` and `config` are
  mapped back to the frozen values by `compat`, and the check also compares them.
- **A3 — `run_bundle` precedence.** Bundle keys override preset keys, because the test passes options in the
  bundle. A separate API test (P2) must use the presets alone.

**Findings in the frozen code (filed, not fixed; each needs the next cycle's general check before any change):**
- **F1 — CatBoost binary loss.** `research_core_v2.py:172` and `research_core_v5_1.py:121` test
  `task_type == "BINARY"`, but the task type is `"BINARY_CLASSIFICATION"`. Binary tasks therefore train CatBoost
  with `MultiClass` loss. Confirmed in source by Claude.
- **F2 — LightGBM wall cap.** When the cap fires, the iteration at the cap is kept, not the best one.
- **F3 — `_lane_guard` context size.** It assumes 8,000 context rows when `gpu_context_rows` is 0, while larger GPUs
  use 20k/50k. No effect on the 4 GB card.
- **F4 — `_frame` and pandas 3.** It detects categoricals by `dtype == object`, which breaks under pandas 3. The
  benchmark venvs use pandas 2.3.3 (checked), so there is no effect now. The product must pin `pandas<3` or fix
  this with a check.

## 10. Correction, 11-05 ~22:00 (reviewer): F1 withdrawn, and a test defect is mine

**F1 is withdrawn.** `tools/research/dev_suite.py:74` and `contracts.TaskType` use `"BINARY"`, `"MULTICLASS"` and
`"REGRESSION"`, and real receipts record `"task_type": "BINARY"`. So every benchmark cell trained binary CatBoost
with Logloss. My note "confirmed in source by Claude" checked only the comparison line, not what callers pass. That
was an error.

**Where it came from: my own parity test.** `test_parity.py` used `"BINARY_CLASSIFICATION"` and
`"MULTICLASS_CLASSIFICATION"`, which the cores never receive. It also used `"rmse"` for regression, which
`_Metric` does not implement.
- Fixed before any parity case ran, to `BINARY` / `MULTICLASS` / `mae`. New sha256 `d9d8c1fefe72ab5b…`, in both the
  worktree and the copy.
- The one control run at 20:49 used the wrong binary string. It must be re-run in Phase 1 and does not count.

**Kept, as an engine-contract item, not a bug in the frozen code (reviewer ruling):**
- The API normalises task types to `contracts.TaskType` at the boundary, and fails loudly on unknown strings.
- The copied cores compare against the enum values.
- Closed test added for P3: on a binary preset, the CatBoost member reports `loss_function == "Logloss"`.
- This is engineering correctness with no accuracy claim, so it needs no screen.

## 11. Frozen lever state (reviewer, 11-05 ~22:10): what next-cycle specs start from

From `final_eval_options.json` (sha256 `e4c2b50444b721327a0314161202e6a95d4209527eee31bae4eeeb43d5588d66`), not from the code defaults:
- **Both arms (`vixana_g1_2@final`, `vixana_core_v5_7_1`), classification and regression routes:**
  - on: `stack`, `deep_bag`, `focus`, `screen`, `neural_bag_only`, `knn`, `xgboost`, `neural`,
    `surrogate_candidates`, `hgb_target_encoding`, `screen_surrogates`;
  - values: `soft_budget_factor` 1.2, `focus_cv_max_rows` 30000, `stack_lightgbm_min_rows` 5000.
- **Classification:** on: `l2`, `lgb_xt`, `bag_only`. Off: `repeat_cv`. Values: `l1_fraction` 0.6, `l2_end` 0.97,
  `screen_fraction` 0.15, `neural_priority` 0.5.
- **icl:** true in V5.7.1, false in G-final.
- **Regression:** `snap_lattice` on.
- **G-final only:** `gpu_members` ["kumo"], `lane_guard` "rows", `nn_fix` false, `small_tabicl_rows` 0.
- **Both:** `small_rows` 400, `small_prior` 1.

In code, `stack` and `deep_bag` default to False. Every next-cycle spec states its lever relative to the state above.

## 12. First valid parity run and test amendment (11-09 23:32, Python 3.14.10 after the Fedora 45 upgrade)

**First run (old test d9d8c1fe…, light profile; log `artifacts/research_runs/engine_parity/light_*.log`, the latest of three):**
9 passed, 3 failed.
- **Passed:** binary-600 GPU, multiclass-600 and multiclass-200 and binary-200 on both presets, the seed control, and the
  import rule. So the engine matches the frozen arms bitwise on those 7 cases.
- **regression-600 on both presets: test defect, mine.** `_light` added an `icl` key to the regression route, which
  the frozen regression config rejects, so the frozen arm itself raised TypeError. No engine result was produced.
- **binary-600 best_cpu: mismatch of 1.1e-16.** Control (scratchpad `control.py`):
  - threads=2: frozen run twice also differs by 1.1e-16, the engine equals the second run exactly. The cause is the
    thread-ordered tree sum in sklearn forests (T10b), so the case is not repeatable.
  - threads=1: frozen == frozen == engine, bitwise.

**Amendment, registered before any re-run:** `test_parity.py` is now sha256 `4561b4aa6ded9a5cb6aac59b21a2619e0325e74c50dfa76329c78f809e8645e2`.
- `_light` sets `icl` only on the classification route.
- Every case runs at threads=1 and threads=2. On a mismatch the frozen arm runs once more; if it differs from itself,
  the case is XFAIL ("not repeatable") and never counts as a pass. Otherwise the test fails as an engine defect.
- The earlier 9 passes are kept as observed under the old test. The re-run covers all 20 cases.

**Re-run under the amended test (log `light_v2_*.log`, ~9.7 min, Python 3.14.10, CUDA hidden):**
**21 passed, 1 XFAIL.**
- All 20 parity cases (2 presets × 5 cases × threads 1 and 2) match the frozen arm's route string.
- At threads=1 all 10 are bitwise equal to the frozen arm.
- At threads=2, 9 are bitwise equal. The 10th (binary-600 best_gpu) is not repeatable: the frozen arm differs from
  itself by 1.11e-16, and the engine differs from it by the same amount. That is XFAIL, never a pass.
- The seed control passes (the comparison can fail), and the import rule passes.
- **Scope: light profile only** (neural, CPU TabICL and the GPU lane switched off). The full-profile run is still to
  do, and the 14-task identity comparison is the compressed cycle's control (28 cells).

## 13. API test result and second amendment (11-09 23:58)

**First API run (test_api.py d7f16c18…, light profile, log `api_light_*.log`, ~12 min):** 42 passed, 2 skipped (full
profile only), 2 XFAIL, **1 FAILED**: `test_parity_fit_then_predict[binary-600-best_gpu]`.

**Cause: the control was too weak, not the engine.** Re-checked by hand (`api_control.py`, 4 frozen runs):
- threads=2: the reference produced 2 distinct outputs in 4 runs (spread 1.1e-16). The API matched 3 of the 4 exactly.
  The 2-run repeatability check had passed by luck.
- threads=1: all 4 reference runs are identical, and the API is bitwise equal to every one.

**Amendment, registered before the re-run:**
- `test_api.py` (848892634c0466c6…) and `test_parity.py` (bbdb7a99a1b4f31f…): on any mismatch the reference runs up to 3 more
  times. If any run differs, the case is XFAIL, never a pass. Only a perfectly repeatable reference makes a mismatch an
  engine defect.
- `test_parity_fit_then_predict` now runs at threads=1 and threads=2.
- The API test compares against `run_bundle`, which `test_parity` ties to the frozen arm. That chain is bitwise at
  threads=1.

**Re-run under the strengthened tests (log `both_light_v3_*.log`, 22.8 min, Python 3.14.10, light profile):**
**76 passed, 2 skipped (full profile only), 1 XFAIL, 0 failed.**
- The XFAIL is `test_parity_probe_fit_characterisation`, a characterisation test of the transductive items T4-T6: a
  one-row probe fit differs from the eval-batch fit by 1.11e-16. It was expected and is not a gate.
- Save → load → predict in a fresh process, the replay-equals-inline check, the batch-independence characterisation,
  the inference rules, the task-type refusal, the changed-sha refusal and the CatBoost Logloss check all pass.
- Still unverified: the full profile (neural, CPU TabICL, GPU lane), checked next.

## 14. Full profile (11-10 00:40)

- **Run 1, system python3.14 (log `full_parity_*.log`):** 22 passed. Neural members (mlp, l2~mlp) and CPU TabICL
  (best_cpu, tabicl~holdout) were exercised. **The GPU lane was not exercised**: the system Python has torch+cpu, so the
  notes say "gpu lane off: no CUDA device".
- **Under artifacts/venvs/gpu (torch 2.13.0+cu126, CUDA):** at the 60 s test budget the lane stops at its deadline,
  still not exercised.
- **Registered test `test_gpu_lane_exercised_and_equal`** (300 s budget, threads=1, binary/regression/multiclass at
  600 rows; log `gpu_lane_*.log`): **3 passed**. Each frozen run had a completed gpu~ member (asserted), the engine
  had the same gpu members and route, and the predictions are bitwise equal.

**P3 parity status:** the frozen presets are reproduced bitwise by `backend.vixana_engine` on the synthetic parity
tables:
- light and full profiles, both presets;
- threads=1, plus threads=2 where repeatable;
- the GPU lane included.

**Not covered:** real dev tables with text and date columns, and tables above 5k rows (focus CV, the 30k holdout).
The compressed cycle's 28-cell control on the reserve exercises the frozen arms on real tables, not the engine.

## 15. Coverage statement (reviewer, 11-10)

P3 passed on synthetic and small tables (≤ 600 rows), both presets, light and full profiles, including the GPU lane
on 3 tables at threads=1.

Not covered:
- real tables with text or dates;
- tables > 5k rows (focus CV, the 30k holdout);
- the GPU lane at threads=2 and at the 60 s budget.

Every G-next/CPU-next claim carries this list. Engine paths for those cases stay off until they are covered. The
frozen arms are reproducible within 1e-12 at threads=2, not bitwise (§12).
