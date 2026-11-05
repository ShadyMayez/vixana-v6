# corpus_v1 (OpenML CC18 / CTR23 / TabArena tables)

**Role:** DEVELOPMENT AND CONFIRMATION of V5.1–V5.6 (sealed confirmation, then reference set)

**Protocol:** OpenML task splits; 120 s or 300 s, 2 CPUs, 4 GiB.

**Reports:** [`CONFIRMATION_V5_2.md`](../../docs/research/CONFIRMATION_V5_2.md), [`CORE_V5_1_FROZEN.md`](../../docs/research/CORE_V5_1_FROZEN.md)

**Datasets:** 158 (`datasets.json`; data files in `data/`: 141). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### Design runs (Vixana variants only) (`corpus_v1_design`)

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_1@frozen | vixana_core_v5_2@a | 16 | 4 | 12 | 0 | -1.47% | 0.323 |
| vixana_core_v5_1@frozen | vixana_core_v5_2@a2 | 16 | 5 | 9 | 2 | -0.08% | 0.0676 |
| vixana_core_v5_1@frozen | vixana_core_v5_2@b | 58 | 21 | 35 | 2 | -0.01% | 0.0493 |
| vixana_core_v5_1@frozen | vixana_core_v5_2@b_a2 | 16 | 3 | 13 | 0 | -0.44% | 0.00919 |
| vixana_core_v5_1@frozen | vixana_core_v5_2@b_c | 37 | 17 | 18 | 2 | +0.00% | 0.903 |
| vixana_core_v5_1@frozen | vixana_core_v5_2@b_f | 14 | 8 | 6 | 0 | +0.04% | 0.626 |
| vixana_core_v5_1@frozen | vixana_core_v5_2@final | 58 | 19 | 37 | 2 | -0.04% | 0.00283 |
| vixana_core_v5_2@a | vixana_core_v5_2@a2 | 16 | 9 | 7 | 0 | +0.63% | 0.782 |
| vixana_core_v5_2@a | vixana_core_v5_2@b | 16 | 11 | 5 | 0 | +0.74% | 0.744 |
| vixana_core_v5_2@a | vixana_core_v5_2@b_a2 | 16 | 8 | 7 | 1 | +0.01% | 0.934 |
| vixana_core_v5_2@a | vixana_core_v5_2@b_c | 9 | 3 | 6 | 0 | -3.13% | 0.25 |
| vixana_core_v5_2@a | vixana_core_v5_2@b_f | 2 | 1 | 1 | 0 | +1.20% | 1 |
| vixana_core_v5_2@a | vixana_core_v5_2@final | 16 | 8 | 7 | 1 | +0.14% | 0.978 |
| vixana_core_v5_2@a2 | vixana_core_v5_2@b | 16 | 9 | 7 | 0 | +0.06% | 0.464 |
| vixana_core_v5_2@a2 | vixana_core_v5_2@b_a2 | 16 | 7 | 8 | 1 | -0.00% | 0.599 |
| vixana_core_v5_2@a2 | vixana_core_v5_2@b_c | 9 | 4 | 5 | 0 | -0.03% | 0.82 |
| vixana_core_v5_2@a2 | vixana_core_v5_2@b_f | 2 | 1 | 1 | 0 | +0.77% | 1 |
| vixana_core_v5_2@a2 | vixana_core_v5_2@final | 16 | 8 | 8 | 0 | +0.01% | 0.562 |
| vixana_core_v5_2@b | vixana_core_v5_2@b_a2 | 16 | 5 | 9 | 2 | -0.05% | 0.426 |
| vixana_core_v5_2@b | vixana_core_v5_2@b_c | 37 | 18 | 16 | 3 | +0.00% | 0.648 |

