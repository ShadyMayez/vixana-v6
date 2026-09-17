# Vixana Stage 2 — Advanced Model Store, Tabular Transformers, Intelligent Routing, and Agentic Tuning

**Status:** implementation blueprint  
**Scope:** Vixana V5, tabular classification and regression only  
**Primary objective:** improve genuine out-of-fold/development performance and final holdout accuracy without leakage or brute-force testing of every model  
**Audience:** Kudix/Codex implementation team

> This plan assumes the Vixana correctness foundation is complete first: immutable benchmark manifests, fold-safe transforms, a holdout firewall, reproducible traces, and the QA repair loop. The contaminated historical 80.80% result is not a target or baseline. Every comparison below must use the locked development protocol.

## 1. Executive decision

Do not create a flat list of 30 models and grid-search all of them. Build a **model store** with capability metadata, dependency status, task support, resource estimates, and search-space schemas. Stage 2 should:

1. profile the dataset;
2. route it to two or three model families likely to match its structure;
3. run a small, equal-budget pilot;
4. eliminate weak families using confidence-aware evidence;
5. allocate most compute to the surviving families with multi-fidelity racing;
6. tune complementary finalists and blend only when out-of-fold errors are meaningfully different.

The default production shortlist should be:

- **CatBoost** — categorical-heavy or mixed data, small/medium data, minimal encoding.
- **LightGBM** — large, sparse, high-dimensional, or fast CPU/GPU boosting; native categorical path where valid.
- **XGBoost** — strong numeric/mixed-data challenger, robust regularization and GPU histogram training.
- **TabM** — modern parameter-efficient tabular deep ensemble; classification and regression candidate when a PyTorch runtime is available.
- **FT-Transformer** — attention-based mixed-type challenger; use when sample size and compute justify it.
- **TabPFN/TabPFN-2-class models** — pretrained small-tabular challenger, only within its supported task/size/license/runtime limits.

The following are valuable optional challengers, not automatic defaults: HistGradientBoosting, NODE, TabNet, SAINT, TabR, TabICL, GRANDE, DNF-Net, NGBoost, Explainable Boosting Machine, and calibrated ensembles. “More complex” is not a guarantee of higher accuracy; the router must earn each family more budget with evidence.

## 2. Model store contract

Create a registry such as `backend/brain/v5/model_store/registry.yaml` (exact path must be mapped to the real repository). Each entry must contain:

```yaml
id: lightgbm_classifier
family: gbdt
tasks: [binary_classification, multiclass_classification, regression]
library: lightgbm
version_policy: vetted_pinned
status: production_candidate   # production_candidate | optional | research_only | unavailable
supports_categorical: native_or_encoded
supports_missing: true
supports_sparse: true
supports_gpu: [cuda, rocm, cpu]
data_regimes: [small, medium, large, high_dimensional, sparse]
strengths: [nonlinearities, interactions, speed]
risks: [overfitting_small_data, categorical_encoding_mismatch]
fit_adapter: adapters/lightgbm.py
search_space: search_spaces/lightgbm.yaml
early_stopping: true
prediction_interfaces: [predict, predict_proba]
resource_class: medium
```

The registry is authoritative for what can run. An agent may propose a new model or package, but it may not import it dynamically. Unknown dependencies produce a non-executable `pending_user_approval` proposal. Only an exact vetted package/version/source/license/hash policy can become installable.

Every adapter must implement a common interface:

```python
fit(X_train, y_train, X_valid=None, y_valid=None, *, seed, budget, sample_weight=None)
predict(X)
predict_proba(X)              # classification only when supported
get_feature_importance()
estimate_cost(profile, budget)
serialize_run_metadata()
```

Adapters must accept fold-local transformed data, expose deterministic seeds, support cancellation/pruning, and record library versions and parameter fingerprints in the trial artifact.

## 3. Recommended model families

### 3.1 High-priority gradient-boosted tree families

