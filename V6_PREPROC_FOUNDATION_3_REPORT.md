# Vixana V6 Preprocessing Foundation Milestone 3 Report
**STEP_ID:** `V6-PREPROC-FOUNDATION-3`  
**Title:** Deterministic Preprocessing Candidate Planner, Candidate Census, Fold-Local OOF Evaluation, Empirical Comparison, Survivor Selection, Experiment Ledger, and Evidence Artifacts  
**Branch:** `v6/automl-next`  
**Status:** COMPLETED & VERIFIED (108/108 tests passing, 0 failures, 100% green)

---

## 1. Executive Summary

Milestone 3 of the Vixana V6 AutoML data processing subsystem establishes the complete **deterministic empirical preprocessing-search substrate**. Following the core architectural contract:

> **Agents propose. Deterministic services validate. Deterministic services execute. Empirical OOF evidence decides.**

This step operationalizes the lifecycle from `DatasetProcessingProfile` through candidate proposal, static validation, capability-aware probe model evaluation across inner development out-of-fold partitions, metric aggregation, survivor selection, and append-only experiment ledger recording.

### Key Boundary Enforcements
1. **Model-Dependent Preprocessing Evidence:** Preprocessing quality is explicitly evaluated through a fixed, versioned, deterministic **probe model set** (`probe_linear`, `probe_gbdt`, `probe_extra_trees`). Preprocessing candidates are never declared universally optimal independently of learners.
2. **Survivor Set, Not Universal Winner:** Search yields a bounded survivor set (family champions + mandatory baseline retention + metric tolerance candidates) preserved for the downstream modeling layer.
3. **Strict Split Custody & True Inner OOF:** Evaluation runs strictly over the development partition (`outer_train_row_ids`), which is deterministically partitioned into $K$ disjoint folds. Every development row is predicted out-of-fold. The protected evaluation partition (`outer_eval_row_ids`) is strictly forbidden from participating in search, tuning, or survivor selection.
4. **Adversarial Tampering Proof:** Mutating `outer_eval` features and targets drastically leaves the preprocessing candidate census, inner fold evidences, aggregate metrics, and survivor set 100% identical.
5. **No Timestamps in Scientific Identity:** All cryptographic digests (`canonical_digest`, `scientific_digest`) completely exclude wall-clock timestamps and execution durations, ensuring identical runs yield identical hashes across machines and executions.

---

## 2. Updated Architecture & Lifecycle Flow

```
                      Raw Input Dataset
                             |
                             v
                   Canonical pyarrow.Table
                             |
                             v
                 DatasetProcessingProfile
                             |
                             v
           Deterministic Preprocessing Planner
                             |
                             v
              Candidate PreprocessingPrograms
                             |
                             v
                 Compiler + Resource Admission
                             |
              +--------------+--------------+
              |                             |
              v                             v
       Rejected Census               Admitted Census
  (COMPILE / RESOURCE / DUP)                |
                                            v
                                 Development OOF Folds
                            (outer_train partitioned into K)
                                            |
                         +------------------+------------------+
                         |                                     |
                         v                                     v
                   Fold Train Row IDs                 Fold Val Row IDs
                         |                                     |
                         v                                     |
                 FIT Preprocessing                             |
                         |                                     |
                         v                                     v
                  Transform Train                       Transform Val
                         |                                     |
                         v                                     v
                 Fixed Probe Model                   Validation Prediction
                         |                                     |
                         +------------------+------------------+
                                            |
                                            v
                                 Inner OOF Evidence
                         (Concatenated Val Row Predictions)
                                            |
                                            v
                                  Complete OOF Check
                               (Fail-closed on mismatch)
                                            |
                                            v
                                    Experiment Ledger
                               (Cryptographic Scientific IDs)
                                            |
                                            v
                                 Deterministic Comparison
                                 (Cascade: Metric -> Cost)
                                            |
                                            v
                                      Survivor Set
                             (Champions + Baseline + Margin)
                                            |
                                            v
                               [Downstream Modeling Layer]
                                            |
                       =====================+=====================
                       CRITICAL BOUNDARY: OUTER EVAL IS ISOLATED
                       =====================+=====================
                                            |
                                            v
                                   Locked Recipe Refit
                                   (on outer_train ONLY)
                                            |
                                            v
                                    Single Transform
                                   (on outer_eval ONLY)
```

---

## 3. Files Created and Modified

