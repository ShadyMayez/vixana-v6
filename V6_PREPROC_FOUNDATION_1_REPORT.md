# Vixana V6 AutoML Preprocessing Foundation Report
**Step ID:** `STEP_ID: V6-PREPROC-FOUNDATION-1`  
**Branch:** `v6/automl-next`  
**Architectural Contract:** *Agents propose. Deterministic services validate and execute.*  
**Date:** 2026-09-28  
**Status:** COMPLETE (Ready for Human Review)

---

## 1. Executive Summary

In `STEP_ID: V6-PREPROC-FOUNDATION-1`, we implemented the deterministic data processing foundation for Vixana V6 on the `v6/automl-next` branch. This layer replaces the legacy, ad-hoc matrix materialization and row-0-dependent type inference with a robust, type-safe, and statically verifiable preprocessing architecture.

All five mandatory corrections from the Senior Architect Review were incorporated:
1. **Arrow as Canonical Intake**: Standard intake representation is `pyarrow.Table`. Pandas `DataFrame` and Python `Mapping` are intake adapters that normalize deterministically into canonical Arrow tables.
2. **Conservative Boolean Inference**: Strings (`"0"`, `"1"`, `"true"`, `"false"`, `"yes"`, `"no"`) and numeric flags are not auto-coerced to boolean; they remain `CATEGORICAL` or `NUMERIC_INTEGER` unless explicitly typed.
3. **Conservative Datetime Inference**: Only native Arrow timestamp/date types or strict ISO-8601 calendar-validated string formats are recognized as `DATETIME`. Ambiguous date-like strings conservatively remain `CATEGORICAL` or `TEXT`.
4. **Peak Memory Safety Validation**: Dimension and resource compatibility checks compute peak memory consumption ($M_{\text{peak}} = M_{\text{final}} + M_{\text{temp}} + M_{\text{copy}} + M_{\text{working}}$) and validate strictly against the active `ResourcePolicy` without hardcoding limits.
5. **Structural Impossibility of Arbitrary Code**: The `PreprocessingProgram` schema guarantees safety by construction. Invocation payloads accept only registered operator IDs, parameter profile IDs, and bounded primitives. No executable code, callables, lambdas, or AST expressions can enter the system.

No production HTTP API endpoints, CLI routines, or legacy V5 pipelines were modified. All 45 tests across the new foundation and the existing operational gate passed with zero regressions.

---

## 2. Deliverables & Module Breakdown

### 2.1. Robust Deterministic Type Inference
- **Path:** `backend/automl/v6/type_inference.py`
- **Classes & Functions:**
  - `InferredType` (Enum): `NUMERIC_FLOAT`, `NUMERIC_INTEGER`, `BOOLEAN`, `CATEGORICAL`, `DATETIME`, `TEXT`, `ALL_MISSING`, `UNSUPPORTED`.
  - `infer_column_type(column, sample_budget=5000, text_distinct_ratio_threshold=0.5, text_mean_length_threshold=32.0)`
- **Behavior & Safeguards:**
  - Scans up to `sample_budget` values across the column.
  - Immune to row-0 nulls (scans until valid non-null samples are evaluated).
  - Flags mixed types (e.g. integer and string mixed in the same column) as `UNSUPPORTED`.
  - Distinguishes low-cardinality strings (`CATEGORICAL`) from long, high-entropy strings (`TEXT`).

### 2.2. Dataset Processing Profile Schema & Service
- **Path:** `backend/automl/v6/dataset_processing_profile.py`
- **Classes & Functions:**
  - `normalize_to_arrow_table(data)`: Normalizes `pyarrow.Table`, `pd.DataFrame`, and `Mapping[str, Sequence[Any]]` into canonical Arrow representation.
  - `NumericColumnDescriptor`: Computes finite count, min, max, mean, median, standard deviation, IQR, quantiles (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99), skewness, and unique ratio.
  - `CategoricalColumnDescriptor`: Cardinality, missing count, rare-level fraction, and top frequency summaries.
  - `DatasetRepresentationEstimate`: Estimated dense/sparse dimensions and dense/sparse memory sizes.
  - `TargetDescriptor`: Task type, class count, class frequencies, imbalance ratio, and regression metrics.
  - `DatasetProcessingProfile`: Complete dataset profile, serializable to dictionary and canonical JSON, with a deterministic SHA-256 digest (`profile_digest`).
  - `build_dataset_processing_profile(data, target_column, ...)`: Deterministic extraction service.

