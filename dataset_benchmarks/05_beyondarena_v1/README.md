# BeyondArena v1 (23 datasets, TabArena team 2026)

**Role:** UNSEEN — pre-registered for V5.5.1; V5.7 re-run is post-hoc

**Protocol:** Seeded splits, folds 0–2, 300 s, 2 CPUs, 4 GiB, CPU.

**Reports:** [`beyondarena_v1_preregistration.md`](../../docs/research/beyondarena_v1_preregistration.md), [`SESSION_REPORT_V5_7.md`](../../docs/research/SESSION_REPORT_V5_7.md)

**Datasets:** 23 (`datasets.json`; data files in `data/`: 23). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### Pre-registered run (V5.5.1 and 5 AutoML systems) (`beyondarena_v1`)

**Average rank** over the 23 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| autogluon163 | 2.17 | 0 | 374 |
| vixana_core_v5_5_1 | 2.39 | 0 | 282 |
| h2o | 3.78 | 0 | 342 |
| flaml270 | 3.91 | 0 | 331 |
| mljar | 4.13 | 1 | 442 |
| lightautoml | 4.61 | 0 | 236 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_5_1 | autogluon163 | 23 | 10 | 13 | 0 | -0.11% | 0.36 |
| vixana_core_v5_5_1 | flaml270 | 23 | 16 | 7 | 0 | +5.23% | 0.00242 |
| vixana_core_v5_5_1 | h2o | 23 | 20 | 3 | 0 | +1.83% | 0.000552 |
| vixana_core_v5_5_1 | lightautoml | 23 | 19 | 4 | 0 | +3.84% | 0.00128 |
| vixana_core_v5_5_1 | mljar | 23 | 18 | 5 | 0 | +2.05% | 0.0101 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | flaml270 | h2o | lightautoml | mljar | vixana_core_v5_5_1 |
|---|---|---|---|---|---|---|---|
| 8000000 5g_energy_consumption | mae | 3.7184 | 4.4928 | 6.9072 | 8.657 | **3.3415** | 4.2577 |
| 8000001 anes_voting_2026 | roc_auc | 0.88287 | 0.88369 | 0.88081 | 0.88107 | **0.88603** | 0.87592 |
| 8000002 asp_potassco_classification | log_loss | 2.2364 | 2.3543 | 2.3144 | 2.26 | 2.2483 | **2.2022** |
| 8000003 cardiotocography | log_loss | 0.22219 | 0.25817 | 0.25124 | 0.26458 | 0.27477 | **0.20363** |
| 8000004 drug_induced_autoimmunity_pr | roc_auc | 0.82691 | 0.79123 | 0.79832 | 0.80475 | 0.78427 | **0.8357** |
| 8000005 early_learning_predictors | mae | **10.169** | 10.508 | 10.452 | 10.772 | 10.384 | 10.287 |
| 8000006 emscad | roc_auc | 0.98899 | 0.9703 | 0.97396 | 0.97763 | 0.89504 | **0.99178** |
| 8000007 garments_worker_productivity | mae | 0.062398 | 0.064473 | 0.10608 | 0.20462 | **0.061859** | 0.069649 |
| 8000008 ghanas_indigenous_intel | log_loss | **0.14908** | 0.2783 | 0.31801 | 0.34675 | 0.32589 | 0.2291 |
| 8000009 hepatitis_c_prediction | log_loss | 0.13525 | 0.22394 | 0.15681 | **0.11938** | 0.22484 | 0.12022 |
| 8000010 hotel_booking_demand | roc_auc | 0.76943 | 0.78019 | 0.77731 | 0.70681 | **0.78793** | 0.7637 |
| 8000011 iranian_churn | roc_auc | 0.98923 | 0.98526 | 0.98802 | 0.981 | 0.98458 | **0.99529** |
| 8000012 kick | roc_auc | 0.78487 | **0.79471** | 0.78773 | 0.73911 | 0.72869 | 0.78861 |
| 8000013 musk | roc_auc | **0.77383** | 0.6782 | 0.66098 | 0.76989 | 0.44652 | 0.72671 |
| 8000014 mutual_funds_india | mae | **3.0779** | 4.2382 | 3.2548 | 3.4944 | 3.4646 | 3.1584 |
| 8000015 qsar_aquatic_toxicity | mae | **0.77662** | 0.84451 | 0.79778 | 0.79914 | 0.79618 | 0.78327 |
| 8000016 sat11_hand_algo_runtime | mae | **1.1775** | 1.7557 | 1.2621 | 2.3701 | 1.351 | 1.2598 |
| 8000017 sepsis_survival_minimal_clin | roc_auc | **0.70703** | 0.70664 | 0.70582 | 0.70495 | 0.70429 | 0.70625 |
| 8000018 sf_permit_time | mae | 1.1574 | 1.1449 | **1.081** | 1.1573 | 1.173 | 1.1568 |
| 8000019 telemonitoring_parkinsons_bi | mae | 11.326 | 12.401 | 10.864 | **8.2648** | 10.766 | 9.15 |
| 8000020 thyroid_discordant | roc_auc | 0.98565 | 0.97116 | 0.98187 | 0.97061 | 0.92561 | **0.98708** |
| 8000021 tour_travels_churn | roc_auc | 0.96175 | **0.96463** | 0.95756 | 0.90719 | 0.95665 | 0.96161 |
| 8000022 wine_world_cost | mae | **0.27833** | 0.32019 | 0.31084 | 0.32654 | 0.2951 | 0.29603 |