| File | Status | Description |
|---|---|---|
| `backend/automl/v6/preprocessing_probe_models.py` | **Created** | Versioned deterministic probe model descriptors (`probe_linear`, `probe_gbdt`, `probe_extra_trees`), capability-based compatibility checker (`is_compatible`), and fold fit/predict handlers. |
| `backend/automl/v6/preprocessing_planner.py` | **Created** | Deterministic Preprocessing Candidate Planner and Candidate Census (`CandidateCensusEntry`, `PreprocessingCandidateCensus`, `PlannerConfig`). Enforces bounded profile-motivated archetypes and canonical deduplication. |
| `backend/automl/v6/preprocessing_search.py` | **Created** | Fold-local OOF execution engine, development fold generator, metric aggregator, survivor selector (`SurvivorRecipeDescriptor`), typed OOF prediction artifact (`OutOfFoldPredictionArtifact`), and append-only experiment ledger (`PreprocessingExperimentLedger`). |
| `backend/automl/v6/preprocessing_programs.py` | **Modified** | Added `canonical_digest` alias and `invocations` property across branches (`numeric_branch`, `categorical_branch`, `text_branch`, `global_transforms`). |
| `backend/automl/v6/preprocessing_compiler.py` | **Modified** | Added `memory_threshold_bytes` extraction support to `_resolve_resource_limit_bytes` for Gate 6 resource policy compatibility. |
| `backend/automl/v6/v6_mainline.py` | **Modified** | Integrated Foundation-3 seam behind `enable_deterministic_preprocessing_search` flag in `V6MainlineOrchestrator`, while strictly preserving explicit `preprocessing_program` and legacy compatibility paths. Added `preprocessing_search_result` property. |
| `tests/v6/test_v6_preprocessing_search.py` | **Created** | 41 unit and integration tests covering Gates A through AO (determinism, isolation, OOF coverage, capability checks, tie-breaking, ledger integrity, and adversarial tampering). |

---

## 4. Subsystem Design & Technical Details

### 4.1 Probe Model Contract & Capability-Based Compatibility
Instead of scattered `if model == "catboost"` ad-hoc checks, probe models declare static capabilities via `ProbeModelDescriptor`:
- `supports_native_categorical: bool`
- `requires_scaling: bool`
- `supports_sparse: bool`
- `supported_tasks: tuple[TaskType, ...]`

| Probe ID | Family | Supported Tasks | Native Categorical | Requires Scaling | Sparse Support |
|---|---|---|---|---|---|
| `probe_linear` | `linear` | Binary, Multiclass, Regression | No | Yes | Yes |
| `probe_gbdt` | `tree_gbdt` | Binary, Multiclass, Regression | Yes | No | No |
| `probe_extra_trees` | `tree_forest` | Binary, Multiclass, Regression | No | No | No |

When an admitted preprocessing program produces a feature view (e.g. `NATIVE_CATEGORICAL`), `is_compatible(view)` validates capability compatibility. Incompatible pairs are skipped and recorded in the aggregate evidence and ledger as `INCOMPATIBLE_PROBE` with a descriptive failure rationale.

### 4.2 Candidate Planner Rules & Census Schema
The planner avoids combinatorial explosion by generating at most 8 bounded, profile-motivated candidate archetypes:
1. `baseline_minimal`: Median numeric imputation, missing token + ordinal categorical encoding, no scaling (ideal fast tree baseline).
2. `standard_scaled_linear`: Mean numeric imputation, standard scaling, missing token + dense one-hot encoding (linear model representation).
3. `robust_scaled_linear`: Median numeric imputation, robust IQR scaling, missing token + dense one-hot encoding (outlier-resilient linear representation).
4. `native_categorical_trees`: Median numeric imputation, native categorical passthrough (HistGBDT representation; generated only if categoricals exist).
5. `sparse_one_hot_linear`: Median numeric imputation, standard scaling, missing token + sparse one-hot encoding (sparse linear representation).
6. `unscaled_trees_fast`: Median numeric imputation, ordinal encoding without tokens (minimal unscaled tree representation).
7. `drop_nulls_robust`: Structural dropping of all-null columns, median imputation, robust scaling, ordinal encoding (generated only if all-null columns exist).
8. `pca_compressed`: Mean imputation, standard scaling, ordinal encoding, 95% variance PCA compression (generated only if $\ge 2$ numeric columns exist and `allow_pca=True`).

