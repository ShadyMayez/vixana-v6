# Benchmark results — `b0_v1`

Execution class: `RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED`. Scores are recomputed by the independent scorer from saved held-out predictions. Failed cells count as missing and are listed.

## credit-g — roc_auc (higher is better)

| System | Folds scored | Mean | Std | Mean wall s | Max peak RSS MiB | Failures |
|---|---:|---:|---:|---:|---:|---|
| autogluon | 10/10 | 0.7988 | 0.0339 | 78.0 | 787 | — |
| flaml | 10/10 | 0.7781 | 0.0321 | 68.7 | 615 | — |
| tuned_rf | 10/10 | 0.7907 | 0.0388 | 27.4 | 221 | — |
| vixana_core | 10/10 | 0.7757 | 0.0457 | 11.1 | 288 | — |

Fold-level scores:

| System | f0 | f1 | f2 | f3 | f4 | f5 | f6 | f7 | f8 | f9 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| autogluon | 0.8586 | 0.7605 | 0.7548 | 0.7952 | 0.7838 | 0.8333 | 0.8195 | 0.8219 | 0.7686 | 0.7919 |
| flaml | 0.8167 | 0.741 | 0.759 | 0.781 | 0.7548 | 0.8043 | 0.7962 | 0.8243 | 0.7748 | 0.7295 |
| tuned_rf | 0.8624 | 0.7845 | 0.7495 | 0.77 | 0.7731 | 0.8324 | 0.8145 | 0.8129 | 0.7388 | 0.7693 |
| vixana_core | 0.8443 | 0.7348 | 0.7324 | 0.7657 | 0.7267 | 0.831 | 0.7905 | 0.8333 | 0.7543 | 0.7443 |

Budget, cost and model counts:

| System | Framework budget s | Max wall s | Wall ceiling s | Over ceiling | Mean CPU s | Models / fits |
|---|---:|---:|---:|---:|---:|---|
| autogluon | 60 | 89.2 | 600 | 0 | 116.4 | 7, 8 |
| flaml | 60 | 71.8 | 600 | 0 | nan | lgbm, rf, xgboost |
| tuned_rf | — | 35.6 | 600 | 0 | nan | 500 |
| vixana_core | — | 18.7 | 600 | 0 | nan | 17 |

Paired vs `vixana_core` (positive Δ = system better than vixana_core). Primary interval: Nadeau–Bengio corrected resampled t (accounts for overlapping CV training sets); the naive t interval and Wilcoxon p assume independent folds and are shown for reference only.

| System | Paired folds | Mean Δ | 95% CI corrected | 95% CI naive | Wins/Losses | Wilcoxon p (naive) |
|---|---:|---:|---:|---:|---:|---:|
| autogluon | 10 | +0.0231 | [+0.002247, +0.04394] | [+0.008746, +0.03744] | 9/1 | 0.006 |
| flaml | 10 | +0.002429 | [-0.01931, +0.02417] | [-0.01253, +0.01739] | 6/4 | 0.717 |
| tuned_rf | 10 | +0.01502 | [-0.009175, +0.03922] | [-0.001631, +0.03168] | 8/2 | 0.064 |

## covertype — log_loss (lower is better)

| System | Folds scored | Mean | Std | Mean wall s | Max peak RSS MiB | Failures |
|---|---:|---:|---:|---:|---:|---|
| autogluon | 10/10 | 0.2906 | 0.0565 | 994.3 | 4320 | — |
| flaml | 10/10 | 0.1763 | 0.0523 | 1756.0 | 2499 | — |
| tuned_rf | 10/10 | 0.1147 | 0.0113 | 338.3 | 2338 | — |
| vixana_core | 10/10 | 0.1651 | 0.0096 | 1428.3 | 4235 | — |

Fold-level scores:

| System | f0 | f1 | f2 | f3 | f4 | f5 | f6 | f7 | f8 | f9 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| autogluon | 0.287 | 0.3248 | 0.2845 | 0.3115 | 0.2893 | 0.3089 | 0.1363 | 0.3263 | 0.3167 | 0.3212 |
| flaml | 0.2159 | 0.1602 | 0.1583 | 0.09871 | 0.2285 | 0.2252 | 0.2077 | 0.1502 | 0.2262 | 0.09171 |
| tuned_rf | 0.1063 | 0.1037 | 0.1278 | 0.106 | 0.1292 | 0.1081 | 0.1057 | 0.127 | 0.1059 | 0.1266 |
| vixana_core | 0.1593 | 0.1759 | 0.1733 | 0.1711 | 0.1708 | 0.1642 | 0.1498 | 0.1537 | 0.1759 | 0.157 |

Budget, cost and model counts:

| System | Framework budget s | Max wall s | Wall ceiling s | Over ceiling | Mean CPU s | Models / fits |
|---|---:|---:|---:|---:|---:|---|
| autogluon | 900 | 1029.9 | 3600 | 0 | 3075.2 | 4, 5 |
| flaml | 900 | 3007.7 | 3600 | 0 | 5276.8 | catboost, lgbm, xgb_limitdepth, xgboost |
| tuned_rf | — | 461.4 | 3600 | 0 | 1107.0 | 100 |
| vixana_core | — | 2266.6 | 3600 | 0 | 2334.8 | 17 |

Paired vs `vixana_core` (positive Δ = system better than vixana_core). Primary interval: Nadeau–Bengio corrected resampled t (accounts for overlapping CV training sets); the naive t interval and Wilcoxon p assume independent folds and are shown for reference only.

| System | Paired folds | Mean Δ | 95% CI corrected | 95% CI naive | Wins/Losses | Wilcoxon p (naive) |
|---|---:|---:|---:|---:|---:|---:|
| autogluon | 10 | -0.1255 | [-0.1799, -0.07113] | [-0.163, -0.08809] | 1/9 | 0.004 |
| flaml | 10 | -0.01114 | [-0.06579, +0.04351] | [-0.04876, +0.02647] | 5/5 | 0.846 |
| tuned_rf | 10 | +0.05046 | [+0.03413, +0.06678] | [+0.03922, +0.06169] | 10/0 | 0.002 |

## california_housing — mae (lower is better)

| System | Folds scored | Mean | Std | Mean wall s | Max peak RSS MiB | Failures |
|---|---:|---:|---:|---:|---:|---|
| autogluon | 10/10 | 29028.6577 | 1197.8949 | 147.1 | 1404 | — |
| flaml | 10/10 | 30533.0497 | 501.7302 | 132.7 | 684 | — |
| tuned_rf | 10/10 | 31057.8445 | 693.6385 | 327.0 | 1005 | — |
| vixana_core | 10/10 | 32457.2829 | 747.3778 | 45.3 | 455 | — |

Fold-level scores:

| System | f0 | f1 | f2 | f3 | f4 | f5 | f6 | f7 | f8 | f9 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| autogluon | 2.794e+04 | 2.887e+04 | 2.867e+04 | 2.779e+04 | 2.891e+04 | 3.121e+04 | 2.959e+04 | 3.074e+04 | 2.898e+04 | 2.76e+04 |
| flaml | 2.985e+04 | 3.085e+04 | 3.095e+04 | 3.033e+04 | 2.997e+04 | 3.069e+04 | 3.15e+04 | 3.043e+04 | 3.01e+04 | 3.065e+04 |
| tuned_rf | 3.073e+04 | 3.175e+04 | 3.084e+04 | 3.036e+04 | 3.136e+04 | 3.178e+04 | 3.224e+04 | 3.032e+04 | 3.093e+04 | 3.026e+04 |
| vixana_core | 3.242e+04 | 3.281e+04 | 3.2e+04 | 3.15e+04 | 3.235e+04 | 3.374e+04 | 3.343e+04 | 3.182e+04 | 3.285e+04 | 3.167e+04 |

Budget, cost and model counts:

| System | Framework budget s | Max wall s | Wall ceiling s | Over ceiling | Mean CPU s | Models / fits |
|---|---:|---:|---:|---:|---:|---|
| autogluon | 120 | 165.4 | 900 | 0 | 253.1 | 3, 4, 5 |
| flaml | 120 | 140.1 | 900 | 0 | 195.9 | catboost, lgbm |
| tuned_rf | — | 678.7 | 900 | 0 | nan | 500 |
| vixana_core | — | 75.9 | 900 | 0 | nan | 17 |

Paired vs `vixana_core` (positive Δ = system better than vixana_core). Primary interval: Nadeau–Bengio corrected resampled t (accounts for overlapping CV training sets); the naive t interval and Wilcoxon p assume independent folds and are shown for reference only.

| System | Paired folds | Mean Δ | 95% CI corrected | 95% CI naive | Wins/Losses | Wilcoxon p (naive) |
|---|---:|---:|---:|---:|---:|---:|
| autogluon | 10 | +3429 | [+2416, +4442] | [+2731, +4126] | 10/0 | 0.002 |
| flaml | 10 | +1924 | [+1149, +2699] | [+1391, +2458] | 10/0 | 0.002 |
| tuned_rf | 10 | +1399 | [+1031, +1768] | [+1146, +1653] | 10/0 | 0.002 |

## Across tasks

Average rank per task (1 = best), computed on the folds every system scored in that task, and per-task relative improvement of the mean over the reference.

| System | Tasks ranked | Mean rank | Tasks better than ref (mean) | Median rel. gain vs ref | Mean wall s |
|---|---:|---:|---:|---:|---:|
| autogluon | 3 | 2.00 | 2/3 | +2.98% | 406.5 |
| flaml | 3 | 2.67 | 2/3 | +0.31% | 652.5 |
| tuned_rf | 3 | 2.00 | 3/3 | +4.31% | 230.9 |
| vixana_core | 3 | 3.33 | 0/3 | +0.00% | 494.9 |