### Confirmation, 120 s (`corpus_v1_confirmation`)

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_1@frozen | autogluon | 57 | 28 | 29 | 0 | -0.01% | 0.171 |
| vixana_core_v5_1@frozen | autogluon163 | 27 | 2 | 25 | 0 | -7.51% | 3.08e-06 |
| vixana_core_v5_1@frozen | flaml | 57 | 43 | 14 | 0 | +1.21% | 0.00117 |
| vixana_core_v5_2@frozen | autogluon | 57 | 31 | 26 | 0 | +0.02% | 0.597 |
| vixana_core_v5_2@frozen | autogluon163 | 27 | 2 | 25 | 0 | -7.28% | 3.08e-06 |
| vixana_core_v5_2@frozen | flaml | 57 | 45 | 12 | 0 | +1.58% | 0.000204 |
| vixana_core_v5_3@max | autogluon | 26 | 7 | 19 | 0 | -2.46% | 0.011 |
| vixana_core_v5_3@max | autogluon163 | 26 | 6 | 20 | 0 | -3.89% | 0.00613 |
| vixana_core_v5_3@max | flaml | 26 | 20 | 6 | 0 | +1.16% | 0.0559 |
| vixana_core_v5_3@max2 | autogluon | 26 | 11 | 15 | 0 | -0.11% | 0.19 |
| vixana_core_v5_3@max2 | autogluon163 | 26 | 7 | 19 | 0 | -0.67% | 0.013 |
| vixana_core_v5_3@max2 | flaml | 26 | 20 | 6 | 0 | +3.30% | 0.013 |
| vixana_core_v5_3@max3 | autogluon | 11 | 3 | 8 | 0 | -6.19% | 0.0537 |
| vixana_core_v5_3@max3 | autogluon163 | 11 | 1 | 10 | 0 | -10.99% | 0.00488 |
| vixana_core_v5_3@max3 | flaml | 11 | 8 | 3 | 0 | +6.01% | 0.32 |
| vixana_core_v5_4@e | autogluon | 26 | 8 | 18 | 0 | -0.55% | 0.0993 |
| vixana_core_v5_4@e | autogluon163 | 26 | 9 | 17 | 0 | -0.27% | 0.136 |
| vixana_core_v5_4@e | flaml | 26 | 24 | 2 | 0 | +4.82% | 2.69e-05 |
| vixana_core_v5_5 | autogluon | 57 | 42 | 15 | 0 | +0.63% | 0.000111 |
| vixana_core_v5_5 | autogluon163 | 27 | 16 | 11 | 0 | +0.05% | 0.117 |
| vixana_core_v5_5 | flaml | 57 | 49 | 7 | 1 | +3.35% | 5.55e-08 |
| vixana_core_v5_5_1 | autogluon | 28 | 19 | 9 | 0 | +0.53% | 0.0247 |
| vixana_core_v5_5_1 | autogluon163 | 27 | 18 | 9 | 0 | +0.32% | 0.041 |
| vixana_core_v5_5_1 | flaml | 28 | 24 | 4 | 0 | +4.61% | 2.75e-05 |
| vixana_core_v5_6 | autogluon | 26 | 16 | 10 | 0 | +0.26% | 0.181 |
| vixana_core_v5_6 | autogluon163 | 26 | 15 | 11 | 0 | +0.23% | 0.208 |
| vixana_core_v5_6 | flaml | 26 | 23 | 3 | 0 | +5.55% | 0.00019 |

### Confirmation, 300 s (`corpus_v1_b300_confirmation`)

