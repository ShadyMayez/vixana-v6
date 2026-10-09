# Vixana V6 AutoML Preprocessing Foundation 2 Report
**Step ID:** `STEP_ID: V6-PREPROC-FOUNDATION-2`  
**Branch:** `v6/automl-next`  
**Architectural Contract:**  
*Agents propose. Deterministic services validate. Deterministic services execute. Empirical OOF evidence decides.*  
**Date:** 2026-09-28  
**Status:** COMPLETE (Ready for Human Review)

---

## 1. Executive Summary

In `STEP_ID: V6-PREPROC-FOUNDATION-2`, we implemented the deterministic fold-local execution engine and transformer runtime for Vixana V6 on the `v6/automl-next` branch. This layer translates the validated, typed `PreprocessingProgram` (built in Foundation-1) into an immutable, leakage-safe transformation pipeline.

Key achievements:
1. **Strict Fit/Transform Separation**: `FittedPreprocessingPipeline` exposes strictly a `transform()` method and contains no fitting logic or mutable learning accumulators, rendering accidental refits during inference or validation impossible.
2. **Leakage-Safe Fold Boundaries**: All transformers (medians, means, scalers, vocabularies, ordinal maps, PCA/SVD components) and structural decisions (dropping constant or all-missing features) derive solely from the training fold (`fold_train`). Validation data (`fold_validation`) never contributes to fitted statistics.
3. **Deterministic Unseen Category Handling**: Validation categories absent from training vocabularies are mapped deterministically (all-zeros in one-hot encoding, `-1.0` in ordinal encoding) without altering the fitted pipeline.
4. **Typed Feature View & Lineage**: Transformed output is materialized as a `MaterializedFeatureView` carrying exact dimensions, sparsity flags, memory bounds, SHA-256 program and pipeline digests, native categorical indices, and individual feature lineage chains.
5. **Memory and Sparsity Safeguards**: Sparse representations (`scipy.sparse.csr_matrix`) remain sparse by default. Densification via `to_dense_matrix()` calculates required memory before allocation and enforces the active `ResourcePolicy`.
6. **Locked Refit Semantics**: After recipe selection, the locked recipe is refitted strictly on the full development training partition (`outer_train`), never touching protected evaluation or test data.
7. **Frozen Recipe Artifact**: `FrozenPreprocessingRecipe` provides an inspectable, declarative artifact recording the exact operator sequence, resolved parameters, random seeds, and cryptographic digests.
8. **Mainline Integration**: Seamlessly integrated into `V6MainlineOrchestrator` through a clean seam, enabling execution via `PreprocessingExecutor` while retaining 100% backward compatibility.
9. **Zero Regressions**: 67 of 67 tests passed across all foundation, execution, mainline core, and Gate 6 operational test gates.

---

## 2. Architectural Overview & Execution Lifecycle

```text
Dataset (pyarrow.Table, pandas.DataFrame, Mapping)
  │
  ▼
Canonical pyarrow.Table (normalize_to_arrow_table)
  │
  ▼
Split Custody (DevelopmentNestedSplitManifest)
  │
  ├─────────────────────────────────────────────────┐
  │                                                 │
  ▼                                                 ▼
Fold Train (inner_fit)                         Fold Validation (inner_val)
  │                                                 │
  ▼                                                 │
Validated PreprocessingProgram                      │
(statically checked by PreprocessingCompiler)       │
  │                                                 │
  ▼                                                 │
FIT deterministic pipeline                          │
(PreprocessingExecutor.fit)                         │
  │                                                 │
  └────────────────────────┬────────────────────────┘
                           │
                           ▼
                 Frozen Fold Pipeline
            (FittedPreprocessingPipeline)
               │                      │
               ▼                      ▼
        transform(train)       transform(validation)
               │                      │
               └──────────┬───────────┘
                          │
                          ▼
              MaterializedFeatureViews
          (lineage, native categoricals, digests)
                          │
                          ▼
                   Model Evaluation
            (LightGBM, CatBoost, Sklearn)
                          │
                          ▼
                     OOF Evidence
                          │
                          ▼
                  Empirical Selection
                          │
                          ▼
              LOCKED Preprocessing Recipe
              (FrozenPreprocessingRecipe)
                          │
                          ▼
            REFIT on full TRAINING partition only
             (outer_train, NEVER outer_eval)
                          │
                          ▼
        Frozen Production Preprocessing Artifact
```

