# Development suite dev_v1

**Role:** DEVELOPMENT — Vixana was designed on these datasets; not evidence

**Protocol:** Seeded 5-fold splits of 14 OpenML datasets; budgets per section.

**Reports:** [`V2_V5_COMPARISON.md`](../../docs/research/V2_V5_COMPARISON.md), [`V5_1_ABLATIONS.md`](../../docs/research/V5_1_ABLATIONS.md), [`G1_V5_7_1_RESULTS.md`](../../docs/research/G1_V5_7_1_RESULTS.md)

**Datasets:** 14 (`datasets.json`; data files in `data/`: 14). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### Core versions V1 → V5.1 (5-fold, various budgets) (`dev_v1`)

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core | autogluon | 14 | 4 | 10 | 0 | -4.14% | 0.0166 |
| vixana_core | flaml | 14 | 6 | 8 | 0 | -0.30% | 0.326 |
| vixana_core@nofs | autogluon | 14 | 3 | 11 | 0 | -3.41% | 0.00854 |
| vixana_core@nofs | flaml | 14 | 5 | 9 | 0 | -0.39% | 0.358 |
| vixana_core_v2@budget120 | autogluon | 14 | 8 | 6 | 0 | +0.22% | 0.808 |
| vixana_core_v2@budget120 | flaml | 14 | 10 | 4 | 0 | +1.49% | 0.194 |
| vixana_core_v2@strong_cv | autogluon | 14 | 6 | 8 | 0 | -0.50% | 0.463 |
| vixana_core_v2@strong_cv | flaml | 14 | 10 | 4 | 0 | +1.43% | 0.135 |
| vixana_core_v2@strong_cv_ens | autogluon | 14 | 9 | 5 | 0 | +0.31% | 0.715 |
| vixana_core_v2@strong_cv_ens | flaml | 14 | 11 | 3 | 0 | +2.19% | 0.058 |
| vixana_core_v2@strong_holdout | autogluon | 14 | 5 | 9 | 0 | -1.51% | 0.0676 |
| vixana_core_v2@strong_holdout | flaml | 14 | 10 | 4 | 0 | +0.73% | 0.296 |
| vixana_core_v2@v1learners_holdout | autogluon | 14 | 3 | 11 | 0 | -3.84% | 0.00854 |
| vixana_core_v2@v1learners_holdout | flaml | 14 | 5 | 9 | 0 | -1.14% | 0.241 |
| vixana_core_v3 | autogluon | 14 | 8 | 6 | 0 | +0.11% | 0.808 |
| vixana_core_v3 | flaml | 14 | 10 | 4 | 0 | +0.94% | 0.119 |
| vixana_core_v3@nobag | autogluon | 1 | 0 | 1 | 0 | -4.21% | nan |
| vixana_core_v3@nobag | flaml | 1 | 0 | 1 | 0 | -3.31% | nan |
| vixana_core_v3@nostack | autogluon | 1 | 0 | 1 | 0 | -1.18% | nan |
| vixana_core_v3@nostack | flaml | 1 | 0 | 1 | 0 | -0.24% | nan |
| vixana_core_v3@onefamily | autogluon | 1 | 0 | 1 | 0 | -1.18% | nan |
| vixana_core_v3@onefamily | flaml | 1 | 0 | 1 | 0 | -0.25% | nan |
| vixana_core_v4 | autogluon | 14 | 5 | 9 | 0 | -0.44% | 0.326 |
| vixana_core_v4 | flaml | 14 | 10 | 4 | 0 | +0.73% | 0.135 |
| vixana_core_v4@nomlp | autogluon | 14 | 7 | 7 | 0 | -0.20% | 0.542 |
| vixana_core_v4@nomlp | flaml | 14 | 10 | 4 | 0 | +0.97% | 0.0785 |
| vixana_core_v4@nostack | autogluon | 14 | 4 | 10 | 0 | -0.98% | 0.119 |
| vixana_core_v4@nostack | flaml | 14 | 10 | 4 | 0 | +0.91% | 0.119 |
| vixana_core_v5 | autogluon | 14 | 7 | 7 | 0 | -0.12% | 0.463 |
| vixana_core_v5 | flaml | 14 | 10 | 4 | 0 | +1.41% | 0.194 |
| vixana_core_v5@bag | autogluon | 14 | 8 | 6 | 0 | +0.06% | 0.358 |
| vixana_core_v5@bag | flaml | 14 | 11 | 3 | 0 | +1.29% | 0.241 |
| vixana_core_v5@nolgb | autogluon | 14 | 7 | 7 | 0 | -0.23% | 0.391 |
| vixana_core_v5@nolgb | flaml | 14 | 10 | 4 | 0 | +1.41% | 0.194 |
| vixana_core_v5_1@e1 | autogluon | 14 | 7 | 7 | 0 | -0.14% | 0.268 |
| vixana_core_v5_1@e1 | flaml | 14 | 9 | 5 | 0 | +0.76% | 0.502 |
| vixana_core_v5_1@e1p | autogluon | 14 | 8 | 6 | 0 | +0.16% | 0.903 |
| vixana_core_v5_1@e1p | flaml | 14 | 11 | 3 | 0 | +2.32% | 0.0295 |
| vixana_core_v5_1@r1e2 | autogluon | 14 | 8 | 6 | 0 | +0.13% | 0.952 |
| vixana_core_v5_1@r1e2 | flaml | 14 | 11 | 3 | 0 | +2.21% | 0.0353 |
| vixana_core_v5_1@r1e3 | autogluon | 14 | 9 | 5 | 0 | +0.13% | 1 |
| vixana_core_v5_1@r1e3 | flaml | 14 | 12 | 2 | 0 | +2.36% | 0.0676 |
| vixana_core_v5_1@r1e4 | autogluon | 14 | 8 | 6 | 0 | +0.16% | 1 |
| vixana_core_v5_1@r1e4 | flaml | 14 | 11 | 3 | 0 | +2.32% | 0.0353 |
| vixana_core_v5_1@r1e5 | autogluon | 14 | 9 | 5 | 0 | +0.17% | 0.715 |
| vixana_core_v5_1@r1e5 | flaml | 14 | 11 | 3 | 0 | +2.38% | 0.0245 |
| vixana_core_v5_1@r1e5b | autogluon | 14 | 8 | 6 | 0 | +0.19% | 1 |
| vixana_core_v5_1@r1e5b | flaml | 14 | 11 | 3 | 0 | +2.44% | 0.0419 |
| vixana_core_v5_1@r1e6 | autogluon | 14 | 9 | 5 | 0 | +0.17% | 0.542 |
| vixana_core_v5_1@r1e6 | flaml | 14 | 13 | 1 | 0 | +2.49% | 0.000366 |
| vixana_core_v5_1@r1e7 | autogluon | 5 | 2 | 3 | 0 | -1.48% | 1 |
| vixana_core_v5_1@r1e7 | flaml | 5 | 3 | 2 | 0 | +5.17% | 0.438 |
| vixana_core_v5_1@r2 | autogluon | 14 | 9 | 5 | 0 | +0.17% | 0.715 |
| vixana_core_v5_1@r2 | flaml | 14 | 11 | 3 | 0 | +2.38% | 0.0245 |
| vixana_core_v5_1@r2e5b | autogluon | 14 | 9 | 5 | 0 | +0.25% | 0.761 |
| vixana_core_v5_1@r2e5b | flaml | 14 | 11 | 3 | 0 | +2.46% | 0.0245 |
| vixana_core_v5_1@r2e6 | autogluon | 14 | 10 | 4 | 0 | +0.23% | 0.358 |
| vixana_core_v5_1@r2e6 | flaml | 14 | 13 | 1 | 0 | +3.10% | 0.000366 |
| vixana_core_v5_1@ref | autogluon | 14 | 7 | 7 | 0 | -0.12% | 0.463 |
| vixana_core_v5_1@ref | flaml | 14 | 10 | 4 | 0 | +1.41% | 0.194 |

