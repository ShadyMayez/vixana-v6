# Vixana V6 Preprocessing Foundation Milestone 3 Architecture Review & Modeling Handoff Report
**STEP_ID:** `STEP_ID: V6-PREPROC-FOUNDATION-3-HR1`  
**Title:** Preprocessing Foundation-3 Architecture Review and Modeling Handoff Verification  
**Branch:** `v6/automl-next`  
**Status:** PASS (Ready for Human Review)  
**Date:** 2026-09-28  

---

## 1. Executive Summary

This architectural review mechanically audits the deterministic preprocessing search substrate delivered across `Foundation-1`, `Foundation-2`, and `Foundation-3`, specifically evaluating the handoff interface to the upcoming `V6-MODELING-FOUNDATION-1` milestone.

### Key Audit Findings
1. **Survivor Set Retention:** The selection of a "top survivor recipe" in `V6MainlineOrchestrator` is strictly a backward-compatible execution default for the legacy Core V1 baseline pipeline. The complete bounded survivor set (`tuple[SurvivorRecipeDescriptor, ...]`), including all typed `PreprocessingProgram` objects, candidate descriptors, probe family associations, and metrics, is durably preserved on `orchestrator.preprocessing_search_result.survivors`. Downstream modeling can consume and iterate over all survivors without re-executing search.
2. **Split Custody Isolation:** Outer evaluation custody (`outer_eval_row_ids`) and internal development OOF folds (`outer_train_row_ids` partitioned into $K$ disjoint subsets) are formally separated. `outer_eval` is structurally forbidden from entering candidate generation, fold construction, probe evaluation, or survivor selection.
3. **Deferred Types Disposition:** Text vectorization and datetime decomposition are classified as **Safe to add after Modeling Foundation** (or in an incremental preprocessing operator expansion milestone). Their outputs compile into standard dense or sparse numeric views already supported by `MaterializedFeatureView`; modeling learners consume only the resulting numeric representations.
4. **Data-LLM Training Compatibility:** All candidates—including compile-rejected, resource-rejected, duplicate, probe-incompatible, and runtime-failed candidates—are durably preserved in the census and ledger with explicit rationale strings, non-score statuses, and cryptographic scientific digests. The data structures provide a trustworthy foundation for future Data-LLM fine-tuning data export.
5. **No Universal Winner Fallacy:** Preprocessing evaluation is explicitly model-dependent. The three probe models (`probe_linear`, `probe_gbdt`, `probe_extra_trees`) act as lightweight empirical filters; family champions and metric-tolerant candidates are preserved together for joint downstream optimization ($\text{Preprocessing Survivor} \times \text{Learner} \times \text{Hyperparameters}$).
6. **Zero Code Modifications:** In accordance with the review instructions, no production code was modified during this review. All 108 regression tests remain 100% green.

---

## 2. Review 1: Survivor Set Preservation & Modeling Handoff

### 2.1 Mechanical Audit of Current Mainline Seam
In `backend/automl/v6/v6_mainline.py` (lines 600–644), when `enable_deterministic_preprocessing_search=True`:
```python
dev_profile = build_dataset_processing_profile(outer_train_feat, target_column=None)
search_engine = PreprocessingSearchEngine()
search_res = search_engine.search(
    dev_profile,
    outer_train_feat,
    outer_train_ids,
    outer_train_y,
    task_type=task_spec.task_type,
    metric_name=task_spec.metric.metric_id,
    metric_direction=task_spec.metric.direction,
    seed=getattr(commitment, "seed", 20260922),
    resource_policy=self._worker_pool.policy if self._worker_pool else None,
)
self._preprocessing_search_result = search_res

if search_res.survivors:
    active_program = search_res.survivors[0].program
    preprocessing_program = active_program
    search_pipeline = PreprocessingExecutor.fit(
        active_program,
        inner_fit_feat,
        ...
    )
    ...
```

### 2.2 Formal Audit Answers

