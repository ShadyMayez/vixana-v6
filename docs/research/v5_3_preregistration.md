# Core V5.3 — pre-registration

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-10-31, after the V5.2 confirmation
(`CONFIRMATION_V5_2.md`) and before any V5.3 code or result.

## Owner direction

"do v5.3 but only test it on the databases that we lose to autogluon … just autogluon vs v5.3 on the
datasets that autogluon wins only to save time".

## Evaluation set (fixed now)

The 26 corpus_v1 confirmation datasets where frozen V5.2 is worse than AutoGluon under the lenient rule
(`conf_v5_2_vs_autogluon.json`): 44992 307 44969 22 28 41027 40975 40979 1501 44980 14 18 46 44978 44972
46905 44981 44956 46916 46930 44967 40668 46929 40983 1461 1486 (9 regression, 11 multiclass,
6 binary). Same 3 folds, seeds, isolation and 120 s budget. AutoGluon's existing receipts are reused
(it is not rerun). V5.3 is compared only with AutoGluon, under the lenient rule, plus V5.3's own
budget discipline (no run over 132 s, no failure).

**Consequences, stated up front:** the confirmation split is now development data, so V5.3 has no
untouched test set. The set was chosen because V5.2 lost there, so part of any improvement is
regression to the mean, and V5.3 is never checked on the datasets V5.2 already wins. Before any
general claim, V5.3 needs a fresh sealed set and a check that it does not lose what V5.2 wins.

## Candidates (built on frozen V5.2; V5.2 code untouched; `research_core_v5_3.py`)

| ID | Evidence from the confirmation | Design (fixed now) |
|---|---|---|
| S | AutoGluon's winning model on 5/6 lost multiclass datasets is a stacked `WeightedEnsemble_L3` | After the extra candidates: second-level candidates trained on the out-of-fold predictions of the six best first-level candidates (log-probabilities for classification), with the same CV folds. `stack~lightgbm` uses original features plus those predictions; `stack~linear` uses the predictions only. Their test inputs are the first-level bagged test predictions, frozen at stacking time. They join ensemble selection like any candidate, so selection drops them where they do not help. Runs only with CV and only if the projected time fits before the refit reserve. |
| T | On 8k–25k-row datasets the five-family first pass takes the whole CV phase; boosters stop early (CatBoost 140 iterations on fps_benchmark) and no extra candidate runs | n > 5,000 rows: 3-fold CV instead of 5, and CV (not holdout) up to 100,000 rows. Portfolio items run only for families whose first-pass default is among the three best. |
| K | Lost datasets include digit/shape data (optdigits, mfeat-*, semeion, vowel) where distance-based models are strong | New `knn` family on the linear model's input view (median impute, standardize, one-hot): `knn` (10 neighbours, distance-weighted) and `knn#k30` (30 neighbours, uniform), as extra candidates after the first pass. Skipped when train rows × eval rows × features per fold exceeds 3·10¹⁰. |

## Procedure

1. Run V5.3 with S + T + K on the 26 datasets (78 runs).
2. Report V5.3 vs AutoGluon (lenient) per group: datasets won, median and mean relative difference.
3. Only if time allows and the owner asks: single-toggle runs to attribute the effect.

## Amendment 1 (2026-10-31, owner, before any V5.3 result)

