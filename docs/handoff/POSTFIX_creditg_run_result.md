# Post-fix credit-g run: val UP, holdout DOWN — an overfitting signature

Run `openml_bench_1788826555/credit-g_seed42`, 2026-09-08, seed 42, with this session's
working-tree changes in place. Same three-way split (search 640 / confirmation 160 / holdout 200,
hash 89410198522d).

| | prior run (1788799609) | this run (1788826555) | delta |
|---|---|---|---|
| finalist | CatBoost | **Layer2_LogisticRegression** | — |
| val_score | 0.7375 | **0.7643** | **+0.0268** |
| touchless holdout roc_auc | 0.7837 | **0.7014** | **-0.0823** |
| confirmation | PASS | PASS | — |

## The pattern matters more than the magnitude

**Validation went up while holdout went down.** That is the textbook signature of overfitting the
selection metric, not a random swing: a random swing moves both together. The finalist is
`Layer2_LogisticRegression` — the Layer-2 stacking meta-learner added by the prior session — which
means the stack fits the search partition better and generalises worse.

This strengthens the case in `DEBT_one_se_selection_unwired.md`: selection is argmax on val_score,
so a meta-learner that inflates val is exactly what it will promote.

## What this does NOT establish

Per `P0_detection_floor_finding.md`, the single-split holdout MDE is +/-0.068. The observed
-0.0823 is only marginally outside it, on ONE seed. **This is suggestive, not conclusive**, and it
must not be reported as "the fixes cost 8 AUC points".

Confounded: three unmeasured live-path changes are present simultaneously —
1. Stage 1 now calls `fit()` instead of the bare global transform (target encoding is now active
   in the live path where it previously was NOT — the prior runs had zero `target_enc` columns);
2. the pruner now retains plan-requested features it previously dropped;
3. the prior session's Layer-2 stacking/calibration was already present in both runs.

Attribution across those three from one number is not possible.

## Next step (do not skip to conclusions)

Run Vixana as a fourth arm in `scripts/paired_arm_evaluation.py` across seeds 42-46, paired on
identical folds, and state the MDE. The paired MDE at 5 seeds was 0.0259 for the sklearn arms —
roughly 2.6x tighter than the single-split bound, and enough to resolve an effect of this size if
it is real.

Reference points on the identical seed-42 holdout, for scale:
- `RandomForestClassifier(n_estimators=300)` untuned: **0.8017**
- `HistGradientBoostingClassifier()` untuned: **0.7682**
- Vixana, this run: **0.7014**