1. **Are ALL survivor descriptors and programs retained?**  
   **YES.** `search_res` is an instance of `PreprocessingSearchResult`. In `backend/automl/v6/preprocessing_search.py` (lines 483–505), `PreprocessingSearchResult.survivors` is defined as `tuple[SurvivorRecipeDescriptor, ...]`. Each `SurvivorRecipeDescriptor` retains:
   - `candidate_id: str`
   - `program_digest: str`
   - `program: PreprocessingProgram` (the complete, immutable, typed program AST)
   - `champion_for_probe_families: tuple[str, ...]`
   - `best_probe_id: str`
   - `best_metric_value: float`
   - `selection_reason: str`  
   All survivors selected by `select_survivors()` are fully preserved in this tuple.

2. **Can Modeling Foundation consume all survivors?**  
   **YES.** The complete `PreprocessingSearchResult` object is stored directly on the orchestrator as `self._preprocessing_search_result` and exposed via the public property `orchestrator.preprocessing_search_result`. Any downstream modeling orchestrator or search engine can consume `orchestrator.preprocessing_search_result.survivors` directly.

3. **Does selecting one active program destroy or hide the alternatives?**  
   **NO.** Lines 621–638 assign `active_program = search_res.survivors[0].program` exclusively to initialize the local variable `preprocessing_program` for the legacy Stage 4 baseline portfolio (`raw_logistic_regression`, `raw_hist_gradient_boosting`, `raw_extra_trees`, `raw_catboost`). The assignment does not overwrite, mutate, filter, or truncate `self._preprocessing_search_result` or `search_res.survivors`.

4. **Is the current top-survivor behavior only a backward-compatible execution default?**  
   **YES.** The legacy Core V1 12-state mainline pipeline was designed around a single static feature matrix for its initial baseline evaluation. Selecting `survivors[0]` allowed the mainline to execute end-to-end without crashing or altering existing legacy contracts prior to the introduction of the multi-model search layer.

5. **Can downstream joint optimization operate over the complete survivor set without rerunning preprocessing search?**  
   **YES.** Downstream joint optimization receives `search_res.survivors`. For each survivor recipe, downstream modeling can either:
   - fit/transform fold-locally using `PreprocessingExecutor.fit(survivor.program, fold_train_feat)` on the development folds, or
   - utilize cached fold feature views.  
   Re-running candidate generation or probe evaluation is completely unnecessary.

### 2.3 Proposed Clean Enhancement for Modeling Foundation Handoff
While `orchestrator.preprocessing_search_result` is accessible on the orchestrator instance, `V6MainlineRunResult` (the return value of `run_pipeline`) does not currently expose a `preprocessing_search_result` field.  
**Smallest Clean Correction:** In `V6-MODELING-FOUNDATION-1`, add an optional field `preprocessing_search_result: PreprocessingSearchResult | None = None` to `V6MainlineRunResult` so that callers inspecting only the run result have direct access to the survivor set without referencing the orchestrator instance.

---

## 3. Review 2: OOF / Split Architecture & Custody Invariants

### 3.1 Formal Distinction Between Split Concepts
To prevent any ambiguity, V6 formally maintains two distinct partitioning concepts:

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│ CANONICAL OUTER CUSTODY (DevelopmentNestedSplitManifest)                        │
│                                                                                 │
│   ┌─────────────────────────────────────────┐  ┌─────────────────────────────┐  │
│   │ outer_train_row_ids                     │  │ outer_evaluation_row_ids    │  │
│   │ (Development & Search Partition)        │  │ (Protected Holdout)         │  │
│   └────────────────────┬────────────────────┘  └─────────────────────────────┘  │
└────────────────────────┼────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│ INTERNAL DEVELOPMENT OOF FOLDS (DevelopmentOOFFold)                             │
│ Sub-partitioning strictly bounded to outer_train_row_ids                       │
│                                                                                 │
│   Fold 0: [ train_row_ids: (outer_train \ V0) │ val_row_ids: V0 ]               │
│   Fold 1: [ train_row_ids: (outer_train \ V1) │ val_row_ids: V1 ]               │
│   ...                                                                           │
│   Fold K-1: [ train_row_ids: (outer_train \ VK-1) │ val_row_ids: VK-1 ]         │
│                                                                                 │
│   Invariants:                                                                   │
│   - V_i ∩ V_j = ∅ (mutually disjoint validation sets)                          │
│   - ⋃ V_k = outer_train_row_ids (complete out-of-fold coverage)                  │
│   - (⋃ V_k) ∩ outer_evaluation_row_ids = ∅ (zero custody leakage)              │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Mechanical Proof of Custody Safeguards

