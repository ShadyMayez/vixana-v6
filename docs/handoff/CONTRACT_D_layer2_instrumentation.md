# CONTRACT D — instrument the Layer-2 path (DIAGNOSTIC ONLY, no fix)

**For antigravity to implement. Claude Code does not edit backend/.**

## Read this first: do NOT fix anything

Six hypotheses about the Layer-2 val-to-holdout collapse have been falsified BY MEASUREMENT, three
of them written up as established before they failed (`WITHDRAWN_contract_C.md`,
`DIAGNOSTIC_layer2_optimism.md`). **This contract adds observation only.** If you form a view about
the cause while implementing, write it in your report — do not act on it. A fix will be contracted
once the diff below names a mechanism.

## The unexplained fact

Production, credit-g seed 42, run `openml_bench_1788863925`: `Layer2_LogisticRegression` scored
val 0.7644, won selection, then scored **0.7094** on the touchless holdout with a fully degenerate
confusion matrix `[[0, 60], [0, 140]]` — every row predicted class 1.

Three faithful reconstructions on the SAME partitions do NOT reproduce this:
- clean Layer-2 logistic regression: holdout **0.7987**
- with the measured OOF -> full-fit meta-feature shift applied (sd ratio 1.86): **0.7960**, predictions [45,155]
- raw-feature encoding compared between the training path and `Layer2PipelineWrapper`: **max abs difference 0**

So the collapse is not explained by the method, the encoding, or the distribution shift. Something
in the production path differs from all three reconstructions, and it is not currently observable.

## Why it is not observable: the auditability gap

`runs/<run>/<dataset>/models/` contains ONLY Layer-1 candidate joblibs (`candidate_1_CatBoost.joblib`,
`candidate_1_RandomForest.joblib`, etc. — persisted by `stage3_advanced_lab.py:675-678`).

**No Layer-2 meta-model or `Layer2PipelineWrapper` is saved anywhere.** The model that produced the
reported touchless holdout score cannot be loaded, reproduced, or audited after the fact. Closing
this is half the value of this contract, independent of the accuracy question.

## Required instrumentation

Add a run-scoped diagnostic artifact directory, e.g. `runs/<run>/<dataset>/layer2_diagnostics/`,
written whenever Layer-2 stacking is attempted.

**1. Persist the fitted Layer-2 finalist.** At `v5_pipeline.py:1714`, where
`Layer2PipelineWrapper(...)` is constructed, save the wrapper (and its `meta_model`) with joblib,
alongside the existing Layer-1 candidate artifacts. This alone closes the auditability gap.

**2. Persist the TRAINING meta-feature matrix.** Around `v5_pipeline.py:1598-1627`, where `raw_arr`,
`base_arr` and `meta_X` are assembled, save:
   - `meta_X` itself (`.npy` is fine),
   - the ordered COLUMN IDENTITIES — which entries are raw features (by name), which are base
     probabilities (by candidate model name), which are the appended logit copies,
   - the `real_row_ids` in matrix order.

**3. Persist the INFERENCE meta-feature matrix for the holdout rows.** In
`Layer2PipelineWrapper._get_meta_features`, when invoked on the holdout partition, save the matrix
it returns plus the same column identities and row ids.

**4. Persist per-column summary statistics for both matrices** — mean, sd, min, max per column —
so a shift is visible without loading the full arrays.

**5. Persist the meta-model's fitted coefficients** where the estimator exposes them
(`coef_` / `intercept_` for the logistic-regression meta-learner), paired with the column identities
from (2), so an extreme weight can be attributed to a named column.

## Constraints

- **No behavioural change.** Selection, scoring, fitting and the metric must be bit-identical with
  instrumentation enabled. This is the acceptance criterion, not a nicety.
- Do NOT touch the confirmation or holdout partitions beyond READING the holdout meta-features that
  the pipeline already computes during its existing holdout evaluation. Do not trigger an extra
  holdout evaluation.
- Do NOT modify anything under `docs/handoff/`, `scripts/run_openml_benchmark.py`,
  `scripts/paired_arm_evaluation.py`, or `scripts/diagnose_layer2_optimism.py`.
- Guard the artifact size — if `meta_X` would exceed a few MB, save the summary statistics and
  column identities unconditionally and the full matrices behind a config flag.

## Acceptance

1. A test asserting that enabling instrumentation does not change the selected finalist or its
   score on a fixed fixture — **the no-behavioural-change property must be tested, not assumed.**
2. A test asserting the two matrices' column-identity lists are recorded and have equal length.
3. Full suite failing set unchanged at the 28-item baseline in `AUDIT_findings_from_antigravity.md`.

## What I will do with it

Run credit-g seed 42 (the run that collapses) and seed 43 (which does not, holdout 0.8181), then
diff the training and inference matrices column by column across both. Seed 43 acts as the control:
whatever differs on 42 but not on 43 is the mechanism. **That comparison is the deliverable — this
contract exists to make it possible.**
