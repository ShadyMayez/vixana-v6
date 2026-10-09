# Vixana V6 Modeling Foundation Milestone 1 Report
**STEP_ID:** `V6-MODELING-FOUNDATION-1`  
**Title:** Typed Modeling Language, Learner Capability Registry, Hyperparameter Contract, Compatibility Compiler, and Preprocessing-to-Modeling Handoff  
**Branch:** `v6/automl-next`  
**Architectural Contract:** *Agents propose. Deterministic services validate. Deterministic services execute. Empirical OOF evidence decides.*  
**Status:** COMPLETE & VERIFIED (Ready for Human Review)  
**Date:** 2026-09-28  

---

## 1. Executive Summary

In `STEP_ID: V6-MODELING-FOUNDATION-1`, we implemented the deterministic modeling language, learner capability registry, bounded hyperparameter search space contract, static compatibility compiler, and preprocessing-to-modeling handoff substrate for Vixana V6 on the `v6/automl-next` branch.

In strict adherence to the architectural rule:
- **No LLM Integration:** Neither the Data LLM nor the Modeling LLM was implemented or integrated; Qwen was not fine-tuned.
- **No HPO / Search Execution Yet:** Unrestricted Bayesian/Optuna HPO, bagging, stacking, and ensembles were not implemented in this milestone.
- **Language and Safety Substrate First:** This milestone establishes the deterministic modeling representation, capability boundaries, and fail-closed safety validators that future search engines (Foundation-2 and Foundation-3) and future LLM agents will target.
- **Accurate Model Portfolios:** Based on mechanical inspection of repository adapters, only genuine production adapters (`LogisticRegression`, `Ridge`, `HistGradientBoosting`, `ExtraTrees`, `CatBoost`) are registered as `AVAILABLE`. Descriptors without active production adapters (`LightGBM`, `XGBoost`, `RandomForest`) are formally classified as `STUB` and rejected by the compiler.
- **Mainline Handoff Enhancement:** `V6MainlineRunResult` was updated to directly expose `preprocessing_search_result`, providing direct downstream access to all survivor recipes while retaining 100% backward compatibility.

---

## 2. Deliverables & Component Breakdown

### 2.1. Deterministic Learner Capability Registry
- **File:** `backend/automl/v6/modeling_registry.py`
- **Classes & Contracts:**
  - `LearnerAvailabilityStatus` (Enum): `AVAILABLE`, `UNAVAILABLE`, `OPTIONAL_DEPENDENCY`, `STUB`, `UNSUPPORTED_TASK`.
  - `LearnerResourceProfile` (dataclass, frozen=True): Binds memory multipliers (e.g., 2.0x for linear, 3.0x for GBDT, 4.0x for ExtraTrees/CatBoost), expected worker threads, and GPU capabilities.
  - `LearnerCapabilityDescriptor` (dataclass, frozen=True): Binds learner ID, implementation ID, package version (dynamically queried without importing heavy modules), supported tasks, dense/sparse/native-categorical/missing-value capabilities, probability support, deterministic seed support, thread control, resource profile, availability status, hyperparameter schema version, and adapter identity.
  - `LearnerCapabilityRegistry`: Static, immutable registry. Provides `get()`, `is_available()`, `available_learners()`, `all_learners()`, `get_hyperparameter_space()`, and deterministic `digest`.
