# Core V5.2 — pre-registration

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-10-30 after owner approval ("Yes, set it up":
new design + confirmation collection, candidates A, B, C, F, starting with A and B), before any V5.2
code or result existed. Owner constraints: be generally better and best on the benchmark; no TabPFN or
other downloaded pretrained models; no heavy test runs during development (full tests and B0 run once,
at freeze).

## Why a new task collection

`dev_v1` (14 datasets) informed every choice from V2 to V5.1, so it cannot show general improvement.
V5.2 is designed on a new collection and confirmed on a sealed one.

## Corpus v1 (`tools/research/corpus.py`, manifest `corpus_v1.json`)

- Pool: OpenML-CTR23 (study 353, regression) ∪ TabArena-v0.1 (457) ∪ OpenML-CC18 (99): 158 datasets.
- Excluded: dev_v1 and B0 datasets, any dataset with the same (rows, features) or the same normalized
  name as a dev_v1/B0 dataset, cross-suite duplicates (lowest id kept; `wine_quality` ≡ `red_wine` +
  `white_wine`), fewer than 500 or more than 200,000 rows, more than 1,000 features or 20 M cells,
  more than 30 classes or a class with fewer than 15 rows.
- 115 eligible datasets. Within each group (regression, binary, multiclass) they are ordered by
  SHA-256(`vixana-corpus-v1/split/1`, id) and alternately assigned to **design** (58: 16 regression,
  25 binary, 17 multiclass) and **confirmation** (57: 16 / 25 / 16).
- Metrics: binary ROC-AUC (minority class positive), multiclass log loss, regression MAE. Seeded
  3-fold CV per dataset (FOLD_SEED 20261029). Same isolation, 2 CPUs, 4 GiB, 120 s budget, strict
  132 s rule and independent scorer as dev_v1.
- **Confirmation is sealed**: `corpus.py run --split confirmation` refuses to run until
  `core_v5_2_freeze.json` exists. It is run once, for V5.1, frozen V5.2, AutoGluon and FLAML.

## Reference

`vixana_core_v5_1@frozen` on the design split (174 cells).

## Candidates (each one toggle on the reference, design split only)

| ID | Hypothesis | Concrete design (fixed now) |
|---|---|---|
| A | Training gradient-boosted trees directly on MAE (sign gradients) learns poorly, most of all on small data; a smooth surrogate loss with MAE used only for early stopping and selection is better. | Regression with MAE: LightGBM `objective=l2, metric=l1`; CatBoost `loss_function=RMSE, eval_metric=MAE`; HistGradientBoosting `loss=squared_error, scoring=neg_mean_absolute_error`. Extra Trees and Ridge already use squared error. Other metrics unchanged. |
| B | One default per family under-uses the leftover budget; a portfolio of configurations learned on other datasets finds better and more diverse members (generalizes E6, which helped the two small regression datasets most). | See "Portfolio B" below. |
| C | Small datasets profit from more repeated CV (lower selection variance), large ones cannot afford it. | n ≤ 5,000 rows: up to 3 CV repetitions (instead of 2) while the budget allows; otherwise as reference. |
| F | Learners without native handling lose information on missing values and high-cardinality categoricals. | F1: missing-value indicator columns (for columns with any missing training value) for linear, Extra Trees and Random Forest inputs. F2: categorical columns with more than 32 levels get out-of-fold target encoding (5-fold, smoothing 10; mean for regression/binary, per-class frequency for multiclass) for non-CatBoost learners, replacing one-hot/ordinal codes. |

Stage 1 = A and B (separately, on the reference). Stage 2 = C and F on the best stage-1 result.
Accepted toggles are combined once and the combination is checked on the full design split.

### Portfolio B

1. Search space per family (seeded draws, 16 configurations each, plus the reference default):
   LightGBM (learning rate 0.01–0.1 log, leaves 8–256 log, min child 2–100 log, colsample 0.4–1,
   bagging fraction 0.5–1, λ 1e-3–10 log, extra_trees on/off); CatBoost (learning rate 0.02–0.15 log,
   depth 4–9, l2_leaf_reg 1–10 log, rsm 0.5–1); HistGradientBoosting (learning rate 0.02–0.2 log,
   leaves 8–128 log, min leaf 2–64 log, l2 1e-3–10 log, max_features 0.5–1); Extra Trees and a new
   Random Forest family (max_features {sqrt, 0.2, 0.4, 0.6, 0.8, 1.0}, min leaf {1, 2, 4, 8});
   linear (C or 1/alpha 1e-3–1e3 log, 4 configurations).