---

## 3. Files Created and Modified

### Created Files:
1. **`backend/automl/v6/preprocessing_executor.py`** (1,123 lines):
   - `PreprocessingExecutionError` hierarchy (compilation rejection, representation incompatibility, memory exceeded, fit failure, transform failure, schema mismatch, non-finite output).
   - `FeatureLineageEntry`: Output feature name, source column, operator chain, branch kind, output dtype, and sparsity flag.
   - `MaterializedFeatureView`: Immutable container for dense/sparse transformed matrices, actual and estimated memory bytes, native categorical columns/indices, categorical vocabularies, and digests. Implements safe `to_dense_matrix(max_allowed_bytes)`.
   - `FrozenPreprocessingRecipe`: Immutable declarative artifact with canonical SHA-256 digest.
   - `FittedPreprocessingPipeline`: Frozen transform-only pipeline holding fitted parameters, vocabularies, and models.
   - `PreprocessingExecutor`: Deterministic fitting service with `fit()` and `refit_locked_recipe()`.
   - `create_default_preprocessing_program()`: Helper for generating baseline verified programs.

2. **`tests/v6/test_v6_preprocessing_execution.py`** (714 lines):
   - 22 comprehensive unit tests covering all required test gates (A through V + mainline integration).

### Modified Files:
1. **`backend/automl/v6/v6_mainline.py`**:
   - Added `preprocessing_program: Any | None = None` parameter to `run_pipeline()`.
   - Added properties `search_preprocessing_pipeline`, `locked_preprocessing_pipeline`, and `frozen_preprocessing_recipe` to `V6MainlineOrchestrator`.
   - In Stage 4 (Baseline Portfolio): executes fold-local fit on `inner_fit_feat` and transforms `inner_fit_feat` and `inner_val_feat` via `PreprocessingExecutor`.
   - In Stage 9 (Locked Refit): refits the locked recipe strictly on `outer_train_feat` (full development training partition) and transforms `outer_train_feat` and `outer_eval_feat`.
   - Preserved legacy `to_matrix()` path when `preprocessing_program is None`, ensuring 100% backward compatibility.

---

## 4. Detailed Component Design

### 4.1. Registered Operator Implementations
Deterministic runtime implementations for all 13 Foundation-1 operators:
- `STRUCTURAL_DROP_ALL_MISSING`: Evaluates 100% missing columns on `train_table` only; drops them from both train and validation.
- `STRUCTURAL_DROP_CONSTANT`: Evaluates columns with $\le 1$ unique non-null value on `train_table` only; drops them from both train and validation.
- `NUMERIC_IMPUTE_MEDIAN`: Learns median from finite values in `train_table`; imputes non-finite/null values during transform. Fallback is 0.0 if empty.
- `NUMERIC_IMPUTE_MEAN`: Learns mean from finite values in `train_table`; imputes non-finite/null values during transform.
- `NUMERIC_STANDARD_SCALE`: Learns mean $\mu$ and std $\sigma$ from `train_table`. Protected against zero variance ($\sigma \le 0 \implies \sigma = 1.0$).
- `NUMERIC_ROBUST_SCALE`: Learns median $Q_{50}$ and interquartile range $IQR = Q_{75} - Q_{25}$ from `train_table`. Protected against $IQR \le 0 \implies IQR = 1.0$.
- `CATEGORICAL_IMPUTE_MISSING_TOKEN`: Maps nulls and empty strings to constant `__MISSING__` token.
- `CATEGORICAL_ONE_HOT`: Learns sorted vocabulary strictly from `train_table`. Supports sparse CSR output (`sparse_default`) and dense full level output (`dense_all`). Unseen validation categories map to all zeros (`handle_unknown="ignore"`).
- `CATEGORICAL_ORDINAL`: Learns sorted category-to-integer mapping from `train_table`. Unseen validation categories map to `-1.0`.
- `NATIVE_CATEGORICAL_PASSTHROUGH`: Learns vocabulary; maps to integer codes; exposes `native_categorical_columns` and `native_categorical_indices` for GBDT native handlers.
- `PCA_VAR_95`: Fits `sklearn.decomposition.PCA(n_components=0.95, svd_solver="full", random_state=seed)` on numeric matrix.
- `TRUNCATED_SVD_128`: Fits `sklearn.decomposition.TruncatedSVD(n_components=..., random_state=seed)` on numeric/sparse matrix. Fails closed with `RuntimeRepresentationIncompatibilityError` if invoked on raw text.
- `NOOP`: Identity passthrough.