Every candidate is compiled via `compile_and_validate_plan()` and admitted or rejected into the census:
- `CensusEntryStatus`: `PROPOSED`, `DUPLICATE`, `COMPILE_REJECTED`, `RESOURCE_REJECTED`, `ADMITTED`, `EVALUATION_FAILED`, `EVALUATED`, `SURVIVOR`, `DOMINATED`.
- Deduplication: Identified by `PreprocessingProgram.canonical_digest`. If two candidates compile to the same canonical program, the latter is preserved as `DUPLICATE`.

### 4.3 True Development Out-of-Fold (OOF) Execution
- `generate_development_folds` partitions `outer_train_row_ids` into $K$ disjoint partitions using `StratifiedKFold` (for classification) or `KFold` (for regression).
- Invariants checked:
  - $\bigcup_{k=0}^{K-1} \text{fold\_val\_row\_ids} = \text{outer\_train\_row\_ids}$.
  - Folds are mutually disjoint: $\text{val}_i \cap \text{val}_j = \emptyset$ for $i \ne j$.
  - Within each fold: $\text{train}_k \cap \text{val}_k = \emptyset$.
- Complete OOF Coverage: Every development row is predicted out-of-fold exactly once. The engine checks coverage and fails closed with `IncompleteOOFCoverageError` if any row is missed or duplicated.

### 4.4 Deterministic Survivor Selection & Tie-Breaking Cascade
Survivor selection retains up to `max_survivors` (default 3) candidates based on empirical OOF evidence:
1. **Family Champions:** The top-performing candidate for each compatible probe family (`linear`, `tree_gbdt`, `tree_forest`).
2. **Mandatory Baseline:** Retention of `baseline_minimal` (`cand_01`) if validly evaluated.
3. **Metric Margin:** Retention of candidates within `tolerance` (default 5%) of the best family metric.
4. **Deterministic Tie-Breaking Cascade:**
   1. Normalized primary metric (respecting `MAXIMIZE` or `MINIMIZE`).
   2. Lower peak memory bytes (`max_memory_bytes`).
   3. Lower feature width (`mean_feature_width`).
   4. Lower program operator complexity (`len(program.invocations)`).
   5. Lexicographical canonical program digest (`program.canonical_digest`).
   *(Zero stochastic or wall-clock tie-breaking).*

### 4.5 Experiment Ledger & Evidence Artifacts
- **Logical Append-Only Ledger:** Captures candidate ID, program digest, probe ID, fold ID, split digest, fold metric, and status.
- **Scientific Digest:** In `PreprocessingExperimentRecord`, `scientific_digest` is computed exclusively over scientific identity fields (`record_id`, `experiment_id`, `profile_digest`, `task_type`, `split_digest`, `fold_id`, `candidate_id`, `program_digest`, `probe_id`, `probe_config_digest`, `seed`, `compiler_status`, `pipeline_digest`, `metric_name`, `fold_metric`, `status`, `failure_reason`, and deterministic dimensions). The `timestamp_iso` and execution duration metrics are strictly excluded, ensuring bit-for-bit reproducibility.
- **OutOfFoldPredictionArtifact:** Contains `row_ids`, predictions, true targets, aggregate metric, and deterministic digest.

---

## 5. Mainline Integration Seam

In `backend/automl/v6/v6_mainline.py`, `V6MainlineOrchestrator` exposes:
```python
def run_pipeline(
    ...,
    preprocessing_program: Any | None = None,
    enable_deterministic_preprocessing_search: bool = False,
    preprocessing_search_config: Any | None = None,
) -> V6MainlineRunResult:
```
1. **Explicit Program Mode (`preprocessing_program is not None`):** Executes user/system-supplied PreprocessingProgram directly.
2. **Deterministic Search Mode (`enable_deterministic_preprocessing_search=True`):**
   - Profiles `outer_train_feat`.
   - Runs `PreprocessingSearchEngine.search()`.
   - Populates `orchestrator.preprocessing_search_result`.
   - Selects top survivor recipe and sets it as the active program for `inner_fit` and `inner_val`.
   - Locked Refit refits the active recipe strictly on `outer_train_feat` only, transforming `outer_eval_feat` and producing `FrozenPreprocessingRecipe`.
3. **Legacy Mode (`else`):** Maintains 100% backward compatibility via original matrix coercions.

---

## 6. Verification and Regression Gate Results

### 6.1 Test Execution Matrix

The full 5-suite regression gate was executed with Pytest 9.1.1 on Python 3.14.7:

```bash
pytest \
  tests/v6/test_v6_preprocessing_search.py \
  tests/v6/test_v6_preprocessing_foundation.py \
  tests/v6/test_v6_preprocessing_execution.py \
  tests/v6/test_v6_mainline_core.py \
  tests/v6/test_gate6_s20c_operational.py
```

### 6.2 Test Counts and Timing

| Test Suite | Purpose / Scope | Total Tests | Passed | Failed |
|---|---|---|---|---|
| `test_v6_preprocessing_search.py` | Foundation-3 Candidate Search, OOF, Census, Survivors, Ledger | 41 | 41 | 0 |
| `test_v6_preprocessing_foundation.py` | Foundation-1 Profile, Type Inference, Registry, Compiler | 18 | 18 | 0 |
| `test_v6_preprocessing_execution.py` | Foundation-2 Fold-Local Engine, Transformers, Locked Refit | 22 | 22 | 0 |
| `test_v6_mainline_core.py` | Mainline Core V1 12-state Orchestrator & Legacy Integration | 11 | 11 | 0 |
| `test_gate6_s20c_operational.py` | Gate 6 Split Custody, Authorizations, Resource Policies | 16 | 16 | 0 |
| **Total** | **Comprehensive Full V6 Preprocessing & Mainline Gate** | **108** | **108** | **0** |

**Execution Timing:** 323.70s (0:05:23)  
**Overall Result:** **108 PASSED, 0 FAILED (100% Green)**

---

## 7. Gate A through AO Traceability Matrix

| Gate | Description | Verified Test Case | Result |
|---|---|---|---|
| **A** | Deterministic candidate generation | `test_a_deterministic_candidate_generation` | PASS |
| **B** | Deterministic candidate ordering | `test_b_deterministic_candidate_ordering` | PASS |
| **C** | Canonical candidate deduplication | `test_c_canonical_candidate_deduplication` | PASS |
| **D** | Bounded candidate count | `test_d_bounded_candidate_count` | PASS |
| **E** | Compile-rejected candidate retained in census | `test_e_compile_rejected_candidate_retained_in_census` | PASS |
| **F** | Resource-rejected candidate retained in census | `test_f_resource_rejected_candidate_retained_in_census` | PASS |
| **G** | Planner uses profile facts deterministically | `test_g_planner_uses_profile_facts_deterministically` | PASS |
| **H** | No Cartesian candidate explosion | `test_h_no_cartesian_candidate_explosion` | PASS |
| **I** | True fold-local preprocessing fit | `test_i_true_fold_local_preprocessing_fit` | PASS |
| **J** | Validation row never participates in its preprocessing fit | `test_j_validation_row_never_participates_in_its_preprocessing_fit` | PASS |
| **K** | Validation row never participates in its probe-model fit | `test_k_validation_row_never_participates_in_its_probe_model_fit` | PASS |
| **L** | Complete OOF coverage | `test_l_complete_oof_coverage` | PASS |
| **M** | No duplicate OOF prediction for a row/candidate/probe | `test_m_no_duplicate_oof_prediction` | PASS |
| **N** | Identical folds across candidate comparisons | `test_n_identical_folds_across_candidate_comparisons` | PASS |
| **O** | Candidate enumeration order does not change evidence | `test_o_candidate_enumeration_order_does_not_change_evidence` | PASS |
| **P** | Binary classification metric evidence | `test_p_binary_classification_metric_evidence` | PASS |
| **Q** | Multiclass metric evidence | `test_q_multiclass_metric_evidence` | PASS |
| **R** | Regression metric evidence | `test_r_regression_metric_evidence` | PASS |
| **S** | Metric direction respected | `test_s_metric_direction_respected` | PASS |
| **T** | Deterministic aggregate metrics | `test_t_deterministic_aggregate_metrics` | PASS |
| **U** | Deterministic tie-breaking | `test_u_deterministic_tie_breaking` | PASS |
| **V** | Survivor set bounded | `test_v_survivor_set_bounded` | PASS |
| **W** | Survivor selection uses inner evidence only | `test_w_survivor_selection_uses_inner_evidence_only` | PASS |
| **X** | Outer_eval unavailable to candidate selector | `test_x_outer_eval_unavailable_to_candidate_selector` | PASS |
| **Y** | Native categorical candidate evaluated only by compatible probe | `test_y_native_categorical_candidate_evaluated_only_by_compatible_probe` | PASS |
| **Z** | Incompatible probe pairing recorded deterministically | `test_z_incompatible_probe_pairing_recorded_deterministically` | PASS |
| **AA** | Sparse representation preserved | `test_aa_sparse_representation_preserved` | PASS |
| **AB** | Runtime memory failure recorded as failure, not metric | `test_ab_runtime_memory_failure_recorded_as_failure_not_metric` | PASS |
| **AC** | Failed candidate not interpreted as low score | `test_ac_failed_candidate_not_interpreted_as_low_score` | PASS |
| **AD** | Per-fold pipeline digests recorded | `test_ad_per_fold_pipeline_digests_recorded` | PASS |
| **AE** | Program digest preserved through ledger | `test_ae_program_digest_preserved_through_ledger` | PASS |
| **AF** | Profile digest preserved through ledger | `test_af_profile_digest_preserved_through_ledger` | PASS |
| **AG** | Split/fold identity preserved | `test_ag_split_fold_identity_preserved` | PASS |
| **AH** | Probe config digest preserved | `test_ah_probe_config_digest_preserved` | PASS |
| **AI** | Deterministic ledger scientific IDs | `test_ai_deterministic_ledger_scientific_ids` | PASS |
| **AJ** | Timestamps excluded from scientific digest | `test_aj_timestamps_excluded_from_scientific_digest` | PASS |
| **AK** | Incomplete OOF coverage fails closed | `test_ak_incomplete_oof_coverage_fails_closed` | PASS |
| **AL** | Explicit preprocessing_program path remains supported | `test_al_explicit_preprocessing_program_path_remains_supported` | PASS |
| **AM** | Deterministic-search-disabled compatibility path remains supported | `test_am_deterministic_search_disabled_compatibility_path_remains_supported` | PASS |
| **AN** | Locked refit remains outer_train only | `test_an_locked_refit_remains_outer_train_only` | PASS |
| **AO** | Protected outer_eval tampering does not affect search | `test_ao_adversarial_outer_eval_tampering_does_not_affect_search` | PASS |
| **AP** | Foundation-1 tests remain green | `test_v6_preprocessing_foundation.py` (18/18) | PASS |
| **AQ** | Foundation-2 tests remain green | `test_v6_preprocessing_execution.py` (22/22) | PASS |
| **AR** | Mainline binary regression gate remains green | `test_v6_mainline_core.py` (Binary cases) | PASS |
| **AS** | Mainline multiclass regression gate remains green | `test_v6_mainline_core.py` (Multiclass cases) | PASS |
| **AT** | Mainline regression-task gate remains green | `test_v6_mainline_core.py` (Regression cases) | PASS |
| **AU** | Gate-6 operational/custody tests remain green | `test_gate6_s20c_operational.py` (16/16) | PASS |

