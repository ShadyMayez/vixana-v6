# V6 Modeling Foundation 3 Implementation Report
**Step Identifier**: `STEP_ID: V6-MODELING-FOUNDATION-3`  
**Title**: Deterministic Candidate Search, Inner-CV Evaluation, HPO Contracts, Experiment Ledger Integration, Budget Enforcement, and Selection Isolation  
**Branch**: `v6/automl-next`  
**Status**: COMPLETE — ALL GATES PASSING  
**Verified Regression Baseline**: **193 / 193 PASS (100% Green)**  

---

## 1. Executive Summary & Core Architectural Deliverables

Following the completion of `V6-MODELING-FOUNDATION-1` and `V6-MODELING-FOUNDATION-2`, this milestone implemented the deterministic candidate generation, inner-CV evaluation, hyperparameter search contracts, experiment ledger tracking, budget enforcement, and selection isolation layer for Vixana V6 Modeling Programs.

### Architectural Contract Enforced:
> **"Agents propose. Deterministic compilers validate. Deterministic executors execute. Empirical evidence decides."**

Under this contract:
1. **Zero LLM / Qwen Integration**: `MODELING_LLM_INTEGRATED = NO`. No LLM exists within or touches this layer. Foundation 3 establishes the empirical judge that the future Modeling Qwen will propose candidates into.
2. **Dual Identity Separation**:
   - `candidate_digest`: identifies proposal only (preprocessing recipe digest, learner ID, hyperparameters, seed, task/output contract).
   - `evaluation_digest`: identifies evaluation environment (`candidate_digest` + dataset fingerprint + exact `outer_train` development partition fingerprint + exact inner-CV fold manifest digest + metric contract + evaluation protocol version).
3. **Ledger Deduplication by Evaluation Digest**: Experiment ledger cache lookup and reuse operates strictly on `evaluation_digest`. The same candidate on another dataset, partition, fold split, or metric produces a different `evaluation_digest` and is never conflated.
4. **Primary Selection Score on Reconstructed Complete OOF**: Primary candidate selection metric is computed on the complete reconstructed out-of-fold prediction vector across all `outer_train` rows (with 100% row coverage verification and duplicate/missing row rejection), rather than averaging fold metrics.
5. **Zero Measured Peak RSS in Scientific Ranking**: Peak RSS is monitored and enforced against resource limits during execution, but measured peak RSS is strictly excluded from scientific ranking and scientific digests.
6. **Deterministic Ranking Cascade**: 1) primary complete-OOF metric, 2) cross-fold stability (`fold_metric_std`), 3) declared static complexity class, 4) `candidate_digest` ascending lexical order as final total-order tie breaker. Zero wall-clock time, zero process completion ordering.
7. **STUB Learner Safeguards**: Deterministic candidate generator NEVER yields STUB learners (`lightgbm`, `xgboost`, `random_forest`). Manually constructed or externally proposed STUB candidates fail closed at the compiler gate (`COMPILER_REJECTED`) with zero physical fits; failure evidence is recorded in the ledger.
8. **Preservation of Preprocessing Survivors**: Modeling candidate search operates over ALL Preprocessing Foundation-3 survivors (`survivor × learner × hyperparameters`), enabling genuine joint preprocessing/model search without premature collapse to `survivors[0]`.
9. **Search vs Locked Refit Boundary**: `ModelingSearchEngine` completes search, selects the winner, and freezes it into an immutable `FrozenModelingRecipe` *before* refit. Locked refit (`refit_locked_model_recipe(...)`) remains a distinct downstream operation strictly on `outer_train`.
10. **Full Failure Taxonomy in Ledger**: The ledger records all attempted states: `COMPLETED`, `COMPILER_REJECTED`, `RESOURCE_REJECTED`, `FIT_FAILED`, `PREDICTION_CONTRACT_FAILED`, `SERIALIZATION_FAILED`, `NONFINITE_METRIC`, `DUPLICATE_REUSED`.
11. **Strict Outer-Evaluation Quarantine**: `outer_eval` data is architecturally excluded from search. Tampering with `outer_eval` labels or data has zero impact on candidate generation, ordering, or selected recipes.

---

## 2. Mandatory Architectural Corrections (Applied and Verified)

