# AMLB 19-Dataset Benchmark Comparison: Vixana vs Published SOTA

Source paper: **JMLR 22-0493 (arXiv:2207.12560), "AMLB: an AutoML Benchmark"** (Gijsbers et al. 2022/2024).
All published framework scores report `mean(std)` under 1-hour ("1h") and 4-hour ("4h") budgets.

---

## 1. Binary Classification (Metric: ROC-AUC, higher is better)

| Task Name | Task ID | Metric | AutoGluon (HQ) | Auto-sklearn 2 | FLAML | LightAutoML | Untuned RF | Vixana (Recorded) |
|---|---|---|---|---|---|---|---|---|
| **`credit-g`** | `168757` | ROC-AUC | 0.788(0.044) | 0.796(0.041) | 0.788(0.039) | 0.797(0.043) | **0.801(0.038)** | **0.770(0.052)** |
| **`wilt`** | `146820` | ROC-AUC | 0.994(0.010) | 0.995(0.007) | 0.991(0.011) | 0.994(0.007) | 0.989(0.012) | **0.993(0.005)** |
| **`blood-transfusion`** | `359955` | ROC-AUC | 0.759(0.043) | 0.756(0.049) | 0.730(0.042) | 0.751(0.060) | 0.686(0.064) | **0.756(0.038)** |
| **`kc1`** | `359962` | ROC-AUC | 0.840(0.035) | 0.838(0.037) | 0.841(0.040) | 0.830(0.033) | 0.837(0.037) | **0.822(0.039)** |
| **`kr-vs-kp`** | `359965` | ROC-AUC | 1.000(0.001) | 1.000(0.000) | 0.961(0.123) | 1.000(0.000) | 0.999(0.001) | **0.997(0.004)** |
| **`phishing-websites`**| `359971` | ROC-AUC | 0.997(0.002) | 0.997(0.001) | 0.998(0.001) | 0.998(0.001) | 0.996(0.002) | **0.996(0.001)** |
| **`bank-marketing`** | `359982` | ROC-AUC | 0.940(0.006) | 0.938(0.007) | 0.937(0.006) | 0.941(0.006) | 0.931(0.006) | **0.899(0.020)** |

---

## 2. Multiclass Classification (Metric: Log Loss, lower is better)

| Task Name | Task ID | Metric | AutoGluon (HQ) | Auto-sklearn 2 | LightAutoML | Untuned RF | Vixana |
|---|---|---|---|---|---|---|---|
| **`steel-plates-fault`**| `168784` | Log Loss | **0.463(0.048)** | 0.472(0.029) | 0.478(0.032) | 0.592(0.061) | **0.673(0.197)** (10/10) |
| **`vehicle`** | `190146` | Log Loss | **0.342(0.061)** | 0.329(0.030) | 0.389(0.074) | 0.498(0.035) | **0.497(0.157)** (10/10) |
| **`cmc`** | `359959` | Log Loss | 0.937(0.066) | 0.884(0.037) | **0.886(0.043)** | 1.046(0.108) | **0.910(0.038)** (10/10) |
| **`car`** | `359960` | Log Loss | **0.000(0.001)** | 0.002(0.004) | 0.001(0.001) | 0.105(0.010) | **0.056(0.019)** (10/10) |
| **`segment`** | `359963` | Log Loss | **0.056(0.027)** | 0.062(0.026) | 0.061(0.019) | 0.096(0.022) | **0.203(0.137)** (10/10) |
| **`dna`** | `359964` | Log Loss | 0.116(0.040) | 0.111(0.025) | **0.109(0.025)** | 0.284(0.012) | **0.144(0.027)** (10/10) |

---

## 3. Regression (Metric: RMSE, lower is better)

| Task Name | Task ID | Metric | AutoGluon (HQ) | Auto-sklearn | LightAutoML | Untuned RF | Vixana |
|---|---|---|---|---|---|---|---|
| **`space_ga`** | `359933` | RMSE | 0.100(0.016) | 0.097(0.013) | 0.095(0.014) | 0.110(0.022) | **0.091(0.006)** (10/10) ⭐ |
| **`wine_quality`** | `359935` | RMSE | **0.570(0.024)** | 0.610(0.019) | **0.570(0.022)** | 0.590(0.023) | **0.672(0.029)** (10/10) |
| **`abalone`** | `359944` | RMSE | **2.10(0.12)** | **2.10(0.11)** | **2.10(0.12)** | 2.20(0.097) | **2.18(0.15)** (10/10) |
| **`us_crime`** | `359945` | RMSE | 0.13(0.0074) | 0.13(0.0071) | **0.13(0.0055)** | 0.14(0.006) | **0.132(0.006)** (10/10) |
| **`boston`** | `359950` | RMSE | **2.70(0.74)** | 3.00(1.10) | 2.90(0.82) | 3.10(0.66) | **3.44(0.70)** (10/10) |
| **`house_prices_nominal`**| `359951` | RMSE | 2.6e+04(8.3e+03) | 2.6e+04(8.8e+03) | **2.5e+04(7.8e+03)** | 2.8e+04(6.0e+03) | **3.5e+04(1.4e+04)** (10/10) |

---

## Key Methodological Principles
1. **Resampling**: Uses the exact OpenML `task_id` 10-fold cross-validation splits.
2. **Imputation**: Failed/crashed runs are imputed with the `ConstantPredictorBaseline` per AMLB rule.
3. **Metric Policy**: Evaluated strictly under canonical AMLB metric per task type.
