# Vixana 90% Frontier Plan

**SageMaker Autopilot lessons, current AutoML systems, frontier tabular models, agentic research, and an implementation roadmap for Kudix/Antigravity**  
**Date:** 2026-08-02  
**Scope:** General-purpose supervised tabular classification and regression only

## 1. Decision first

Vixana should not try to reach 90% by adding a larger flat model list or running a larger grid. The strongest modern AutoML systems obtain their gains from a coordinated system:

1. profile the dataset and estimate what kind of signal is available;
2. recommend a small portfolio of complete, diverse pipelines using offline knowledge;
3. run cheap, comparable pilot trials;
4. allocate more budget only to promising and complementary candidates;
5. discover features from residual evidence, not from unlimited guessing;
6. combine strong but different out-of-fold predictions;
7. preserve a strict evaluation firewall throughout the process.

The target of more than 90% is an **experimental objective, not a guaranteed deliverable**. On the 696-row terminal holdout, 90% requires at least 627 correct predictions. A score near 85.20% corresponds to about 593 correct predictions, so Vixana needs roughly **34 additional correct decisions** without sacrificing others. That is a large gain on a small dataset. It may require new predictive signal, corrected labels, better representations, or complementary models; HPO alone may not provide it.

The immediate recommendation is:

> Run an isolated, fold-locked **frontier ceiling campaign** using AutoGluon 1.5 `extreme`, TabPFN-3, TabICLv2, TabM, RealMLP, Mitra, and the existing CatBoost/LightGBM/XGBoost candidates. Use only development OOF predictions. Then use the result to decide whether the missing gain is primarily a model problem, a feature problem, a label/data-quality problem, or a signal-ceiling problem.

Do not integrate every external framework into production. Use strong systems first as **reference challengers and ceiling probes**, then port only the components that prove incremental value in Vixana's controlled ablations.

## 2. Facts and constraints that remain binding

- Vixana remains completely domain-agnostic. No sports, medical, financial, housing, or other dataset-specific column names may enter static production code.
- Agents may propose hypotheses, transformations, search-space changes, questions, and research requests.
- Deterministic services own row repair, data splits, folds, transforms, scoring, budgets, trial execution, promotion, package approval, and terminal evaluation.
- The terminal holdout must not influence feature discovery, routing, HPO, threshold selection, ensembling, stopping, prompts, or agent memory.
- Every learned transformation must be fitted inside its training fold.
- Stage 3 remains lazy. Transformer/neural preprocessing, imports, model weights, tensors, and GPU allocation must remain unloaded unless the validated Stage 2 escalation gate opens.
- The Real Workflow Supervisor remains an active team manager, not merely a state switch. It can question agents, request evidence, initiate bounded research, order upstream rework, and connect findings across stages.
- Browser research remains public, read-only, redacted, bounded, cited, and advisory.
- Unknown packages or model weights are not installable merely because an agent or webpage recommends them.
- The earlier contaminated 80.80% result is not a valid baseline. The new reported 82.87%-85.20% touchless holdout range must have its provenance audited before it is used as the V6 benchmark.

## 3. Critical audit before optimizing again

### 3.1 Holdout provenance

The phrase “touchless holdout accuracy 82.87%-85.20%” needs one exact interpretation in the run manifest:

- If multiple predeclared seeds were run and the holdout was inspected only for a final stability report, retain all results but do not select the best seed using the holdout.
- If models, thresholds, features, seeds, or ensembles were changed after seeing any holdout result, the holdout has become a development set. Stop calling it terminal. Either obtain a new sealed audit set or rely on nested/repeated development CV until new untouched data exists.

Record for every reported score:

```text
dataset_hash
repair_manifest_hash
row_ids_hash
fold_manifest_hash
code_commit
dependency_lock_hash
run_seed
feature_recipe_hash
model_recipe_hash
threshold_recipe_hash
ensemble_recipe_hash
was_terminal_holdout_visible_before_freeze
```

### 3.2 Threshold calibration

Optimizing `tau*` on OOF probabilities and reporting accuracy on the same OOF rows is a second-level fit and can be optimistic. Use one of these valid designs:

1. **Cross-fitted thresholding:** learn the threshold on four OOF blocks and evaluate it on the fifth, rotating across all blocks.
2. **Nested CV:** tune the threshold inside each outer training split and score it on the untouched outer validation split.
3. **Frozen threshold:** learn one threshold from development OOF predictions, freeze it, and evaluate it once on the terminal set.

The current holdout result can still be valid if `tau*` was learned only from development OOF predictions and never revised after holdout inspection.

### 3.3 Statistical reporting

For every candidate, report more than the mean accuracy:

- per-fold accuracy;
- repeated-CV mean and standard deviation;
- paired row-level win/loss counts against the champion;
- paired bootstrap interval for the accuracy difference;
- subgroup/cohort error counts;
- seed sensitivity;
- training time, peak memory, model size, and inference latency.

A one-row change on the 696-row holdout is approximately 0.144 percentage points. Small score differences must not be treated as architectural breakthroughs.

## 4. What the attached SageMaker paper actually contributes