| Mandatory Architectural Correction | Mechanical Implementation & Enforcement | Verification Evidence |
|---|---|---|
| **1. Dual Identity Separation** | `ModelCandidate.candidate_digest` excludes runtime/dataset; `compute_evaluation_digest(...)` binds `candidate_digest` + dataset fingerprint + `outer_train` partition + inner CV manifest + metric. Ledger deduplication uses `evaluation_digest`. | `test_gate_p_ledger_identity_changes_when_scientific_conditions_change`, `test_gate_n_and_o_duplicate_candidates_do_not_retrain` |
| **2. Complete OOF Primary Metric** | `reconstruct_complete_oof(...)` validates exact 1-to-1 `outer_train` row coverage, checks zero duplicates, aligns canonical row order, and computes primary metric on complete OOF predictions. | `test_gate_j_and_k_oof_row_identity_and_metric_aggregation`, `test_user_correction_complete_oof_coverage_and_duplicate_rejection` |
| **3. Remove Peak RSS from Ranking** | `DeterministicCandidateRanker.rank(...)` uses metric direction, `fold_metric_std`, declared complexity, and `candidate_digest` string comparison. Peak RSS and duration are strictly excluded. | `test_user_correction_peak_rss_cannot_alter_candidate_ranking`, `test_runtime_cannot_alter_candidate_ranking`, `test_gate_t_u_v_deterministic_ranking_and_tie_breaking` |
| **4. STUB Learner Safeguards** | Generator filters only `LearnerAvailabilityStatus.AVAILABLE`. Manual STUB candidates fail closed at the compiler gate (`COMPILER_REJECTED`) with 0 physical fits. | `test_gate_f_stub_learners_remain_non_executable` |
| **5. Search vs Refit Boundary** | `ModelingSearchEngine.search(...)` returns `winning_recipe: FrozenModelingRecipe` without fitting on `outer_train`. Downstream caller invokes `refit_locked_model_recipe(...)`. | `test_gate_z_and_locked_refit_boundary`, `test_locked_refit_result_cannot_feed_back_into_candidate_ranking` |
| **6. Full Failure Logging in Ledger** | All 8 statuses (`COMPLETED`, `COMPILER_REJECTED`, `RESOURCE_REJECTED`, `FIT_FAILED`, `PREDICTION_CONTRACT_FAILED`, `SERIALIZATION_FAILED`, `NONFINITE_METRIC`, `DUPLICATE_REUSED`) logged with failure reasons. | `test_gate_d`, `test_gate_e`, `test_gate_f`, `test_gate_r`, `test_gate_s` |
| **7. Preserve All Preprocessing Survivors** | Generator generates candidates across each Preprocessing Survivor. Search evaluates candidates across all survivors. | `test_user_correction_all_preprocessing_survivors_available_to_joint_search`, `test_search_does_not_silently_collapse_to_survivors_0` |
| **8. Quarantined Outer Evaluation** | Search receives `outer_train` only. Outer eval tampering causes zero changes to candidate sequence, evaluations, or selected recipes. | `test_gate_w_x_y_outer_eval_tampering_zero_impact_on_model_selection` |

---

## 3. Subsystem Architecture

### 3.1 Module: `backend/automl/v6/modeling_search.py`
Located in [`backend/automl/v6/modeling_search.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_search.py):
- **`ModelCandidate`**: Dataclass representing model proposals. Computes deterministic `candidate_digest`. Exposes `to_modeling_program(...)` for static compilation.
- **`compute_evaluation_digest(...)`**: Computes deterministic hash binding candidate proposal, dataset fingerprint, outer_train fingerprint, inner CV manifest, metric ID, and metric direction.
- **`reconstruct_complete_oof(...)`**: Combines validation fold predictions, enforces 100% row coverage of outer_train, checks zero duplicates/missing, and evaluates primary metric on complete OOF vector.
- **`DeterministicModelingCandidateGenerator`**: Produces reproducible baseline, grid, and perturbed candidates across all preprocessing survivors and active available learners.
- **`DeterministicCandidateRanker`**: Total order sorting: 1) primary complete OOF metric, 2) cross-fold stability (`fold_metric_std`), 3) declared static complexity, 4) `candidate_digest` lexicographical ascending string comparison.
- **`ModelingExperimentRecord` & `ModelingExperimentLedger`**: Immutable append-only ledger tracking all attempted experiments across all 8 failure taxonomy statuses. Deduplication via `evaluation_digest`.
- **`ModelingSearchBudget`**: Resource-aware budget enforcing `max_candidates`, `max_fits`, `max_failed_candidates`, `memory_limit_bytes`, and `per_fit_timeout_sec`.
- **`ModelingSearchEngine`**: Orchestrates candidate pool generation, static compiler gate, inner CV execution via Foundation-2 `ModelingExecutor`, complete OOF reconstruction, ledger caching, candidate ranking, and recipe freezing before refit.
- **`create_frozen_modeling_recipe(...)`**: Freezes winning candidate into an immutable `FrozenModelingRecipe` ready for downstream locked refit.

---

## 4. Test Suite Execution & Acceptance Evidence

### Dedicated Foundation-3 Test Suite:
Located in [`tests/v6/test_v6_modeling_search.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_modeling_search.py): **26 / 26 PASS (100% Green in 31.77s)**