**Average rank** over the 2 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| autogluon | 1.00 | 0 | 344 |
| vixana_core_v5_3@max4 | 2.50 | 0 | 337 |
| vixana_core_v5_5_1 | 2.50 | 0 | 255 |
| vixana_core_v5_3@max2 | 4.25 | 0 | 323 |
| vixana_core_v5_5 | 4.75 | 6 | 296 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_3@max2 | autogluon | 26 | 6 | 20 | 0 | -0.55% | 0.012 |
| vixana_core_v5_3@max4 | autogluon | 26 | 6 | 20 | 0 | -0.39% | 0.022 |
| vixana_core_v5_5 | autogluon | 57 | 43 | 14 | 0 | +0.87% | 4.51e-05 |
| vixana_core_v5_5_1 | autogluon | 2 | 0 | 2 | 0 | -3.32% | 0.5 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon | vixana_core_v5_3@max2 | vixana_core_v5_3@max4 | vixana_core_v5_5 | vixana_core_v5_5_1 |
|---|---|---|---|---|---|---|
| 44956 abalone | mae | 1.4598 | 1.4562 | 1.4639 | **1.4538** | – |
| 46905 Amazon_employee_access | roc_auc | **0.88014** | 0.87751 | 0.87872 | 0.87537 | 0.87759 |
| 46907 Another-Dataset-on-used-Fiat | mae | 524.16 | – | – | **518.13** | – |
| 46908 APSFailure | roc_auc | **0.99152** | – | – | 0.99139 | – |
| 1461 bank-marketing | roc_auc | 0.93868 | 0.93861 | 0.93859 | **0.93886** | – |
| 15 breast-w | roc_auc | **0.99461** | – | – | 0.99448 | – |
| 40975 car | log_loss | **0.018178** | 0.023602 | 0.022632 | 0.024944 | – |
| 40701 churn | roc_auc | 0.9241 | – | – | **0.92533** | – |
| 46916 coil2000_insurance_policies | roc_auc | **0.76647** | 0.7617 | 0.7603 | 0.75732 | – |
| 40668 connect-4 | log_loss | 0.42424 | 0.35736 | 0.35202 | **0.34819** | – |
| 44984 cps88wages | mae | 223.56 | – | – | **218.43** | – |
| 44978 cpu_activity | mae | **1.4971** | 1.5042 | 1.5136 | 1.5043 | – |
| 29 credit-approval | roc_auc | 0.93723 | – | – | **0.94448** | – |
| 46920 customer_satisfaction_in_air | roc_auc | **0.99451** | – | – | 0.99442 | – |
| 37 diabetes | roc_auc | 0.82624 | – | – | **0.83237** | – |
| 46922 Diabetes130US | roc_auc | 0.6703 | – | – | **0.67231** | – |
| 40670 dna | log_loss | 0.11594 | – | – | **0.10604** | – |
| 151 electricity | roc_auc | 0.98224 | – | – | **0.9824** | – |
| 44960 energy_efficiency | mae | 0.26386 | – | – | **0.24676** | – |
| 45012 fifa | mae | 3665.4 | – | – | **3552.4** | – |
| 1475 first-order-theorem-proving | log_loss | 1.1028 | – | – | **1.0441** | – |
| 44992 fps_benchmark | mae | 0.29816 | 0.28401 | 0.28837 | **0.28024** | – |
| 4538 GesturePhaseSegmentationProc | log_loss | 0.84054 | – | – | **0.59927** | – |
| 46929 GiveMeSomeCredit | roc_auc | **0.86638** | 0.86634 | 0.86634 | 0.86624 | – |
| 1478 har | log_loss | 0.027375 | – | – | **0.022858** | – |
| 46930 hazelnut-spread-contaminant- | roc_auc | 0.97657 | 0.98063 | 0.98015 | **0.99426** | – |
| 44993 health_insurance | mae | 10.123 | – | – | **10.028** | – |
| 1480 ilpd | roc_auc | 0.73632 | – | – | **0.7557** | – |
| 46937 in_vehicle_coupon_recommenda | roc_auc | 0.83934 | – | – | **0.84497** | – |
| 46938 Is-this-a-good-customer | roc_auc | 0.73434 | – | – | **0.74161** | – |
| 41027 jungle_chess_2pcs_raw_endgam | log_loss | **0.16351** | 0.24068 | 0.23602 | 0.24068 | 0.17391 |
| 44980 kin8nm | mae | 0.06847 | 0.051319 | 0.064261 | **0.051245** | – |
| 44989 kings_county | mae | 62002 | – | – | **60046** | – |
| 3 kr-vs-kp | roc_auc | 0.99963 | – | – | **0.99981** | – |
| 46940 Marketing_Campaign | roc_auc | 0.89946 | – | – | **0.91729** | – |
| 46941 maternal_health_risk | log_loss | 0.45052 | – | – | **0.38641** | – |
| 14 mfeat-fourier | log_loss | 0.42191 | 0.42711 | 0.40954 | **0.29203** | – |
| 18 mfeat-morphological | log_loss | **0.56063** | 0.59888 | 0.59722 | 0.58737 | – |
| 40979 mfeat-pixel | log_loss | 0.095889 | 0.10281 | 0.11076 | **0.067021** | – |
| 22 mfeat-zernike | log_loss | 0.27302 | 0.33073 | 0.31978 | **0.23134** | – |
| 41021 Moneyball | mae | 17.396 | – | – | **16.878** | – |
| 46969 NATICUSdroid | roc_auc | 0.98535 | – | – | **0.98544** | – |
| 44969 naval_propulsion_plant | mae | **0.00031366** | 0.00041139 | 0.00031524 | 0.00031473 | – |
| 1486 nomao | roc_auc | **0.99597** | 0.99592 | 0.99593 | 0.99565 | – |
| 23517 numerai28.6 | roc_auc | 0.53021 | – | – | **0.53115** | – |
| 28 optdigits | log_loss | 0.039613 | 0.05064 | 0.043374 | **0.019615** | – |
| 1068 pc1 | roc_auc | 0.8768 | – | – | **0.88677** | – |
| 1050 pc3 | roc_auc | 0.85844 | – | – | **0.8659** | – |
| 44981 pumadyn32nh | mae | 0.016942 | 0.016916 | **0.016845** | 0.016916 | – |
| 44972 red_wine | mae | **0.36974** | 0.40135 | 0.40159 | 0.39558 | – |
| 1501 semeion | log_loss | 0.16826 | 0.19344 | 0.19542 | **0.13634** | – |
| 46 splice | log_loss | 0.10205 | 0.10276 | 0.10313 | **0.095926** | – |
| 44967 student_performance_por | mae | **1.9459** | 1.9481 | 1.9503 | 1.9481 | – |
| 44974 video_transcoding | mae | 0.39527 | – | – | **0.35646** | – |
| 307 vowel | log_loss | 0.097388 | 0.10927 | 0.11021 | **0.021836** | – |
| 1510 wdbc | roc_auc | 0.9957 | – | – | **0.99664** | – |
| 40983 wilt | roc_auc | 0.9947 | 0.99468 | 0.99445 | **0.99478** | – |

</details>
