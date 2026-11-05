# corpus_fe_v1 (12 UCI tables with dates or text)

**Role:** DEVELOPMENT of V5.7 preparation

**Protocol:** Seeded splits, 120 s, 2 CPUs, 4 GiB.

**Reports:** [`SESSION_REPORT_V5_7.md`](../../docs/research/SESSION_REPORT_V5_7.md)

**Datasets:** 12 (`datasets.json`; data files in `data/`: 12). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### V5.7 development, 120 s (`corpus_fe_v1`)

**Average rank** over the 1 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_core_v5_7@noprep | 1.00 | 0 | 147 |
| vixana_core_v5_5_1 | 2.00 | 3 | 88 |
| autogluon163 | 3.00 | 0 | 170 |
| vixana_core_v5_7 | 4.00 | 0 | 138 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_5_1 | autogluon163 | 2 | 1 | 0 | 1 | +0.10% | nan |
| vixana_core_v5_7 | autogluon163 | 12 | 9 | 3 | 0 | +15.34% | 0.0269 |
| vixana_core_v5_7@noprep | autogluon163 | 7 | 4 | 3 | 0 | +1.87% | 0.812 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | vixana_core_v5_5_1 | vixana_core_v5_7 | vixana_core_v5_7@noprep |
|---|---|---|---|---|---|
| 9000228 fe_228 | roc_auc | 0.52287 | – | **0.99734** | – |
| 9000275 fe_275 | mae | **20.18** | – | 21.007 | 21.043 |
| 9000331 fe_331 | roc_auc | 0.48992 | – | **0.91447** | – |
| 9000357 fe_357 | roc_auc | 0.99942 | – | **0.99969** | – |
| 9000359 fe_359 | log_loss | 1.0668 | 1.0668 | **0.19704** | – |
| 9000360 fe_360 | mae | 0.17499 | – | **0.16238** | 0.17884 |
| 9000374 fe_374 | mae | 34.584 | – | **30.381** | 32.035 |
| 9000432 fe_432 | mae | 140.54 | – | 114.49 | **114.29** |
| 9000461 fe_461 | mae | 0.90469 | 0.90285 | 0.9259 | **0.88776** |
| 9000492 fe_492 | mae | 1605.3 | – | **156.91** | 1326.2 |
| 9000560 fe_560 | mae | **86.001** | – | 97.301 | 103.83 |
| 9000911 fe_911 | roc_auc | 0.69766 | – | **0.82781** | – |

</details>