| Test Name | Gate / Category | Status |
|---|---|---|
| `test_gate_a_identical_inputs_produce_identical_candidate_sequence` | Gate A: Deterministic candidate sequence | **PASS** |
| `test_gate_b_candidate_digest_stability` | Gate B: Candidate digest stability | **PASS** |
| `test_gate_c_meaningful_candidate_changes_alter_digest` | Gate C: Candidate digest sensitivity | **PASS** |
| `test_gate_d_invalid_hyperparameters_fail_closed` | Gate D: Invalid hyperparameter fails closed | **PASS** |
| `test_gate_e_parameter_bounds_enforced` | Gate E: Hyperparameter bounds enforced | **PASS** |
| `test_gate_f_stub_learners_remain_non_executable` | Gate F: STUB learners non-executable | **PASS** |
| `test_gate_g_h_i_execution_service_and_fold_isolation` | Gates G, H, I: Execution routing & fold isolation | **PASS** |
| `test_gate_j_and_k_oof_row_identity_and_metric_aggregation` | Gates J, K: OOF row identity & primary metric | **PASS** |
| `test_gate_l_classification_output_contract` | Gate L: Classification probabilities & row-sums | **PASS** |
| `test_gate_m_regression_output_contract` | Gate M: Regression scalar outputs & RMSE | **PASS** |
| `test_gate_n_and_o_duplicate_candidates_do_not_retrain` | Gates N, O: Duplicate candidates reuse ledger (0 fits) | **PASS** |
| `test_gate_p_ledger_identity_changes_when_scientific_conditions_change` | Gate P: Evaluation digest sensitivity | **PASS** |
| `test_gate_q_resource_budget_stops_candidate_execution` | Gate Q: Budget limit enforcement | **PASS** |
| `test_gate_r_candidate_failure_does_not_corrupt_search` | Gate R: Candidate failure containment | **PASS** |
| `test_gate_s_nonfinite_metrics_fail_closed` | Gate S: Nonfinite metrics fail closed | **PASS** |
| `test_gate_t_u_v_deterministic_ranking_and_tie_breaking` | Gates T, U, V: Deterministic ranking & tie breaking | **PASS** |
| `test_user_correction_peak_rss_cannot_alter_candidate_ranking` | Correction 3: Peak RSS zero impact on ranking | **PASS** |
| `test_gate_w_x_y_outer_eval_tampering_zero_impact_on_model_selection` | Gates W, X, Y: Outer eval quarantine & tamper resistance | **PASS** |
| `test_gate_z_and_locked_refit_boundary` | Gate Z: Selected recipe frozen before refit | **PASS** |
| `test_gate_aa_ab_ac_ad_locked_refit_rejects_mutation` | Gates AA-AD: Locked refit rejects parameter mutation | **PASS** |
| `test_user_correction_all_preprocessing_survivors_available_to_joint_search` | Correction 7: All preproc survivors available | **PASS** |
| `test_user_correction_complete_oof_coverage_and_duplicate_rejection` | Correction 2: OOF coverage & duplicate check | **PASS** |
| `test_changing_fold_ordering_does_not_corrupt_row_prediction_alignment` | Specific: Fold order invariance | **PASS** |
| `test_runtime_cannot_alter_candidate_ranking` | Specific: Runtime zero impact on ranking | **PASS** |
| `test_search_does_not_silently_collapse_to_survivors_0` | Specific: Multi-survivor joint evaluation | **PASS** |
| `test_locked_refit_result_cannot_feed_back_into_candidate_ranking` | Specific: Refit isolation from ranking | **PASS** |

---

## 5. Full Regression Baseline Suite

All 8 test suites were run together, demonstrating 100% test passing:

```text
============================= test session starts ==============================
platform linux -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/shady/Vixana-V6-automl
configfile: pytest.ini
plugins: dash-4.4.1, typeguard-4.6.0, anyio-4.13.0
collected 193 items

tests/v6/test_v6_modeling_search.py ..........................           [ 13%]
tests/v6/test_v6_modeling_execution.py ...............................   [ 29%]
tests/v6/test_v6_modeling_foundation.py ............................     [ 44%]
tests/v6/test_v6_preprocessing_search.py ............................... [ 60%]
..........                                                               [ 65%]
tests/v6/test_v6_preprocessing_foundation.py ..................          [ 74%]
tests/v6/test_v6_preprocessing_execution.py ......................       [ 86%]
tests/v6/test_v6_mainline_core.py ...........                            [ 91%]
tests/v6/test_gate6_s20c_operational.py ................                 [100%]

================= 193 passed, 8 warnings in 407.41s (0:06:47) ==================
```

---

## 6. Official Success Markers

```text
STEP_ID:
V6-MODELING-FOUNDATION-3

STEP_STATUS:
PASS

DETERMINISTIC_CANDIDATE_GENERATION:
COMPLETE

HYPERPARAMETER_CONTRACTS:
VALID

INNER_CV_SEARCH:
VALID

FOLD_LOCAL_EXECUTION:
VALID

EXPERIMENT_LEDGER:
COMPLETE

DUPLICATE_EXECUTION_PREVENTION:
VALID

SEARCH_BUDGET:
VALID

DETERMINISTIC_RANKING:
VALID

OUTER_EVAL_USED_FOR_SELECTION:
NO

SELECTED_RECIPE_FROZEN:
YES

LOCKED_REFIT_PRESERVED:
YES

STUB_LEARNERS_EXECUTABLE:
NO

MODELING_LLM_INTEGRATED:
NO

ENSEMBLING_STARTED:
NO

FOUNDATION_MODELS_STARTED:
NO

NEW_TESTS:
26/26

REGRESSION_TESTS:
193/193

READY_FOR_MODELING_FOUNDATION_4:
YES

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
