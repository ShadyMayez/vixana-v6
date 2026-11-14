# amlb_unseen_v1 (31 AutoML Benchmark tasks)

**Role:** UNSEEN — main pre-registered CPU benchmark (V5.7)

**Protocol:** Official OpenML folds 0–2, 300 s, 2 CPUs, 4 GiB, CPU.

**Reports:** [`amlb_unseen_v1_preregistration.md`](../../docs/research/amlb_unseen_v1_preregistration.md), [`SESSION_REPORT_V5_7.md`](../../docs/research/SESSION_REPORT_V5_7.md)

**Datasets:** 31 (`datasets.json`; data files in `data/`: 31). Metrics: ROC AUC for binary (higher better), log loss for multiclass and MAE for regression (lower better).

## Results (generated from the receipts)

### V5.7 vs 5 AutoML systems (`amlb_unseen_v1`)

**Average rank** over the 31 tasks every system finished (1 = best):

| System | Avg rank | Failed runs | Mean wall (s) |
|---|---|---|---|
| vixana_core_v5_7 | 1.55 | 0 | 295 |
| autogluon163 | 2.74 | 0 | 370 |
| mljar | 3.73 | 8 | 513 |
| lightautoml | 4.03 | 0 | 242 |
| flaml270 | 4.08 | 0 | 333 |
| h2o | 4.87 | 0 | 339 |

**Vixana against each system** (per task, mean over folds; positive median = Vixana better):

| Vixana | Other | Tasks | Vixana won | lost | tied | Median | Wilcoxon p |
|---|---|---|---|---|---|---|---|
| vixana_core_v5_7 | autogluon163 | 31 | 26 | 5 | 0 | +0.95% | 0.000261 |
| vixana_core_v5_7 | flaml270 | 31 | 27 | 4 | 0 | +4.65% | 2.36e-07 |
| vixana_core_v5_7 | h2o | 31 | 31 | 0 | 0 | +5.20% | 9.31e-10 |
| vixana_core_v5_7 | lightautoml | 31 | 29 | 2 | 0 | +1.38% | 1.02e-07 |
| vixana_core_v5_7 | mljar | 31 | 25 | 6 | 0 | +1.40% | 0.0036 |

<details><summary>Per-task scores (mean over folds; best in bold)</summary>

| Dataset | Metric | autogluon163 | flaml270 | h2o | lightautoml | mljar | vixana_core_v5_7 |
|---|---|---|---|---|---|---|---|
| 41156 ada | roc_auc | **0.92739** | 0.92739 | 0.92601 | 0.92461 | 0.92466 | 0.92663 |
| 40981 Australian | roc_auc | 0.9335 | 0.92643 | 0.93294 | **0.93831** | 0.92501 | 0.9352 |
| 41540 black_friday | mae | 2696.1 | 2669.4 | 2688.2 | 2673.2 | 2671.3 | **2636.3** |
| 531 boston | mae | 1.624 | 1.703 | 1.7769 | **1.6094** | 1.6723 | 1.6113 |
| 42733 Click_prediction_small | roc_auc | 0.70517 | 0.69007 | 0.69123 | 0.67666 | 0.6845 | **0.7241** |
| 42727 colleges | mae | **0.096309** | 0.10408 | 0.10562 | 0.10358 | 0.10037 | 0.098967 |
| 216 elevators | mae | 0.0013607 | 0.0015267 | 0.0015704 | 0.0015057 | 0.0014441 | **0.0013177** |
| 41164 fabert | log_loss | 0.73601 | 0.82775 | 0.82875 | 0.78706 | 0.82201 | **0.73357** |
| 41158 gina | roc_auc | 0.98618 | 0.98145 | 0.98239 | 0.97839 | 0.97863 | **0.9866** |
| 41169 helena | log_loss | **2.5648** | 2.7617 | 2.8001 | 2.8979 | 3.4221 | 2.673 |
| 574 house_16H | mae | 14012 | 14926 | 14926 | 14272 | 14239 | **13810** |
| 42563 house_prices_nominal | mae | 13780 | 14482 | 14023 | 14331 | 14474 | **12593** |
| 41168 jannis | log_loss | 0.68185 | 0.67968 | 0.68585 | 0.67704 | **0.67638** | 0.67678 |
| 41143 jasmine | roc_auc | 0.89712 | 0.88865 | 0.89462 | 0.88916 | 0.88209 | **0.9096** |
| 41144 madeline | roc_auc | 0.92818 | 0.92498 | 0.92727 | 0.91974 | 0.92792 | **0.93172** |
| 42570 Mercedes_Benz_Greener_Manufa | mae | 4.9243 | 5.398 | 5.2688 | 4.882 | 5.398 | **4.8693** |
| 43071 MIP-2016-regression | mae | 10634 | 12009 | 12912 | 13535 | **9581.5** | 9929 |
| 42734 okcupid-stem | log_loss | 0.56809 | 0.57227 | 0.61504 | 0.57281 | 0.57095 | **0.56352** |
| 42724 OnlineNewsPopularity | mae | 3041.3 | 2470.6 | 2751.7 | 2351 | 2351.7 | **2348.9** |
| 41145 philippine | roc_auc | **0.87533** | 0.86891 | 0.85342 | 0.86184 | 0.87434 | 0.8647 |
| 201 pol | mae | 1.2067 | 1.8025 | 2.0752 | 2.9354 | 1.736 | **0.71778** |
| 550 quake | mae | 0.13547 | **0.13502** | 0.14251 | 0.13528 | 0.13703 | 0.1351 |
| 40900 Satellite | roc_auc | 0.99546 | 0.9894 | 0.9857 | 0.98362 | 0.98135 | **0.99583** |
| 546 sensory | mae | 0.50536 | 0.5244 | 0.50882 | 0.53626 | **0.47845** | 0.5 |
| 40685 shuttle | log_loss | 0.0028438 | 0.0010717 | 0.0029982 | 0.00090395 | **0.00044834** | 0.00068903 |
| 41146 sylvine | roc_auc | 0.98824 | 0.9889 | 0.9861 | 0.98621 | 0.9871 | **0.99765** |
| 422 topo_2_1 | mae | 0.01925 | 0.01991 | 0.019127 | 0.018391 | 0.019279 | **0.01837** |
| 42730 us_crime | mae | **0.085327** | 0.090842 | 0.09624 | 0.086451 | 0.088847 | 0.0856 |
| 41166 volkert | log_loss | 0.96982 | 0.91397 | 0.92975 | 1.1821 | **0.83784** | 0.927 |
| 181 yeast | log_loss | 0.99655 | 1.0293 | 1.1193 | 1.0264 | 1.0407 | **0.96829** |
| 416 yprop_4_1 | mae | 0.01822 | 0.019029 | 0.019183 | 0.018218 | 0.018302 | **0.018172** |

</details>