### 4.2. Leakage Guarantees & Fold Isolation
- Training statistics are extracted strictly from `train_data`.
- Validation data cannot alter means, medians, scales, category vocabularies, or dimensionality components.
- Structural drop decisions are frozen during training: if a column is constant in training but variable in validation, it is dropped in validation. If variable in training but constant in validation, it is retained in validation.

### 4.3. Resource Enforcement & Sparse/Dense Safety
- Static plan check via `PreprocessingCompiler` prior to execution.
- Dynamic runtime check: actual memory bytes are measured after materialization. If actual memory exceeds `max_worker_rss_bytes` or `worker_memory_mib` from `ResourcePolicy`, `MemoryBudgetExceededError` is raised.
- `to_dense_matrix(max_allowed_bytes)` computes required dense buffer size ($N \times D \times 8$) before calling `.toarray()`, preventing accidental out-of-memory crashes on large sparse datasets.

### 4.4. Locked Refit Semantics
- During search, pipelines are fit on inner training folds and evaluate on inner validation folds.
- After empirical selection freezes a finalist, the locked recipe is refitted strictly on the full training partition (`outer_train_row_ids`).
- Validation, test, or holdout rows are never included in the refit boundary.

---

## 5. Verification & Test Evidence

### Test Commands Executed:
```bash
# 1. Foundation-2 Execution Engine Tests (22 tests)
pytest tests/v6/test_v6_preprocessing_execution.py -v

# 2. Complete Test Suite: Foundation-1 + Foundation-2 + Mainline Core + Gate 6 Operational (67 tests)
pytest tests/v6/test_v6_preprocessing_foundation.py \
       tests/v6/test_v6_preprocessing_execution.py \
       tests/v6/test_v6_mainline_core.py \
       tests/v6/test_gate6_s20c_operational.py -v
```

### Exact Test Suite Results:
| Test File | Passed | Failed | Execution Time | Description |
|---|---|---|---|---|
| `test_v6_preprocessing_foundation.py` | 18 | 0 | 1.1s | Foundation-1: intake, type inference, registry, compiler |
| `test_v6_preprocessing_execution.py` | 22 | 0 | 16.9s | Foundation-2: fold execution, leakage guards, refit, mainline seam |
| `test_v6_mainline_core.py` | 11 | 0 | 75.3s | Core V1: binary, multiclass, regression, leakage, tiebreak |
| `test_gate6_s20c_operational.py` | 16 | 0 | 227.4s | Gate 6: isolated workers, split custody, cold restart |
| **Total** | **67** | **0** | **320.78s (5m 20s)** | **100% Pass Rate (Zero Regressions)** |

