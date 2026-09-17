Paste this into Codex. It is designed around the exact failure mode showing in your current Vixana logs: Sherlock already detects high-cardinality categoricals, material missingness, and ID-like leakage risk, but external search returns only one weak lead; then training silently skips CatBoost, LightGBM, and XGBoost as unavailable and still labels the plateau as “minor” and “close to target.” fileciteturn0file0 fileciteturn0file1

```text
You are upgrading Vixana so the new Machine Learning Engineering Knowledge Base becomes a first-class runtime intelligence system, not just a static document.

Main objective:
Take the advanced ML knowledge that we collected and make Vixana actually use it during training, diagnosis, plateau recovery, model selection, feature engineering, evaluation, export, and UI explanation.

Current observed problem:
Vixana can detect useful dataset clues, but it still behaves too lazily:
- Sherlock can detect high-cardinality categoricals, material missingness, and ID-like leakage risk.
- Sherlock can recommend CatBoost-like handling.
- Search can still return only weak generic leads.
- Training can silently skip CatBoost, LightGBM, and XGBoost when unavailable.
- Plateau logic can wrongly say "close to target" / "minor plateau" even when the score gap is clearly major.
- Feature engineering remains generic instead of knowledge-guided and clue-guided.
- Vixana stores reasoning text but does not consistently convert knowledge into concrete experiments.

I want you to implement a real, local-first, executable Knowledge Engine for Vixana.

==================================================
PRODUCT PRINCIPLE
==================================================

The knowledge base must not be a passive wiki.

It must actively answer:
- What known techniques match this dataset profile?
- What should we try next?
- Why did we choose that?
- Which official method/source suggested it?
- What validation constraints make it safe?
- What signal would tell us this direction is working?
- What failure signs mean stop and re-route?
- What follow-up experiments should run when a clue gives a big jump?
- When target is not met, what structured escalation path should start?

The knowledge base must output executable experiments, not only advice.

==================================================
HIGH-LEVEL DELIVERABLES
==================================================

Build these subsystems:

1. A structured local knowledge base
2. A retrieval and ranking engine
3. A runtime controller that calls the knowledge base at key moments
4. A knowledge-based experiment generator
5. A clue-aware follow-up loop
6. A target-not-met controller
7. A source registry with trust levels
8. UI integration so the user sees what knowledge Vixana used
9. Tests proving the system changes behavior
10. Status logic so Vixana does not falsely say success when the target is not met

==================================================
CREATE THE KNOWLEDGE BASE DIRECTORY
==================================================

Create:

backend/knowledge_base/
  README.md
  kb_index.json
  source_registry.json
  cards/
    data_quality_and_labeling/
    target_sanity/
    leakage_detection/
    validation_strategy/
    missingness_handling/
    feature_engineering/
    categorical_encoding/
    scaling_and_normalization/
    imputation/
    feature_selection_and_ablation/
    model_families/
    hpo_and_pruning/
    ensembling/
    calibration_and_thresholds/
    class_imbalance/
    time_series/
    anomaly_detection/
    export_formats/
    deployment_and_trust/
    diagnostics_and_explainability/
    research_resources/
  prompts/
    kb_query_prompt.md
    kb_synthesis_prompt.md
    target_not_met_prompt.md
    plateau_recovery_prompt.md
    clue_followup_prompt.md
    experiment_generation_prompt.md
  runtime/
    kb_loader.py
    kb_retriever.py
    kb_ranker.py
    kb_synthesizer.py
    kb_runtime.py
    source_registry.py
    kb_card_schema.py
    kb_query_types.py

==================================================
METHOD CARD SCHEMA
==================================================

Every knowledge card must be machine-readable and follow a strict schema.

Use YAML or JSON-like structure with these fields:

{
  "id": "string",
  "title": "string",
  "category": "data_quality | target | leakage | validation | missingness | feature_engineering | encoding | scaling | imputation | selection | model_family | hpo | ensemble | calibration | imbalance | time_series | anomaly | export | deployment | diagnostics | research_resource",
  "summary": "string",
  "problem_patterns": [],
  "trigger_conditions": [],
  "diagnostic_tests": [],
  "recommended_interventions": [],
  "anti_patterns": [],
  "safe_validation_rules": [],
  "expected_signal": [],
  "failure_signs": [],
  "experiment_templates": [],
  "dependencies": [],
  "offline_local_support": {
    "works_offline": true,
    "requires_optional_library": false,
    "library_names": []
  },
  "source_refs": [],
  "priority": 0.0,
  "local_feasibility": "high | medium | low",
  "estimated_cost": "low | medium | high",
  "supports_tasks": [],
  "supports_metrics": [],
  "notes": []
}

Add optional fields when useful:
- clue_followups
- escalation_stage
- export_impact
- trust_impact
- code_stub
- pseudocode
- related_cards

==================================================
SEED THE KB WITH STRONG COVERAGE
==================================================

Seed the KB with high-quality cards covering at least these topics.

A. Data quality and labeling
- duplicate detection
- inconsistent categories
- label noise
- target repair
- invalid binary labels
- class drift
- row corruption detection
- cleanlab-based label issue detection
- dataset fingerprinting

B. Target sanity
- target type detection
- row-index / leakage-like target detection
- target cardinality analysis
- binary vs multiclass ambiguity
- regression target outlier review
- target imbalance diagnosis
- ceiling / noise limit estimation

C. Leakage detection
- ID-like columns
- row-order leakage
- future leakage
- group/entity leakage
- target-derived leakage
- preprocessing fitted before split
- target encoding leakage
- leakage-safe pipeline patterns

D. Validation strategy
- train/validation/test split selection
- stratified split
- GroupKFold
- StratifiedGroupKFold
- TimeSeriesSplit
- blocked time split
- nested cross-validation
- repeated CV
- validation skeptic checks

E. Missingness handling
- missing indicators
- missing count per row
- group-wise missingness features
- native NaN handling models
- simple imputation
- iterative imputation
- KNN imputation
- robust imputation for skewed variables
- missingness interaction features

F. Feature engineering
- ratios
- interactions
- polynomial/monotonic interactions when appropriate
- group normalization
- domain composites
- featuretools/deep feature synthesis
- time decomposition
- lag/rolling/window features
- seasonality indicators
- entity-conditioned features
- categorical crossings
- embedding-ready transformed inputs

G. Categorical encoding
- one-hot for low cardinality
- frequency encoding
- count encoding
- rare category grouping
- hashing encoder
- fold-safe target encoding
- leave-one-out encoding with leakage safeguards
- CatBoost native categorical handling
- LightGBM categorical handling
- XGBoost categorical handling
- learned embeddings for neural models

H. Scaling and normalization
- standard scaling
- robust scaling
- min-max scaling
- quantile transform
- power transform
- per-group z-score
- time-aware normalization
- when tree models should skip scaling

I. Imputation
- mean/median/mode
- constant value
- group-wise imputation
- iterative imputer
- KNN imputer
- model-aware missing handling
- when not to impute aggressively

J. Feature selection and ablation
- variance threshold
- mutual information
- permutation importance
- SHAP-guided pruning
- recursive feature elimination
- stability selection
- ablation by family
- quick delta scoring
- remove-one-family tests
- add-one-family tests

K. Model families
- sklearn baselines
- logistic/linear
- SVM / LinearSVC
- random forest
- extra trees
- HistGradientBoosting
- gradient boosting families
- XGBoost
- LightGBM
- CatBoost
- TabPFN
- AutoGluon Tabular
- FT-Transformer
- TabTransformer
- Wide & Deep
- DeepFM
- residual MLP for tabular
- time-series forecasting families
- anomaly detection families

L. HPO and pruning
- random search
- Bayesian optimization
- Hyperband
- ASHA
- Optuna pruning
- KerasTuner
- Ray Tune
- early stopping
- budget allocation by clue strength

M. Ensembling
- bagging
- soft voting
- weighted blending
- stacking
- level-1/level-2 stacking
- diversity audit before ensembling
- calibration after ensembling

N. Calibration and threshold tuning
- Platt scaling
- isotonic regression
- CalibratedClassifierCV
- threshold sweeps
- operating point by metric
- precision-recall tradeoff
- balanced accuracy thresholding
- cost-sensitive thresholding

O. Class imbalance
- class_weight
- scale_pos_weight
- focal loss
- downsampling
- oversampling
- SMOTE family
- threshold tuning instead of resampling
- calibration under imbalance
- AUCPR preference

P. Time series
- chronological split
- lags
- rolling stats
- differencing
- trends / seasonality
- holidays and events
- panel forecasting
- leakage-safe transformation order
- global vs local models

Q. Anomaly detection
- isolation forest
- one-class SVM
- local outlier factor
- autoencoders
- residual anomalies after supervised model

R. Export formats
- sklearn joblib
- pickle warnings
- ONNX
- CatBoost CBM
- XGBoost JSON/UBJ
- LightGBM text/json
- TensorFlow SavedModel / .keras / .h5
- PyTorch .pt / .pth / safetensors
- portable inference bundle
- export validation in clean environment

S. Deployment and trust
- explainability gates
- fairness review hooks
- calibration health
- monitoring metrics
- drift detection
- trust status
- safe export labels
- experimental vs production-ready

T. Diagnostics and explainability
- confusion slices
- subgroup error analysis
- false-positive / false-negative forensics
- permutation importance
- SHAP
- partial dependence / ALE
- dependence on suspicious columns
- dead-model diagnosis
- capability failure diagnosis

U. Research resources
- official docs cards
- original paper cards
- book cards
- repo cards
- mature community cards marked lower trust

==================================================
SOURCE REGISTRY
==================================================

Create a strict source registry:

backend/knowledge_base/source_registry.json

Schema:
{
  "source_id": "string",
  "title": "string",
  "kind": "official_docs | original_paper | book | library_docs | mature_repo | community_example | blog",
  "publisher": "string",
  "topics": [],
  "reliability": "very_high | high | medium | low",
  "preferred_for": [],
  "used_by_cards": [],
  "notes": []
}

Priority order:
1. official_docs
2. original_paper
3. books
4. mature library docs
5. mature repo examples
6. community examples
7. blogs only as weak inspiration

If a community/blog method conflicts with official docs or original papers, prefer the stronger source.

==================================================
RUNTIME RETRIEVAL SYSTEM
==================================================

Implement two retrieval modes:

1. Structured retrieval
Use deterministic filtering from:
- category
- trigger_conditions
- problem_patterns
- supports_tasks
- supports_metrics
- dependencies
- local_feasibility
- priority

2. Semantic retrieval
Add optional local embeddings with local vector store support.
Requirements:
- must work offline
- must not require cloud APIs
- optional Qdrant/Chroma support
- fallback to pure local JSON/YAML matching if vector store unavailable

Create:

backend/knowledge_base/runtime/kb_loader.py
backend/knowledge_base/runtime/kb_retriever.py
backend/knowledge_base/runtime/kb_ranker.py
backend/knowledge_base/runtime/kb_synthesizer.py
backend/knowledge_base/runtime/kb_runtime.py

Main retrieval input:

{
  "task_type": "classification | regression | time_series | anomaly_detection",
  "dataset_profile": {},
  "target_profile": {},
  "sherlock_deduction": {},
  "metric": "accuracy | f1 | roc_auc | balanced_accuracy | pr_auc | r2 | rmse | mae | mape",
  "target_score": 0.95,
  "best_score": 0.8346,
  "score_gap": 0.1154,
  "plateau_events": [],
  "clue_ledger": [],
  "failed_models": [],
  "available_libraries": [],
  "validation_mode": "",
  "error_slices": {},
  "export_goal": "experimental | local_production | portable_bundle"
}

Retrieval output:

{
  "matched_cards": [],
  "why_matched": [],
  "blocked_cards": [],
  "missing_dependencies": [],
  "risk_warnings": [],
  "recommended_actions": [],
  "knowledge_queries_answered": []
}

==================================================
MAKE THE KB EXECUTABLE
==================================================

The KB must not stop at saying "use target encoding" or "try CatBoost."

It must generate runnable experiment objects.

Create:

backend/agents/kb_experiment_generator.py

Input:
- dataset profile
- Sherlock deduction
- current metric target
- matched knowledge cards
- clue ledger
- available libraries
- failed models
- current best pipeline

Output:
[
  {
    "experiment_id": "string",
    "source_cards": [],
    "reason": "string",
    "hypothesis": "string",
    "pipeline_changes": {
      "drop_columns": [],
      "preprocessing": [],
      "feature_engineering": [],
      "encoding": [],
      "scaling": [],
      "imputation": [],
      "model_family": "",
      "model_params_space": {},
      "validation": "",
      "metric": "",
      "threshold_tuning": false,
      "calibration": false,
      "postprocessing": []
    },
    "expected_lift": "low | medium | high",
    "risk": "string",
    "budget": "quick | medium | deep",
    "success_criteria": "",
    "safe_validation_checks": [],
    "priority": 0.0
  }
]

Important:
HypothesisOrchestrator must consume KB-generated experiments before any generic "try another model" behavior.

==================================================
KEY RUNTIME MOMENTS WHEN VIXANA MUST QUERY THE KB
==================================================

Vixana must call the KB at these points:

1. After Sherlock deduction
Question:
“What known methods match this dataset shape, target behavior, missingness, leakage risk, and categorical structure?”

2. Before feature engineering
Question:
“What feature families should be tested first, and why?”

3. Before model ranking
Question:
“What model families are appropriate for this data and metric, given local library availability?”

4. When a recommended model is unavailable
Question:
“What equivalent alternative or dependency fix should run?”

5. After a score jump
Question:
“What deeper experiments follow from this clue?”

6. When plateau is detected
Question:
“What plateau recovery methods match the current failure pattern?”

7. When target is not met
Question:
“What diagnoses and escalation paths apply?”

8. Before export
Question:
“Is this model trustworthy and portable enough to export, and in which format?”

==================================================
TARGET-NOT-MET CONTROLLER
==================================================

Create:

backend/agents/target_not_met_controller.py

Activation:
best_score < target_score

This controller must:
1. classify the failure
2. retrieve relevant knowledge cards
3. generate next experiments
4. update the run state
5. block fake success UI
6. pass ranked next experiments to HypothesisOrchestrator

Failure classes:
- capability_failure
- metric_misalignment
- unsafe_validation
- leakage_risk
- weak_representation
- low_signal_or_noisy_target
- label_noise
- class_imbalance
- wrong_model_family
- missing_dependency
- overfitting
- underfitting
- calibration_needed
- threshold_misaligned
- benchmark_not_attempted
- ceiling_or_noise_limit

Output:
{
  "state": "TARGET_NOT_MET_MINOR_GAP | TARGET_NOT_MET_MAJOR_GAP | UNDERPERFORMED_USER_BENCHMARK | UNSAFE_TO_DECLARE_SUCCESS",
  "diagnosis": [],
  "cards_used": [],
  "next_experiments": [],
  "ui_message": "",
  "must_not_export_as_success": true
}

Rules:
- Do not say success when best_score < target_score.
- If best_score < user_benchmark, status must reflect underperformance.
- If validation safety is unresolved, block trusted export.

==================================================
MODEL AVAILABILITY AND CAPABILITY FAILURE
==================================================

Implement:

backend/agents/model_availability_guard.py

This must run before HPO and before model ranking is finalized.

Behavior:
- Check importability and basic availability of CatBoost, LightGBM, XGBoost, AutoGluon, TabPFN, Optuna, Ray Tune, KerasTuner, featuretools, tsfresh, cleanlab, imbalanced-learn.
- If Sherlock or the KB recommends a top model/tool that is unavailable, do not silently skip it.
- Mark this as capability_failure or missing_dependency.
- Re-rank the plan with alternatives.
- Surface the quality impact in UI and report.

Output:
{
  "available": [],
  "unavailable": [],
  "blocked_top_hypotheses": [],
  "quality_risk": "low | medium | high",
  "recommended_action": "install_if_allowed | replan | continue_with_fallback",
  "notes": []
}

==================================================
METRIC ALIGNMENT GUARD
==================================================

Create:

backend/agents/metric_alignment_guard.py

Problem:
Sometimes HPO optimizes one metric while UI/target uses another.
This can produce false plateau logic and bad threshold decisions.

Responsibilities:
- define a single primary metric for the run
- ensure model selection, HPO, threshold tuning, plateau analysis, and final status use that same primary metric unless intentionally multi-objective
- if metric mismatch exists, create a diagnosis and corrective experiment

==================================================
CLUE LEDGER INTEGRATION
==================================================

Integrate the KB with the Clue Ledger.

Whenever an experiment changes score:
- delta >= 0.01 => useful clue
- delta >= 0.03 => strong clue
- delta >= 0.07 => breakthrough clue

For every useful/strong/breakthrough clue:
1. query the KB:
   “What deeper methods follow from this clue?”
2. create follow-up experiments
3. allocate more budget in that direction
4. avoid random switching unless the clue fails follow-up validation

Create or extend:
backend/memory/clue_ledger.py
backend/agents/clue_followup_orchestrator.py

Example:
If frequency encoding improves score:
- retrieve high-cardinality encoding cards
- test fold-safe target encoding
- test CatBoost native categoricals if available
- test hashing
- test embeddings if neural stage active

If missing indicators improve score:
- retrieve missingness cards
- test native NaN models
- test group-wise missingness interactions
- test missing-count features
- test different imputation strategies

==================================================
PLATEAU ESCALATION STAGES
==================================================

Implement a staged escalation system driven by the KB.

Stage 1:
Normal pipeline

Stage 2:
Stuck Sign
- activate KB-guided representation search
- activate encoding strategist
- activate metric strategist
- activate validation skeptic

Stage 3:
Swarm escalation
- activate error forensics
- activate ablation scientist
- activate data quality investigator
- activate external research synthesizer
- activate clue synthesizer

Stage 4:
Custom model lab
- only after KB-guided classical search has been exhausted safely
- use clues to design custom neural or hybrid models

Escalation rules:
- after 3 serious failed attempts => Stage 2
- if improvement after Stage 2 is < 0.02 => Stage 3
- if improvement after Stage 3 is < 0.02 and strong clues remain => Stage 4
- if gap to target >= 0.15 => do not call this minor
- if best_score < 0.80 when target is 0.90+ => major plateau
- if top models are blocked by missing deps and the run continues with weaker models => mark capability failure clearly

==================================================
SAFE VALIDATION RULES
==================================================

Every knowledge card that changes preprocessing or encoding must define safe validation rules.

Examples:
- target encoding must be fit in a fold-safe / cross-fitted way
- imputers must be trained inside CV folds
- scaling must be trained inside CV folds
- group- or entity-like columns require grouped validation if leakage risk exists
- time-derived features require chronological splits
- threshold tuning must use validation set, not training data
- calibration must use held-out or CV-safe calibration methods

Create a helper:
backend/validation/validation_policy_engine.py

Input:
- card ids
- dataset profile
- validation risks

Output:
- approved validation strategy
- blocked unsafe combinations
- warnings

==================================================
EXAMPLE HIGH-VALUE METHOD CARDS TO IMPLEMENT FIRST
==================================================

Implement at least these priority cards first:

1. target_binary_sanity
2. target_index_leakage_detection
3. id_like_column_drop
4. group_entity_leakage_review
5. high_cardinality_encoding_tournament
6. missingness_signal_features
7. group_normalized_features
8. ratio_and_interaction_features
9. metric_alignment
10. threshold_optimizer
11. probability_calibration
12. benchmark_model_suite
13. capability_failure_when_top_model_missing
14. CatBoost_native_categoricals
15. LightGBM_categorical_strategy
16. XGBoost_categorical_strategy
17. HistGradientBoosting_safe_usage
18. AutoGluon_benchmark_attempt
19. TabPFN_small_tabular_classifier
20. feature_family_ablation
21. permutation_importance_feedback_loop
22. SHAP_sanity_review
23. error_slice_forensics
24. class_imbalance_strategy
25. custom_tabular_embedding_model
26. portable_export_bundle
27. trust_status_gate
28. drift_monitoring_stub
29. cleanlab_label_issue_audit
30. time_series_switch_controller

==================================================
PORTABLE EXPORT KNOWLEDGE
==================================================

The KB must also influence export.

Implement:
backend/export/export_decision_engine.py

Behavior:
- choose export format based on model family and portability
- if custom backend objects exist, prevent claiming portable export
- create model bundle metadata with:
  - model type
  - task type
  - feature schema
  - target
  - validation strategy
  - metric
  - trust status
  - experimental vs production-ready
  - required runtime dependencies
  - loading test result

Never mark a model “production_ready” if:
- target not met
- unsafe validation unresolved
- missing-dependency fallback materially reduced search quality
- export cannot load in clean environment
- trust status unresolved

==================================================
UI INTEGRATION
==================================================

Add new UI sections:

1. Knowledge Used
Show which KB cards were retrieved and actually influenced the run.

2. Why Target Was Not Met
Show diagnoses from TargetNotMetController.

3. Current Clue
Show the strongest clue Vixana is currently following.

4. Next Experiments From Knowledge Base
Show the ranked KB-generated experiments.

5. Capability Gaps
Show unavailable libraries/models that weakened the search.

6. Safe Validation
Show the validation policy currently in effect and why.

7. Trust Status
Show:
- experimental
- candidate
- trusted
- blocked

8. Reasoning Timeline integration
Each stage should show:
- cards retrieved
- experiments generated
- experiment deltas
- knowledge that was kept or rejected

Do not show:
“Run completed successfully”
when the target is not met.

Show instead:
- “Target not met. Vixana is generating stronger experiments from the knowledge base.”
- “Search quality degraded because top recommended model libraries were unavailable.”
- “Escalating due to major score gap.”

==================================================
REPORTING REQUIREMENTS
==================================================

Create:
backend/reports/knowledge_trace_report.py

Each run report must include:

A. Knowledge cards retrieved
B. Why each card matched
C. Which cards actually changed experiments
D. Which experiments improved score
E. Which clues were created
F. Which follow-up experiments were spawned
G. Which cards were blocked by missing dependencies
H. Which validation rules were enforced
I. Whether target was met
J. Whether export is trusted
K. Final status

Add a section:
“Knowledge-Guided Learning Path”

Example language:
“High-cardinality encoding cards matched because School showed high cardinality and one-hot risk. Frequency encoding improved validation by 0.028, which created a strong clue. Vixana then deepened the direction with fold-safe target encoding and CatBoost-native categorical experiments.”

==================================================
INGESTION OF LONG RESEARCH DOCS
==================================================

Assume we may have a long research report or markdown knowledge document later.

Create:
backend/knowledge_base/ingest/markdown_to_cards.py

Responsibilities:
- parse headings
- extract methods
- turn sections into draft cards
- map references into source_registry
- flag cards that need human cleanup
- preserve source provenance

If no research markdown exists yet, seed the KB manually with curated cards and clear source refs.

==================================================
EXAMPLE KB QUERY TYPES
==================================================

Create standard query types:

- dataset_profile_query
- feature_engineering_query
- model_selection_query
- missing_dependency_query
- target_not_met_query
- clue_followup_query
- export_trust_query
- validation_safety_query
- threshold_and_calibration_query
- time_series_switch_query

Example runtime query:
{
  "query_type": "target_not_met_query",
  "task_type": "classification",
  "metric": "accuracy",
  "target_score": 0.95,
  "best_score": 0.8346,
  "dataset_profile": {
    "high_cardinality_cols": ["School"],
    "missingness_level": "material",
    "id_like_cols": ["Id"]
  },
  "failed_models": ["CatBoost", "LightGBM", "XGBoost"],
  "available_libraries": ["sklearn"],
  "clue_ledger": []
}

==================================================
DO NOT BREAK CURRENT SYSTEMS
==================================================

Integrate with these existing components:
- SherlockAgent
- SearchEngine
- HypothesisOrchestrator
- FeatureEngineer
- HPOSearcher
- TrainingEngine
- PlateauAwareness
- StuckSignEscape
- Clue Ledger
- Export system
- UI reasoning timeline

If current APIs are inconsistent, write adapter layers rather than breaking the whole pipeline.

==================================================
CONCRETE FIXES REQUIRED FROM CURRENT FAILURE MODE
==================================================

Use the current failure pattern as a required behavior test.

Required improvements:
1. If Sherlock recommends CatBoost but CatBoost is unavailable, this must become a visible capability failure, not a silent skip.
2. If search returns only one weak generic lead, the KB must still generate internal next experiments from known cards.
3. If the score gap is large, plateau must not be called “minor” or “close.”
4. If feature engineering is generic, the KB must replace it with named feature families and concrete experiments.
5. If the target is not met, UI must not say success.
6. If a clue improves score meaningfully, Vixana must deepen that direction using knowledge cards.

==================================================
TESTS
==================================================

Add tests for:

1. KB loads all cards successfully.
2. Retrieval returns high_cardinality encoding cards when high-cardinality columns exist.
3. Retrieval returns missingness cards for material missingness.
4. Retrieval returns leakage cards for ID-like/group/time leakage risks.
5. TargetNotMetController triggers when best_score < target_score.
6. Large score gap is classified as major, not minor.
7. ModelAvailabilityGuard marks capability failure when top recommended models are unavailable.
8. KBExperimentGenerator produces executable experiments, not generic advice.
9. HypothesisOrchestrator consumes KB experiments before fallback model swapping.
10. Clue Ledger triggers KB clue-followup retrieval after positive delta.
11. ValidationPolicyEngine blocks unsafe target encoding usage.
12. UI does not show success when target not met.
13. ExportDecisionEngine prevents production-ready status when trust is unresolved.
14. Search weakness does not block KB-guided recovery.
15. KnowledgeTraceReport includes cards, clues, follow-ups, and final trust status.

==================================================
ACCEPTANCE CRITERIA
==================================================

This work is complete only when:

- Vixana has a local, structured, searchable ML engineering knowledge base.
- Vixana can retrieve matching knowledge cards from a dataset profile and failure context.
- Vixana can convert those cards into executable experiments.
- KB-generated experiments are used before generic model swapping.
- Positive score deltas create clue-aware follow-up experiments.
- Missing top-model dependencies become visible capability failures.
- Feature engineering becomes named, concrete, and knowledge-guided.
- Plateau logic correctly distinguishes minor vs major gaps.
- Target-not-met state is explicitly handled.
- UI explains what knowledge was used and why.
- Export/trust logic is aware of target status, validation safety, and portability.
- Run reports can answer:
  - “Why did Vixana try this?”
  - “Which knowledge suggested it?”
  - “What clue is Vixana following?”
  - “Why is this not marked as success?”

Final principle:
Turn Vixana’s knowledge base into an executable ML decision engine.
It must not only remember techniques.
It must change what Vixana actually does next.
```