2. Meta-evaluation on the design split only: every configuration is fit once per design dataset on the
   fold-0 training rows (an inner seeded 80/20 split, training rows capped at 20,000, a 30 s wall cap),
   scored on the inner 20%. No outer held-out rows are used.
3. Portfolio construction (greedy forward selection, size 12): start from the five reference defaults;
   repeatedly add the configuration that most reduces the mean over datasets of the normalized error of
   the best configuration in the set (normalized per dataset to [0, 1] between the best and the median
   configuration).
4. **Leave-one-dataset-out**: the portfolio used on design dataset d is built without d's meta-results,
   so the design evaluation of B is not in-sample. The final portfolio (all design datasets) is what is
   frozen and run on the confirmation split.
5. Runtime: after the reference first pass, portfolio configurations run in portfolio order while the
   budget allows after reserving refit time (the E6 mechanism with the learned list), and join ensemble
   selection, repeated CV and refit like any other candidate.

## Retention rule (strict rule, design split)

All must hold: median relative difference > 0 over affected datasets; better on a strict majority of
affected datasets; no dataset worse by more than 1% relative with its NB interval excluding zero; no new
failed or over-budget cells; mean wall increase ≤ 30%. Results are also reported per group (regression,
binary, multiclass); a candidate that helps one group and hurts another beyond the 1% rule is rejected.

## Final evaluation

1. Confirmation split, once: V5.1 frozen, V5.2 frozen, AutoGluon (amended B0 configuration), FLAML;
   paired per-group tests (Wilcoxon), budget-strict for Vixana and lenient for the external frameworks,
   as on dev_v1.
2. B0 once with frozen V5.2 (adaptive comparison).
3. Full tests once, at freeze.

## Amendment 1 (2026-10-30, after the stage-1 A result, before any A′ code or result)

**A result: rejected.** On the 16 regression design datasets it was better on 12, median +1.45%,
wall −1%, no new failed or over-budget cells. But solar_flare (83% zero targets) was −40.7% with its
interval excluding zero, and forest_fires (48% zeros) was −46.1%. Mechanism: squared error estimates
the conditional mean, while MAE needs the conditional median. On zero-inflated or heavy-tailed targets
these differ, so a fixed loss swap cannot be correct in general. (`v5_2_stage1_a.json`)

**A′ (new candidate, stage 1): let validation choose the loss.** The MAE-objective defaults stay. For
regression scored by MAE, three surrogate-loss variants (`lightgbm~l2`, `catboost~l2`,
`hist_gradient_boosting~l2`, same settings as A) are added as extra candidates. They run right after
the first pass, before any portfolio item, with the same budget guard as B. Ensemble selection by MAE
decides whether each one is used. Other metrics are unchanged.
Toggle: `surrogate_candidates`. A′ is judged against the reference with the same retention rule.

**Portfolio B, as built** (`v5_2_portfolio.json`, before any B run): 58 design meta-files, 51 of 5,162
fits failed, all from HistGradientBoosting on three datasets with a categorical over 255 levels (the
same failure the reference default has; failures count as normalized error 1). The final portfolio
holds LightGBM 4, CatBoost 4, HGB 3 and Extra Trees 1 configurations. Mean normalized best-of-set
error falls from 0.300 (defaults only) to 0.046 in-sample. There are 25 distinct LODO portfolios.

## Amendment 2 (2026-10-31, after stage-1 A′ and B results, before any C or F result)

**Stage 1 results** (strict rule, vs `vixana_core_v5_1@frozen`, design split):

| Candidate | Affected | Better | Median | Worst (CI excl. 0) | New fail/over | Wall | Decision |
|---|---|---|---|---|---|---|---|
| A′ (`v5_2_stage1_a2.json`) | 14 regression | 9 | +0.18% | none | 0 | +9% | retained |
| B (`v5_2_stage1_b.json`) | 56 | 36 | +0.01% | none | 0 | +22% | retained |