- **Learner Availability Matrix:**
  | Learner ID | Display Name | Task Support | Dense | Sparse | Native Cat | Probability | Availability | Status Rationale |
  |---|---|---|---|---|---|---|---|---|
  | `logistic_regression` | Logistic Regression | Binary, Multiclass | Yes | Yes | No | Yes | `AVAILABLE` | Active adapter in `learner_adapters.py` |
  | `ridge_regression` | Ridge Regression | Regression | Yes | Yes | No | No | `AVAILABLE` | Active adapter in `learner_adapters.py` |
  | `hist_gradient_boosting` | HistGBDT | Binary, Multiclass, Regression | Yes | No | Yes | Yes | `AVAILABLE` | Active adapter in `learner_adapters.py` |
  | `extra_trees` | Extra Trees | Binary, Multiclass, Regression | Yes | No | No | Yes | `AVAILABLE` | Active adapter in `learner_adapters.py` |
  | `catboost` | CatBoost | Binary, Multiclass, Regression | Yes | No | Yes | Yes | `AVAILABLE` | Active adapter in `learner_adapters.py` |
  | `lightgbm` | LightGBM | Binary, Multiclass, Regression | Yes | Yes | Yes | Yes | `STUB` | Registered in legacy census, adapter missing in V6 |
  | `xgboost` | XGBoost | Binary, Multiclass, Regression | Yes | Yes | Yes | Yes | `STUB` | Registered in legacy census, adapter missing in V6 |
  | `random_forest` | Random Forest | Binary, Multiclass, Regression | Yes | No | No | Yes | `STUB` | Registered in legacy census, adapter missing in V6 |

### 2.2. Typed Closed Modeling Program Schema
- **File:** `backend/automl/v6/modeling_programs.py`
- **Classes & Contracts:**
  - `ModelingProgram` (dataclass, frozen=True):
    - `program_id: str`
    - `learner_id: str`
    - `preprocessing_program_digest: str` (Cryptographically binds the specific preprocessing survivor recipe!)
    - `hyperparameters: dict[str, Any]` (Validated primitive parameters)
    - `seed: int`
    - `task_type: TaskType`
    - `metric_contract: str`
    - `resource_contract_version: str`
    - `schema_version: str`
  - **Closed Schema Guarantees:**
    - Schema validation in `__post_init__` structurally rejects callables, lambdas, code objects, arbitrary Python objects, imports, and non-primitives.
    - Explicitly rejects `NaN` and `Inf` float parameter values.
    - Strictly validates that `preprocessing_program_digest` is a 64-character hexadecimal SHA-256 string.
    - Requires non-negative integer seeds.
  - **Deterministic Canonical Digest:**
    - `program.canonical_digest` hashes normalized JSON according to RFC 8785, strictly omitting wall-clock timestamps, duration, and process IDs.

### 2.3. Bounded Hyperparameter Search Space Contract
- **File:** `backend/automl/v6/modeling_programs.py`
- **Parameter Descriptors:**
  - `IntegerParameter(name, min_val, max_val, default, step, log_scale)`: Rejects non-integers (including booleans) and out-of-bounds values.
  - `FloatParameter(name, min_val, max_val, default, step, log_scale)`: Rejects non-floats, non-finite values (`NaN`, `Inf`), and out-of-bounds values.
  - `CategoricalParameter(name, allowed_values, default)`: Rejects non-strings and values not in the allowed choice set.
  - `BooleanParameter(name, default)`: Rejects non-booleans.
  - `HyperparameterSpace`: Container grouping declared parameters for a learner, providing `validate_parameters()` and `default_parameters()`.
- **Curated Search Surfaces:**
  - `logistic_regression`: `C` [0.001, 100.0] (log), `max_iter` [50, 1000], `solver` ("lbfgs", "saga"), `penalty` ("l2").
  - `ridge_regression`: `alpha` [0.001, 100.0] (log), `solver` ("auto", "saga").
  - `hist_gradient_boosting`: `max_iter` [20, 200], `max_depth` [3, 12], `learning_rate` [0.01, 0.3] (log), `min_samples_leaf` [5, 50], `l2_regularization` [0.0, 10.0].
  - `extra_trees`: `n_estimators` [20, 150], `max_depth` [3, 20], `min_samples_split` [2, 20], `min_samples_leaf` [1, 10], `max_features` ("sqrt", "log2").
  - `catboost`: `iterations` [30, 300], `depth` [3, 8], `learning_rate` [0.01, 0.3] (log), `l2_leaf_reg` [1.0, 10.0].