1. **`outer_eval` never enters fold construction:**  
   In `backend/automl/v6/preprocessing_search.py` (lines 553–556), `PreprocessingSearchEngine.search()` asserts:
   ```python
   if outer_eval_row_ids is not None or outer_eval_targets is not None:
       raise SplitCustodyViolationError(
           "outer_eval data is strictly forbidden from participating in preprocessing search"
       )
   ```
   Furthermore, `generate_development_folds()` accepts only `row_ids` (which callers populate with `outer_train_row_ids`).
2. **`outer_eval` target never enters candidate generation:**  
   `PreprocessingCandidatePlanner.plan()` operates exclusively on `DatasetProcessingProfile`. In `v6_mainline.py` (line 606), `dev_profile = build_dataset_processing_profile(outer_train_feat, target_column=None)`. Neither `outer_eval_feat` nor `outer_eval_y` is passed to the profiler or planner.
3. **Fold definitions are deterministic:**  
   `generate_development_folds()` uses `StratifiedKFold` (for classification) or `KFold` (for regression) seeded with `seed=seed`. Identical inputs and seeds produce bit-identical row index assignments across runs.
4. **Identical folds across candidate comparisons:**  
   Folds are generated once at the start of `PreprocessingSearchEngine.search()` (line 574) and iterated over for every admitted candidate and compatible probe. Verified by `test_n_identical_folds_across_candidate_comparisons`.
5. **Fold identity is represented in durable evidence:**  
   Each fold generates a `DevelopmentOOFFold` containing `fold_id` (`dev_fold_{idx}`) and `fold_digest`. Every `FoldEvaluationEvidence` (lines 758–779) and `PreprocessingExperimentRecord` (lines 781–808) in the ledger records `fold_id` and `split_digest=fold.fold_digest`.
6. **Split digest binds enough information to reproduce folds:**  
   `fold.fold_digest` is computed via `canonical_digest` over:
   ```python
   {
       "fold_idx": fold_idx,
       "fold_id": fold_id,
       "train_row_ids": list(fold_train_ids),
       "val_row_ids": list(fold_val_ids),
       "seed": seed,
   }
   ```
   Every row assignment and the seed are cryptographically bound.
7. **No silent disagreement with canonical split contract:**  
   `V6MainlineOrchestrator` Stage 2 executes deterministic leakage audits verifying `train_eval_row_overlap` and `outer_eval_in_search`. Adversarial tampering tests (`test_ao_adversarial_outer_eval_tampering_does_not_affect_search`) prove that even drastic perturbations to `outer_eval` features and targets have zero effect on inner candidate census, fold evidences, aggregate metrics, and survivor selection.

---

## 4. Review 3: Foundation-2 Deferred Types Disposition

### 4.1 Mechanical Analysis of Deferred Types

| Deferred Capability | Output Representation | Downstream Model Interaction | Dependency Classification |
|---|---|---|---|
| **Text Vectorization** (TF-IDF, Tokenizers, Embeddings) | High-dimensional sparse matrix (`scipy.sparse.csr_matrix`) or dense numeric projection | Models consume dense/sparse floats. Linear models natively ingest sparse; tree models ingest dense SVD/PCA projections. | **Safe to add after Modeling Foundation** |
| **Datetime Decomposition** (Calendar parts, elapsed time, cyclic sin/cos) | Bounded numeric columns (int/float series) | Models ingest decomposed features as ordinary numeric columns. Models have zero semantic awareness of datetime. | **Safe to add after Modeling Foundation** |

