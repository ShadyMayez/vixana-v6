# Engine consolidation P2: AutoGluon-style API and fit/predict split (contract)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-05 ~21:45, after P1 was written and before any P2 code
exists. Implementer: in-process helper agent, in the copy `/home/shady/vixana-engine-work/repo`, writing only in
`backend/vixana_engine/`. **Static checks only while the final evaluation runs**, as in P1 §3a.

## 1. Goal

A user can train once, save, load, and predict new data later without retraining. Today the research cores take
`eval_features` at fit time and return only `eval_predictions`.

## 2. API (new module `api.py`; names follow AutoGluon's TabularPredictor where that makes sense)

```python
p = VixanaPredictor(label="y", problem_type=None, eval_metric=None, path="models/run1")
p.fit(train_df, time_limit=300, presets="best_gpu" | "best_cpu", seed=0)
p.predict(df); p.predict_proba(df)   # predict_proba: DataFrame, one column per class
p.leaderboard(); p.fit_summary()     # members, weights, CV scores, route, timings
p.save(); VixanaPredictor.load("models/run1")
```

**Inference**

| Target | Problem type | Metric |
|---|---|---|
| object / bool / category, or integer with ≤ 20 unique values and ≤ 5% unique | `BINARY` / `MULTICLASS` (the strings `tools/research/dev_suite.py:74` and `contracts.TaskType` use; any other string raises `ValueError` at the API boundary) | binary → `roc_auc` (positive = sorted-last class); multiclass → `log_loss` |
| otherwise | `REGRESSION` | `mae` (the only regression metric the frozen cores implement; `_Metric` has no rmse) |

An explicit `problem_type` or `eval_metric` always wins. The input is a pandas DataFrame, converted to the
column-dict bundle format the core uses, exactly as `tools/research/dev_suite.load_dev` converts columns. Copy that
conversion; do not import it.

## 3. Fit/predict split

- **What fit keeps.** It runs the same core functions and retains everything needed to predict new rows:
  - the fitted `PrepV56` state;
  - target-encoding maps;
  - fitted members, whether full-data refits or bagged fold models, whichever the frozen code uses for eval
    predictions;
  - the stacker / level-2 models, ensemble weights, temperatures, and the small-data prior;
  - for the GPU/ICL members, their context: the training rows they condition on.
- **Predict** replays the frozen eval-prediction code path on new rows.
- **Core changes allowed.** The core functions may be refactored only as far as needed to return the fitted
  state. Every arithmetic expression and call order on the eval path stays verbatim.
- **Transductive steps.** First enumerate every place where eval rows influence anything other than their own
  prediction. Examples: category codes built from train ∪ eval, scaling fitted on eval, or batch-dependent
  pandas categories.
  - Report each one.
  - For parity, `fit(train)` followed by `predict(eval)` on the same eval batch must equal `run_bundle` exactly.
  - Then state what a different batch would get: the product behaviour.
  - Do not change behaviour to fix these. They are product findings for the owner.
- **Persistence.**
  - A directory with `manifest.json`: engine version, the sha256 of every engine source file, preset, options,
    problem type, metric, class order, column schema, and timings.
  - Plus `joblib` files for the fitted state. torch modules are saved as `state_dict` plus constructor arguments.
  - GPU foundation-model members store their context arrays, not weights. Weights stay under
    `artifacts/models/`, referenced by checkpoint name and sha256.
  - `load` refuses a manifest whose engine source sha256s differ, unless the caller passes `allow_version_drift=True`.

## 4. Gate (registered now; runs only after the final evaluation)

Test file `tests/vixana_engine/test_api.py`, written by the helper and reviewed by Claude before any run:

1. **Parity.** For each P1 parity case (P1 A1 repeatability control applies), `VixanaPredictor.fit` on the train
   part, then `predict_proba` / `predict` on the eval part, equals `run_bundle` predictions bitwise.
2. **Save/load round trip.** After `save` → `load` in a fresh process, predictions are bitwise equal to before saving.
3. **Batch independence check.** Predicting the eval rows in two halves, compared with all at once:
   - Equal if no transductive step exists.
   - Otherwise the test asserts the reported, documented difference. It is a characterisation test, marked as such.
4. **Inference rules.** One test per row of §2.
5. **Refusal.** `load` refuses a manifest with a changed source sha256.

**Prediction:** 1, 2, 4 and 5 pass. For 3, the outcome depends on the transductive enumeration, which is
registered here before the run.

## 5. Out of scope

- Accuracy changes and pruning of dead options. The dead options are listed in P1 §5 of the helper's report, and
  pruning them is P1b after the P0 trace.
- Memory and time guards inside the engine: P2b.
- Text, images and time series.

## 6. P2 written (11-05 ~22:25). Status: written, not run

**Checked statically by Claude:**
- 23 modules plus `test_api.py` compile.
- The gate's import rule passes; the earlier grep hits were docstring mentions only.
- `test_parity.py` is unchanged (d9d8c1fe…).
- Manifest `p2_after` is the same as `p1_before` (797 files).
- 22 frozen files unchanged.

The helper's report is corroboration only. Process slip: `compat.py` was patched with a Python string-replace script.
No package code ran.

**Design.** The cores take an optional `fit_state`. The only additions are `if fit_state is not None:` blocks, 20 in
classification and 16 in regression, that store references. `core/replay.py` re-runs the eval-prediction statements,
copied verbatim, on new rows.

**Amendments registered before any run:**
- **A4 — threads=1 control.** sklearn ExtraTrees/RandomForest `predict_proba` with `n_jobs > 1` sums trees in
  thread-completion order, so it is not repeatable bitwise (T10b).
  - Every parity case (P1 and P2 test 1) also runs at `threads=1`.
  - Bitwise equality is required at `threads=1`.
  - At `threads=2` the P1 A1 repeatability control decides.
- **A5 — parity uses `predict_batch=eval`.** Fit is batch-shaped by T4-T6: k-NN eligibility, CPU TabICL projections
  and timed eval prediction. Plain `fit(train)` → `predict(eval)` is a characterisation test, not a gate.

**Product findings in the frozen code (filed, not fixed):**
- **T1 — fast date parsing guesses the format from the batch.** One batch can read `01/02/2020` as 2 January,
  another as 1 February.
- **T2 — date-derived hour columns exist only if the batch has a non-midnight time.** An all-midnight batch is
  missing trained columns, so prediction fails. This is latent in the frozen code too: an eval split with
  all-midnight times would fail.
- **T6 — eval prediction is timed inside the run, so the eval batch size shapes caps and skips.** It only matters for
  fairness if eval sizes differ between arms. They do not: every arm gets the same eval rows.