B per group: regression 13/16 better (median +0.14%, Wilcoxon p = 0.013); binary 15/25 (median
+0.007%); multiclass 8/17 (median 0.000%, mean +6.1%, letter +52%, SDSS17 +39%). No group is hurt
beyond the 1% rule.

**Stage 2 base = B** (the best stage-1 result: larger, broader effect). C and F are each tested on B,
against B. A′ joins in the single final combination check.

**F, as implemented before any F result** (`feature_prep` toggle): fit on each training set only (each
CV fold, each refit). F1: one 0/1 indicator column per column with a missing training value, for
linear, Extra Trees and Random Forest. F2: every categorical with more than 32 training levels is
replaced, for all learners except CatBoost, by smoothed target-mean columns (smoothing 10; the
regression target on its fitting scale, P(class 1) for binary, one column per class for multiclass).
The training rows get 5-fold out-of-fold values; held-out rows get the full-training mapping; unseen
or missing levels get the prior. This also removes the HistGradientBoosting failure on categoricals
with more than 255 levels.

## Amendment 3 (2026-10-31, after the stage-2 results, before any F′ code or result)

**Stage 2 results** (strict rule, vs B, affected datasets only):

| Candidate | Affected | Better | Median | Worst (CI excl. 0) | Wall | Decision |
|---|---|---|---|---|---|---|
| C (`v5_2_stage2_b_c.json`) | 34 | 16 | −0.001% | none (1468 −15%, MiceProtein −18%, CIs incl. 0) | +3% | rejected |
| F (`v5_2_stage2_b_f.json`) | 14 | 6 | −0.03% | none | +1% | rejected |

F's only large effect is SDSS17 (+14%), where HistGradientBoosting no longer crashes on a categorical
with more than 255 levels. Elsewhere, replacing LightGBM/HGB native categorical handling with target
encoding is neutral to slightly harmful (−1.2% to −2.4% on three datasets).

**F′ (robustness fix, not tuning):** only HistGradientBoosting inputs, and only categoricals with more
than 255 training levels (the case where the learner raises and the candidate is lost), get the F2
target encoding. Nothing else changes. Toggle `hgb_target_encoding`. It affects only the design datasets
where the HGB default fails (Food_Delivery_Time 46928, SDSS17 46955, 46939). F′ is judged on those
three with the same rule, against B + A′.

**Final combination check**, run once on the full design split:
`vixana_core_v5_2@b_a2` (B + A′) on the 16 regression datasets (A′ is inactive elsewhere, so B + A′ =
B there), and `vixana_core_v5_2@final` (B + A′ + F′) on all 58. Reported: B + A′ vs B (A′ inside the
combination), final vs B + A′ on the F′ datasets, and final vs `vixana_core_v5_1@frozen` (overall and
per group). If F′ fails its rule, the frozen V5.2 is B + A′.

## Amendment 4 (2026-10-31): final combination results (design split)

| Check | Affected | Better | Median | Worst (CI excl. 0) | New fail/over | Wall | Decision |
|---|---|---|---|---|---|---|---|
| A′ inside B (B+A′ vs B, `v5_2_final_ba2_vs_b.json`) | 14 | 9 | +0.11% | none | 0 | +1% | retained |
| F′ on its datasets (final vs B+A′/B) | 3 | 3 | +0.15% | none | 0 | 0% | retained (46928 +0.15%, 46955 +8.9%, 46939 +0.07%) |
| **Final (B+A′+F′) vs V5.1** (`v5_2_final_vs_v5_1.json`) | 56 | 38 | +0.07% | none | 0 | +22% | **retained** |

Final vs V5.1 per group: regression 12/16 better (median +0.57%, Wilcoxon p = 0.013); binary 15/25
(median +0.008%); multiclass 11/17 (median +0.12%, mean +7.2%); classification overall p = 0.034.

**Noise note.** Configurations that are identical on a dataset still differ between runs because what
fits inside the 120 s budget depends on timing: letter (where neither A′ nor F′ applies) differs by
+14.8% between the B and final runs, socmob by ±4%. Single-dataset differences below a few percent
are within run-to-run variation; the decisions above rest on counts, medians and paired tests.

**V5.2 = B + A′ + F′** (`vixana_core_v5_2@final`). Rejected: A, C, F.