### 4.2 Mechanical Rationale for Post-Modeling Addition
- **No Ingestion Block:** `MaterializedFeatureView` in `backend/automl/v6/preprocessing_executor.py` already supports sparse CSR matrices, dense numpy matrices, feature width limits, and memory budgeting.
- **Learners Only Consume Numbers:** Machine learning algorithms (GBDT, ExtraTrees, Ridge, CatBoost) do not ingest raw text strings or datetime timestamps. Preprocessing transforms them into numbers before the learner sees them.
- **Learner Capability Checks Are Already Active:** In `backend/automl/v6/preprocessing_probe_models.py`, `supports_sparse` and `supports_native_categorical` are already verified at the feature view level. For example, sparse TF-IDF outputs are already routed to linear models and rejected by histogram GBDT learners.
- **Architectural Prudence:** Adding text tokenizers or datetime parsers before establishing `ModelingProgram` and HPO would create unsearchable operator parameters without a learner tuning substrate. Adding them after Modeling Foundation allows hyperparameter search (e.g. `ngram_range`, `max_features`) to be tuned jointly with model parameters.

---

## 5. Review 4: Future Data-LLM Training Evidence

### 5.1 Preservation of Non-Winning Candidates
A critical risk in AutoML agent design is training an LLM exclusively on successful/winning pipelines, causing the model to hallucinate that all proposed pipelines compile and succeed.  
The V6 architecture explicitly guarantees that non-winning candidates are preserved:

1. **Compile-Rejected Candidates:** Preserved in `PreprocessingCandidateCensus.entries` with status `COMPILE_REJECTED` and detailed `rejection_reasons` (e.g. ordering violations, duplicate operators, missing seeds). Verified by Test E (`test_e_compile_rejected_candidate_retained_in_census`).
2. **Resource-Rejected Candidates:** Preserved in census with status `RESOURCE_REJECTED` and estimated peak memory details exceeding `ResourcePolicy`. Verified by Test F (`test_f_resource_rejected_candidate_retained_in_census`).
3. **Duplicate Candidates:** Preserved in census with status `DUPLICATE` and matching canonical program digests. Verified by Test C (`test_c_canonical_candidate_deduplication`).
4. **Probe-Incompatible Candidates:** Preserved in aggregate evidence and ledger with status `INCOMPATIBLE_PROBE` and descriptive mismatch reasons. Verified by Test Z (`test_z_incompatible_probe_pairing_recorded_deterministically`).
5. **Runtime Memory Breaches:** Preserved in ledger with status `RUNTIME_RESOURCE_REJECTED` and explicit memory bytes recorded. Never conflated with poor metric scores. Verified by Test AB (`test_ab_runtime_memory_failure_recorded_as_failure_not_metric`).
6. **Dominated Candidates:** Preserved in census (`DOMINATED`), aggregate evidence, and ledger records alongside full metric scores, standard deviations, and durations.

### 5.2 Representation for Future Training Examples
The current schema allows a future training-data exporter to reconstruct complete supervised or preference pairs:
$$\text{Input Context} = \langle \text{DatasetProcessingProfile}, \text{TaskSpec}, \text{ResourcePolicy} \rangle$$
$$\text{Proposal} = \text{PreprocessingProgram}$$
$$\text{Static Outcome} = \langle \text{compiler\_status}, \text{rejection\_reasons}, \text{estimated\_peak\_bytes} \rangle$$
$$\text{Empirical Outcome} = \langle \text{probe\_family}, \text{OOF\_metrics}, \text{actual\_memory}, \text{survivor\_status} \rangle$$

### 5.3 Additional Non-Invasive Fields Recommended for Exporter
When the training-data exporter milestone is scheduled, the following non-invasive fields can be computed or attached without altering underlying ledger schemas:
- `relative_metric_delta`: Delta between candidate metric and `baseline_minimal` metric ($\Delta = \text{score}_{\text{cand}} - \text{score}_{\text{base}}$).
- `normalized_cost_efficiency`: Ratio of metric gain per megabyte of RAM or per second of CPU.
- `failure_classification_code`: Standardized category enum for compilation errors (`ORDERING_VIOLATION`, `TYPE_MISMATCH`, `MEMORY_OVERFLOW`).

---

## 6. Review 5: Model-Dependent Preprocessing & Probe Boundaries

### 6.1 Probe Model Design Verification
The three probe models implemented in `backend/automl/v6/preprocessing_probe_models.py` are strictly bounded empirical probes:
- `PROBE_LINEAR`: L2 Ridge / Logistic Regression ($C=1.0$, `max_iter=200`).
- `PROBE_GBDT`: Low-iteration HistGradientBoosting (`max_iter=40`, `max_depth=6`).
- `PROBE_EXTRA_TREES`: Low-iteration ExtraTrees (`n_estimators=30`, `max_depth=8`).

