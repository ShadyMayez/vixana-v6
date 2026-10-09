# Vixana V6 AutoML Completion Matrix & Architecture Census
**Census Identifier**: `V6-AUTOML-ARCH-CENSUS-1`  
**Branch**: `v6/automl-next`  
**Status**: CENSUS COMPLETE — AWAITING HUMAN REVIEW  
**Scope**: Product-Development Track / Real AutoML Engine  

---

## 1. Executive Summary & Core Findings

This census mechanically traces the current production-reachable V6 AutoML execution path from all active system entrypoints (`backend/main.py`, `backend/runner/cli.py`, and `backend/automl/v6/v6_mainline.py`) without inferring V6 behavior from legacy V5 classes.

### Primary Census Findings:
1. **Production Entrypoint Disconnect**:
   - The primary HTTP API entrypoint ([`start_run`](file:///home/shady/Vixana-V6-automl/backend/main.py#L6228-L6340)) resolves architecture modes through Gate 5 migration policies. However, the registered production adapter for `v6_pipeline` in [`_get_gate5_adapter_registry()`](file:///home/shady/Vixana-V6-automl/backend/main.py#L5036-L5084) is [`_UnavailableV6ProductionAdapter`](file:///home/shady/Vixana-V6-automl/backend/main.py#L5026-L5034) (`runtime_capable=False`), which raises `RuntimeError("V6 real fitting is unavailable without separately authorized capability")`.
   - The direct pipeline fallback in [`run_pipeline`](file:///home/shady/Vixana-V6-automl/backend/main.py#L2246-L2249) explicitly raises [`UnsupportedArchitectureModeRefused("v6_pipeline requires a committed Gate 5 dispatch plan")`](file:///home/shady/Vixana-V6-automl/backend/main.py#L2247-L2249).
   - Thus, **V6 AutoML is currently NOT reachable from the production HTTP API or Electron UI**.
2. **Mainline Engine State (`v6_mainline.py`)**:
   - The real V6 engine exists in [`backend/automl/v6/v6_mainline.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L216) as [`V6MainlineOrchestrator`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L216-L250), which runs a frozen 12-state Core V1 pipeline (17 logical fits total: 4 raw portfolio learners, 8 CatBoost-anchored feature searches, 4 feature-transformed portfolio learners, and 1 dedicated outer refit).
   - Currently, [`V6MainlineOrchestrator`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L216) is only invoked directly by tests ([`test_v6_mainline_core.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_mainline_core.py#L64) and [`test_gate6_s20c_operational.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_gate6_s20c_operational.py#L72)). It has no CLI entrypoint and is not wired to `backend/main.py`.
3. **Subsystem Maturity Disparity**:
   - **Mature / Complete in V6 Core V1**: Feature Generation ([`DeterministicFeatureProgramGeneratorV1`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_deterministic_feature_search.py#L58), [`OPERATOR_REGISTRY`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L173), [`FeatureAdmissionAuthority`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L300)), Candidate Selection ([`v6_mainline_selection.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_selection.py#L1-L110)), and Isolated Physical Worker Fitting ([`gate6_real_worker_child.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_real_worker_child.py#L51-L100)).
   - **Isolated / Unreachable in V6 Mainline**: Weighted Ensembles ([`GreedyWeightedEnsemble`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ensemble.py#L37)), Schedulers ([`BoundedScheduler`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/scheduler.py#L87)), and Checkpointing stores ([`checkpoints.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/checkpoints.py#L61)) exist as isolated modules or scripted test paths ([`engine.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/engine.py#L1)), but `v6_mainline.py` explicitly enforces `"Zero ensembles (B5 boundary)"` and sequential execution.
   - **Completely Missing in V6**: Hyperparameter Search (HPO), Model Routing, Out-Of-Fold (OOF) Prediction infrastructure, Bagging, and Stacking.
   - **Rudimentary / Fragile**: Dataset Profiling and Type Inference (both rely on an ad-hoc 1-row check: `features[col][0]`), Preprocessing (local nested `to_matrix()` converts all columns to float via ad-hoc dictionary mapping without leakage-safe fold fitting, imputation, or scaling).

---

## 2. Mechanical Trace from System Entrypoints

```mermaid
flowchart TD
    subgraph HTTP_API["HTTP API (backend/main.py)"]
        POST_RUN["POST /run"] --> GATE5_EVAL["_evaluate_gate5_admission()"]
        GATE5_EVAL --> ADMIT["_commit_gate5_admission()"]
        ADMIT --> REGISTRY["_get_gate5_adapter_registry()"]
        REGISTRY -->|v6_pipeline| UNAVAIL["_UnavailableV6ProductionAdapter.execute()"]
        UNAVAIL -->|RAISES| ERR1["RuntimeError: V6 real fitting is unavailable..."]
        POST_RUN -->|dispatch_plan=None| FALLBACK["run_pipeline()"]
        FALLBACK -->|is_v6_pipeline| ERR2["UnsupportedArchitectureModeRefused"]
    end

    subgraph CLI["CLI Entrypoint (backend/runner/cli.py)"]
        VIXANA_RUNNER["vixana-runner submit"] --> SPOOL["Persistent Spool Worker"]
        SPOOL -->|Supports| TESTS["focused_test | full_gate | benchmark"]
        SPOOL -.->|NO User AutoML Command| NO_CLI["No product dataset training CLI"]
    end

    subgraph V6_ENGINE["V6 AutoML Core Engine (backend/automl/v6/)"]
        TEST_CALL["pytest tests/v6/"] --> MAINLINE["V6MainlineOrchestrator.run()"]
        MAINLINE --> INTAKE["1. Intake & Profiling (features[col][0])"]
        INTAKE --> LEAK_AUDIT["2. Conservative Leakage Audit"]
        LEAK_AUDIT --> RAW_PORTFOLIO["3. B1: 4 CPU Learners (CatBoost, HistGB, ExtraTrees, Linear)"]
        RAW_PORTFOLIO --> DET_SEARCH["4. B2: K=8 Feature Program Search (CatBoost Anchor)"]
        DET_SEARCH --> REP_EVAL["5. Representation Eval (4 Learners)"]
        REP_EVAL --> SELECTION["6. Lexicographic Finalist Selection"]
        SELECTION --> REFIT["7. Locked Outer Refit (Child Worker)"]
        REFIT --> EVAL["8. Touchless Outer Holdout Evaluation"]
        EVAL --> REPORT["9. Frozen Decision Provenance Artifact"]
        REPORT --> COMPLETE["10. Return V6MainlineRunResult"]
    end
```

---

## 3. Subsystem Completion Matrix

| # | Subsystem | Classification | Implementation Source | Operational State | Deficiencies & Production Gaps |
|---|---|---|---|---|---|
| 1 | **Dataset Profiling** | `PARTIAL` | [`v6_mainline.py:342-367`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L342-L367)<br>[`v6_mainline_contracts.py:60`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_contracts.py#L60) | Emits [`V6DatasetProfile`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_contracts.py#L60) & [`V6ShiftMetadata`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_contracts.py#L112). Checks leakage, constant cols, missingness. | Only inspects first row `features[col][0]` for type determination; no distribution statistics (mean, std, quantiles, skewness); no correlation or text detection. |
| 2 | **Type Inference** | `PARTIAL` | [`feature_programs.py:58-70`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L58-L70)<br>[`v6_mainline.py:344-345`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L344-L345) | Typed enum [`FeatureValueType`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/contracts.py#L37) & [`ColumnBinding`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L58). Arity & type verification in [`FeatureAdmissionAuthority`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L300). | Runtime inference in mainline is a 1-line check: numeric vs categorical based on `row[0]`. No datetime format detection, boolean string detection, or text categorization. |
| 3 | **Preprocessing** | `PARTIAL` | [`feature_views.py:24-100`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_views.py#L24-L100)<br>[`v6_mainline.py:544-559`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L544-L559) | Replay transformers exist in [`feature_views.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_views.py#L268). | Mainline uses an ad-hoc local `to_matrix()` function: imputes with literal `0.0`, encodes categories via per-partition `cat_to_id` (leakage/inconsistency between train and validation); zero scaling; no preprocessing operator registry; no native CatBoost categorical handling. |
| 4 | **Model Families** | `PARTIAL` | [`learner_adapters.py:292-1150`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L292-L1150) | 4 concrete CPU adapters with `.fit()` and `.predict()`: CatBoost, HistGradientBoosting, ExtraTrees, LogisticRegression/Ridge. | LightGBM, XGBoost, and RandomForest are only descriptors in [`default_descriptors()`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L186); resolving them raises `KeyError`. TabPFN and Neural Nets are missing. |
| 5 | **Model Routing** | `MISSING` | [`v6_mainline.py:143-157`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L143-L157) | None in V6. Returns hardcoded 4-learner list. | Zero dynamic dataset-aware routing (no complexity scoring, sparsity routing, or size thresholding). Legacy [`DataRouter`](file:///home/shady/Vixana-V6-automl/backend/brain/data_router.py) is `LEGACY_ONLY`. |
| 6 | **Hyperparameter Search** | `MISSING` | `backend/automl/v6/` | None. All models fit with hardcoded default configs. | Zero HPO algorithms, zero search spaces, zero Optuna/Bayesian/grid/random search trials. Legacy [`HPOSearcher`](file:///home/shady/Vixana-V6-automl/backend/agents/hpo_searcher.py) is `LEGACY_ONLY`. |
| 7 | **Validation / CV** | `PARTIAL` | [`gate6_datasets.py:284-360`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_datasets.py#L284-L360)<br>[`v6_mainline.py:330-335`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L330-L335) | Nested single-fold holdout partition (`inner_fit`, `inner_search_validation`, `outer_train`, `outer_eval`) with leakage prevention. | Only supports a single pre-partitioned fold. K-fold CV, stratified split generation for arbitrary user CSVs, and repeated CV are absent. |
| 8 | **Feature Generation** | `COMPLETE` | [`feature_programs.py:173`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L173)<br>[`v6_deterministic_feature_search.py:58`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_deterministic_feature_search.py#L58) | 16 typed operators in [`OPERATOR_REGISTRY`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L173), deterministic K=8 generation, static cost admission, CatBoost anchor evaluation, winning representation selection. | Model-authored proposals via Qwen adapter ([`feature_proposals.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_proposals.py#L1)) exist in protocol but are disabled in Core V1 (`Zero agent calls`). |
| 9 | **Candidate Selection** | `COMPLETE` | [`v6_mainline_selection.py:1-110`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_selection.py#L1-L110)<br>[`selection.py:91`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/selection.py#L91) | Multi-criteria deterministic lexicographic finalist selection: (1) validity, (2) metric direction, (3) CPU time, (4) Wall time, (5) RSS, (6) complexity, (7) digest ascending. | Fully complete for single-model finalist selection. |
| 10 | **Refit** | `PARTIAL` | [`v6_mainline.py:765-806`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L765-L806) | Dedicated locked refit of winning finalist candidate on full `outer_train` inside isolated child worker. | Refit covers outer training split for validation purposes; final full-dataset refit (100% rows including holdout) for export/deployment is not executed. |
| 11 | **Serialization** | `PARTIAL` | [`learner_adapters.py:431-443`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L431-L443)<br>[`gate6_real_worker_child.py:534`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_real_worker_child.py#L534) | Low-level joblib dump/load in adapters, child worker writes `artifact.joblib` and validates reload probe (`reload_predict`). | No composite `ModelBundle` created in mainline; no portable deployment zip or ONNX export; not integrated with [`ModelRegistry`](file:///home/shady/Vixana-V6-automl/backend/model_registry.py#L64). |
| 12 | **Prediction** | `PARTIAL` | [`learner_adapters.py:416-430`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L416-L430)<br>[`gate6_real_worker_child.py:487-532`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_real_worker_child.py#L487-L532) | Estimator prediction in worker child on evaluation features with class order & finite value verification. | No user-facing prediction API/CLI for inference on unseen raw data; mainline does not expose an inference pipeline taking raw tabular inputs. |
| 13 | **OOF Infrastructure** | `MISSING` | `backend/automl/v6/` | None. Mainline evaluates on a single holdout partition. | Zero out-of-fold prediction generator, store, or matrix assembler. Legacy [`oof_store.py`](file:///home/shady/Vixana-V6-automl/backend/brain/v5/oof_store.py) is `LEGACY_ONLY`. |
| 14 | **Bagging** | `MISSING` | `backend/automl/v6/` | None. | No repeated fold fitting, bootstrap sampling, or seed-bagging over models. Legacy [`bagged_oof.py`](file:///home/shady/Vixana-V6-automl/backend/brain/v5/bagged_oof.py) is `LEGACY_ONLY`. |
| 15 | **Stacking** | `MISSING` | `backend/automl/v6/` | None. Deferred from V6.0 per brief. | Zero stacking infrastructure in V6. Legacy V5 stacking in [`v5_pipeline.py`](file:///home/shady/Vixana-V6-automl/backend/brain/v5/v5_pipeline.py#L2319) is `LEGACY_ONLY`. |
| 16 | **Ensembles** | `NOT_REACHABLE_FROM_V6` | [`ensemble.py:37-166`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ensemble.py#L37-L166)<br>[`engine.py:279`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/engine.py#L279) | [`GreedyWeightedEnsemble`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ensemble.py#L37) (Caruana greedy selection with replacement) implemented and tested in scripted Gate 2 slice. | Completely excluded from `v6_mainline.py` (`"Zero ensembles (B5 boundary)"`, `ensemble_fit_count = 0`). Unreachable in mainline execution. |
| 17 | **Scheduler / Checkpointing** | `NOT_REACHABLE_FROM_V6` | [`scheduler.py:87`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/scheduler.py#L87)<br>[`checkpoints.py:61`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/checkpoints.py#L61) | [`BoundedScheduler`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/scheduler.py#L87) (fixed work & deadline modes) and [`CheckpointStore`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/checkpoints.py#L61) exist for scripted Gate 1 / Gate 2. | `v6_mainline.py` uses a hardcoded linear sequence without `BoundedScheduler`, does not allocate budget dynamically, and does not persist restartable checkpoints on disk. |

---

## 4. Deep Forensic Trace by Subsystem

### 4.1 Dataset Profiling & Type Inference
- **Where it lives**: [`backend/automl/v6/v6_mainline.py:342-374`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L342-L374) and [`backend/automl/v6/v6_mainline_contracts.py:60-128`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_contracts.py#L60-L128).
- **Execution trace**:
  ```python
  # v6_mainline.py line 344:
  numeric_count = sum(1 for col in feature_names if isinstance(features[col][0], (int, float)) and not isinstance(features[col][0], bool))
  categorical_count = len(feature_names) - numeric_count
  ```
- **Analysis**:
  - The deterministic leakage check is solid: verifies `target_in_predictors`, exact duplicate column copies (`col_str == target_str`), train/eval overlap, and outer_eval contamination in search.
  - However, column type inference is an unsafe 1-row check: if row 0 is `None` or mixed, type inference fails or misclassifies.
  - No summary statistics (mean, variance, skew, quantiles), no datetime parsing, no text length detection.
  - Formal contracts exist in [`FeatureSchema`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L72) and [`ColumnBinding`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L58), but the profiler does not emit full column bindings.

### 4.2 Preprocessing & Feature Views
- **Where it lives**: [`backend/automl/v6/feature_views.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_views.py#L1) and [`backend/automl/v6/v6_mainline.py:544-559`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L544-L559).
- **Execution trace**:
  ```python
  # v6_mainline.py lines 544-559:
  def to_matrix(feat_dict: Mapping[str, Sequence[Any]]) -> np.ndarray:
      cols_data = []
      for col in feature_names:
          raw_vals = feat_dict[col]
          sample_val = raw_vals[0] if len(raw_vals) > 0 else 0.0
          if isinstance(sample_val, (int, float)) and not isinstance(sample_val, bool):
              col_floats = [float(v) if v is not None and not (isinstance(v, float) and not math.isfinite(v)) else 0.0 for v in raw_vals]
          else:
              unique_cats = sorted({str(v) for v in raw_vals if v is not None})
              cat_to_id = {cat: float(idx + 1) for idx, cat in enumerate(unique_cats)}
              col_floats = [cat_to_id.get(str(v), 0.0) if v is not None else 0.0 for v in raw_vals]
          cols_data.append(col_floats)
      return np.column_stack(cols_data) if cols_data else ...
  ```
- **Analysis**:
  - [`feature_views.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_views.py#L1) was designed as a "replay-only" container without a fitting API, expecting an external fitting worker to produce `FittedFeatureView`.
  - Because no fitting worker was ever implemented for feature views, `v6_mainline.py` resorted to a local `to_matrix()` hack.
  - `to_matrix()` converts all features to float. In particular, CatBoost never receives native categorical columns; linear models never receive one-hot or scaled columns; missing values are universally zero-filled without indicators.
  - There is NO Preprocessing Operator Registry (only a Feature Generation registry exists).

### 4.3 Model Families & Adapters
- **Where it lives**: [`backend/automl/v6/learner_adapters.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L292-L1158).
- **Execution trace**:
  - Mainline calls [`resolve_learner_adapter(learner_id)`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L1139).
  - Child subprocess ([`gate6_real_worker_child.py:456`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_real_worker_child.py#L456)) invokes `adapter.fit(bundle=bundle)` and `adapter.predict(fitted, bundle.eval_features)`.
- **Analysis**:
  - The 4 active adapters ([`LogisticRegression`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L292)/[`Ridge`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L392), [`HistGradientBoosting`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L456), [`ExtraTrees`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L643), [`CatBoost`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/learner_adapters.py#L938)) are well-isolated and properly defer imports to the fit boundary.
  - `default_descriptors()` defines entries for `lightgbm`, `xgboost`, and `random_forest`, but there are no corresponding classes in `learner_adapters.py`.

### 4.4 Model Routing
- **Where it lives**: [`backend/automl/v6/v6_mainline.py:143-157`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L143-L157).
- **Analysis**:
  - Pure static dispatch: Regression runs `[ridge_regression, hist_gradient_boosting, extra_trees, catboost]`; Classification runs `[logistic_regression, hist_gradient_boosting, extra_trees, catboost]`.
  - Zero dynamic dataset routing.

### 4.5 Hyperparameter Search (HPO)
- **Where it lives**: `backend/automl/v6/`
- **Analysis**:
  - Completely MISSING. All models run single fits with default static parameters.
  - Search in V6 is exclusively *feature program search* (B2), not hyperparameter search.

### 4.6 Validation & CV
- **Where it lives**: [`backend/automl/v6/gate6_datasets.py:284-360`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_datasets.py#L284-L360) and [`backend/automl/v6/v6_mainline.py:330-335`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L330-L335).
- **Analysis**:
  - The nested partition contracts ([`DevelopmentNestedSplitManifest`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_datasets.py#L284)) provide excellent leakage prevention.
  - However, it executes only a single nested fold. There is no K-fold cross-validation loop and no stratified K-fold splitter for arbitrary user datasets.

### 4.7 Feature Generation
- **Where it lives**: [`backend/automl/v6/feature_programs.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L1), [`backend/automl/v6/v6_deterministic_feature_search.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_deterministic_feature_search.py#L1), and [`backend/automl/v6/feature_proposals.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_proposals.py#L1).
- **Analysis**:
  - This is the most mature and complete subsystem in V6.
  - 16 typed operators with static arity and type enforcement.
  - Deterministic K=8 candidate generation via [`DeterministicFeatureProgramGeneratorV1`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_deterministic_feature_search.py#L58).
  - Single-anchor evaluation on CatBoost, representation selection, and feature augmentation.

### 4.8 Candidate Selection
- **Where it lives**: [`backend/automl/v6/v6_mainline_selection.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_selection.py#L1).
- **Analysis**:
  - Fully implemented deterministic lexicographic ranking and finalist selection.
  - Strictly adheres to the 7-tier tie-breaking policy without fuzzy heuristics.

### 4.9 Refit, Serialization & Prediction
- **Where it lives**: [`backend/automl/v6/v6_mainline.py:765-806`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L765-L806), [`backend/automl/v6/gate6_real_worker_child.py:534-560`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate6_real_worker_child.py#L534-L560).
- **Analysis**:
  - The finalist model is refit on `outer_train` and evaluated on `outer_eval`.
  - Child subprocess saves raw `artifact.joblib` and validates reload.
  - However, no composite pipeline artifact (bundle) is exported. There is no user-facing prediction script or endpoint.

### 4.10 OOF, Bagging, Stacking & Ensembles
- **Where it lives**: [`backend/automl/v6/ensemble.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ensemble.py#L1)
- **Analysis**:
  - OOF: MISSING in V6.
  - Bagging: MISSING in V6.
  - Stacking: MISSING in V6 (deferred per brief).
  - Ensembles: [`GreedyWeightedEnsemble`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ensemble.py#L37) is implemented in `ensemble.py`, but explicitly forbidden and unused in `v6_mainline.py` (`Zero ensembles (B5 boundary)`).

### 4.11 Scheduler & Checkpointing
- **Where it lives**: [`backend/automl/v6/scheduler.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/scheduler.py#L1), [`backend/automl/v6/checkpoints.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/checkpoints.py#L1).
- **Analysis**:
  - Both exist as contracts and are tested in Gate 1 / Gate 2 scripted slices.
  - Neither is used by `v6_mainline.py`. Mainline execution is a hardcoded linear execution sequence with no incremental on-disk checkpointing or recovery.

---

## 5. Architectural Rule Enforcement: Agent vs Deterministic Services

The census verified the fundamental architectural rule:
> **"Agents propose. Deterministic services validate and execute."**

1. **Feature Proposals**:
   - In [`feature_proposals.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_proposals.py#L1) and [`agent_context.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/agent_context.py#L1), LLM agents (Qwen) can only return structured JSON matching [`PROPOSAL_PROTOCOL_VERSION`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_proposals.py#L32).
   - The LLM cannot execute arbitrary Python code.
   - All proposed programs must pass [`FeatureAdmissionAuthority`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L300), which strictly validates against the registered 16 operators in [`OPERATOR_REGISTRY`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/feature_programs.py#L173), checks static costs via [`StaticFeatureCostPolicy`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/gate4_policies.py#L20), and rejects any reference to protected columns.
2. **Evaluation & Winner Selection**:
   - The LLM never selects a model winner or feature representation winner.
   - Winner selection is strictly deterministic and empirical via [`v6_mainline_selection.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline_selection.py#L1).
3. **Partition Isolation**:
   - The LLM and feature discovery services are only given access to `inner_fit` statistics and column names. `outer_eval` row identities and labels are strictly excluded.

---

## 6. Strategic Gap Analysis & Recommendations for `v6/automl-next`

To make V6 AutoML a true, production-grade, end-to-end AutoML system, the following areas must be prioritized on `v6/automl-next`:

### Priority 1: Production Entrypoint Wiring
- Replace [`_UnavailableV6ProductionAdapter`](file:///home/shady/Vixana-V6-automl/backend/main.py#L5026-L5034) in `backend/main.py` with a functional `V6ProductionAdapter` that invokes [`V6MainlineOrchestrator`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/v6_mainline.py#L216) (or its successor).
- Provide a first-class CLI entrypoint (e.g. `python -m backend.automl.v6.cli fit --data dataset.csv --target target_col`).

### Priority 2: Preprocessing Operator Registry & Leakage-Safe Encoders
- Replace the primitive `to_matrix()` float coercion with a real Preprocessing Operator Registry:
  - Robust median/mean/mode imputation with missingness indicators.
  - Leakage-safe, fold-fitted categorical encoders (out-of-fold target encoding, ordinal encoding with explicit unknown category tokens, one-hot encoding for linear models).
  - Standard/Robust scaling for linear models.
  - Native categorical column pass-through for tree models (CatBoost, HistGB, LightGBM).

### Priority 3: Cross-Validation & Out-Of-Fold (OOF) Engine
- Implement true K-Fold and Stratified K-Fold CV partitioning for user CSVs.
- Accumulate complete Out-Of-Fold (OOF) prediction blocks across all training rows.

### Priority 4: Ensembling & Post-Processing
- Wire the existing [`GreedyWeightedEnsemble`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ensemble.py#L37) into the mainline after portfolio search over OOF prediction blocks.
- Implement temperature/sigmoid probability calibration over OOF predictions.

### Priority 5: Model Portfolio Completion & HPO
- Complete the adapter implementations for `LightGBM` and `XGBoost`.
- Implement bounded hyperparameter refinement (e.g. 5-10 targeted perturbations or Bayesian search around the incumbent).

### Priority 6: Deployable Model Packaging & Prediction Pipeline
- Build an end-to-end `V6ModelBundle` export that packages:
  - The fitted preprocessing pipeline.
  - The selected feature programs.
  - The fitted model estimators / ensemble weights.
  - A deterministic `.predict(df)` inference entrypoint.
- Connect this bundle to `backend/model_registry.py` and the `/predict` API endpoints.
