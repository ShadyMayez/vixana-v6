# Vixana Brain V2 — Ready Hypothesis + HPO Catalog Implementation Plan

## 1. Purpose

The goal is to give Vixana a large library of strong predefined hypothesis templates so it selects strong candidates instead of inventing weak ones from scratch. This eliminates blind trial-and-error and ensures that all modeling pathways are built on established machine learning best practices.

## 2. Core Principle

Vixana should not blindly generate model ideas. It should match the dataset profile and prepared-data contract against a large, staged hypothesis catalog. This brings structure, quality control, and safety to the AutoML generation phase.

## 3. Runtime Flow

Prepared Data Contract
→ Dataset Profile
→ Hypothesis Catalog
→ Hypothesis Selector
→ Compatibility Filter
→ Candidate Signature Deduplication
→ Candidate Queue
→ Stage 2 Classical Modeling
→ Supervisor Checkpoint
→ Stage 3 Gate
→ Stage 3 Advanced Hypotheses
→ BestModelKeeper

## 4. Hypothesis Types

The catalog supports various levels of modeling choices:
- **preprocessing hypothesis**: scaling, imputation, outlier management.
- **missingness hypothesis**: handling strategy for numeric/categorical missing columns.
- **categorical encoding hypothesis**: high-cardinality vs low-cardinality encoders.
- **scaling hypothesis**: tree-based (none) vs linear/neural-based scaling.
- **feature engineering hypothesis**: interactions, datetime splits, custom math formulas.
- **feature selection hypothesis**: variance thresholds or feature ablation constraints.
- **model selection hypothesis**: classifier/regressor type selections.
- **HPO search space hypothesis**: parameter grids for specific algorithms.
- **calibration hypothesis**: probability calibration (sigmoid/isotonic).
- **threshold tuning hypothesis**: optimization of classification cut-offs.
- **ensemble hypothesis**: stacking or voting configuration rules.
- **neural architecture hypothesis**: design configurations for deep tabular nets.
- **neural training hypothesis**: epoch limits, optimizer types, learning rate schedules.
- **Stage 3 advanced hypothesis**: heavy optimization and search strategies.

## 5. Stage Policy

- **Stage 1**: May create/select hypotheses based on dataset analysis but must not perform model training.
- **Stage 2**: May use classical and tabular hypotheses (trees, linear, ensembles) across multiple scheduled cycles.
- **Stage 3**: May use advanced Neural Network, stacking ensembles, and heavy HPO hypotheses only after gate evidence has unlocked Stage 3.

## 6. Catalog Tiers

- **Tier 0**: Fast baselines (linear classifiers, naive bayes, default lightweight trees).
- **Tier 1**: Strong classical default candidates (XGBoost/LightGBM with solid defaults).
- **Tier 2**: Richer preprocessing, alternative encoding, and hyperparameter variations.
- **Tier 3**: Advanced classical HPO search grids and ensembling.
- **Tier 4**: Stage 3 neural network architectures and advanced adapters.

## 7. Dataset Matching Rules

Hypotheses are matched dynamically using context fields:
- task type
- metric
- dataset size
- number of rows
- number of features
- numeric/categorical ratio
- high cardinality
- missingness percentage
- target imbalance
- outliers
- leakage risk
- sparse/dense data
- datetime columns
- text-like columns
- available budget
- previous candidate history
- plateau status

## 8. Deduplication Rules

Candidate signatures are generated deterministically and hashed. The signature includes:
- hypothesis id
- stage
- tier
- task type
- model family
- model type
- preprocessing policy
- missingness policy
- encoding policy
- scaling policy
- feature engineering policy
- feature selection policy
- hpo space id
- validation strategy id
- prepared data contract version
- feature contract hash

Pure random seed differences are ignored unless the run explicitly tests seed stability.

## 9. BestModelKeeper Rule

Hypotheses do not promote models. Candidate results must be submitted to `BestModelKeeper`. The keeper remains the only authority for determining the best score, keeping the best model, handles promotion, and performing the final export.

## 10. Safety and Privacy Rules

No hypothesis artifact may include:
- raw rows
- raw target values
- raw predictions
- row-level probabilities
- private file paths
- emails
- phone numbers
- API keys
- tokens
- passwords
- unredacted logs

## 11. Required Artifacts

- `hypothesis_catalog.json`
- `hypothesis_family_registry.json`
- `hypothesis_compatibility_report.json`
- `candidate_signature_registry.json`
- `candidate_queue.json`
- `stage_2_hypothesis_batch.json`
- `stage_2_cycle_report.json`
- `stage_3_hypothesis_batch.json`
- `hypothesis_selection_trace.jsonl`
- `hypothesis_catalog_summary.json`

## 12. Future Implementation Phases

- **Phase 1**: Create schemas and catalog foundation.
- **Phase 2**: Create preprocessing and feature-engineering hypothesis catalogs.
- **Phase 3**: Create classical model and HPO search-space catalogs.
- **Phase 4**: Create candidate signature registry and dedupe engine.
- **Phase 5**: Create hypothesis selector and candidate queue builder.
- **Phase 6**: Wire into Stage 2 candidate scheduler.
- **Phase 7**: Create Stage 3 NN/advanced hypothesis portfolio.
- **Phase 8**: Add UI visibility and reports.

## 13. Acceptance Criteria

The system is accepted only if:
- hypotheses are machine-readable
- hypotheses are stage-aware
- hypotheses are tiered
- hypotheses are deduplicated before training
- hypothesis selection is explainable
- Stage 3 hypotheses are gated
- no hypothesis can promote/export models
- BestModelKeeper remains authority
- artifacts are privacy-safe