### 6.2 Structural Guarantees
1. **Not Final Portfolio:** They utilize fixed, non-optimized default hyperparameters and restricted iteration counts to minimize compute while providing an accurate empirical signal.
2. **No Universal Winner:** In `select_survivors()`, candidates are evaluated separately per probe family. A candidate that is optimal for linear models (e.g. `standard_scaled_linear`) is selected as the linear champion, even if tree models achieve higher absolute metric values.
3. **Survivor Margin:** In addition to family champions and the mandatory baseline, any candidate within `tolerance` (default 5%) of the best score is retained, preserving a diverse portfolio of feature representations for downstream modeling.

---

## 7. Review 6: Modeling Handoff Contract for V6-MODELING-FOUNDATION-1

### 7.1 Input Contract Specification
`V6-MODELING-FOUNDATION-1` will receive the following verified artifacts from Preprocessing Foundation:

```python
@dataclass(frozen=True, slots=True)
class ModelingFoundationInputContract:
    profile: DatasetProcessingProfile
    survivors: tuple[SurvivorRecipeDescriptor, ...]
    development_folds: tuple[DevelopmentOOFFold, ...]
    resource_policy: ResourceExecutionPolicy
    task_spec: TaskSpec
    split_manifest: DevelopmentNestedSplitManifest
    outer_train_data: Mapping[str, Sequence[Any]]
    outer_train_row_ids: Sequence[str]
    outer_train_targets: Sequence[Any]
```

### 7.2 Target Modeling Foundation Architecture
Building on this contract, `V6-MODELING-FOUNDATION-1` will implement:

```text
┌────────────────────────────────────────────────────────────────────────┐
│ Preprocessing Survivor Recipes (1..M)                                  │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ LearnerCapabilityRegistry                                              │
│ (logistic_regression, ridge, hist_gbdt, extra_trees, catboost, lgbm)   │
│ - supported_tasks, supports_sparse, supports_native_categorical        │
│ - memory_overhead_multiplier, hyperparameter_bounds                    │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ ModelingProgram (Typed Closed Schema)                                  │
│ - learner_id: str                                                      │
│ - preprocessing_recipe_digest: str (bound to survivor)                 │
│ - hyperparameters: dict[str, primitive]                                │
│ - seed: int                                                            │
│ - canonical_digest: str                                                │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ ModelingCompatibilityCompiler                                          │
│ - MaterializedFeatureView compatibility matching                       │
│ - Static hyperparameter boundary checking                              │
│ - Peak RAM validation (FeatureView bytes × Learner multiplier)         │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Bounded Modeling Candidate Search Grid                                 │
│ (Preprocessing Survivor × Learner Family × Hyperparameter Archetype)   │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ Subprocess / Worker Execution on Development OOF Folds                 │
│ - Fit learner on fold_train MaterializedFeatureView                    │
│ - Predict on fold_val MaterializedFeatureView                          │
│ - Concatenate out-of-fold predictions over outer_train_row_ids         │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ ModelingExperimentLedger & OutOfFoldEvidence                           │
│ - Append-only ledger recording all modeling trials                     │
│ - Scientific digests excluding wall-clock timestamps                   │
│ - Finalist / Survivor model selection based on empirical OOF metric    │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 8. Success Criteria Checklist & Status

```text
STEP_STATUS:
PASS

SURVIVOR_SET_PRESERVED_FOR_MODELING:
YES

JOINT_PREPROCESSING_MODEL_SEARCH_POSSIBLE:
YES

OUTER_CUSTODY_ISOLATION_VALID:
YES

DEVELOPMENT_OOF_REPRODUCIBLE:
YES

FOUNDATION3_LEDGER_SUITABLE_FOR_FUTURE_LLM_DATA:
YES

TEXT_DATETIME_DISPOSITION:
Safe to add after Modeling Foundation

READY_FOR_MODELING_FOUNDATION_1:
YES

CURRENT_REGRESSION_BASELINE:
108/108

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
