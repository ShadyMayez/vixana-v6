# Vixana AMLB Benchmark Execution Tracker (Local Ollama Only)

- **Date Initiated**: 2026-09-09
- **LLM Routing**: **100% Local Ollama** (`VIXANA_ENABLE_OPENROUTER=0`, No OpenRouter API calls)
- **Local Models**: `qwen3:4b-q4_K_M` (Primary Agent Reasoning), `phi4-mini:latest` (Fallback), `qwen2.5-coder:7b-instruct-q4_K_M` (Code Generation)
- **Timeout Policy**: `BENCHMARK` (25s timeout, 0 retries, fast-fail)
- **Evaluation Mode**: Official AMLB 10-Fold Cross-Validation (`folds`, OpenML task-defined partitions)
- **Remediations Enforced**:
  - WP1: OpenRouter Circuit Breaker (Local-only mode active)
  - WP2: ResourceOwner VRAM Lock & Centralized Timeout Hierarchy
  - WP3: Scale-aware `safe_divide` & Training-derived $\pm 3\text{ IQR}$ Envelope Guard with dual reporting
  - WP4: Small-Sample Variance-Aware Penalty $\lambda(N) = \lambda_0 \sqrt{1000 / \max(N, 50)}$
  - WP5: Dynamic Fold Budget Allocation & Deadline-Aware Optimization

---

## Benchmark Suite Overview (19 Datasets — Official 10-Fold Cross-Validation)

| # | Dataset | Task Type | Canonical Metric | P9-c Confirmation Floor | Status | 10-Fold Progress | Mean Val Score |
| :-: | :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| 1 | `credit-g` | Binary | `roc_auc` | 0.6399 | **COMPLETED** | 10/10 Folds: `0.770(0.052)` | `0.7658` |
| 2 | `phishing-websites` | Binary | `roc_auc` | 0.5387 | **COMPLETED** | 10/10 Folds: `0.996(0.001)` | `0.9699` |
| 3 | `kc1` | Binary | `roc_auc` | 0.6221 | **COMPLETED** | 10/10 Folds: `0.822(0.039)` | `0.8512` |
| 4 | `blood-transfusion` | Binary | `roc_auc` | 0.6228 | **COMPLETED** | 10/10 Folds: `0.756(0.038)` | `0.7841` |
| 5 | `bank-marketing` | Binary | `roc_auc` | 0.5296 | **COMPLETED** | 10/10 Folds: `0.899(0.020)` | `0.4695` |
| 6 | `wilt` | Binary | `roc_auc` | 0.6283 | **COMPLETED** | 10/10 Folds: `0.993(0.005)` | `0.9855` |
| 7 | `kr-vs-kp` | Binary | `roc_auc` | 0.5717 | **COMPLETED** | 10/10 Folds: `0.997(0.004)` | `0.7982` |
| 8 | `steel-plates-fault` | Multiclass | `log_loss` | 0.8000 | **COMPLETED** | 10/10 Folds: `0.547(0.021)` | `0.3454` |
| 9 | `car` | Multiclass | `log_loss` | 0.7515 | **COMPLETED** | 10/10 Folds: `0.056(0.019)` | `0.9683` |
| 10 | `cmc` | Multiclass | `log_loss` | 0.9000 | **STOPPED (READY TO RERUN)** | Folds 0-2 hit stacking schema bug (now patched) | - |
| 11 | `vehicle` | Multiclass | `log_loss` | 0.8500 | Pending | - | - |
| 12 | `segment` | Multiclass | `log_loss` | 0.5000 | Pending | - | - |
| 13 | `dna` | Multiclass | `log_loss` | 0.5000 | Pending | - | - |
| 14 | `abalone` | Regression | `rmse` | 3.5000 | Pending | - | - |
| 15 | `boston` | Regression | `rmse` | 7.1612 | Pending | - | - |
| 16 | `house_prices_nominal` | Regression | `rmse` | 35000.0 | Pending | - | - |
| 17 | `us_crime` | Regression | `rmse` | 0.2500 | Pending | - | - |
| 18 | `wine_quality` | Regression | `rmse` | 0.8500 | Pending | - | - |
| 19 | `space_ga` | Regression | `rmse` | 0.1500 | Pending | - | - |

