# CORE_ARCHITECTURE_FROZEN — VIXANA Core V5.1

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED · 2026-10-30 · freeze record `core_v5_1_freeze.json` ·
selection evidence `V2_V5_COMPARISON.md`, `V5_1_ABLATIONS.md` · rules `core_foundation_preregistration.md`.

## What is frozen

`vixana_core_v5_1` with `{"schedule": "fair_share_capped", "extra_seeds": 2, "log_target": true, "repeat_cv": true}`,
all other `CoreV51Config` fields at code defaults. `research_core_v5_1.py` sha256
`286fb9b58d3515096d2726072a51c578d1aaa72cdf54b3a0b5a9d7fb3942432e` — identical to the source recorded in
every stage-2/3 receipt. Test file `tests/v6/test_research_core.py`: 31 passed on the frozen source.

Pipeline (one 120 s budget, 2 CPUs):

1. Positive regression targets with skew > 1 are modelled on log(y) (E7).
2. Five learners (linear, LightGBM, HistGradientBoosting, Extra Trees, CatBoost) run cheap-first; each gets
   an equal share of the remaining CV time; tree ensembles grow in warm-started chunks under a per-fit
   wall cap and keep partial models (E1').
3. A second 5-fold repetition per learner, best first, while budget remains (E5b).
4. Caruana ensemble selection on out-of-fold predictions.
5. Full-data refit of the members, with 2 extra seeds averaged per member when budget allows (E5).
6. Temperature scaling for log-loss tasks.

## Final dev comparison (`dev_v1`, 14 datasets × 5 folds, all 70 cells per system)

Mean held-out score per dataset (lower is better for log_loss and mae):

| Dataset | Metric | V1 | V2 @budget120 | V2 unrestricted | V5 | **V5.1** | AutoGluon | FLAML |
|---|---|---|---|---|---|---|---|---|
| dev_1067 | roc_auc | 0.8156 | 0.8407 | 0.8407 | 0.8402 | 0.8405 | 0.8367 | 0.8335 |
| dev_1464 | roc_auc | 0.7473 | 0.7519 | 0.7519 | 0.7545 | **0.7559** | 0.7421 | 0.7352 |
| dev_1489 | roc_auc | 0.9668 | 0.9687 | 0.9687 | 0.9688 | **0.9691** | 0.9658 | 0.9620 |
| dev_1494 | roc_auc | 0.9316 | 0.9399 | 0.9399 | 0.9389 | 0.9397 | 0.9369 | 0.9204 |
| dev_1497 | log_loss | 0.01145 | 0.00707 | 0.00707 | 0.00874 | 0.00838 | 0.00934 | 0.01307 |
| dev_182 | log_loss | 0.2270 | 0.2001 | 0.2001 | 0.2081 | 0.2032 | 0.2036 | 0.2267 |
| dev_188 | log_loss | 0.9531 | 0.7141 | 0.7141 | 0.7268 | 0.7248 | **0.6877** | 0.7712 |
| dev_23 | log_loss | **0.8987** | 0.9084 | 0.9084 | 0.9033 | 0.9056 | 0.8999 | 0.8999 |
| dev_41150 | roc_auc | 0.9801 | 0.9861 | **0.9865** | 0.9861 | 0.9859 | 0.9848 | 0.9850 |
| dev_44957 | mae | 1.0865 | 0.9927 | 0.9927 | 0.9750 | 0.9687 | 0.9384 | **0.9093** |
| dev_44959 | mae | 3.2825 | 2.6675 | 2.6675 | 2.6607 | 2.6339 | **2.3708** | 2.5916 |
| dev_44964 | mae | 4.9917 | 5.6672 | **4.9567** | 6.4913 | 4.9592 | 5.1838 | 5.4235 |
| dev_44979 | mae | 290.57 | 256.91 | 256.91 | 257.49 | **255.33** | 273.82 | 268.83 |
| dev_46931 | mae | 2581.3 | 1624.3 | 1624.3 | 1613.3 | 1588.9 | **1579.6** | 2525.1 |
| **Mean rank** (raw means) | | 5.86 | 3.07 | 3.43 | 3.86 | **2.71** | 3.86 | 5.21 |

| System | Wall median / mean / max (s) | Cells > 132 s | Peak RSS median / max (MiB) | Failed cells |
|---|---|---|---|---|
| V1 (`vixana_core`) | 12 / 39 / 277 | 5 | 294 / 952 | 0 |
| V2 @budget120 | 47 / 77 / 241 | 13 | 490 / 1379 | 0 |
| V2 unrestricted (`@strong_cv_ens`) | 45 / 118 / 607 | 24 | 383 / 1395 | 0 |
| V5 | 58 / 67 / 124 | 0 | 490 / 1269 | 0 |
| **V5.1** | 115 / 93 / 124 | **0** | 504 / 1105 | **0** |
| AutoGluon 1.4 best_quality | 142 / 170 / 542 | 68 | 1020 / 1163 | 2 (dev_44979) |
| FLAML 2.6 | 142 / 150 / 442 | 70 | 915 / 1476 | 0 |

Paired V5.1 comparisons (Wilcoxon over per-dataset relative differences; AutoGluon/FLAML and unrestricted
V2 under the lenient rule because they exceed the budget by design; JSON `v5_1_final_vs_*.json`):

| V5.1 vs | Classification better / median / p | Regression better / median / p |
|---|---|---|
| AutoGluon (lenient) | 7/9 · +0.30% · 0.36 | 2/5 · −0.59% · 1.00 |
| FLAML (lenient) | 8/9 · +2.1% · **0.012** | 3/5 · +5.0% · 0.44 |
| V1 (strict) | 8/9 · +1.2% · **0.020** | 5/5 · +12.1% · 0.062 |
| V2 @budget120 (strict) | 6/9 · +0.10% · 0.16 | 5/5 · +2.4% · 0.062 |
| V2 unrestricted (lenient) | 3/9 · −0.03% · 0.36 | 4/5 · +1.3% · 0.13 |
| V5 (strict) | 7/9 · +0.08% · 0.074 | 5/5 · +1.0% · 0.062 |

## Reading

- V5.1 has the best mean rank on the dev suite and, with V5, is the only system with no failed and no
  over-budget cell; its peak memory (max 1.1 GiB) is below V5, V2, AutoGluon and FLAML.
- Classification: ahead of AutoGluon on 7/9 and FLAML on 8/9 (significant against FLAML), while using
  less wall time than either. Unrestricted V2 is ahead on the three slow multiclass tasks only by
  running up to 5× over the budget.
- **Regression is the remaining gap:** AutoGluon leads on dev_44959 (−10%), dev_44957 (−3%) and dev_46931
  (−0.6%); FLAML leads on dev_44957. These are exactly the datasets where E6 (hyperparameter alternatives)
  gave +9.5% and +3.5% but was not added under the pre-registered rule. E6 is the first candidate for an
  untouched confirmation suite.
- With 5 regression datasets the smallest attainable Wilcoxon p is 0.0625, so no regression claim can
  reach p < 0.05 on this suite.

## Limitations

dev_v1 informed every design choice from V2 onward, E1' was post-hoc, and the passing candidates were
ranked on the same suite, so these numbers are optimistic. AutoGluon and FLAML are run at the same nominal
budget but spend 15–30 s more in framework overhead. Research isolation only; no production or Gate 6 claim.
B0 (credit-g, California, covertype) is run once with the frozen configuration as an adaptive comparison.