### G1 GPU settings test (600 s, 2 CPUs, GTX 1650) (`g1_dev_v1`)

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_g1@full | vixana_g1@kumo | 13 | 9 | 4 | 0 | +0.09% | 0.376 |
| vixana_g1@full | vixana_g1@nokumo | 8 | 6 | 2 | 0 | +0.19% | 0.312 |
| vixana_g1@full | vixana_g1@off | 13 | 9 | 4 | 0 | +0.54% | 0.0479 |
| vixana_g1@kumo | vixana_g1@nokumo | 8 | 5 | 3 | 0 | +0.42% | 0.195 |
| vixana_g1@kumo | vixana_g1@off | 13 | 10 | 3 | 0 | +0.81% | 0.0266 |
| vixana_g1@nokumo | vixana_g1@off | 8 | 4 | 4 | 0 | -0.05% | 0.945 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | vixana_g1@full | vixana_g1@kumo | vixana_g1@nokumo | vixana_g1@off |
|---|---|---|---|---|---|
| 44957 airfoil_self_noise | mae | **0.55379** | 0.55777 | – | 0.86363 |
| 1464 blood-transfusion-service-ce | roc_auc | 0.73776 | 0.74031 | 0.73483 | **0.74555** |
| 23 cmc | log_loss | **0.88168** | 0.88222 | 0.88208 | 0.88648 |
| 44959 concrete_compressive_strengt | mae | **1.9568** | 1.9763 | – | 2.459 |
| 44979 diamonds | mae | 247.1 | **247.1** | – | 252.92 |
| 188 eucalyptus | log_loss | **0.58296** | 0.58471 | 0.58884 | 0.58573 |
| 46931 healthcare_insurance_expense | mae | **1228.3** | 1229.4 | – | 1487.6 |
| 1067 kc1 | roc_auc | 0.84429 | 0.83871 | 0.84246 | **0.84582** |
| 1489 phoneme | roc_auc | **0.98075** | 0.98053 | 0.97918 | 0.97586 |
| 1494 qsar-biodeg | roc_auc | 0.9338 | 0.9323 | **0.93512** | 0.93395 |
| 182 satimage | log_loss | **0.13941** | 0.14023 | 0.14266 | 0.14577 |
| 44964 superconductivity | mae | 4.7806 | **4.7408** | – | 4.9673 |
| 1497 wall-robot-navigation | log_loss | 0.0065237 | **0.0062715** | 0.0063365 | 0.0063229 |