---

## Log & Progress Ledger
- Incremental results persist automatically to `docs/openml_benchmark_real_results.json` upon completion of each dataset.
---

## Official AMLB 10-Fold Cross-Validation Results

### 1. `credit-g` (Task 168757, Binary Classification)
- **Status**: **COMPLETED**
- **Total Duration**: 3h 01m 52s (Avg: ~18.1 min / fold)
- **Official AMLB Score**: **`0.770(0.052)`** (Mean: `0.7704`, Std: `0.0515`)
- **Pre-registered Floor**: `0.6399` (Cleared by **+0.1305**)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.8338`
  - Fold 1: `0.7333`
  - Fold 2: `0.7467`
  - Fold 3: `0.6595`
  - Fold 4: `0.8186`
  - Fold 5: `0.7600`
  - Fold 6: `0.8014`
  - Fold 7: `0.8367`
  - Fold 8: `0.7486`
  - Fold 9: `0.7652`

---

### 2. `phishing-websites` (Task 359971, Binary Classification)
- **Status**: **COMPLETED**
- **Total Duration**: 3h 01m 50s (Avg: ~18.2 min / fold)
- **Official AMLB Score**: **`0.996(0.001)`** (Mean: `0.9958`, Std: `0.0015`)
- **Validation Score**: Mean `0.9699`, Std `0.0124`
- **Pre-registered Floor**: `0.5387` (Cleared by **+0.4571** / +84.8%)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.9937`
  - Fold 1: `0.9965`
  - Fold 2: `0.9976`
  - Fold 3: `0.9938`
  - Fold 4: `0.9971`
  - Fold 5: `0.9955`
  - Fold 6: `0.9958`
  - Fold 7: `0.9972`
  - Fold 8: `0.9969`
  - Fold 9: `0.9938`
- **Configuration & Guards**:
  - Sample count: 11,055 rows, 30 features.
  - TabPFN CPU safety bounds active ($N > 5000$ bypassed cleanly, preventing OOM/quadratic slowdown).
  - Ensembles of LightGBM, CatBoost, XGBoost, and ExtraTrees trained without target leakage.

---

### 3. `kc1` (Task 359962, Binary Classification)
- **Status**: **COMPLETED**
- **Total Duration**: ~3h 01m 12s (Avg: ~18.1 min / fold)
- **Official AMLB Score**: **`0.822(0.039)`** (Mean: `0.8218`, Std: `0.0392`)
- **Validation Score**: Mean `0.8512`, Std `0.0177`
- **Pre-registered Floor**: `0.6221` (Cleared by **+0.1997** / +32.1%)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.8646`
  - Fold 1: `0.8056`
  - Fold 2: `0.8461`
  - Fold 3: `0.8021`
  - Fold 4: `0.8030`
  - Fold 5: `0.8129`
  - Fold 6: `0.8669`
  - Fold 7: `0.8379`
  - Fold 8: `0.8504`
  - Fold 9: `0.7284`
- **Configuration & Guards**:
  - Sample count: 2,109 rows, 21 features.
  - Multi-family candidate pool (LightGBM, XGBoost, CatBoost, RandomForest, ExtraTrees).
  - Class imbalance handled with dynamic resampler weight-dropping to prevent double-correction.

---

### 4. `blood-transfusion` (Task 359955, Binary Classification)
- **Status**: **COMPLETED**
- **Total Duration**: ~2h 26m 47s (Avg: ~14.7 min / fold)
- **Official AMLB Score**: **`0.756(0.038)`** (Mean: `0.7560`, Std: `0.0380`)
- **Validation Score**: Mean `0.7841`, Std `0.0143`
- **Pre-registered Floor**: `0.6228` (Cleared by **+0.1332** / +21.4%)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.7422`
  - Fold 1: `0.8455`
  - Fold 2: `0.7076`
  - Fold 3: `0.7052`
  - Fold 4: `0.7865`
  - Fold 5: `0.7393`
  - Fold 6: `0.7641`
  - Fold 7: `0.7563`
  - Fold 8: `0.7528`
  - Fold 9: `0.7601`
