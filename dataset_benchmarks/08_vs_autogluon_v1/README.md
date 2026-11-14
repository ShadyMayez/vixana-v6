# vs_autogluon_v1 (70 unseen OpenML tasks, stages S → XL)

**Role:** UNSEEN — the large staged comparison (running)

**Protocol:** See the pre-registration (stage budgets).

**Reports:** [`vs_autogluon_v1_preregistration.md`](../../docs/research/vs_autogluon_v1_preregistration.md), [`VS_AUTOGLUON_LOG.md`](../../docs/research/VS_AUTOGLUON_LOG.md)

**Datasets:** 70 (`datasets.json`; data files in `data/`: 70). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### All stages so far (`vs_autogluon_v1`)

**Average rank** over the 20 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_g1_1 | 1.85 | 0 | 162 |
| autogluon163gpu | 2.33 | 0 | 52 |
| vixana_core_v5_7_1 | 2.58 | 0 | 131 |
| autogluon163 | 3.25 | 0 | 311 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_7_1 | autogluon163 | 20 | 14 | 4 | 2 | +1.63% | 0.0182 |
| vixana_core_v5_7_1 | autogluon163gpu | 20 | 7 | 10 | 3 | -0.07% | 0.329 |
| vixana_g1_1 | autogluon163 | 20 | 15 | 3 | 2 | +2.26% | 0.000534 |
| vixana_g1_1 | autogluon163gpu | 20 | 11 | 7 | 2 | +0.18% | 0.0599 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | autogluon163gpu | vixana_core_v5_7_1 | vixana_g1_1 |
|---|---|---|---|---|---|
| 1061 ar4 | roc_auc | 0.77533 | 0.76961 | 0.78486 | **0.78949** |
| 463 backache | roc_auc | 0.75269 | **0.77204** | **0.77204** | 0.76774 |
| 1121 badges2 | roc_auc | **1** | **1** | **1** | **1** |
| 434 benzo32 | mae | 0.15771 | 0.15622 | 0.15692 | **0.15513** |
| 25 colic | roc_auc | 0.92162 | 0.92207 | 0.92214 | **0.94338** |
| 987 collins | roc_auc | **1** | **1** | **1** | **1** |
| 46149 dataFTR | mae | – | – | 714.69 | **712.99** |
| 35 dermatology | log_loss | 0.10051 | **0.057524** | 0.066058 | 0.057702 |
| 676 disclosure_x_tampered | mae | 23773 | **23633** | 23892 | 23867 |
| 329 hayes-roth | log_loss | 0.29444 | 0.21187 | **0.21018** | 0.21113 |
| 49 heart-c | roc_auc | **0.94986** | 0.94012 | 0.92965 | 0.93182 |
| 47063 LimeSoda_B.204_dataset | mae | **0.18453** | 0.18765 | 0.18667 | 0.18761 |
| 230 machine_cpu | mae | 25.323 | 25.571 | 21.383 | **20.15** |
| 1442 MegaWatt1 | roc_auc | 0.67579 | 0.67101 | **0.70687** | 0.69554 |
| 46163 mgus | mae | 2347.4 | **2284.6** | 2299.7 | 2296.6 |
| 46981 regensburg_pediatric_appendi | log_loss | 0.18304 | 0.15681 | 0.15183 | **0.14971** |
| 1499 seeds | log_loss | 0.10606 | 0.10106 | 0.14186 | **0.091322** |
| 4153 Smartphone-Based_Recognition | log_loss | 0.069859 | 0.031358 | 0.046215 | **0.013183** |
| 505 tecator | mae | 0.73263 | 0.38656 | 0.55293 | **0.30358** |
| 40705 tokyo1 | roc_auc | 0.9835 | **0.98554** | 0.98416 | 0.98479 |
| 1508 user-knowledge | log_loss | 0.22113 | **0.18277** | 0.19768 | 0.18362 |

</details>