| Family | Add to store | When to route | Important search dimensions |
|---|---|---|---|
| CatBoost | production candidate | categorical/mixed, missing values, small-medium rows | depth, learning rate, l2 leaf regularization, random strength, bagging temperature, border count, iterations |
| LightGBM | production candidate | larger rows, sparse/high-dimensional, speed-sensitive | num leaves, max depth, min data in leaf, feature/bagging fractions, lambda L1/L2, min gain, learning rate, estimators |
| XGBoost `hist` | production candidate | numeric/mixed, strong regularization, GPU available | max depth, min child weight, gamma, subsample, colsample, reg alpha/lambda, learning rate, estimators |
| XGBoost `dart` | optional | noisy data where ordinary boosting overfits | dropout rate, skip/drop rates, tree parameters; require a larger budget |
| LightGBM GOSS / extra-trees mode | optional | very large or noisy data; diversity in ensembles | boosting type, top/bottom rate, feature/bagging fractions, leaf constraints |
| sklearn HistGradientBoosting | fallback challenger | all-numeric, no new dependency, fast baseline | max leaf nodes, max depth, l2, learning rate, max bins, early stopping |

LightGBM documents native categorical handling and GPU/precision tradeoffs; XGBoost documents categorical data and CUDA histogram execution. These should be implemented behind capability checks, not assumed to work for every input type. [LightGBM parameters](https://lightgbm.readthedocs.io/en/latest/Parameters.html), [LightGBM categorical data](https://lightgbm.readthedocs.io/en/latest/Advanced-Topics.html), [XGBoost categorical data](https://xgboost.readthedocs.io/en/stable/tutorials/categorical.html), [XGBoost GPU support](https://xgboost.readthedocs.io/en/stable/gpu/).

Do not add weak legacy learners merely to inflate the registry. Linear/logistic models may remain diagnostics and calibration baselines, but SVM, k-nearest neighbors, and shallow single trees should not enter the Stage 2 production competition.

### 3.2 Modern tabular deep models

Implement these through a separate PyTorch adapter and mark them `optional` until isolated-worker and dependency QA pass:

| Model | Classification | Regression | Best use | Caveat |
|---|---:|---:|---|---|
| **TabM** | yes | yes | strong modern deep challenger; shared-parameter ensemble | requires careful normalization, seeds, and enough compute |
| **FT-Transformer** | yes | yes | mixed numerical/categorical attention interactions | can overfit small data; tune tokenization and dropout |
| **TabTransformer** | yes | limited/custom | high-cardinality categorical interactions | usually needs a numeric branch and careful embeddings |
| **SAINT** | yes | yes/custom | row/column attention and contrastive pretraining | higher memory and more sensitive training |
| **TabNet** | yes | yes | sequential attention and feature masks | variable performance; not automatically better than GBDT |
| **NODE** | yes | yes | differentiable oblivious-tree ensembles | expensive and less mature operationally |
| **TabR** | yes | yes | tabular deep learning with nearest-neighbor retrieval | inference/index complexity; use only when row similarity is meaningful |
| **TabPFN** | yes | some variants | very small/medium tabular datasets, pretrained prior | strict supported-size/task/runtime/license limits; no blind extrapolation |
| **TabICL** | yes | research/custom | in-context tabular prediction for compatible regimes | research-only until reproducibility and licensing are verified |
| **GRANDE / DNF-Net** | yes | yes/custom | research challengers for differentiable trees | research-only; require benchmark evidence before promotion |

TabM is a current high-priority addition: its ICLR 2025 paper presents parameter-efficient ensembling for supervised tabular learning and releases code. TabPFN is a pretrained tabular foundation-model line intended for small datasets, but its constraints must be checked per version. [TabM paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/c1ba41c694834aeef91ae161711d4939-Paper-Conference.pdf), [TabM repository](https://github.com/yandex-research/tabm), [TabPFN repository](https://github.com/PriorLabs/TabPFN), [TabPFN paper](https://www.nature.com/articles/s41586-024-08328-6).

The store must support both classification heads (binary/multiclass logits with calibrated probabilities) and regression heads (MSE/Huber/quantile or Gaussian NLL where the model supports uncertainty). Do not compare regression RMSE models directly with classification accuracy; task metrics are part of the manifest.

### 3.3 Probabilistic and explainable challengers

- **NGBoost**: optional regression/classification uncertainty challenger when predictive distributions matter.
- **EBM**: interpretability and monotonicity challenger; not presumed to beat boosted trees.
- **Calibrated blend/stack**: only after base-model OOF predictions are frozen.

These models are useful for uncertainty, auditability, or diversity. They must not displace the primary accuracy-focused families without OOF evidence.

## 4. Intelligent model-selection rule

The router must select candidates from measurable dataset properties, not an LLM’s intuition alone. Build a `DatasetProfile` from the development data only:

- row count and feature count;
- numeric/categorical/text-like ratios;
- cardinality distribution and rare-category rate;
- missingness and constant-column rate;
- sparsity and density;
- skew/outlier summaries;
- duplicate/near-duplicate rate;
- target entropy, class imbalance, minority support;
- suspected groups, time ordering, and drift indicators;
- memory estimate and available CPU/GPU budget.

Use deterministic routing rules as priors:

1. **Categorical-heavy mixed data:** CatBoost + LightGBM + XGBoost with fold-safe categorical handling.
2. **Mostly numeric, medium/large, nonlinear:** LightGBM + XGBoost + CatBoost numeric mode.
3. **Sparse/high-dimensional:** LightGBM and XGBoost; deep models only if a dense embedding path is justified.
4. **Small rows/high-cardinality categories:** CatBoost first; TabPFN/FT-Transformer as bounded challengers.
5. **Many rows and GPU available:** LightGBM/XGBoost GPU pilot, then TabM/FT-Transformer if they pass the pilot.
6. **Strong temporal/group structure:** use group/time splits and route only models compatible with the split; do not treat random-CV gains as valid.
7. **Regression with heteroscedasticity or uncertainty need:** boosted-tree regressors, TabM/FT-Transformer regression heads, and NGBoost as an uncertainty challenger.

The router initially selects at most three families plus one diagnostic baseline. A pilot gives each family the same wall-clock or trial budget. Eliminate a family only when its confidence interval is below the incumbent or its failure/resource rate exceeds policy; do not eliminate on one noisy fold.

## 5. Efficient tuning: racing, not exhaustive grids

### 5.1 Budget tiers

Define three budgets in the run manifest:

- **Pilot:** 3–5 trials/family, shallow trees or low epochs, one fixed development split plus a small fold sample.
- **Main:** 20–50 trials for surviving families, stratified/group folds, early stopping and pruning.
- **Finalist:** 2–5 seeds/configurations, full development folds, OOF predictions, calibration and diversity checks.

Budgets must be configurable by row count, feature count, GPU availability, and time limit. A trial that exhausts its budget is `timed_out`, not silently dropped.

### 5.2 Search strategy

1. Start with a small random/Sobol design to cover qualitatively different regions.
2. Use Optuna TPE for conditional, tree-structured spaces and persistent trial storage.
3. Add ASHA/Hyperband-style successive halving for epochs, estimators, or sample fractions.
4. Optionally run BOHB or SMAC3 as a challenger for mixed categorical/conditional spaces after the foundation is stable.
5. Use multi-objective ranking: primary metric, variance across folds, wall time, memory, and calibration penalty.
6. Warm-start only from a manifest-compatible prior run; never transfer trials across different target repair, split, metric, or feature universe.

Do not let an agent change the objective, fold assignments, holdout boundary, or pruning rules. The agent can propose a bounded search-space revision; a deterministic validator accepts or rejects it.

### 5.3 Conditional spaces

Search spaces must reflect model semantics. Examples:

- if `boosting_type == dart`, expose dropout parameters;
- if `device == cuda`, validate GPU availability and precision policy;
- if categorical features exist, expose native-categorical choices only for adapters that support them;
- if a transformer is selected, expose embedding dimension, attention heads, layers, dropout, normalization, optimizer, scheduler, batch size, and weight decay;
- if class imbalance is material, expose class weights/scale-pos-weight but require OOF calibration and minority-support reporting.

Use log scales for learning rate, regularization, and weight decay; integer/log-int scales for tree count and dimensions; categorical choices for objective, booster, scheduler, and normalization. Keep ranges narrow enough to be learnable and wide enough to avoid a hand-picked optimum.

## 6. Hybrid fine-tuning and feature engineering

### 6.1 Safe feature candidates

Feature engineering must be fitted inside each training fold and approved by a derivability validator:

- missingness indicators and row-wise missing counts;
- robust log/signed-log transforms for skewed numeric features;
- quantile/rank transforms when distribution shape is informative;
- clipped winsorized versions for extreme outliers;
- pairwise ratios/differences/products only for semantically compatible numeric columns;
- group aggregates, residuals, and within-group ranks through `GroupStatTransformer`;
- frequency encoding as a fitted transformer;
- OOF target encoding only with fold-local mappings and locked unknown fallback;
- monotonic constraints where domain policy supports them;
- text-like columns converted through a separately versioned, leakage-safe representation only if explicitly in scope.

Do not generate all pairwise interactions. Use a feature proposal budget, rank candidates by mutual information/stability/ablation gain on development folds, and remove redundant or unstable features.

### 6.2 Hybrid tuning loops

Use a bounded outer loop:

1. **Schema analyst:** identifies data regime and likely missing representations.
2. **Model strategist:** chooses two or three families and initial spaces.
3. **Tuner:** runs deterministic trials.
4. **Failure analyst:** groups failures by overfit, underfit, instability, resource, or preprocessing error.
5. **Feature scientist:** proposes at most a small number of fold-safe feature changes tied to evidence.
6. **Research gate:** requests browser research only for an unresolved, specific question.
7. **Validator:** checks every proposed parameter/feature against the local schema and package registry.
8. **Racer:** evaluates the revised candidates under the remaining budget.

Allow at most two development feedback loops per run, and require a minimum improvement margin plus confidence/stability evidence before accepting a loop. A low score alone is not a research trigger.

### 6.3 Ensembling

Generate OOF predictions for finalists. Compute pairwise error correlation and calibration. Blend only when the blend improves the locked development metric with a confidence-aware margin and no fold-specific collapse. Use weighted averaging or constrained stacking; the meta-model must train only on OOF predictions. Never stack on in-sample predictions.

## 7. Agent prompts and decision contracts

### Model strategist prompt

> You are the Stage 2 Model Strategist. Read only the redacted `DatasetProfile`, manifest, development metrics, and model registry. Select at most three candidate families and explain the structural evidence for each. Do not invent columns, alter metrics/splits, request unvetted packages, or claim that a complex model is automatically stronger. Return JSON with `selected_models`, `excluded_models`, `evidence`, `pilot_budget`, `risks`, and `research_request` (null unless one concrete unresolved question exists).

### HPO analyst prompt

> You are the HPO Analyst. Inspect only completed manifest-compatible trials and OOF diagnostics. Identify whether the incumbent is underfit, overfit, unstable, resource-limited, or preprocessing-limited. Propose bounded changes to the registered search space. Every proposal must include parameter name, old range, new range, rationale, expected risk, and rollback condition. You cannot execute code or change the holdout policy.

### Research-gate prompt

> Request browser research only when a specific decision cannot be resolved from local evidence—for example, whether a registered model supports a categorical representation, whether a published method applies to this data regime, or whether a parameter has a documented semantic effect. Include the question, redacted schema facts, allowed scope, requesting stage, and blocking flag. “The score is low” is not sufficient.

### HPO review prompt

> Compare the research brief with Vixana’s installed registry and task manifest. Accept only source-backed suggestions that map to an installed model API and a fold-safe implementation. Convert unknown packages into research-only proposals. Never directly alter a model, install a package, or promote a score.

### Promotion prompt

> Promote a model only if its manifest matches, its OOF primary metric improves or ties within the configured tolerance, minority-support warnings are understood, variance is acceptable, and no leakage or holdout-access finding is open. Record the decision and evidence; do not use private reasoning as evidence.

## 8. Required artifacts and observability

For every run, persist:

- `dataset_profile.json`;
- `model_registry_snapshot.json`;
- `search_space_snapshot.json`;
- `trial_table.parquet/jsonl` with parameters, seeds, budget, status, metrics, timings, and failure class;
- OOF predictions and fold assignments;
- `routing_decision.json` with evidence and rejected candidates;
- `research_request.json` and `research_brief.json` when invoked;
- `ensemble_decision.json`;
- append-only `AgentTrace`, `DecisionRecord`, `QAResult`, and `Finding` records;
- final terminal holdout audit, exactly once.

The Browser Agent remains on-demand. If it is invoked, Stage 2 may enter `waiting_for_browser_research` for that bounded decision, then resume with `complete`, `blocked`, `timed_out`, `failed`, or `skipped`. Browser output is advisory and cannot bypass local validators.

## 9. Acceptance tests

### Registry and adapter tests

- Every production candidate imports in the isolated worker and reports its version.
- Classification/regression capability declarations match actual adapter behavior.
- Invalid parameters are rejected before a trial starts.
- GPU requests fail clearly or fall back according to policy.
- Missing/categorical/sparse fixtures run through each declared path.

### Routing and tuning tests

- Synthetic profiles route categorical-heavy, sparse, numeric, small, and temporal datasets as specified.
- Pilot budgets are equal and bounded across families.
- ASHA/Hyperband pruning never changes the evaluation contract.
- Prior trials are reused only with identical manifest-defining fields.
- Agent proposals cannot modify split, metric, holdout, registry, or package policy.

### Leakage and promotion tests

- Group statistics, frequency encoding, target encoding, calibration, feature selection, and stacking are fold-local.
- Holdout data is unavailable to all agents and stages until the single terminal audit.
- A model with a higher but invalid score is rejected.
- A blend cannot use in-sample predictions.
- Low minority support emits a warning and confidence interval, not a false claim of certainty.

### Research and approval tests

- Research is not triggered on upload or merely because accuracy is low.
- A Stage 2 request contains only redacted schema facts.
- Browser failures resume with `fallback_local_schema`.
- Unknown packages remain non-executable.
- Only exact vetted registry entries can generate an install proposal.

## 10. Implementation phases for Kudix

### Phase A — store and contracts

Inventory existing V5 adapters and map them to the registry. Add common adapter interfaces, capability validation, snapshots, and isolated-worker smoke tests. Do not change the benchmark protocol.

### Phase B — strong tree challengers

Add LightGBM and XGBoost adapters with native categorical/GPU capability checks, then DART and LightGBM alternative boosting modes as optional challengers. Add search-space schemas and pilot tests.

### Phase C — transformer worker

Add TabM first, then FT-Transformer. Add TabTransformer, SAINT, TabNet, NODE, TabR, and TabPFN behind explicit compatibility flags. Pin versions, record licenses, and require task/size checks before execution.

### Phase D — router and racing

Implement `DatasetProfile`, deterministic routing priors, equal-budget pilot, Optuna TPE, pruning, and successive halving. Add trial persistence and manifest compatibility checks.

### Phase E — agentic feedback

Add strategist, analyst, failure-analysis, research-gate, and HPO-review prompts with JSON schemas. Wire the on-demand browser request state and visible UI events. Keep agents advisory.

### Phase F — feature and ensemble loops

Add bounded feature proposals, fold-safe ablations, OOF blending, calibration, and two-loop stopping rules. Run only after correctness and QA gates are green.

### Phase G — controlled accuracy campaign

Run the new locked reference protocol. Compare model families using development OOF evidence first; perform one terminal holdout audit after the winner is frozen. Report accuracy alongside balanced accuracy, macro-F1, PR-AUC/ROC-AUC where valid, confidence intervals, resource cost, and provenance.

## 11. Stop conditions

Stop and report rather than optimize when:

- the baseline manifest cannot be reproduced or is incomplete;
- a proposed model requires an unvetted package;
- a transformer exceeds the declared row/feature/memory limits;
- a trial accesses holdout data or uses a non-fold-safe transform;
- the agent proposes an unbounded grid or changes the metric/split;
- improvements occur only in one fold or disappear under a fresh seed;
- a browser source is unavailable or its recommendation cannot be validated locally.

## 12. Deliverable checklist

Kudix’s implementation is complete only when it delivers:

- registry and adapter code;
- pinned dependency manifests for core and transformer workers;
- deterministic router and pilot/racing engine;
- conditional search spaces for every production candidate;
- fold-safe feature and ensemble utilities;
- agent prompt schemas and trace records;
- browser-request and package-approval integration;
- QA fixtures and regression tests;
- a locked reference run and terminal audit;
- a report showing which families were selected, why others were rejected, and whether any genuine improvement survived the holdout firewall.

## References

- [LightGBM parameters and GPU guidance](https://lightgbm.readthedocs.io/en/latest/Parameters.html)
- [LightGBM categorical features](https://lightgbm.readthedocs.io/en/latest/Advanced-Topics.html)
- [XGBoost categorical data](https://xgboost.readthedocs.io/en/stable/tutorials/categorical.html)
- [XGBoost GPU algorithms](https://xgboost.readthedocs.io/en/stable/gpu/)
- [TabM ICLR 2025 paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/c1ba41c694834aeef91ae161711d4939-Paper-Conference.pdf)
- [TabM implementation](https://github.com/yandex-research/tabm)
- [TabPFN Nature paper](https://www.nature.com/articles/s41586-024-08328-6)
- [Random Search for Hyper-Parameter Optimization](https://www.jmlr.org/papers/volume13/bergstra12a/bergstra12a.pdf)
- [Practical Bayesian Optimization](https://papers.nips.cc/paper/4522-practical-bayesian-optimization-of-machine-learning-algorithms)
- [Hyperband](https://arxiv.org/abs/1603.06560)
- [BOHB](https://proceedings.mlr.press/v80/falkner18a.html)
- [Optuna](https://optuna.org/)
- [SMAC3](https://github.com/automl/SMAC3)