The 26 datasets are the reference set for V5.3 development. V5.3 is compared with **AutoGluon and
frozen V5.2** on them (V5.2's confirmation receipts are reused; nothing is rerun). If V5.3 beats both,
it is run on the whole benchmark; if not, it is improved and re-run on these 26.

## Amendment 2 (2026-10-31, owner, before any V5.3 result)

Owner: "give it extra neural nets and deeper bagging and the permission to run over time … and give it
xgboost". Added toggles (fixed now):

| ID | Design |
|---|---|
| X | XGBoost candidate after the first pass: hist trees, native categoricals, learning rate 0.05, depth 6, subsample/colsample 0.8, λ 1, early stopping (50 rounds) on an inner 10% split, wall cap; objective = absolute error for MAE regression, else squared error / log loss. |
| N | RealMLP-TD neural network (pytabkit, CPU, no pretrained weights) for n ≤ 20,000 rows, epochs = clip(256·3000/n, 32, 256), numeric missing values median-filled; runs only if at least 25% of the budget is still free before its stop. |
| D | Deeper bagging: 8-fold CV for n ≤ 5,000; each final member averages its full-data refits with its bagged fold models. |
| O | Soft time limit: internal budget = 1.2 × framework budget (144 s for 120 s), about AutoGluon's median wall time on this corpus (it ran 133–212 s). Wall time is reported next to accuracy. |

**Runs on the 26 reference datasets:** `vixana_core_v5_3@max` (S T K X N D O, plus the V5.2
configuration) first; then `vixana_core_v5_3@full` (S T K only, 120 s strict) to separate the effect of
the extra time and models. Each is compared with AutoGluon and frozen V5.2 (lenient rule, wall time
reported).

## Amendment 3 (2026-10-31, before any V5.3 result on the 26 datasets)

Probe on four reference datasets at the real budget (144 s internal): the five-family first pass used the
whole CV phase, so XGBoost, the neural net, the portfolio and (on optdigits) stacking never ran. Added
**T2 `screen`** to `@max`: every default family plus X, N and K is first fit once on CV fold 0 (≤ 10,000
training rows; 25% of the budget shared equally); full CV then runs best-first by screening score, each
candidate taking at most half of the remaining CV phase (unused time passes on). Candidates that are not
reached are skipped. The rest of the pipeline (A′/portfolio for the top families, stacking, repeated CV,
refit, deep bagging) is unchanged. `@full` (S T K, 120 s) is unchanged.

## Amendment 4 (2026-10-31, before any 26-dataset V5.3 result)

Probes (fold 0 of vowel, kin8nm, optdigits, fps_benchmark; not part of the evaluation) showed RealMLP
cannot be wall-capped: one fit outlasted the CV phase and nothing else ran. **N is now a compact PyTorch
MLP** (`_TorchMLP`): the linear model's preprocessing, three SiLU layers of 256, dropout 0.1, AdamW
(lr 2e-3), batches of 256, inner 10% early stopping (patience 15, best epoch restored), wall cap checked
every epoch; the refit trains on all rows for the learned epoch count. Fixed: XGBoost now receives
categoricals with no training levels as numeric NaN (it raised on fps_benchmark). The 26-dataset run
uses `@max` only; `@full` is deferred.

## Result 1 and Amendment 5 (2026-10-31)

**`@max` on the 26 datasets** (`v5_3_max_vs_autogluon.json`, `v5_3_max_vs_vixana_core_v5_2.json`):
vs AutoGluon 7/26 won (V5.2: 0/26), median −2.5%; vs V5.2 19/26 won, median +1.1%; mean wall 144 s
vs AutoGluon 149 s; no failed run. Big gains over V5.2: vowel +62%, kin8nm +36%, optdigits +19%,
mfeat-zernike +17%, fps_benchmark +14%. Losses: connect-4 −29%, car −24%, red_wine −4.7%.

Diagnosis (fold 0 receipts and one offline LightGBM check):
- connect-4 (67k rows): 3-fold CV on all rows left LightGBM truncated (CV log loss 0.56 vs 0.37 on
  V5.2's holdout).
- car: the neural member, refit on all rows for a fixed epoch count, was over-confident (CV 0.044,
  test 0.032 vs V5.2 0.019).
- red_wine (1.6k rows): `stack~lightgbm` took weight 1.0 and overfit.
- fps_benchmark: LightGBM with squared-error loss reaches MAE 0.50 vs 0.78 with absolute-error loss
  (AutoGluon 0.37); the A′ squared-error candidates never ran because extras come after the screen.

**`@max2` = `@max` plus four fixes:** holdout above 30,000 rows again (`focus_cv_max_rows` 30,000); neural
members use their fold models, never a refit (`neural_bag_only`); `stack~lightgbm` only from 5,000 rows;
the A′ squared-error variants join the screen (`screen_surrogates`). Re-run on the same 26 datasets.

## Result 2 (2026-10-31): `@max2` on the 26 datasets

`v5_3_max2_vs_{autogluon,vixana_core_v5_2,vixana_core_v5_3_max}.json`. No failed run; mean wall 141 s
(AutoGluon 149 s).

| Group | vs AutoGluon won | median | vs V5.2 won | median |
|---|---|---|---|---|
| Regression (8) | 6 | +0.22% | 7 | +3.7% |
| Binary (7) | 3 | −0.05% | 4 | +0.03% |
| Multiclass (11) | 2 | −5.5% | 9 | +3.2% |
| All (26) | 11 | −0.11% | 20 | +1.4% |

fps_benchmark now beats AutoGluon (+12.6%; +63% over V5.2) and connect-4 recovered (+2.3% vs AutoGluon).
Still behind: car (−64%; absolute log-loss gap 0.02 on ~580 test rows), mfeat-pixel (−21%),
jungle_chess (−17%), red_wine (−13%), naval_propulsion (−10%). Multiclass log loss remains the main gap.

## Amendment 6 (2026-10-31, owner: "Multiclass round"; before any `@max3` result)

Evidence from the 33 multiclass `@max2` runs: XGBoost took about 18 s per run for 0.6 total ensemble
weight; Extra Trees earned 0; the neural net and `stack~linear` carried the most weight after LightGBM;
on average only 4.4 candidates finished full CV. `@max3` = `@max2` plus, for multiclass only (k ≥ 3):
- `multiclass_focus`: XGBoost, Extra Trees and Random Forest are left out; a second, wider neural
  member `mlp#wide` (512 units, dropout 0.2, lr 1e-3) joins the screen.
- `member_temperature`: for log loss, each member gets its own temperature on its OOF predictions before
  ensemble selection, and its test predictions get the same temperature; the ensemble temperature
  follows as before.
Binary and regression are unchanged by construction, so `@max3` runs only on the 11 multiclass datasets
and is compared with AutoGluon, V5.2 and `@max2` there.

## Result 3 (2026-10-31): `@max3` on the 11 multiclass datasets — not better than `@max2`

`v5_3_max3_vs_{autogluon,vixana_core_v5_2_frozen,vixana_core_v5_3_max2}.json`. vs `@max2`: 3/11 won,
median −0.49% (splice +5.2%, mfeat-fourier +5.1%; car −30%, vowel −8.2%, optdigits −3.7%). vs AutoGluon:
3/11, median −6.2% (`@max2`: 2/11, −5.5%). vs V5.2: 9/11, +6.8%. Mean wall 140 s (AutoGluon 152 s).
**Decision: `multiclass_focus` and `member_temperature` are not adopted; `@max2` remains the best V5.3.**

## Amendment 7 / Result 4 (2026-10-31): max4 research round — not run on the 26

Owner: "max4 … after a long search … build what max3 failed to do". Sources read: AutoGluon-Tabular
(multi-layer stacking, repeated k-fold bagging), TabRepo (zero-shot portfolios, greedy selection),
LightAutoML (two-level stacking used for multiclass only), TabArena (tuned+ensembled RealMLP/TabM ≥ GBDTs),
TabM (ICLR 2025, parameter-efficient MLP ensembles), RealMLP (NeurIPS 2024: robust scaling + smooth
clipping, scaling layer, AdamW β2 0.95), post-hoc ensembling literature (greedy selection strong for NLL).

Implemented (all default off): `_TorchMLP(style="tabm")` = RealMLP preprocessing, learnable scaling layer
(6× lr), TabM-mini members with per-member heads, mean-probability validation loss; `nn_holdout`
(one TabM fit on 80%, a single blend weight on the unseen 20%); `neural_members` (RealMLP/TabM net in the
CV'd neural slot).

Stand-alone fold-0 checks (one network, fit on the fold's training rows): TabM-style beat the plain MLP on
7/8 datasets, often by a wide margin (optdigits 0.082 → 0.041, car 0.050 → 0.015, semeion 0.41 → 0.23,
mfeat-pixel 0.171 → 0.095) but needs 30–60 s per fit on 2 CPUs (8 members; 4 members 18–43 s; 1 member
9–19 s with smaller gains).

Inside the 144 s pipeline (fold-0 probes on optdigits, mfeat-pixel, vowel, car) both integrations were worse
than `@max2`: `nn_holdout` 0.062/0.100/0.157/0.068 and `neural_members=1` 0.057/0.074/0.117/0.053 vs
`@max2` 0.047/0.075/0.065/0.041. The network's time starves the rest of the ensemble, and an 80% single fit
loses to cross-validated members. **Decision: max4 is not run on the 26; `@max2` remains the best V5.3.**

## Amendment 8 (2026-10-31, owner: "TabM-style … on bigger time budget … accuracy first, then time")

`@max4` = `@max2` + the TabM-style network (`neural_members` 8: RealMLP preprocessing, scaling layer, 8
TabM-mini members) in the neural slot, cross-validated **first** after the screen on its own 3-fold split
(`neural_folds` 3) with half of the remaining CV phase (`neural_priority` 0.5), and refit on all rows like
other members (`neural_bag_only` false; fold-0 probes showed the 3-fold bag alone loses too much data on
small sets). **Budget 300 s** (soft 360 s), label `corpus_v1_b300` (options `corpus_options_b300.json`).
On the same 26 datasets, at the same budget: `@max4`, `@max2` (to separate the budget effect from the
network) and AutoGluon (rerun at 300 s). Compared per group (regression, binary, multiclass) with the
lenient rule and wall time; the strict limit is 330 s.

## Amendment 9 (2026-10-31, owner, before any 300 s result)

"make sure we will not repeat the 26 again if vixana wins in this test only run them through the rest".
If `@max4` beats AutoGluon at 300 s on the 26 reference datasets, the full benchmark reuses the 26 results
from label `corpus_v1_b300` (same folds, seeds, budget) and runs only the other 31 confirmation
datasets (3 15 29 37 151 1050 1068 1475 1478 1480 1510 4538 23517 40670 40701 41021 44960 44974 44984 44989 44993 45012 46907 46908 46920 46922 46937 46938 46940 46941 46969) plus B0, under the same label and options. Final `@max4` uses the
max2 path for regression; the regression results on the 26 are therefore the `@max2` 300 s receipts. The
classification-only switch must leave classification runs identical to the ones measured here.

## Result 5 (2026-11-01): 300 s run on the 26 — max4 does not beat AutoGluon

`b300_max4_vs_autogluon.json`, `b300_max2_vs_autogluon.json`, `b300_max4_vs_max2.json` (label
`corpus_v1_b300`, 234 runs, no failures). Lenient rule, datasets won / median relative difference:

| Group | max4 vs AG | max2 vs AG | max4 vs max2 | AG 300 vs 120 s | max2 300 vs 120 s |
|---|---|---|---|---|---|
| Regression (8) | 3, −0.25% | 4, +0.02% | 2, −0.32% | 8, +1.0% | 7, +0.9% |
| Binary (7) | 1, −0.01% | 1, −0.01% | 2, −0.00% | 5, +0.02% | 5, +0.05% |
| Multiclass (11) | 2, −13.2% | 1, −12.2% | 7, +1.5% | 9, +5.8% | 9, +2.3% |
| All (26) | 6, −0.39% | 6, −0.55% | 11, −0.01% | 22, +0.7% | 21, +0.8% |

Mean wall: max4 337 s, max2 323 s, AutoGluon 342 s. At 120 s max2 beat AutoGluon on 11/26; at 300 s only
6/26, because AutoGluon gains more from the extra time on multiclass (vowel +27%, jungle_chess +24%,
optdigits +18%). The TabM network helps multiclass a little inside the pipeline (7/11 vs max2, +1.5%) and
hurts regression (2/8; kin8nm −25%), confirming classification-only use. Per Amendment 9 the full
benchmark is **not** run.
