Vixana Tabular AutoML: accuracy recovery and feature roadmap

Scope. This plan is deliberately limited to supervised tabular classification and regression. “Vicuna” is treated as Vixana. It does not add CV or NLP features.

Decision first. Do not promise 80% from the current 71% number. V5's 71% is raw holdout accuracy; V4's 80.9% was raw cross-validation accuracy on the full data, so they are not comparable. On a stated 68:1 class imbalance, a majority-only classifier is about 98.5% accurate. The immediate objective is therefore: (1) repair the benchmark contract, (2) optimize a minority-aware primary metric, and only then (3) demonstrate whether >=80% is achievable on a locked test set. If the real business KPI is raw accuracy, Vixana must show why that score is not a useful optimization target.

1. What the supplied SageMaker paper contributes

The 2020 SageMaker Autopilot paper describes four separable jobs:

Extract dataset and column metadata.

Infer task/schema and recommend a small search space rather than brute-force all pipelines.

Train/evaluate complete preprocessing-plus-model pipelines.

Tune and rank a diverse candidate set; expose editable artifacts.

Its useful lessons for Vixana are: fixed, inspectable preprocessing recipes; warm-start/default configurations; staged budget allocation rather than equal HPO spend; explicit imbalance handling; hardware-aware guards; and white-box artifacts. Its most important design decision is to optimize preprocessing offline/at recipe-selection time, then tune model hyperparameters online. Vixana should copy that separation, not the AWS service architecture.

2. What current managed AutoML products add

SageMaker Autopilot: Explicit modeling strategy, selectable algorithms, candidate/feature processing details, performance and explainability reports. Make every candidate a reproducible PipelineSpec, and export a report with candidate metric, confusion matrix, threshold, feature schema and artifacts.

Azure AutoML: Configurable metric, iteration limits and featurization; preprocessing is embedded in the deployed model. Version a single fitted inference pipeline; never export model weights without fitted transforms.

Google tabular workflow: Separate controls for split, feature engineering, architecture search, training, ensembling and distillation; component graph and artifacts. Replace stage monoliths with durable DAG components whose inputs/outputs are typed artifacts. Keep individual controls but offer one-click defaults.

Google tabular data types: First-class categorical, numeric and timestamp transformations; prediction schema must match training. Implement a semantic schema registry plus strict inference-time validation and drift checks.

3. Non-negotiable evaluation contract (Milestone 0)

3.1 Split and metrics
Create one BenchmarkManifest before modelling. It contains dataset fingerprint/hash, row IDs, target, task, seed, split indices, group/time semantics, primary metric, secondary metrics, class counts and majority baseline. Persist it read-only in the run directory.

Partition:
Train (60-70%): fitting inside each fold
Development validation / OOF CV (10-20%): HPO, feature choice, threshold and ensemble choice
Test / touchless holdout (20%): a single final audit

3.2 Leakage rules
Every learned transform must be inside an imblearn.Pipeline and be fitted only on each training fold: imputers, scalers, one-hot/frequency/target encoders, selectors, PCA, winsorization, resampling, feature synthesis and calibration. Target encoding must be out-of-fold. SMOTE/SMOTENC must run after split and only within a training fold. Stacking meta-models may consume only OOF predictions. The holdout must never enter agent prompts, model ranking, stopping, thresholds, HPO, escalation, or feature discovery.

3.3 Benchmark gates
Re-run V4 and V5 on exactly the same immutable manifest.
Include DummyClassifier, regularized logistic regression, and a simple CatBoost baseline.
Emit confusion matrix, minority precision/recall, PR-AUC, ROC-AUC, macro-F1, balanced accuracy, calibration curve, and bootstrap 95% intervals.
Reject a run as “comparison invalid” if manifests differ.

4. Target architecture
Deterministic services own splitting, feature fitting, scores, budgets and promotion. Agents receive redacted profile summaries plus artifact IDs; they return validated Recommendation objects.

5. Tabular profiler and schema intelligence (Milestone 1)
Build a deterministic TabularProfiler first. Per-column outputs: storage dtype; semantic type; missing rate; unique ratio; correlation/MI with target.

6. Recipe library: the accuracy engine (Milestone 2)
CatBoost, LightGBM/XGBoost, ExtraTrees/RandomForest, HistGradientBoosting, and regularized linear models as initial supported families.

7. Search, HPO and ensemble redesign (Milestone 3)
Budgeted tournament, Optuna TPE, OOF ensembling, probability threshold optimization on out-of-fold predictions.

8. V5 integration map
Move split/holdout logic to SplitService; delegate Stage 2 HPO to CandidateRunner and BudgetManager; convert transforms to declarative fold-safe steps.

9. Deliverables, tests and acceptance gates
Milestone 0: Benchmark truth
Milestone 1: Profiler and deterministic recipes
Milestone 2: Fold-safe candidate execution
Milestone 3: Budgeted HPO, ensemble and agents
Milestone 4: Finalisation and product UX

10. How to judge the >80% objective honestly
Optimize primary metric (PR-AUC, balanced accuracy, macro-F1). Report raw accuracy as secondary.