### 2.4. Fail-Closed Modeling Compatibility Compiler
- **File:** `backend/automl/v6/modeling_compiler.py`
- **Classes & Contracts:**
  - `ModelingCompilationStatus` (Enum): `VALID`, `REJECTED`.
  - `ModelingCompilationRejectionReason` (Enum):
    - `UNKNOWN_LEARNER`, `LEARNER_STUB`, `LEARNER_UNAVAILABLE`
    - `UNSUPPORTED_TASK`, `TARGET_TASK_MISMATCH`
    - `PREPROCESSING_DIGEST_MISMATCH`
    - `SPARSE_INCOMPATIBLE`, `DENSE_INCOMPATIBLE`, `NATIVE_CATEGORICAL_INCOMPATIBLE`
    - `PROBABILITY_UNSUPPORTED`
    - `UNKNOWN_HYPERPARAMETER`, `INVALID_HYPERPARAMETER_TYPE`, `HYPERPARAMETER_OUT_OF_BOUNDS`, `HYPERPARAMETER_NON_FINITE`
    - `MISSING_DETERMINISTIC_SEED`, `FEATURE_DIMENSIONALITY_ZERO`, `MEMORY_BUDGET_EXCEEDED`
  - `ModelingCompilationIssue`: Structured issue recording rejection code, human-readable message, parameter name, and context.
  - `ModelingCompilationResult`: Immutable result containing compilation status, boolean admission flag, list of rejection codes/reasons, estimated peak memory bytes, diagnostics, and deterministic SHA-256 digest.
  - `ModelingCompatibilityCompiler`: Statically compiles and validates a `ModelingProgram` against a feature view, `TaskSpec`, and `ResourcePolicy`.

### 2.5. Mainline Run Result Handoff Enhancement
- **Files Modified:**
  - `backend/automl/v6/v6_mainline_contracts.py`: Added `preprocessing_search_result: Any | None = None` to `V6MainlineRunResult`.
  - `backend/automl/v6/v6_mainline.py`: Passed `preprocessing_search_result=self._preprocessing_search_result` to `V6MainlineRunResult`.
  - `backend/automl/v6/preprocessing_compiler.py`: Updated `_resolve_resource_limit_bytes` to support `Mapping` dictionary inputs.

---

## 3. Preprocessing-to-Modeling Handoff Topology

In accordance with the review principles established in `Foundation-3-HR1`:
- **All Survivors Preserved:** The Modeling layer is designed to consume the complete `PreprocessingSearchResult.survivors` tuple, never only `survivors[0]`.
- **Search Topology:** Supports the future joint optimization topology:
  $$\text{Preprocessing Survivor}_i \times \text{Learner}_j \times \text{Hyperparameters}_k$$
- **Cryptographic Binding:** Each `ModelingProgram` explicitly binds `preprocessing_program_digest`. The compiler statically verifies that the feature view presented to the learner was derived from the exact recipe bound by the model program.

---

## 4. Verification & Regression Evidence

A dedicated unit test suite covering Gates A through X and mainline handoffs was created in `tests/v6/test_v6_modeling_foundation.py`.

### 4.1. Gate Traceability Matrix

