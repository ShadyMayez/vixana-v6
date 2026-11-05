# B0 baseline (credit-g, california, covertype)

**Role:** DEVELOPMENT — early baseline

**Protocol:** See b0_protocol.json.

**Reports:** [`b0_v1_results.md`](../../docs/research/b0_v1_results.md)

**Datasets:** 3 (`datasets.json`; data files in `data/`: 1). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### B0, 10 folds (`b0_v1`)

**Average rank** over the 3 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_core_v5_5 | 1.33 | 0 | 322 |
| vixana_core_v5_2@frozen | 2.67 | 0 | 333 |
| tuned_rf | 3.33 | 0 | 231 |
| autogluon | 3.67 | 0 | 406 |
| flaml | 4.67 | 0 | 652 |
| vixana_core | 5.33 | 0 | 495 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core | autogluon | 3 | 1 | 2 | 0 | -2.89% | 1 |
| vixana_core | flaml | 3 | 1 | 2 | 0 | -0.31% | 1 |
| vixana_core | tuned_rf | 3 | 0 | 3 | 0 | -4.51% | 0.25 |
| vixana_core_v5_2@frozen | autogluon | 3 | 2 | 1 | 0 | +2.65% | 0.5 |
| vixana_core_v5_2@frozen | flaml | 3 | 3 | 0 | 0 | +7.45% | 0.25 |
| vixana_core_v5_2@frozen | tuned_rf | 3 | 2 | 1 | 0 | +0.87% | 0.75 |
| vixana_core_v5_5 | autogluon | 3 | 3 | 0 | 0 | +2.81% | 0.25 |
| vixana_core_v5_5 | flaml | 3 | 3 | 0 | 0 | +7.60% | 0.25 |
| vixana_core_v5_5 | tuned_rf | 3 | 2 | 1 | 0 | +1.30% | 0.5 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon | flaml | tuned_rf | vixana_core | vixana_core_v5_2@frozen | vixana_core_v5_5 |
|---|---|---|---|---|---|---|---|
| 43939 california_housing | mae | 29029 | 30533 | 31058 | 32457 | 28260 | **28214** |
| 1596 covertype | log_loss | 0.29065 | 0.17625 | **0.11465** | 0.16511 | 0.11605 | 0.1158 |
| 31 credit-g | roc_auc | 0.79881 | 0.77814 | 0.79074 | 0.77571 | 0.79762 | **0.80105** |

</details>