</details>

### G1 fast versions (150 s; incomplete, stopped) (`g1_dev_fast`)

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_g1@fast | vixana_g1@fast_kumo | 2 | 2 | 0 | 0 | +0.18% | 0.5 |
| vixana_g1@fast | vixana_g1@fast_off | 2 | 1 | 1 | 0 | +0.26% | 1 |
| vixana_g1@fast | vixana_g1@lite | 2 | 1 | 1 | 0 | +0.27% | 1 |
| vixana_g1@fast | vixana_g1@lite_kumo | 2 | 1 | 1 | 0 | -0.06% | 1 |
| vixana_g1@fast_kumo | vixana_g1@fast_off | 6 | 4 | 2 | 0 | +0.42% | 0.562 |
| vixana_g1@fast_kumo | vixana_g1@lite | 2 | 1 | 1 | 0 | +0.09% | 1 |
| vixana_g1@fast_kumo | vixana_g1@lite_kumo | 5 | 0 | 4 | 1 | -0.02% | 0.125 |
| vixana_g1@fast_off | vixana_g1@lite | 2 | 1 | 1 | 0 | +0.01% | 1 |
| vixana_g1@fast_off | vixana_g1@lite_kumo | 5 | 2 | 3 | 0 | -0.48% | 0.625 |
| vixana_g1@lite | vixana_g1@lite_kumo | 2 | 1 | 1 | 0 | -0.33% | 1 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | vixana_g1@fast | vixana_g1@fast_kumo | vixana_g1@fast_off | vixana_g1@lite | vixana_g1@lite_kumo |
|---|---|---|---|---|---|---|
| 44957 airfoil_self_noise | mae | – | – | **0.88961** | – | – |
| 1464 blood-transfusion-service-ce | roc_auc | 0.74129 | 0.74007 | 0.73727 | 0.73654 | **0.7436** |
| 23 cmc | log_loss | – | 0.8823 | 0.88639 | – | **0.88212** |
| 44959 concrete_compressive_strengt | mae | – | – | **2.472** | – | – |
| 44979 diamonds | mae | – | – | **256.74** | – | – |
| 188 eucalyptus | log_loss | – | **0.58198** | 0.58497 | – | – |
| 46931 healthcare_insurance_expense | mae | – | – | **1484.6** | – | – |
| 1067 kc1 | roc_auc | – | 0.83871 | **0.84582** | – | 0.84119 |
| 1489 phoneme | roc_auc | – | **0.98053** | 0.97581 | – | **0.98053** |
| 1494 qsar-biodeg | roc_auc | 0.93415 | 0.9323 | 0.9343 | **0.93511** | 0.93245 |
| 182 satimage | log_loss | – | – | **0.1477** | – | – |
| 44964 superconductivity | mae | – | – | **4.9625** | – | – |
| 1497 wall-robot-navigation | log_loss | – | – | **0.007887** | – | – |