| Gate | Verification Target | Test Function | Result |
|---|---|---|---|
| **A** | Registry deterministic digest | `test_a_registry_deterministic` | **PASS** |
| **B** | Registry learner IDs unique | `test_b_registry_learner_ids_unique` | **PASS** |
| **C** | Unavailable/stub learner rejected | `test_c_unavailable_or_stub_learner_rejected` | **PASS** |
| **D** | Supported task accepted | `test_d_supported_task_accepted` | **PASS** |
| **E** | Unsupported task rejected | `test_e_unsupported_task_rejected` | **PASS** |
| **F** | Sparse compatibility enforced | `test_f_sparse_compatibility_enforced` | **PASS** |
| **G** | Dense compatibility enforced | `test_g_dense_compatibility_enforced` | **PASS** |
| **H** | Native categorical compatibility enforced | `test_h_native_categorical_compatibility_enforced` | **PASS** |
| **I** | Probability requirement enforced | `test_i_probability_requirement_enforced` | **PASS** |
| **J** | Unknown hyperparameter rejected | `test_j_unknown_hyperparameter_rejected` | **PASS** |
| **K** | Wrong hyperparameter type rejected | `test_k_wrong_hyperparameter_type_rejected` | **PASS** |
| **L** | Out-of-range hyperparameter rejected | `test_l_out_of_range_hyperparameter_rejected` | **PASS** |
| **M** | NaN / Inf parameter values rejected | `test_m_nan_inf_rejected` | **PASS** |
| **N** | Missing deterministic seed rejected | `test_n_missing_deterministic_seed_rejected` | **PASS** |
| **O** | Canonical ModelingProgram digest deterministic | `test_o_canonical_modeling_program_digest_deterministic` | **PASS** |
| **P** | Digest changes when scientific config changes | `test_p_digest_changes_when_scientific_config_changes` | **PASS** |
| **Q** | Timestamps absent from scientific identity | `test_q_timestamps_absent_from_scientific_identity` | **PASS** |
| **R** | Preprocessing digest binding enforced | `test_r_preprocessing_digest_binding_enforced` | **PASS** |
| **S** | All preprocessing survivors remain representable | `test_s_all_preprocessing_survivors_remain_representable` | **PASS** |
| **T** | Survivors[0] not only modeling input | `test_t_survivors_0_not_only_modeling_input` | **PASS** |
| **U** | Resource rejection fail-closed | `test_u_resource_rejection_fail_closed` | **PASS** |
| **V** | Rejection codes deterministic | `test_v_rejection_codes_deterministic` | **PASS** |
| **W** | No arbitrary executable objects accepted | `test_w_no_arbitrary_executable_objects_accepted` | **PASS** |
| **X** | Outer_eval absent from modeling contract | `test_x_outer_eval_absent_from_modeling_foundation_contract` | **PASS** |
| **Mainline** | Result handoff backward compatibility | `test_mainline_run_result_exposes_preprocessing_search_result` | **PASS** |
| **Space** | Default parameters validity | `test_default_hyperparameters_valid_for_all_learners` | **PASS** |
| **Filter** | Learner task filtering | `test_available_learners_task_filtering` | **PASS** |
| **Adversarial** | Outer eval tampering produces 0-delta | `test_adversarial_outer_eval_tampering_zero_impact_on_modeling_compilation` | **PASS** |

---

## 5. Success Condition Checklist & Status

```text
STEP_STATUS:
PASS

ACTIVE_LEARNER_FAMILIES:
- LogisticRegression (logistic_regression)
- RidgeRegression (ridge_regression)
- HistGradientBoosting (hist_gradient_boosting)
- ExtraTrees (extra_trees)
- CatBoost (catboost)

STUB_OR_UNAVAILABLE_LEARNERS:
- LightGBM (lightgbm) [STUB]
- XGBoost (xgboost) [STUB]
- RandomForest (random_forest) [STUB]

LEARNER_CAPABILITY_REGISTRY:
COMPLETE

MODELING_PROGRAM_SCHEMA:
COMPLETE

BOUNDED_HYPERPARAMETER_CONTRACT:
COMPLETE

COMPATIBILITY_COMPILER:
COMPLETE

ALL_PREPROCESSING_SURVIVORS_CONSUMABLE:
YES

OUTER_EVAL_EXCLUDED:
YES

MAINLINE_RESULT_HANDOFF:
COMPLETE

MODELING_LLM_INTEGRATED:
NO

FULL_HPO_STARTED:
NO

REGRESSION_TESTS:
136 / 136 PASS (100% Green)

READY_FOR_MODELING_FOUNDATION_2:
YES

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