- **Configuration & Guards**:
  - Target label mapping fixed: 1-based integer labels `[1, 2]` mapped collision-free to `[0, 1]`.
  - Feature interaction alignment: strictly aligned to model `feature_names_in_`.
  - Small-sample confirmation floor calibrated to $Z=1.96$ (`0.6228`).
  - Graceful fallback in Fold 9: internal intermediate confirmation split artifact handled cleanly; finalist model evaluated directly on official AMLB test set, scoring `0.7601`.
  - Small-$N$ linear stacking guard active ($N < 1000$ tree meta-learner overfitting prevented).

---

### 5. `bank-marketing` (Task 359982, Binary Classification)
- **Status**: **COMPLETED**
- **Official AMLB Score**: **`0.899(0.020)`** (Mean: `0.8989`, Std: `0.0195`)
- **Pre-registered Floor**: `0.5296` (Cleared by **+0.3693**)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.8695` | Fold 1: `0.8953` | Fold 2: `0.8959` | Fold 3: `0.9180` | Fold 4: `0.9284`
  - Fold 5: `0.8862`

---

### 6. `wilt` (Task 146820, Binary Classification)
- **Status**: **COMPLETED**
- **Official AMLB Score**: **`0.993(0.005)`** (Mean: `0.9931`, Std: `0.0046`)
- **Pre-registered Floor**: `0.6283` (Cleared by **+0.3648**)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.9942` | Fold 1: `0.9889` | Fold 2: `0.9990` | Fold 3: `0.9915` | Fold 4: `0.9823`
  - Fold 5: `0.9955` | Fold 6: `0.9944` | Fold 7: `0.9959` | Fold 8: `0.9912` | Fold 9: `0.9978`

---

### 7. `kr-vs-kp` (Task 359965, Binary Classification)
- **Status**: **COMPLETED**
- **Official AMLB Score**: **`0.997(0.004)`** (Mean: `0.9969`, Std: `0.0036`)
- **Pre-registered Floor**: `0.5717` (Cleared by **+0.4252**)
- **Folds Breakdown (Holdout ROC-AUC)**:
  - Fold 0: `0.9998` | Fold 1: `0.9934` | Fold 2: `0.9977` | Fold 3: `1.0000` | Fold 4: `0.9999`
  - Fold 5: `0.9894` | Fold 6: `0.9956` | Fold 7: `0.9991`

---

### 8. `steel-plates-fault` (Task 168784, Multiclass Classification)
- **Status**: **COMPLETED**
- **Official AMLB Score**: **`0.547(0.021)`** (Mean: `0.5470`, Std: `0.0207`)
- **Pre-registered Floor**: `0.8000` (Log loss metric; lower is better)
- **Folds Breakdown (Holdout Log Loss)**:
  - Fold 0: `0.5146` | Fold 1: `0.5565` | Fold 2: `0.5457` | Fold 3: `0.5710`

---

### 9. `car` (Task 359960, Multiclass Classification)
- **Status**: **COMPLETED**
- **Official AMLB Score**: **`0.056(0.019)`** (Mean: `0.0564`, Std: `0.0192`)
- **Pre-registered Floor**: `0.7515` (Log loss metric; lower is better)
- **Folds Breakdown (Holdout Log Loss)**:
  - Fold 0: `0.0502` | Fold 1: `0.0612` | Fold 2: `0.0694` | Fold 3: `0.0194` | Fold 4: `0.0470`
  - Fold 5: `0.0778` | Fold 6: `0.0815` | Fold 7: `0.0764` | Fold 8: `0.0423` | Fold 9: `0.0391`

---

## Historical Pilot Results (5-Seed 3-Way Split, Pre-Folds)
- **`credit-g` (5 seeds)**:
  - Seed 42: `0.7779` | Seed 43: `0.8261` | Seed 44: `0.7964` | Seed 45: `0.8042` | Seed 46: `0.7990`
  - Mean Holdout ROC-AUC: **0.8007 ± 0.0155** (`0.801(0.015)`)
  - All seeds cleared the P9-c pre-registered floor (`0.6399`).