### Detailed Breakdown of Foundation-2 Test Gates (A through V + Mainline):
- **Test A (`test_fold_local_median_leakage`)**: PASSED. Train median (15.0) imputes val null, ignoring val median (150.0).
- **Test B (`test_fold_local_mean_leakage`)**: PASSED. Train mean (15.0) imputes val null, ignoring val mean (150.0).
- **Test C (`test_fold_local_scaler_leakage`)**: PASSED. Train mean=15, std=5 scales val values (17.0, 37.0) rather than val stats.
- **Test D (`test_one_hot_vocab_train_only`)**: PASSED. Val category "C" produces zeros; no new columns added.
- **Test E (`test_ordinal_vocab_train_only`)**: PASSED. Val category "cherry" mapped to `-1.0` (unknown).
- **Test F (`test_unseen_validation_category_deterministic`)**: PASSED. Repeated transforms of unseen categories yield identical outputs.
- **Test G (`test_structural_drop_train_only`)**: PASSED. Columns constant or all-missing in train are dropped in val; variable columns in train are kept even if constant in val.
- **Test H (`test_pca_fit_train_only`)**: PASSED. PCA fit on train only; val projected onto train components.
- **Test I (`test_svd_incompatible_representation_rejection`)**: PASSED. SVD on raw text raises `RuntimeRepresentationIncompatibilityError`.
- **Test J (`test_deterministic_repeated_execution`)**: PASSED. Identical inputs/seeds produce identical digests and values.
- **Test K & L (`test_deterministic_feature_ordering_and_lineage`)**: PASSED. Stable feature order and exact lineage chains.
- **Test M (`test_sparse_one_hot_remains_sparse`)**: PASSED. `sparse_default` emits `scipy.sparse.csr_matrix`.
- **Test N (`test_unsafe_densification_rejected`)**: PASSED. Densification exceeding memory limit raises `MemoryBudgetExceededError`.
- **Test O (`test_actual_memory_resource_guard`)**: PASSED. Materialization exceeding `ResourcePolicy` raises `MemoryBudgetExceededError`.
- **Test P (`test_native_categorical_metadata_preserved`)**: PASSED. `native_categorical_columns` and indices preserved in feature view.
- **Test Q (`test_invalid_schema_at_transform_rejected`)**: PASSED. Missing required input column raises `TransformSchemaMismatchError`.
- **Test R (`test_arbitrary_code_still_impossible`)**: PASSED. OperatorInvocation rejects lambdas and non-primitives.
- **Test S (`test_fitted_transform_path_cannot_refit`)**: PASSED. Multiple transforms on extreme values leave fitted statistics unchanged.
- **Test T (`test_locked_refit_uses_training_partition_only`)**: PASSED. `refit_locked_recipe()` refits solely on train partition.
- **Test U (`test_program_digest_preserved_through_execution_provenance`)**: PASSED. Program and pipeline digests preserved in view.
- **Test V (`test_non_finite_transformed_output_handled`)**: PASSED. Zero variance protected against division by zero.
- **Mainline Integration (`test_mainline_orchestrator_preprocessing_integration`)**: PASSED. Full 9-stage pipeline runs with `PreprocessingProgram`, storing search pipeline, locked pipeline, and frozen recipe.

---

## 6. Unresolved Limitations & Architectural Observations

1. **Text and Datetime Feature Engineering**: Foundation-2 intentionally limits text and datetime execution. Text columns require an explicit tokenizer/vectorizer operator before SVD can execute; SVD on raw text appropriately fails closed. Datetime decomposition operators are deferred to Foundation-3.
2. **FeatureProgram vs PreprocessingProgram Synergy**: In `v6_mainline.py`, `FeatureProgram` (Stage 5 deterministic arithmetic features) and `PreprocessingProgram` (deterministic transforms) operate sequentially. A unified representation compiler can merge both into a single DAG in future milestones.

---

## 7. Recommended Next Step: Foundation-3

As recommended in the architectural roadmap:
- **`STEP_ID: V6-PREPROC-FOUNDATION-3`**: *Deterministic Preprocessing Planner, Candidate Census, Fold-Local OOF Evaluation, Empirical Comparison, and Experiment Ledger.*
- This milestone will establish the empirical evaluation and candidate comparison substrate, generating the ground-truth benchmark data required before plugging in LLM proposal specialists.

*(Execution stopped here for human review.)*
