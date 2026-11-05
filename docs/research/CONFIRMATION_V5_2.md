# Core V5.2 — sealed confirmation (corpus_v1)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Run once, 2026-10-31 07:05–14:24, after `core_v5_2_freeze.json`.
57 datasets never used in design (16 regression, 25 binary, 16 multiclass), seeded 3-fold, 2 CPUs,
4 GiB, no network, 120 s budget. 684 runs: V5.1 frozen, V5.2 frozen, AutoGluon 1.4.0 (best_quality,
dynamic stacking off), FLAML 2.6.0. Comparisons: `conf_v5_2_vs_{vixana_core_v5_1,autogluon,flaml}.json`.

## Budget discipline

| System | Runs over 132 s | Failed |
|---|---|---|
| V5.1 | 0 / 171 | 0 |
| V5.2 | 0 / 171 | 0 |
| AutoGluon | 163 / 171 (mean 133–212 s on regression) | 0 |
| FLAML | 171 / 171 | 1 unscored |

Because almost every external run overran, the strict rule (overruns count as failures) is not a
meaningful accuracy comparison against AutoGluon or FLAML. The lenient rule (their overruns accepted) is
the honest accuracy comparison and is used below. It favours them: they had 10–75% more time.

## Results (lenient rule; relative difference > 0 = V5.2 better)

| V5.2 vs | Regression | Binary | Multiclass |
|---|---|---|---|
| V5.1 | 12/16, median +0.22%, p = 0.016 | 15/25, median +0.02% | 10/16, median +0.01% |
| FLAML | 11/16, median +3.0% | 23/25, median +0.31% | 10/16, median +2.6% |
| AutoGluon | 8/16, median +0.29%, mean −8.8% | 18/25, median +0.04% | **5/16, median −10.4%** |

- **V5.1 → V5.2 is confirmed** on regression (p = 0.016); classification is better on 25/41 but not
  significant (p = 0.074). No dataset failed or overran.
- **FLAML is beaten** in every group.
- **AutoGluon:** binary is ours (18/25). Regression is even on counts, but AutoGluon wins big on
  fps_benchmark (−138%), naval_propulsion (−33%) and kin8nm (−15%), while we win big on
  video_transcoding (+35%), energy_efficiency (+8%) and Moneyball (+6%). **Multiclass log loss is
  AutoGluon's**: vowel −75%, mfeat-zernike −28%, optdigits −26%, jungle_chess −25%, car −22%,
  mfeat-pixel −21% (we win har +80%, maternal_health +6%).

## What the losses show

1. **AutoGluon wins with stacking.** On the multiclass datasets it wins, its chosen model is
   `WeightedEnsemble_L3` (a stacked layer above bagged models) in 5 of 6 cases. Our final model there
   is a weighted average of 2–3 first-level models.
2. **Medium data (8k–25k rows) starves V5.2.** On fps_benchmark, kin8nm, naval and cpu_activity, the
   five-family first pass uses the whole CV phase (about 4–6 s per fold per learner). CatBoost stops at
   140 iterations on fps_benchmark. **None** of the portfolio or A′ candidates run, so V5.2 equals V5.1
   there. Weak families (Extra Trees MAE 26.8 vs LightGBM 1.2 on fps_benchmark) get the same share as
   the strong ones.
3. Digit/shape multiclass data (optdigits, mfeat-*, vowel) is where smooth, distance-like models
   (k-NN, neural networks) are strong. AutoGluon includes them; our pool has only trees and linear models.

## Limitations

- Confirmation is now spent. Any V5.3 work must not be judged on it; a new sealed set is needed.
- AutoGluon/FLAML had more wall time than V5.2.
- Run-to-run timing variation is several percent on some datasets.
- Not production qualified; no Gate 6 claim.

## B0 (run once with frozen V5.2, 2026-10-31; adaptive comparison, 10 folds each)

| Task (metric) | V5.2 | AutoGluon | FLAML | Tuned RF | Vixana V1 |
|---|---|---|---|---|---|
| credit-g (ROC-AUC ↑, 60 s) | 0.7976 (61 s) | **0.7988** (78 s) | 0.7781 | 0.7907 | 0.7757 |
| california (MAE ↓, 120 s) | **28,260** (108 s) | 29,029 (147 s) | 30,533 | 31,058 | 32,457 |
| covertype (log loss ↓, 900 s) | 0.1161 (829 s) | 0.2906 (994 s) | 0.1763 | **0.1147** (338 s) | 0.1651 |

V5.2 ties AutoGluon on credit-g, beats it by 2.7% on california and by a wide margin on covertype, in
less time on all three. On covertype a plain tuned Random Forest is slightly better (0.1147).