</details>

### V5.7.1 small-data test (training rows cut to 50/200; 60 s) (`small_dev_v1`)

**Average rank** over the 8 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_core_v5_7 | 2.75 | 0 | 52 |
| vixana_core_v5_7_1@p1 | 2.88 | 0 | 53 |
| autogluon163 | 3.00 | 0 | 74 |
| vixana_core_v5_7_1@p5 | 3.00 | 0 | 54 |
| vixana_core_v5_7_1@p0 | 3.38 | 0 | 53 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_7 | autogluon163 | 8 | 5 | 3 | 0 | +0.64% | 0.742 |
| vixana_core_v5_7_1@p0 | autogluon163 | 8 | 4 | 4 | 0 | +0.05% | 0.945 |
| vixana_core_v5_7_1@p1 | autogluon163 | 8 | 4 | 4 | 0 | +0.42% | 0.945 |
| vixana_core_v5_7_1@p5 | autogluon163 | 8 | 3 | 5 | 0 | -0.56% | 0.641 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | vixana_core_v5_7 | vixana_core_v5_7_1@p0 | vixana_core_v5_7_1@p1 | vixana_core_v5_7_1@p5 |
|---|---|---|---|---|---|---|
| 1464 blood-transfusion-service-ce | roc_auc | **0.66825** | 0.66277 | 0.65771 | 0.66051 | 0.66234 |
| 23 cmc | log_loss | **1.0011** | 1.0334 | 1.0354 | 1.0309 | 1.0186 |
| 188 eucalyptus | log_loss | 1.0067 | 0.92615 | **0.88817** | 0.90422 | 0.89287 |
| 1067 kc1 | roc_auc | 0.77165 | 0.77926 | 0.77903 | 0.78286 | **0.78334** |
| 1489 phoneme | roc_auc | 0.87117 | **0.8737** | 0.87267 | 0.86908 | 0.8691 |
| 1494 qsar-biodeg | roc_auc | 0.86264 | 0.87378 | 0.86197 | **0.8771** | 0.86996 |
| 182 satimage | log_loss | **0.47406** | 0.50633 | 0.4894 | 0.49193 | 0.50344 |
| 1497 wall-robot-navigation | log_loss | 0.33042 | **0.3235** | 0.32777 | 0.32685 | 0.3378 |

</details>
