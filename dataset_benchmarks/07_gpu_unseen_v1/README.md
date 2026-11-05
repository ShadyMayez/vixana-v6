# gpu_unseen_v1 / gpu_local_v1 (12 of 29 unseen tasks run)

**Role:** UNSEEN — first GPU check (G1)

**Protocol:** Seeded 10-fold, fold 0, 300 s, 2 CPUs, 8 GiB, GTX 1650.

**Reports:** [`gpu_local_v1_preregistration.md`](../../docs/research/gpu_local_v1_preregistration.md), [`gpu_local_v1_results.md`](../../docs/research/gpu_local_v1_results.md)

**Datasets:** 12 (`datasets.json`; data files in `data/`: 12). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### G1, V5.7.1 and AutoGluon 1.6.3 (best, extreme), fold 0 (`gpu_unseen_v1`)

**Average rank** over the 12 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_g1 | 1.46 | 0 | 263 |
| vixana_core_v5_7_1 | 2.54 | 0 | 245 |
| autogluon163 | 2.67 | 0 | 311 |
| autogluon163gpu | 3.33 | 1 | 194 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_7_1 | autogluon163 | 12 | 6 | 3 | 3 | +0.06% | 0.496 |
| vixana_core_v5_7_1 | autogluon163gpu | 12 | 7 | 2 | 3 | +0.89% | 0.0391 |
| vixana_g1 | autogluon163 | 12 | 8 | 1 | 3 | +4.93% | 0.0195 |
| vixana_g1 | autogluon163gpu | 12 | 9 | 0 | 3 | +4.97% | 0.00391 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | autogluon163gpu | vixana_core_v5_7_1 | vixana_g1 |
|---|---|---|---|---|---|
| 44137 Ailerons | mae | 0.00010544 | 0.00018881 | 0.0001016 | **9.5782e-05** |
| 44055 analcatdata_supreme | mae | 0.014995 | 0.017898 | 0.015012 | **0.01355** |
| 1471 eeg-eye-state | roc_auc | 0.99394 | 0.99394 | 0.9972 | **0.9999** |
| 44157 eye_movements | roc_auc | 0.76288 | 0.83941 | 0.7729 | **0.90569** |
| 1476 gas-drift | log_loss | 0.031294 | 0.72249 | 0.014791 | **0.007058** |
| 451 irish | roc_auc | **1** | **1** | **1** | **1** |
| 40496 LED-display-domain-7digit | log_loss | **0.77021** | 0.80228 | 0.80407 | 0.80067 |
| 333 monks-problems-1 | roc_auc | **1** | **1** | **1** | **1** |
| 334 monks-problems-2 | roc_auc | **1** | **1** | **1** | **1** |
| 40536 SpeedDating | roc_auc | 0.85151 | 0.8403 | 0.85258 | **0.85746** |
| 377 synthetic_control | log_loss | 0.065014 | 0.10383 | 0.047487 | **1.6431e-10** |
| 44056 visualizing_soil | mae | 0.0028829 | 0.066244 | 0.0057803 | **0.0011561** |

</details>