---

## 8. Unresolved Architectural Issues & Limitations

1. **Text & Datetime Transformers Deferred:** As specified in Foundation-1, text vectorization (e.g. TF-IDF, embeddings) and datetime decomposition operators are deferred. Text columns are currently treated as categorical if low cardinality or passed as raw text.
2. **Probe Model Set is Fixed (Not HPO-driven):** Probe models utilize frozen default hyperparameters (e.g., `HistGBDT(max_iter=40, max_depth=6)`). Full hyperparameter optimization will be handled during the future ModelingProgram milestone.
3. **No LLM Integration Yet:** In strict accordance with instructions, neither the Data LLM nor the Modeling LLM has been implemented or given execution authority.

---

## 9. Recommended Next Milestone: Modeling Deterministic Substrate

With the completion of:
- **Foundation-1:** Preprocessing language and static safety compiler.
- **Foundation-2:** Fold-local execution engine and frozen recipes.
- **Foundation-3:** Deterministic candidate planner, probe models, OOF search, survivor selection, and experiment ledger.

The entire data processing empirical foundation is complete and rigorously verified. The recommended next milestone is:

> **`V6-MODELING-FOUNDATION-1`: ModelingProgram Schema, Learner Capability Registry, Compatibility Compiler, and Deterministic Modeling Search Substrate.**

Building the deterministic modeling substrate will mirror the discipline established in Preprocessing Foundation:
1. `ModelingProgram` typed schema and operator/learner registry.
2. Capability matching between Preprocessing `MaterializedFeatureView` and Modeling Learners.
3. Bounded deterministic HPO search space and worker subprocess isolation.
4. Unified joint Preprocessing $\times$ Modeling empirical ledger.

Only after both deterministic sides are locked and producing reproducible empirical evidence will the LLM agents have a clean proposal contract and trustworthy training/evaluation targets.