### 2.3. Preprocessing Operator Registry
- **Path:** `backend/automl/v6/preprocessing_registry.py`
- **Classes & Functions:**
  - Enums: `OperatorPhase`, `BranchKind`, `FitScope`, `SparseBehavior`, `DenseBehavior`, `ResourceClass`.
  - `OperatorParameterProfile`: Declares parameter types, defaults, and allowable bounds.
  - `OperatorDefinition`: Declares operator capabilities, ordering constraints, supported inputs/outputs, and memory overhead multipliers.
  - `PreprocessingOperatorRegistry`: Static, immutable registry.
- **Initial 13 Registered Operators:**
  1. `STRUCTURAL_DROP_ALL_MISSING` (Drops 100% missing columns)
  2. `STRUCTURAL_DROP_CONSTANT` (Drops zero-variance columns)
  3. `NUMERIC_IMPUTE_MEDIAN` (Leakage-safe median imputation)
  4. `NUMERIC_IMPUTE_MEAN` (Leakage-safe mean imputation)
  5. `NUMERIC_STANDARD_SCALE` (Zero mean, unit variance scaling)
  6. `NUMERIC_ROBUST_SCALE` (Median and IQR scaling)
  7. `CATEGORICAL_IMPUTE_MISSING_TOKEN` (Imputes missing values with `__MISSING__`)
  8. `CATEGORICAL_ONE_HOT` (One-hot encoding for low cardinality)
  9. `CATEGORICAL_ORDINAL` (Integer index encoding)
  10. `NATIVE_CATEGORICAL_PASSTHROUGH` (Passes categorical series to GBDT native handlers)
  11. `PCA_VAR_95` (PCA retaining 95% variance; requires pre-imputed/scaled inputs)
  12. `TRUNCATED_SVD_128` (Truncated SVD for sparse/text representations)
  13. `NOOP` (Identity passthrough)

### 2.4. Typed Preprocessing Program Schema
- **Path:** `backend/automl/v6/preprocessing_programs.py`
- **Classes & Functions:**
  - `OperatorInvocation`: Typed invocation referencing an operator ID, parameter profile ID, parameter override map, output column names, and optional RNG seed. Validates that parameters contain only primitive types.
  - `BranchProgram`: Sequence of invocations for a single feature branch (`numeric`, `categorical`, `datetime`, `text`, or `composite`).
  - `PreprocessingProgramMetadata`: Source profile digest, target model family suitability, estimated peak memory, and authoring metadata.
  - `PreprocessingProgram`: Complete multi-branch pipeline with deterministic SHA-256 digest (`canonical_digest`).

### 2.5. Static Safety Validator and Compiler
- **Path:** `backend/automl/v6/preprocessing_compiler.py`
- **Classes & Functions:**
  - `CompilationIssue` / `CompilationResult`: Detailed validation outcome.
  - `PeakMemoryBreakdown`: Itemizes final matrix memory, temporary transform memory, estimator copy buffer, and operator working space.
  - `PreprocessingCompiler.compile_and_validate_plan(program, profile, resource_policy)`:
    - Verifies operator registration in `PreprocessingOperatorRegistry`.
    - Validates parameter profiles and type boundaries.
    - Validates feature branch compatibility (e.g. numerical operators on numeric branches).
    - Enforces strict execution ordering (e.g. imputation before scaling; scaling before PCA).
    - Detects illegal duplicates and mutually exclusive operator pairs.
    - Requires deterministic seeds for stochastic operators (e.g. SVD).
    - Validates estimated peak memory against `resource_policy.max_worker_rss_bytes` or `worker_memory_mib`.

---

## 3. Test Evidence

A dedicated unit test suite covering all 14 mandatory test cases and edge cases was created and executed alongside existing core and operational test gates:

```bash
pytest tests/v6/test_v6_preprocessing_foundation.py \
       tests/v6/test_v6_mainline_core.py \
       tests/v6/test_gate6_s20c_operational.py -v
```