</details>

### Post-hoc re-run (V5.7; AutoGluon and LightAutoML with raw strings) (`beyondarena_v1_rerun`)

**Average rank** over the 9 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_core_v5_7 | 1.33 | 0 | 294 |
| autogluon163 | 2.00 | 3 | 412 |
| lightautoml | 2.67 | 0 | 236 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_7 | autogluon163 | 13 | 8 | 5 | 0 | +0.15% | 0.946 |
| vixana_core_v5_7 | lightautoml | 9 | 8 | 1 | 0 | +8.79% | 0.00781 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | lightautoml | vixana_core_v5_7 |
|---|---|---|---|---|
| 8000000 5g_energy_consumption | mae | **4.0151** | – | 4.1971 |
| 8000001 anes_voting_2026 | roc_auc | – | – | **0.88507** |
| 8000002 asp_potassco_classification | log_loss | – | – | **2.1997** |
| 8000003 cardiotocography | log_loss | – | – | **0.20716** |
| 8000004 drug_induced_autoimmunity_pr | roc_auc | – | – | **0.84073** |
| 8000005 early_learning_predictors | mae | 10.151 | 1690.1 | **10.143** |
| 8000006 emscad | roc_auc | 0.99103 | 0.97985 | **0.99446** |
| 8000007 garments_worker_productivity | mae | **0.057398** | 0.20122 | 0.06384 |
| 8000008 ghanas_indigenous_intel | log_loss | 0.17907 | 0.25636 | **0.17447** |
| 8000009 hepatitis_c_prediction | log_loss | – | – | **0.11259** |
| 8000010 hotel_booking_demand | roc_auc | 0.79127 | 0.71495 | **0.79925** |
| 8000011 iranian_churn | roc_auc | – | – | **0.99666** |
| 8000012 kick | roc_auc | 0.78889 | **0.7927** | 0.7901 |
| 8000013 musk | roc_auc | – | – | **0.66649** |
| 8000014 mutual_funds_india | mae | 3.2406 | 3.4462 | **3.1435** |
| 8000015 qsar_aquatic_toxicity | mae | **0.77751** | – | 0.78776 |
| 8000016 sat11_hand_algo_runtime | mae | **1.1712** | – | 1.2704 |
| 8000017 sepsis_survival_minimal_clin | roc_auc | – | – | **0.70662** |
| 8000018 sf_permit_time | mae | 1.1573 | 1.1541 | **1.1318** |
| 8000019 telemonitoring_parkinsons_bi | mae | 11.326 | – | **9.3218** |
| 8000020 thyroid_discordant | roc_auc | – | – | **0.98806** |
| 8000021 tour_travels_churn | roc_auc | – | – | **0.96204** |
| 8000022 wine_world_cost | mae | **0.2811** | 0.31206 | 0.29016 |

</details>
