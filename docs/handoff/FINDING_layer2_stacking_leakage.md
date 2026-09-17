# ROOT CAUSE: Layer-2 stacking is evaluated without nesting

Derived 2026-09-08 from the post-Contract-A run `openml_bench_1788863925` (credit-g, seed 42).
**This supersedes both of my earlier hypotheses. Both were falsified by measurement.**

## Two falsified premises, reported as falsified

**Contract A premise — REFUTED by its own measurement.** I argued the unconditional
`avoid_families` blacklist forced the pipeline onto a fallback learner. Contract A landed and
worked mechanically: the blacklist shrank from all 7 families to
`["ExtraTrees","XGBoost","TabPFN"]`, leaving CatBoost, LightGBM, RandomForest and flaml available.
**The outcome did not change**: still `Layer2_LogisticRegression`, holdout 0.7094 (was 0.7014),
confusion matrix still degenerate `[[0,60],[0,140]]`. The blacklist was a real bug but NOT the cause.

**Contract B premise — REFUTED before dispatch.** Observed scores:

| candidate | val_score |
|---|---|
| flaml (best base) | 0.7438 (std 0.0249) |
| **Layer2_LogisticRegression** | **0.7644** |
| Layer2_RandomForest | 0.7508 |

L2's lead over the best base is 0.021. With SE = 0.0249/sqrt(5) ~ 0.011, that is **~1.9 SE** — it
SURVIVES a one-standard-error filter. Dispersion-aware selection would have chosen it too.
**Contract B should not be dispatched as-is.**

## The actual defect

`v5_pipeline.py:1676-1695`. The Layer-2 candidates ARE cross-validated over the fold ids:

```python
for f_id in unique_folds:
    train_idx = np.where(fold_ids != f_id)[0]
    model.fit(meta_X[train_idx], meta_y[train_idx])
    preds_va = model.predict_proba(meta_X[val_idx])
l2_score = metric(meta_y, oof_preds_l2)
```

That looks correct in isolation. It is not, because of what `meta_X` contains:
**`[X_raw || Layer-1 OOF predictions]`.**

Row *i*'s Layer-1 meta-feature was produced by an L1 model trained on every fold EXCEPT *i*'s —
a training set that **includes the L2 validation fold**. So when L2 trains on `train_idx`, those
rows' features already encode information about the `val_idx` labels.

This is the standard reason stacking requires **nested** cross-validation: L1 OOF generation must
sit inside the L2 evaluation split, not alongside it.

## Why this explains everything observed

- L2's CV score is optimistically biased -> it beats base models on a score that is not comparable
  to theirs (0.7644 vs 0.7438).
- Selection is a comparison between biased and unbiased scores, so L2 wins structurally, not by merit.
- The touchless holdout has no such leak, so the score collapses (0.7644 -> 0.7094).
- It explains the val-UP / holdout-DOWN signature recorded in `POSTFIX_creditg_run_result.md`,
  which no other hypothesis accounted for.
- It explains why seeds 44/45 (which chose Layer2_RandomForest, a lower-variance meta-learner)
  degraded less than seeds 42/46 (Layer2_LogisticRegression).

## What it does NOT explain

The degenerate confusion matrix `[[0,60],[0,140]]` is a decision-THRESHOLD artifact and is
logically separate — ROC-AUC is rank-based, and seed 42 still scored 0.7094 with every row
predicted class 1. Leakage explains the inflated selection; it does not by itself explain a
collapsed threshold. Treat that as a second, open defect.

## Status of landed work

Contract A stays. Blacklisting every tried family unconditionally was a genuine bug and its fix is
verified clean (1583 passed, failing set 28 = 28 byte-identical). It simply was not the cause.
