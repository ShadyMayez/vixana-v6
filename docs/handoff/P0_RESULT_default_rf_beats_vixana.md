# P0 RESULT: a default RandomForest beats Vixana on credit-g, and clears the 0.80 target

Derived 2026-09-08. Identical production partitions (`generate_three_way_split`,
search 640 / confirmation 160 / holdout 200), arms trained on the search partition and
scored on the touchless holdout. No feature engineering, no agents, no research, no tuning.

## Seed 42 — the seed every credit-g claim in this project has used

| arm | holdout roc_auc |
|---|---|
| `RandomForestClassifier(n_estimators=300)` | **0.8017** |
| Vixana full agent pipeline (openml_bench_1788799609) | 0.7837 |
| `HistGradientBoostingClassifier()` | 0.7682 |
| `LogisticRegression()` | 0.7420 |

**A three-line default RandomForest scores 0.8017 — above the 0.80 target the project has been
trying to reach, and above the full pipeline's 0.7837, on the identical holdout.**

## Across 5 seeds (42-46)

| arm | mean | sd |
|---|---|---|
| random_forest_default | 0.8091 | 0.0173 |
| hist_gbdt_default | 0.7911 | 0.0315 |
| logistic_regression | 0.7314 | 0.0197 |

Per-seed GBDT range: 0.7475 (seed 45) .. 0.8190 (seed 43). **The same model, same code, swings
0.07 AUC across seeds** — wider than every effect the project has been engineering for.

## Paired MDE

Pairing on identical folds cut the MDE from +/-0.0682 (single-split bootstrap) to **0.0259**
(paired, 5 seeds) — a 2.6x gain, and the reason pairing is mandatory here.

| comparison | paired diff | MDE (95%/80%) | verdict |
|---|---|---|---|
| random_forest vs hist_gbdt | +0.0180 | 0.0259 | below MDE — cannot decide |
| logistic_regression vs hist_gbdt | -0.0597 | 0.0497 | RESOLVABLE |

## What this does and does not establish

**Does:** the 0.80 target on credit-g is reachable by an untuned baseline, so "break 0.80" was
never evidence of pipeline quality. Single-seed credit-g holdout numbers cannot support any
accuracy claim — seed noise (sd 0.017-0.032) exceeds the effects being chased (~0.016).

**Does NOT:** show the pipeline adds nothing. Vixana was not re-run under this harness; its 0.7837
is read from a prior artifact and predates the current working-tree fixes. Claiming "the pipeline
is worse than a RandomForest" from one seed would repeat exactly the error this document exists to
correct.

## Required next step

Run Vixana itself as a fourth arm inside `scripts/paired_arm_evaluation.py` across the same seeds,
so it is compared pairwise on identical folds rather than against a remembered number. Until then
no credit-g accuracy claim should be promoted in either direction.

Caveats: arms train on the search partition only; if Vixana's finalist trains on search+confirmation
the comparison is slightly unfair to the baselines. Categorical encoding is ordinal (suits trees,
handicaps logistic regression). TabPFN arm remains blocked on `TABPFN_TOKEN` license acceptance.