### Test Results Breakdown:
- **`tests/v6/test_v6_preprocessing_foundation.py`**: **18 passed**
  - `test_arrow_canonical_intake_parity`: Confirms `pyarrow.Table`, `pd.DataFrame`, and `Mapping` produce identical canonical profiles and digests.
  - `test_deterministic_profile_reproduction`: Confirms identical data produces identical SHA-256 profile digests.
  - `test_row_0_null_type_inference`: Confirms nulls in row 0 do not bias type inference.
  - `test_late_non_null_type_inference`: Confirms nulls in the first 100 rows correctly resolve to numeric when values appear later.
  - `test_mixed_type_rejection`: Confirms mixed integer/string columns fail closed with `UNSUPPORTED`.
  - `test_all_missing_classification`: Confirms completely empty columns classify as `ALL_MISSING`.
  - `test_conservative_boolean_inference`: Confirms string booleans (`"0"`, `"1"`, `"true"`, `"yes"`) remain `CATEGORICAL`.
  - `test_conservative_datetime_inference`: Confirms non-ISO date strings remain `CATEGORICAL` or `TEXT`.
  - `test_registry_unknown_operator_rejection`: Confirms unknown operator IDs are rejected by the compiler.
  - `test_unknown_parameter_profile_rejection`: Confirms invalid parameter profiles are rejected.
  - `test_illegal_ordering_rejection`: Confirms scaling before imputation is rejected.
  - `test_duplicate_operator_rejection`: Confirms duplicate operators on the same branch are rejected.
  - `test_missing_stochastic_seed_rejection`: Confirms stochastic operators without seeds are rejected.
  - `test_incompatible_input_type_rejection`: Confirms categorical operators on numeric branches are rejected.
  - `test_predicted_ram_overflow_rejection`: Confirms pipelines exceeding the memory budget fail static compilation.
  - `test_deterministic_canonical_program_digest`: Confirms deterministic SHA-256 program digests.
  - `test_arbitrary_code_cannot_enter_program_schema`: Confirms schemas reject callables or executable objects.
  - `test_valid_preprocessing_plan_compilation`: Confirms an end-to-end multi-branch program compiles successfully.
- **`tests/v6/test_v6_mainline_core.py`**: **11 passed**
  - Confirms zero regressions across existing binary, multiclass, regression, missing values, and leakage guards.
- **`tests/v6/test_gate6_s20c_operational.py`**: **16 passed**
  - Confirms zero regressions across split custody, R execution boundary, worker failure handling, and durability.

**Overall Summary:** `45 passed in 295.50s (0:04:55) — 100% pass rate`.

---

## 4. Architectural Integration Map into V6 Mainline

The diagram below illustrates how `STEP_ID: V6-PREPROC-FOUNDATION-1` integrates into the broader V6 AutoML execution flow, and how the upcoming execution step (`V6-PREPROC-FOUNDATION-2`) will replace the current ad-hoc `to_matrix()` float coercion.

```text
========================================================================================================
CURRENT MAINLINE FLOW (PRE-FOUNDATION):
[Raw Data] -> [Split Engine] -> [V6MainlineOrchestrator] -> [Ad-Hoc to_matrix() float coercion] -> [LightGBM/CatBoost]
                                                                (Leakage risk, no typed plans)
========================================================================================================

TARGET MAINLINE FLOW (POST-FOUNDATION):

[Raw Input (DataFrame / Dict / Arrow)]
                   │
                   ▼  (normalize_to_arrow_table)
       [Canonical pyarrow.Table]
                   │
                   ▼  (SplitCustodyService)
       [Train / Validation Splits]
                   │
                   ▼  (build_dataset_processing_profile)
       [DatasetProcessingProfile] (SHA-256 Digest)
                   │
                   ├──────────────────────────────────────┐
                   ▼                                      ▼
       [Deterministic Baseline Planner]     [Future Data Processing Agent]
                   │                               (Proposes typed JSON)
                   └───────────────────┬──────────────────┘
                                       │
                                       ▼
                           [PreprocessingProgram]
                                       │
                                       ▼  (compile_and_validate_plan)
                           [PreprocessingCompiler]
                                       │
                                       ├─ Reject invalid operators / orderings
                                       ├─ Reject peak RAM overflows (ResourcePolicy)
                                       └─ Issue Validated Executable Plan
                                       │
                   ┌───────────────────┴───────────────────┐
                   ▼                                       ▼
        [Fold-Local Pipeline Fit]               [Full Dataset Refit Pipeline]
         (Foundation-2 Executor)                 (Foundation-2 Refit Path)
                   │                                       │
                   ▼                                       ▼
        [OOF Matrix Materialization]            [Production Model Artifacts]
                   │
                   ▼
      [V6 Model Router & Ensembles]
```

### Planned Mainline Hooks:
1. **Intake Normalization (`V6MainlineOrchestrator.fit`)**: Accept Arrow, DataFrame, or mapping, normalizing to canonical Arrow tables prior to split custody partitioning.
2. **Profiling Step**: Call `build_dataset_processing_profile()` on the training split to produce the authoritative `DatasetProcessingProfile`.
3. **Program Synthesis / Planning**: Generate a default deterministic `PreprocessingProgram` (or accept a validated agent proposal).
4. **Static Compilation**: Execute `compile_and_validate_plan(program, profile, resource_policy)` before allocating fold workers or fitting estimators.
5. **Execution**: Pass the validated `PreprocessingProgram` to the fold execution worker to fit transformers fold-locally.

---

## 5. Next Steps

Execution stops here for human review as instructed.

Upon explicit human authorization, the next planned step is:
- **`STEP_ID: V6-PREPROC-FOUNDATION-2`**: *Fold-Local Pipeline Execution Engine, Transformer Operators Implementation, and Leakage-Safe Materialization.*