The attached paper, **Amazon SageMaker Autopilot: a white box AutoML solution at scale**, describes several ideas that are directly useful to Vixana. The important contribution is the architecture of the search, not the age of its model list. See the [paper](https://arxiv.org/abs/2012.08483) and the open-source [SageMaker scikit-learn extension](https://github.com/aws/sagemaker-scikit-learn-extension).

### 4.1 Strategy versus pipeline

Autopilot distinguishes:

- a **strategy**, which contains dataset-dependent conditions and symbolic hyperparameters; and
- a **pipeline**, which is one fully realized preprocessing-and-model recipe.

Vixana should adopt the same distinction. Agents propose strategies; deterministic code materializes immutable pipelines.

### 4.2 Offline preprocessing portfolio, online algorithm tuning

The paper observes that jointly tuning a large conditional preprocessing space and algorithm space is expensive and can make Bayesian optimization ineffective. Autopilot therefore pre-optimizes preprocessing strategies offline and tunes algorithm parameters online.

Vixana should build an offline **Strategy Portfolio Store** containing approximately 10-20 high-coverage recipes rather than rediscovering preprocessing from zero on every dataset.

### 4.3 Zero-shot portfolio selection

The paper selects a compact set of strategies that performs well across a collection of prior datasets. This is more useful than a single default pipeline and cheaper than a full search.

Vixana's initial portfolio can be hand-curated and benchmarked. Later it should be learned from Vixana's own runs plus public meta-data from TabRepo/OpenML-style benchmarks.

### 4.4 Bandit budget allocation

Autopilot begins with fair exploration and then uses observed rewards to allocate more trials to promising pipeline families. Vixana should implement a stronger cost-aware version using expected improvement per unit time, uncertainty, and ensemble complementarity.

### 4.5 Ambiguous schema and multiple compatible views

The paper allows a column to have more than one plausible type and therefore more than one transformation. Vixana should store type probabilities and competing recipes instead of forcing every ambiguous integer, string, or date-like column into one irreversible type.

### 4.6 White-box artifacts

Every candidate should be inspectable and replayable. Vixana should emit a complete recipe, code or declarative transform graph, resource requirements, fold lineage, trial history, and OOF predictions for each promoted candidate.

### 4.7 Resource-aware search

Autopilot recommends hardware from dataset and pipeline characteristics. Vixana should predict memory and runtime before dispatch, reject impossible jobs, and route CPU/GPU candidates independently.

### 4.8 Modern update to the 2020 design

Current SageMaker Autopilot now uses AutoGluon stacking in ensemble mode, and Bayesian or multi-fidelity HPO in HPO mode. Poor trials can be stopped early and promising trials receive more resources. [Current SageMaker modes](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html).

## 5. Lessons from current AutoML systems

| System | Useful idea for Vixana | How to use it |
|---|---|---|
| [AutoGluon 1.5](https://auto.gluon.ai/stable/whats_new/v1.5.0.html) | Strong zero-shot portfolios, bagging, dynamic stacking, foundation models, memory estimation | First ceiling probe; later port model portfolio and OOF ensemble ideas |
| [TabArena / BeyondArena](https://github.com/autogluon/tabarena) | Author-verified model pipelines, inner/outer evaluation, IID plus temporal/grouped stress tests | Reference benchmark harness and capability metadata |
| [TabRepo](https://proceedings.mlr.press/v256/salinas24a.html) | Cached predictions and metrics from over 1,200 models; transfer-learned portfolios and ensembles | Seed Vixana's meta-knowledge and portfolio selection research |
| [SageMaker Autopilot](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html) | Automatic routing between ensembling and HPO; multi-fidelity early stopping | Dataset/resource router and staged budgets |
| [Google End-to-End AutoML](https://docs.cloud.google.com/gemini-enterprise-agent-platform/machine-learning/tabular-data/tabular-workflows/e2e-automl) | Inspectable components for splitting, feature engineering, architecture search, CV, ensembling, and distillation | Stage 4 distillation and inspectable DAG artifacts |
| [Azure AutoML](https://learn.microsoft.com/en-us/azure/machine-learning/concept-automated-ml?view=azureml-api-2) | Caruana-style ensemble selection, voting and stacking, reusable preprocessing inside the model | Sparse OOF ensemble builder and deployment-safe recipes |
| [H2O AutoML](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html) | “All Models” and “Best of Family” sparse stacked ensembles | Maintain accuracy and production ensemble variants |
| [Auto-sklearn 2.0](https://arxiv.org/abs/2007.04074) | Portfolio warm-start, bandit budgets, automatic AutoML policy selection | Offline policy portfolio and policy router |
| [FLAML](https://github.com/microsoft/FLAML) | Cost-effective learner selection and HPO | Expected-improvement-per-cost challenger |
| [LightAutoML](https://github.com/sb-ai-lab/LightAutoML) | Modular tabular pipelines and strong practical defaults | Isolated benchmark, not a production dependency initially |
| [TPOT2](https://github.com/EpistasisLab/tpot2) | Graph-based evolutionary pipeline search | Research-only source for bounded pipeline-graph mutations |
| [FEDOT](https://github.com/aimclub/FEDOT) | Composite DAG pipeline evolution | Research-only inspiration for Stage 4 composite models |

## 6. Proposed Vixana V6 architecture

```mermaid
flowchart TD
    S["Real Workflow Supervisor"] --> A["Stage 1: Signal and Feature Lab"]
    S --> B["Stage 2: Classical Portfolio and HPO"]
    S --> C["Lazy Stage 3: Neural Preparation and Training"]
    S --> D["Stage 4: OOF Ensemble and Distillation"]
    S --> E["Stage 5: Terminal Audit and Deployment"]
    A --> B
    B -->|"valid plateau + neural hypothesis"| C
    B --> D
    C --> D
    D --> E
    B -->|"residual evidence"| A
    C -->|"representation evidence"| A
```

Two additional services sit beside the stages:

- **Research Broker:** performs bounded, cited public research for an unresolved decision.
- **Meta-Knowledge Store:** retains dataset fingerprints, pipeline recipes, trial outcomes, failures, costs, OOF diversity, and transfer priors across runs.

The supervisor may reason across all stages, but only the deterministic state machine can commit a transition.

## 7. The missing centerpiece: Dataset Fingerprint and Signal-Ceiling Audit

Before expensive search, create a `DatasetFingerprint` from development rows only.

### 7.1 Fingerprint contents

```text
task_type, metric_contract, row_count, feature_count
target_entropy, class_counts, imbalance_ratio
numeric/categorical/text/date/boolean/identifier probabilities
missingness rates and missingness patterns
cardinalities, rare-level rates, unseen-level risk
skewness, tail weight, outlier rates, monotonicity candidates
duplicate and near-duplicate clusters
feature correlations and redundancy groups
univariate and pairwise landmark scores
simple-model landmark scores and learning curves
group/time/entity leakage risks
estimated memory and runtime by model family
```

Do not store raw terminal-holdout facts in the fingerprint.

### 7.2 Signal-ceiling questions

The `SignalAuditor` must answer:

1. Are errors concentrated in a small number of suspicious or ambiguous rows?
2. Do different strong model families fail on the same rows?
3. Does accuracy continue rising with additional development data, or has the learning curve flattened?
4. Are there probable label issues detectable from cross-validated predictions?
5. Are there missing variables that the schema cannot reconstruct?
6. Are apparent gains coming only from threshold changes or one unstable fold?
7. Is there evidence of grouped or temporal structure that IID folds ignore?

Use [Cleanlab](https://github.com/cleanlab/cleanlab) or an equivalent confident-learning implementation only with OOF probabilities. Suspected label issues become audit findings and ablation candidates; Vixana must never silently delete or relabel rows.

### 7.3 Outcome classes

```text
MODEL_LIMITED        -> expand/tune portfolio
REPRESENTATION_LIMITED -> feature or neural-recipe loop
DATA_QUALITY_LIMITED -> label/duplicate/schema audit
DATA_VOLUME_LIMITED  -> favor priors, bagging, foundation models
SIGNAL_LIMITED       -> report likely ceiling; request new data/variables
EVALUATION_INVALID   -> stop and repair
```

## 8. Stage 1: evolve into a Signal and Feature Lab

Stage 1 should retain canonical repair and schema intelligence, then add three controlled feature channels.

### 8.1 Channel A: deterministic typed features

- safe date decompositions;
- missingness indicators and missingness patterns;
- frequency/count features fitted inside folds;
- monotonic transforms such as signed-log, square root, winsorized variants, and quantile candidates;
- ratios, differences, products, and normalized residuals where numeric semantics allow them;
- group statistics fitted inside folds;
- text length/shape features for real text-like columns;
- duplicate-group and entity-frequency indicators when legitimate.

### 8.2 Channel B: automated feature generation

Adopt the main idea from [OpenFE](https://proceedings.mlr.press/v202/zhang23ay.html): generate a large typed candidate pool, evaluate candidates cheaply, prune coarse-to-fine, and fully validate only finalists.

Implement `FeatureCandidate` as a declarative expression tree:

```text
operation
input_feature_ids
type_constraints
fit_scope
missing_policy
output_type
complexity_cost
lineage
hypothesis
```

Do not execute unrestricted Python as the primary feature representation. `exec(snippet, local_scope)` is not sufficient isolation by itself. Prefer a whitelisted transformation IR compiled to audited code and run in a resource-limited worker. Agent-written code can remain an experimental path only after AST validation, import denial, filesystem/network denial, timeout, memory limit, and deterministic replay checks.

For relational or multi-table datasets in the future, use [Featuretools](https://featuretools.alteryx.com/) as a design reference for deep feature synthesis. Do not enable multi-table expansion in the current single-table benchmark path.

### 8.3 Channel C: agent/research features

Use the existing SherlockLead, FeatureEngineer, BrowserAgent, and Supervisor to propose semantic features. Incorporate ideas from [LLM-FE](https://github.com/nikhilsab/llmfe), which treats feature engineering as an evolutionary program search, but preserve Vixana's stricter validator and leakage firewall.

Every proposal must include:

```text
semantic interpretation
why the target relationship may exist
required columns by stable IDs, never hardcoded names
mathematical definition
invalid-domain handling
leakage analysis
expected model families helped
cheap falsification test
```

### 8.4 Residual-guided feature loop

After a valid Stage 2 plateau:

1. build an OOF residual map;
2. cluster errors by feature ranges, missingness patterns, categories, and model disagreement;
3. identify the top three error cohorts;
4. ask Stage 1 agents what representation is missing;
5. request web research only for a specific unresolved semantic or technical question;
6. generate at most 20 cheap feature candidates per hypothesis;
7. coarse-screen on inner folds;
8. fully cross-fit at most five finalists;
9. retain only stable gains;
10. return the new feature-view version to Stage 2.

Maximum default loops: two. A third requires explicit supervisor evidence that expected gain exceeds the remaining cost.

## 9. Stage 2: meta-learned classical portfolio and adaptive HPO

### 9.1 Model families

Keep the production-first classical portfolio:

- CatBoost;
- LightGBM, including GBDT and DART branches;
- XGBoost, including histogram and DART branches;
- ExtraTrees and RandomForest only as inexpensive diversity candidates;
- HistGradientBoosting or equivalent dependency-light fallback;
- optional Explainable Boosting Machine as an interpretable nonlinear challenger.

Tree ensembles that score below the leader can still improve the final ensemble if their OOF errors are complementary. Do not discard solely by individual rank.

### 9.2 Offline Strategy Portfolio Store

Create versioned `PipelineStrategy` objects:

```text
strategy_id, version, compatible_task_types
dataset_fingerprint_conditions
feature_recipe_id
model_family
zero_shot_configuration
conditional_search_space
budget_schedule
resource_profile
known_failure_signatures
expected_diversity_tags
source_evidence
```

Start with 10-20 manually verified strategies. Later learn a compact portfolio that minimizes regret across a meta-training collection, following SageMaker and Auto-sklearn 2.0. TabRepo provides a useful external source of cached model evaluations and predictions for this research.

### 9.3 Three-level search

**Level 0 - zero-shot defaults**

- run the compact portfolio;
- include known strong defaults and meta-learned configurations;
- record time, memory, OOF score, and prediction diversity.

**Level 1 - pilot racing**

- give each compatible family a minimum fair budget;
- use reduced iterations and limited inner folds where statistically defensible;
- prune failures and clearly dominated candidates;
- preserve at least one diverse candidate from each promising family.

**Level 2 - model-aware refinement**

- tune topology/structure first;
- tune sampling and regularization second;
- tune learning dynamics third;
- perform full-fidelity repeated evaluation only for finalists.

### 9.4 Optimizer routing

| Search condition | Optimizer |
|---|---|
| Small/medium conditional spaces | Optuna multivariate TPE |
| Iterative models with meaningful partial curves | ASHA/Hyperband pruning |
| Strong conditionality and few expensive evaluations | [SMAC3](https://jmlr.org/papers/v23/21-0888.html) challenger |
| High-dimensional mixed/discrete neural architecture search | [DEHB](https://github.com/automl/dehb) challenger |
| True neural training with resumable checkpoints | PBT/PB2, Stage 3 only |
| New or poorly understood family | Sobol/QMC or random warm-start before model-based search |

Optuna remains the first production optimizer because it is already used in Vixana. Add SMAC3 or DEHB only after an isolated benchmark proves value.

### 9.5 Cost-aware family allocation

For candidate family `f`, estimate:

```text
utility(f) = expected_improvement
           + diversity_bonus
           + uncertainty_bonus
           - runtime_penalty
           - memory_penalty
           - instability_penalty
           - failure_risk
```

The supervisor may recommend reallocation, but a deterministic allocator computes and commits the budget. Every family receives a minimum exploration budget before exploitation begins.

### 9.6 Search-space learning

After each batch:

- detect boundary saturation;
- compute robust parameter importance;
- identify conditional interactions;
- shrink inactive regions;
- expand only boundaries supported by evidence;
- reject invalid combinations before dispatch;
- preserve the original search-space version for replay.

Agents explain and propose the next search-space revision. They do not directly mutate a running study.

## 10. Lazy Stage 3: frontier neural and foundation-model branch

For 2,781 rows, this branch has a serious chance of helping because current tabular foundation models are strongest on small and medium tables. It must still remain lazy in ordinary runs.

### 10.1 Escalation gate

Stage 3 may open only when all are true:

- Stage 2 completed without system, dependency, leakage, or manifest failure;
- its budget was sufficient and the OOF plateau is reproducible;
- a neural/foundation model is compatible with the fingerprint;
- expected improvement justifies GPU, model-weight, and latency cost;
- licenses and package versions are approved;
- terminal holdout remains sealed.

### 10.2 Priority model portfolio

| Priority | Model | Role |
|---|---|---|
| P0 ceiling probe | [AutoGluon 1.5 `extreme`](https://auto.gluon.ai/stable/api/autogluon.tabular.TabularPredictor.fit.html) | Full frontier reference portfolio and ensemble |
| P0 small-data challenger | [TabPFN-3](https://github.com/PriorLabs/tabpfn) | Strong in-context foundation model; local evaluation with license review |
| P0 classification challenger | [TabICLv2](https://github.com/soda-inria/tabicl) | Scalable tabular in-context learning |
| P0 trained neural challenger | [TabM](https://github.com/yandex-research/tabm) | Parameter-efficient neural ensemble |
| P1 | [RealMLP / PyTabKit](https://github.com/dholzmueller/pytabkit) | Strong tuned-default MLP and tree reference pipelines |
| P1 | [Mitra](https://auto.gluon.ai/dev/tutorials/tabular/tabular-foundational-models.html) | Synthetic-prior foundation model inside AutoGluon |
| P1 | TabDPT / RealTabPFN portfolio through AutoGluon | Current foundation-model diversity candidates |
| P2 research | TabR, FT-Transformer, ModernNCA, SAINT | Architecture-diversity experiments after P0/P1 evidence |

TabPFN model code, weights, local-use terms, and API/Thinking terms must be reviewed separately before production use. AutoML-Agent and several recent research repos also use non-commercial licenses; reference is not permission to ship.

### 10.3 Stage 3 preparation recipes

Stage 3 starts from canonical repaired data and locked folds. It does not consume one universal Stage 1 matrix.

Per model, define:

- categorical vocabulary and unknown/missing tokens;
- numerical normalization or native numerical embedding;
- missingness mask;
- feature identity tokens;
- high-cardinality handling;
- training-fold-only augmentations;
- retrieval index policy where relevant;
- model-specific row/column limits;
- checkpoint, precision, and memory policy.

### 10.4 True layer and training-dynamics tuning

For trainable neural models, Stage 3 agents may propose bounded changes to:

- depth and width;
- embedding dimension;
- ensemble branches;
- attention heads;
- activation and normalization;
- dropout and stochastic depth;
- optimizer, learning rate, weight decay;
- batch size and gradient accumulation;
- warmup, scheduler, early stopping;
- feature masking or contrastive pretraining.

PBT/PB2 is permitted only when checkpoints can be resumed safely and the evaluation curve is meaningful. Foundation models that perform in-context prediction should use their official tuning/ensembling APIs rather than pretending they have an ordinary fine-tuning loop.

## 11. Stage 4: OOF Prediction Lake, ensemble selection, and distillation

This is likely the largest missing source of honest incremental gain after strong models.

### 11.1 OOF Prediction Lake

For every candidate, persist immutable:

```text
row_id, fold_id, repeat_id, class probabilities/prediction
model_recipe_hash, feature_recipe_hash, calibration_state
fit_train_row_hash, predict_row_hash
seed, runtime, memory, status
```

The system must prove that each row's OOF prediction came from a model that did not train on that row.

### 11.2 Ensemble candidates

Build and compare using development OOF predictions only:

1. rank-averaged probabilities;
2. non-negative convex blending;
3. Caruana greedy ensemble selection with replacement;
4. sparse logistic stacking for classification;
5. non-negative or ElasticNet stacking for regression;
6. best-of-family ensemble;
7. full frontier ensemble;
8. latency-constrained Pareto ensemble.

Azure uses Caruana-style ensemble selection; H2O maintains both “All Models” and “Best of Family” ensembles; AutoGluon uses weighted multi-layer ensembles and dynamic stacking. These are better references than unrestricted meta-model search.

### 11.3 Diversity-aware admission

Score each candidate on:

- individual OOF performance;
- residual correlation;
- disagreement on champion errors;
- calibration;
- fold stability;
- seed stability;
- marginal ensemble gain;
- inference cost.

A model is admitted when it is strong **or** adds reproducible complementary information.

### 11.4 Cross-fitted ensemble and threshold

Fit ensemble weights and thresholds inside an outer cross-fitting layer. Never optimize weights on all OOF rows and report the same rows as an unbiased final OOF result.

### 11.5 Distillation

Google's workflow exposes model distillation as a first-class component. After a frontier ensemble is frozen, optionally train a smaller student on development data using cross-fitted teacher probabilities. Distillation is for latency/size; it is not allowed to create a new score using terminal-holdout teacher outputs.

## 12. Stage 5: terminal audit, packaging, and monitoring

Stage 5 performs no discovery.

1. freeze dataset, repairs, folds, features, model portfolio, weights, threshold, and dependencies;
2. refit the frozen pipeline on all permitted development rows;
3. evaluate once on the sealed terminal set;
4. compute accuracy and all predeclared secondary metrics;
5. generate confidence intervals and error cohorts;
6. compare with the frozen prior champion using paired tests;
7. package exact preprocessing and inference code;
8. create model card, lineage, resource profile, and rollback artifact;
9. monitor drift and schema compatibility after deployment.

If the terminal score misses the development estimate, report the discrepancy. Do not reopen HPO against the same holdout.

## 13. Real Workflow Supervisor enhancements for this plan

Add these responsibilities to the existing supervisor prompt and contracts.

### 13.1 Supervisor context

The supervisor receives compressed, redacted summaries of:

- dataset fingerprint and signal audit;
- unresolved schema ambiguities;
- feature hypotheses and ablation outcomes;
- model-family capabilities;
- trial learning curves and failure signatures;
- OOF residual cohorts and model disagreement;
- remaining CPU/GPU/token/research budget;
- dependency and license status;
- current confidence in each proposed action.

It never receives terminal labels, terminal metrics before Stage 5, secrets, or arbitrary raw data.

### 13.2 Supervisor prompt enhancement

```text
You are Vixana's Real Workflow Supervisor. You manage a team of specialist
agents and must improve genuine out-of-sample performance under fixed data,
compute, research, and safety budgets.

Your job is to understand the evidence, question specialists, connect findings
across stages, and propose the smallest experiment that can resolve the most
important uncertainty.

For every decision:
1. State the current bottleneck: evaluation, data quality, representation,
   model family, optimization, ensemble diversity, or resources.
2. Cite the local evidence and its artifact IDs.
3. Ask another agent a bounded question when its expertise could change the
   decision.
4. Request web research only when a precise unresolved question remains and
   local evidence is insufficient.
5. Propose one action, its expected information gain, cost, stopping rule,
   and rollback.
6. Prefer a reproducible falsification experiment over an open-ended loop.
7. Never infer that a more complex model is better merely because it is newer.
8. Never use terminal-holdout evidence for development.

You may recommend, question, pause, backtrack, or escalate. You may not mutate
splits, scores, packages, budgets, models, feature code, or promotion state.
Deterministic validators and the workflow state machine commit all actions.
```

### 13.3 Supervisor loop policy

```text
same-stage loop:
  allowed when a new bounded hypothesis exists

Stage 2 -> Stage 1:
  allowed when OOF residuals identify a representation or data-quality gap

Stage 2 -> Stage 3:
  allowed only after a valid Stage 2 plateau and compatible neural hypothesis

Stage 3 preparation -> Stage 3 training -> preparation:
  allowed once by default when representation diagnostics support it

Stage 2/3 -> Stage 4:
  allowed when at least two valid OOF candidates exist

any stage -> repair:
  mandatory on leakage, manifest, dependency, scoring, or state failure

Stage 5 -> development:
  forbidden for the same terminal holdout
```

## 14. Browser and research upgrade

The Browser Agent should research technologies and model behavior, not merely feature ideas.

### 14.1 Research source tiers

1. official documentation and model cards;
2. original peer-reviewed papers;
3. official repositories and release notes;
4. author-verified benchmarks such as TabArena/BeyondArena;
5. issues/discussions only for known limitations;
6. secondary articles only when primary material is unavailable.

### 14.2 Research request examples

```text
Does TabPFN-3's current local package support this row/column/class scale,
and what license and GPU constraints apply?

Which AutoGluon 1.5 extreme models support binary classification and can emit
OOF probabilities under externally supplied folds?

Does a candidate model require external scaling, one-hot encoding, or native
categorical IDs according to its official implementation?

Which HPO optimizer is appropriate for this conditional search space and does
it support resumable multi-fidelity evaluation?
```

### 14.3 Research output

Every `ResearchBrief` must separate:

- directly supported facts;
- inference;
- unresolved uncertainty;
- package/model/license requirements;
- proposed local validation;
- sources and retrieval date.

Research may create a proposal. It may not install, execute, alter a schema, or promote a model.

## 15. Close repositories: what to inspect, benchmark, or borrow

### 15.1 Highest priority

- [AutoGluon](https://github.com/autogluon/autogluon): use as the strongest immediate ceiling probe and ensemble reference.
- [TabArena / BeyondArena](https://github.com/autogluon/tabarena): borrow benchmark protocols, model capability metadata, memory estimates, and verified pipelines.
- [TabRepo](https://github.com/autogluon/tabarena/blob/main/tabrepo.md): study transfer portfolios and cached-prediction ensemble simulation.
- [OpenFE](https://github.com/IIIS-Li-Group/OpenFE): borrow coarse-to-fine feature screening, not unrestricted feature generation.
- [PyTabKit](https://github.com/dholzmueller/pytabkit): benchmark RealMLP and strong tuned tree defaults.
- [TabPFN](https://github.com/PriorLabs/tabpfn), [TabICL](https://github.com/soda-inria/tabicl), and [TabM](https://github.com/yandex-research/tabm): isolated model adapters.

### 15.2 HPO references

- [Optuna](https://github.com/optuna/optuna): production-first optimizer.
- [SMAC3](https://github.com/automl/smac3): conditional Bayesian optimization challenger.
- [DEHB](https://github.com/automl/dehb): mixed/discrete high-dimensional and neural-architecture challenger.
- [FLAML](https://github.com/microsoft/FLAML): cost-aware learner-selection benchmark.

### 15.3 Agentic references

- [MLZero / AutoGluon Assistant](https://github.com/autogluon/autogluon-assistant): semantic and episodic memory, specialist roles, iterative code repair, and current MCTS-style solution search.
- [LightAutoDS-Tab](https://github.com/sb-ai-lab/LADS): using several AutoML backends behind an agentic layer.
- [AutoML-Agent](https://github.com/DeepAuto-AI/automl-agent): full-pipeline multi-agent reference; non-commercial license means research-only unless terms change.
- [AutoKaggle](https://github.com/multimodal-art-projection/AutoKaggle): iterative debugging and unit testing in an agentic data-science workflow.
- [AgentHPO](https://proceedings.mlr.press/v280/liu25c.html): Creator/Executor trial-memory ideas; deterministic HPO remains Vixana's authority.
- [LLM-FE](https://github.com/nikhilsab/llmfe): evolutionary, evidence-guided feature proposals.

### 15.4 Graph-search references

- [TPOT2](https://github.com/EpistasisLab/tpot2)
- [FEDOT](https://github.com/aimclub/FEDOT)

Do not pull all of these into Vixana. Each must first pass a sidecar evaluation for accuracy gain, resource cost, maintenance, license, reproducibility, and security.

## 16. The experimental ladder most likely to reveal the path to 90%

Use one immutable development protocol for every experiment.

| ID | Experiment | Question |
|---|---|---|
| E0 | Reproduce current engine | Is 85% reproducible from a frozen manifest? |
| E1 | AutoGluon 1.5 extreme sidecar | Does a modern frontier portfolio materially exceed Vixana? |
| E2 | TabPFN-3, TabICLv2, TabM, RealMLP, Mitra individually | Which family creates genuinely different correct predictions? |
| E3 | OOF weighted/greedy ensemble | Is the missing gain primarily ensemble complementarity? |
| E4 | Cleanlab/data-quality audit | Are repeated errors consistent with label issues or contradictions? |
| E5 | OpenFE coarse-to-fine | Are generic nonlinear features missing? |
| E6 | Agent/browser residual feature loop | Is domain/semantic representation the bottleneck? |
| E7 | Meta-learned routing and adaptive budgets | Can Vixana reach the same quality with less compute? |
| E8 | Cross-fitted threshold and calibration | Is the decision boundary stable and honest? |
| E9 | Combined frozen frontier | Does the complete development estimate justify terminal audit? |

Interpretation:

- If E1 exceeds Vixana by several points, prioritize model/ensemble adapters.
- If E1 is similar but E5/E6 helps, prioritize feature discovery.
- If all strong families fail on the same rows, prioritize data quality and missing-signal analysis.
- If only threshold tuning helps, improve calibration and decision policy but do not call it a representation breakthrough.
- If no development protocol approaches 90% after these steps, report that the current variables likely do not contain enough stable signal for that target.

## 17. Promotion rules

A candidate may advance only when:

- all manifests and leakage checks pass;
- the gain is measured on untouched outer folds;
- improvement is paired against the champion on identical rows;
- no single fold or seed explains most of the gain;
- resource and dependency constraints are acceptable;
- any new feature has stable lineage and fold-safe fitting;
- any external model has an approved version, checksum, license, and worker environment;
- the supervisor records the hypothesis and deterministic validators approve it.

Suggested development promotion thresholds:

```text
pilot -> finalist:
  >= 0.5 percentage-point mean gain OR reproducible ensemble complementarity

finalist -> frontier candidate:
  >= 1.0 percentage-point paired OOF gain with stable folds/seeds
  OR a smaller gain with a major latency/memory benefit

frontier -> terminal audit:
  frozen recipe, completed nested/repeated evaluation, no unresolved P0/P1 finding
```

These are governance defaults, not statistical guarantees. The QA report should show the paired uncertainty interval.

## 18. Unit and integration test plan

### 18.1 Evaluation firewall

- terminal rows unavailable to Stage 1-4 agents and prompts;
- threshold and ensemble weights cross-fitted;
- fold-fitted preprocessors reject global fit state;
- OOF provenance proves row exclusion;
- repeated holdout access is detected and blocks promotion.

### 18.2 Fingerprint and routing

- stable fingerprint for identical dataset/manifest;
- ambiguous columns can retain multiple type hypotheses;
- incompatible models are rejected before import/training;
- router decisions are reproducible from fingerprint and capability profiles;
- no domain-specific static column names.

### 18.3 Feature Lab

- expression-tree type validation;
- divide-by-zero, infinities, missingness, and unknown categories handled;
- feature fitting limited to training fold;
- candidate lineage is complete;
- coarse-screen results cannot be reported as final OOF scores;
- arbitrary imports, filesystem, network, and process access denied;
- time and memory limits enforced.

### 18.4 HPO and budgets

- every family receives its minimum pilot budget;
- pruned trials cannot be promoted;
- boundary expansion requires evidence;
- search-space versions are immutable;
- resumed studies preserve sampler and seed state;
- cost-aware allocator respects CPU/GPU/time limits.

### 18.5 Model adapters

- classification probability shape and class order;
- regression prediction shape and finiteness;
- externally supplied fold compliance;
- deterministic seed behavior where supported;
- missing/unknown category behavior;
- GPU absence and OOM fallback;
- model-weight checksum and offline-cache behavior;
- dependency conflicts remain isolated from the Vixana runtime.

### 18.6 Ensemble

- OOF alignment by immutable row IDs;
- no in-fold predictions admitted;
- weights fit only on permitted rows;
- all-zero and singular candidates handled;
- duplicate prediction columns deduplicated;
- sparse and latency-constrained ensembles obey limits;
- marginal contribution recomputed after every addition.

### 18.7 Supervisor and research

- asks a specialist when evidence is missing;
- sends a valid bounded research request;
- distinguishes fact, inference, and proposal;
- backtracks Stage 2 to Stage 1 only with residual evidence;
- refuses Stage 3 escalation on a crash or incomplete search;
- stops loops without a new hypothesis;
- cannot mutate deterministic state;
- never receives terminal facts.

### 18.8 End-to-end scenarios

1. small, mixed-type binary classification;
2. regression with heavy-tailed target;
3. high-cardinality categoricals;
4. ambiguous numeric identifiers;
5. grouped entities requiring grouped CV;
6. time-ordered data requiring temporal CV;
7. label-noise fixture;
8. duplicate/near-duplicate leakage fixture;
9. Stage 2 valid plateau triggering lazy Stage 3;
10. frontier ensemble followed by a one-time terminal audit.

## 19. Implementation phases for Kudix/Antigravity

### Phase A - freeze and measure

1. Map current V5/V6 symbols and preserve dirty changes.
2. Freeze the repaired dataset, folds, current feature recipe, model recipe, and score provenance.
3. Audit `tau*` and the reported holdout range.
4. Add paired OOF comparison and uncertainty reporting.

**Exit:** reproducible E0 baseline with no unresolved evaluation defect.

### Phase B - frontier sidecars

1. Create isolated pinned environments for AutoGluon 1.5, TabPFN-3, TabICLv2, TabM, and PyTabKit.
2. Implement read-only adapters that accept Vixana's locked folds and emit OOF artifacts.
3. Run E1/E2 on development data only.
4. Produce a capability, license, memory, latency, and dependency report.

**Exit:** evidence-backed ranking of model families and complementarity.

### Phase C - OOF Prediction Lake and Stage 4 ensemble

1. Implement immutable OOF storage and provenance validation.
2. Add rank average, convex blend, Caruana selection, sparse stack, and best-of-family ensemble.
3. Cross-fit ensemble weights and thresholds.
4. Run E3 and compare with every singleton.

**Exit:** honest frontier ensemble estimate.

### Phase D - signal and feature lab

1. Implement `DatasetFingerprint` and `SignalAudit`.
2. Add OOF label-quality and duplicate/contradiction diagnostics.
3. Implement declarative feature IR and OpenFE-style coarse-to-fine evaluation.
4. Connect residual cohorts to the existing supervisor/browser/feature loop.
5. Run E4-E6.

**Exit:** measured answer to model-limited versus signal/feature-limited.

### Phase E - meta-learning and adaptive policy

1. Implement Strategy Portfolio Store.
2. Seed it from verified Vixana runs and selected public portfolio evidence.
3. Implement zero-shot warm starts and cost-aware racing.
4. Add SMAC3/DEHB only as isolated challengers.
5. Run E7 and compare quality-versus-cost.

**Exit:** same or better accuracy with less search waste.

### Phase F - final frontier and audit

1. Freeze the winning feature, model, ensemble, threshold, and dependency recipes.
2. Complete nested/repeated development evaluation.
3. Resolve every P0/P1 QA finding.
4. Run one terminal audit.
5. Produce a go/no-go report for the 90% claim.

## 20. Acceptance criteria

- Current baseline is reproducible from immutable artifacts.
- Holdout provenance and threshold calibration are valid.
- No terminal information reaches Stage 1-4.
- AutoGluon/foundation-model sidecars can emit valid OOF predictions on locked folds.
- Stage 3 remains dormant until a valid escalation.
- Feature generation is typed, fold-safe, bounded, replayable, and not based on unrestricted execution.
- Budget allocation is fair initially and evidence-driven afterward.
- Ensemble gains are cross-fitted and paired.
- The supervisor can question, research, backtrack, and stop without gaining mutation authority.
- Every external dependency/model has version, checksum, license, resource, and fallback records.
- Final reporting explicitly distinguishes development estimates, terminal results, and research claims.

## 21. What not to implement

- no giant grid search across every model;
- no automatic installation from browser results;
- no hardcoded benchmark column names or domain lists;
- no global target encoding, group statistics, scaling, retrieval index, augmentation, or pretraining before folds;
- no selection of the best seed/model/threshold after observing terminal results;
- no arbitrary feature-code execution treated as a complete security sandbox;
- no unlimited agent debate or feature loops;
- no assumption that Transformers always beat boosted trees;
- no integration of an entire external agent platform into Vixana's production runtime;
- no promise that software changes alone can force accuracy beyond the information contained in the data.

## 22. Ready-to-send instruction for Kudix/Antigravity

> Continue from the current Vixana working tree and preserve all verified V5/V6 changes. Implement the Vixana 90% Frontier Plan as a staged, evidence-driven enhancement, not a rewrite.
>
> Begin with Phase A: freeze the exact current baseline, audit the 82.87%-85.20% holdout provenance, verify that threshold optimization is cross-fitted or terminal-only, and add paired OOF uncertainty reporting. Do not run new terminal-holdout experiments.
>
> Next build isolated, pinned sidecar adapters for AutoGluon 1.5 extreme, TabPFN-3, TabICLv2, TabM, RealMLP/PyTabKit, and Mitra. All adapters must consume the existing repaired canonical data and locked development folds and emit immutable OOF predictions with row/fold provenance. Do not embed these dependencies into the main Vixana runtime until their value, license, and conflicts are verified.
>
> Then implement the OOF Prediction Lake and cross-fitted Stage 4 ensemble laboratory: rank averaging, non-negative blending, Caruana greedy selection, sparse stacking, best-of-family, and latency-constrained ensemble. Fit weights and thresholds only inside permitted development folds.
>
> Add `DatasetFingerprint`, `SignalAudit`, typed `FeatureCandidate` IR, OpenFE-style coarse-to-fine feature screening, OOF label-quality diagnostics, and the residual-guided Stage 2 -> Supervisor -> Stage 1 feature loop. Replace unrestricted feature snippets as the primary representation with a whitelisted declarative transform graph executed in a resource-limited worker.
>
> Finally add the Strategy Portfolio Store, zero-shot warm starts, cost-aware family racing, and versioned search-space learning. Optuna remains production-first; SMAC3 and DEHB are challengers only. Preserve the lazy Stage 3 gate and the Real Workflow Supervisor's reasoning/questioning/research role while deterministic services retain all mutation authority.
>
> Run experiments E0-E9 in order. After each phase, deliver commands, exact test counts, artifacts, dependency/license findings, paired OOF results, resource cost, failure classifications, and a go/no-go decision. Do not claim 90% until one frozen pipeline is evaluated once on a genuinely untouched terminal set.

## 23. Primary references

- [Amazon SageMaker Autopilot paper](https://arxiv.org/abs/2012.08483)
- [Current SageMaker Autopilot modes](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-model-support-validation.html)
- [AutoGluon 1.5 release](https://auto.gluon.ai/stable/whats_new/v1.5.0.html)
- [AutoGluon extreme preset](https://auto.gluon.ai/stable/api/autogluon.tabular.TabularPredictor.fit.html)
- [TabArena / BeyondArena](https://github.com/autogluon/tabarena)
- [TabRepo paper](https://proceedings.mlr.press/v256/salinas24a.html)
- [Google End-to-End AutoML workflow](https://docs.cloud.google.com/gemini-enterprise-agent-platform/machine-learning/tabular-data/tabular-workflows/e2e-automl)
- [Azure AutoML](https://learn.microsoft.com/en-us/azure/machine-learning/concept-automated-ml?view=azureml-api-2)
- [H2O AutoML](https://docs.h2o.ai/h2o/latest-stable/h2o-docs/automl.html)
- [Auto-sklearn 2.0](https://arxiv.org/abs/2007.04074)
- [OpenFE](https://proceedings.mlr.press/v202/zhang23ay.html)
- [SMAC3](https://jmlr.org/papers/v23/21-0888.html)
- [DEHB](https://arxiv.org/abs/2105.09821)
- [TabPFN-3 technical report](https://priorlabs.ai/technical-reports/tabpfn-3)
- [TabICL paper](https://proceedings.mlr.press/v267/qu25d.html)
- [TabM paper](https://proceedings.iclr.cc/paper_files/paper/2025/file/c1ba41c694834aeef91ae161711d4939-Paper-Conference.pdf)
- [MLZero paper](https://arxiv.org/abs/2505.13941)
- [AgentHPO](https://proceedings.mlr.press/v280/liu25c.html)
- [LLM-FE](https://openreview.net/forum?id=qvI35hkpOO)

