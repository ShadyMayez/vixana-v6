# Vixana — Compute-Aware Lazy Stage 3 and Model-Aware Stage 2

**Status:** architecture correction and implementation blueprint  
**Scope:** Vixana V5, supervised tabular classification and regression  
**Audience:** Codex / Antigravity implementation team  
**Primary goals:** avoid paying for transformer preparation when Stage 2 succeeds; make Stage 2 agents understand and tune each model's internal structure rather than merely widening generic hyperparameter ranges

---

## 1. Executive decision

Adopt both decisions below.

1. **Stage 3 becomes a dormant escalation sub-pipeline.** Do not build transformer inputs during Stage 1 or during a successful Stage 2 run. Stage 3 is activated only by a valid `Stage2Outcome.escalate_stage3` decision. Once activated, it runs:

   `Stage 3 Preparation -> Stage 3 Neural/Transformer Training`

2. **Stage 2 becomes model-anatomy-aware.** Its agents must reason about model topology, regularization, training dynamics, preprocessing compatibility, learning curves, and failure signatures. They may propose bounded structural changes, but deterministic code validates and executes every trial.

This corrects the earlier design that placed transformer preparation too close to Stage 1 or treated transformers as ordinary Stage 2 candidates. The new default path is cheaper:

```mermaid
flowchart TD
    A["Locked canonical data and folds"] --> B["Stage 1 classical preparation"]
    B --> C["Stage 2 model-aware training"]
    C --> D{"Stage 2 outcome"}
    D -->|"promote_and_stop"| E["Terminal candidate"]
    D -->|"escalate_stage3"| F["Stage 3 preparation"]
    F --> G["Stage 3 neural training"]
    G --> H["OOF comparison"]
    H --> E
    D -->|"abort_correctness"| I["Stop and repair"]
```

The terminal holdout remains inaccessible throughout all branches. It is evaluated once only after the development winner and all preprocessing/model decisions are frozen.

---

## 2. Important terminology correction

“Tune the layers inside the model” means different things for different model families.

| Family | What its internal structure actually means |
| --- | --- |
| CatBoost | tree depth or leaf count, grow policy, boosting rounds, leaf estimation, categorical-statistic policy, sampling, split regularization |
| LightGBM | leaf-wise topology, `num_leaves`, depth cap, minimum leaf data/Hessian, histogram bins, boosting type, feature/data sampling |
| XGBoost | grow policy, depth/leaves, histogram bins, boosting rounds, split/leaf constraints, DART dropout, sampling and regularization |
| ExtraTrees / Random Forest | number and depth of trees, features per split, minimum leaf size, bootstrap/sample policy, split criterion |
| TabM / MLP / FT-Transformer / SAINT | true neural depth, width, embeddings, attention heads, activation, normalization, residual paths, dropout, optimizer and scheduler |
| TabPFN | primarily checkpoint/inference configuration and ensembling; it is not normally fine-tuned like an ordinary local transformer |

Therefore:

- Stage 2 should deeply tune the **internal structure** of classical models.
- Stage 3 should own true neural **layer and representation tuning**.
- The agents must never invent a “layer” parameter for a tree model.
- Model weights are fitted independently inside every training fold; no fitted state crosses folds.

---

# Plan A — Lazy Stage 3 Preparation and Training

## 3. Why Stage 3 must be lazy

Most runs should finish in Stage 2. Creating transformer vocabularies, numerical embeddings, augmented datasets, neural caches, GPU workers, or model-specific tensors before they are needed wastes time, memory, disk, dependencies, and agent calls.

The following must **not** happen during the normal Stage 1 -> Stage 2 path:

- importing or initializing transformer workers;
- loading neural checkpoints or allocating GPU memory;
- fitting transformer vocabularies, scalers, quantile transforms, tokenizers, or retrieval indexes;
- producing tensor datasets;
- running transformer-specific feature ablations;
- asking an agent to analyze the full Stage 2 trace for Stage 3.

Stage 1 should perform only work needed by the classical Stage 2 path plus cheap reusable canonical profiling.

## 4. Do not make a literal copy of Stage 1

Stage 3 Preparation should be a **modified logical copy**, not duplicated source code. A literal copy will drift and reproduce repairs, type inference, missing-value handling, and leakage controls in two places.

Refactor shared deterministic behavior into a small `PreparationKernel`:

- load the repaired development partition;
- enforce row identity and locked fold assignments;
- expose typed column roles and lineage;
- fit a transform on training-fold rows only;
- apply the fitted transform to validation-fold rows;
- serialize recipes and fitted-state hashes;
- reject target/holdout access outside the allowed interface.

Then expose two recipes:

- `ClassicalPreparationRecipe`, called by Stage 1;
- `NeuralPreparationRecipe`, created and called only inside Stage 3.

This shares safety mechanics without sharing the same feature matrix.

## 5. Minimal artifact Stage 1 must preserve

To keep Stage 3 independent of Stage 2 activity, Stage 1 should persist a lightweight `CanonicalDataContract`, not a transformer-ready dataset:

```yaml
dataset_fingerprint: immutable hash
development_row_ids: immutable artifact reference
fold_assignments: exact immutable artifact reference
target_contract: name, task type, class metadata
column_roles: numeric, categorical, datetime, boolean, identifier, excluded
missingness_profile: aggregate development-only statistics
cardinality_profile: aggregate development-only statistics
feature_lineage: raw and deterministic derived-column definitions
forbidden_columns: target proxies, row indexes, leakage flags
manifest_version: immutable evaluation identity
```

This artifact is cheap to produce and sufficient to start Stage 3 later. It contains no globally fitted encoders, scalers, target encodings, transformer tokens, or holdout information.

## 6. Stage 2 outcome contract and escalation gate

Stage 3 must not run merely because one model failed, one fold was weak, or accuracy is below 80%. Stage 2 returns exactly one terminal outcome:

| Outcome | Meaning | Next action |
| --- | --- | --- |
| `promote_and_stop` | a Stage 2 candidate satisfies the development promotion contract or further work is not justified | freeze development winner; do not run Stage 3 |
| `escalate_stage3` | Stage 2 is valid, completed its minimum search, plateaued, and neural escalation is eligible | start Stage 3 Preparation |
| `insufficient_evidence` | budget or evidence was too small to declare a valid plateau | request a bounded Stage 2 continuation or stop; do not run Stage 3 automatically |
| `abort_correctness` | leakage, split, manifest, implementation, dependency, or scoring failure exists | stop and repair; never hide a Stage 2 bug by running Stage 3 |

`escalate_stage3` is valid only when all conditions are true:

1. correctness and leakage gates passed;
2. the required Stage 2 pilot and specialist budgets completed;
3. at least two eligible strong classical families were fairly evaluated, unless the router recorded why fewer were possible;
4. OOF improvement has plateaued under the configured patience/minimum-delta rule;
5. the remaining performance gap or residual pattern is plausible for a neural challenger;
6. Stage 3 has a compatible vetted model and enough resource budget;
7. the supervisor produces a structured, auditable escalation decision.

For the current 2,781-row binary dataset, a sensible initial rule is to require stable OOF evidence across the locked folds, not a single best fold or a single trial. The target of greater than 80% remains a goal, not an escalation proof and not a guaranteed achievable score.

## 7. Compact Stage 2 -> Stage 3 handoff

Stage 3 must not replay the Stage 2 conversation or read all trial logs. It receives only:

```yaml
stage2_outcome: escalate_stage3
best_candidate_ids: small ranked list
best_oof_metric_summary: primary and diagnostic metrics
fold_variance: per-fold spread and uncertainty
plateau_evidence: trial count, elapsed budget, recent improvement slope
error_profile: compact OOF-only residual/confusion summary
feature_groups_used: lineage identifiers, not full matrices
stage3_hypothesis: one bounded reason neural models may add value
excluded_neural_families: resource, schema, or compatibility reasons
```

The raw Stage 2 agent transcript is for audit only. It is not an input requirement for Stage 3.

## 8. Stage 3 Preparation workflow

Create a component named `Stage3Preparation` or `NeuralInputFactory`. It starts from `CanonicalDataContract` and the original repaired development data.

### 8.1 Family routing before preparation

Select at most two primary neural families for the initial Stage 3 pilot. Do not prepare every representation for every stored model.

For the current small dataset, recommended initial routing is:

1. TabPFN-compatible native view;
2. TabM with a compact neural recipe;
3. small FT-Transformer only if GPU/time budget remains and its eligibility rules pass.

SAINT, TabTransformer, TabR, TabNet, and other challengers remain available but are activated only by profile evidence or a later research-backed registry change.

### 8.2 Numerical recipe candidates

Fit inside each training fold only. Permit a small conditional set, not a Cartesian product:

- raw numerical value plus missingness mask;
- standard or robust normalization;
- quantile-to-normal transform when sample size and uniqueness support it;
- piecewise-linear numerical embeddings;
- periodic embeddings when the selected model supports them;
- clipping/winsorization only as an explicit fold-fitted ablation.

### 8.3 Categorical recipe candidates

- per-column integer IDs;
- separate `MISSING` and `UNKNOWN` IDs;
- rare-category grouping fitted only on training-fold rows;
- stored per-column vocabularies/cardinalities;
- learned embeddings inside the model;
- native unencoded values for models whose official adapter requires them.

Do not default to one-hot encoding. Do not reuse a globally fitted target encoder. Target-derived inputs are permitted only as an explicit OOF ablation with complete lineage.

### 8.4 Transformer-only training preparation

These operations occur only after the Stage 3 trigger and only inside training folds:

- feature masking or denoising;
- Mixup/CutMix-style augmentation;
- contrastive or self-supervised pretraining;
- learned tokenizers and numerical embeddings;
- categorical embedding tables;
- retrieval indexes for retrieval-based models;
- optimizer, scheduler, and early-stopping state.

Validation rows and the terminal holdout must never participate in fitting any of these objects.

### 8.5 Stage 1 feature reuse

Stage 3 may inspect feature lineage, not blindly consume the classical Stage 1 matrix. Run at most three short OOF ablations per selected family:

1. canonical raw columns;
2. canonical columns plus a small approved set of deterministic Stage 1 features;
3. the approved subset with classical encodings removed.

Promote a feature view only when its gain is stable enough to justify its extra cost.

### 8.6 Caching

Cache prepared fold artifacts by:

`dataset_fingerprint + manifest_version + fold_id + recipe_version + model_adapter_version`

Never cache across a mismatch. Stage 3 caches must be created lazily and may be released after the run according to retention policy.

## 9. Stage 3 Training workflow

Use a two-level neural search:

- **outer structural search:** tokenizer/embedding type, depth, width, attention heads, ensemble size, residual/normalization choice;
- **inner training search:** learning rate, batch size, weight decay, dropout, optimizer, scheduler, patience, gradient clipping.

Run a small pilot, prune weak configurations, then give full folds only to survivors. True layer tuning belongs here—not in the default Stage 2 path.

Recommended controls:

- no more than two active families in the first Stage 3 race;
- one lightweight default plus a small number of structural variants;
- ASHA/Hyperband-style pruning when meaningful intermediate validation signals exist;
- explicit GPU memory, wall-time, and trial limits;
- at least two seeds for a finalist if instability is material;
- OOF predictions for all promotions and ensembles;
- no terminal-holdout access for early stopping, calibration, thresholding, selection, or loop-back.

## 10. Stage 3 completion

Stage 3 returns OOF predictions and a frozen recipe/model bundle. The final development comparison may choose:

- the Stage 2 winner;
- the Stage 3 winner;
- an OOF-validated blend/stack of both when diversity provides stable gain.

Only after that decision is frozen may the terminal audit refit the selected pipeline on all development rows and evaluate the holdout once.

---

# Plan B — Deeper Model-Aware Reasoning and Structural Tuning in Stage 2

## 11. Core design

Do not make the LLM “smarter” by giving it a larger free-form prompt or every model parameter. Give it a typed model anatomy, bounded evidence, and explicit actions.

Create a versioned `ModelCapabilityProfile` for every Stage 2 adapter:

```yaml
model_id: catboost_classifier
adapter_version: pinned code identity
supported_tasks: [binary, multiclass]
data_affinities: categorical, missing values, nonlinear interactions
preprocessing_contract: native categorical values; forbidden encodings
structural_parameters: topology and capacity controls
regularization_parameters: penalties and sampling controls
training_parameters: learning rate, rounds, early stopping
resource_parameters: threads, device, memory-relevant controls
conditional_constraints: valid parameter combinations
warm_start_policy: allowed, forbidden, or adapter-specific
pruning_signal: iteration-level metric or none
failure_signatures: overfit, underfit, unstable folds, timeout, OOM
diagnostic_queries: learning curve, feature importance, calibration, residual groups
search_space_versions: conservative, expanded, recovery
```

Agents reason over this profile. Deterministic validators convert an accepted proposal into actual library parameters and reject invalid combinations.

## 12. Stage 2 roles

### 12.1 Dataset/Model Router

Input: redacted `DatasetProfile`, installed/vetted models, resource budget.  
Output: at most three strong classical families plus one cheap diagnostic baseline if needed.

It explains why each selected family matches the dataset and why excluded families are not worth the current budget.

### 12.2 Model Anatomy Strategist

Input: one `ModelCapabilityProfile`, local pilot results, remaining budget.  
Output: one bounded structural hypothesis and one alternative.

It distinguishes:

- insufficient capacity;
- excessive capacity/overfitting;
- bad regularization;
- optimization too slow or too aggressive;
- feature/preprocessing mismatch;
- fold instability;
- resource failure.

### 12.3 Trial Evidence Analyst

Input: completed trials, fold metrics, learning curves, runtimes, failures, parameter importance.  
Output: evidence-backed diagnosis, search-space contraction/expansion proposal, confidence and stop recommendation.

### 12.4 Deterministic Search Controller

This is code, not an LLM agent. It owns:

- Optuna study creation and persistent storage;
- random warm-start and TPE sampling;
- conditional parameter spaces;
- budgets and pruning;
- seeds and fold execution;
- parameter validation;
- scoring and promotion;
- stop conditions.

### 12.5 Supervisor

The supervisor decides only among schema-valid actions:

- continue current specialist loop;
- switch to another routed family;
- request one bounded Browser Agent question;
- emit one of the four `Stage2Outcome` values.

It cannot change splits, folds, the primary metric, holdout policy, package registry, or scores.

## 13. Model-aware tuning loop

For each routed family:

1. **Sanity fit:** validated default/known-safe configuration on the locked folds or a bounded pilot resource.
2. **Anatomy diagnosis:** compare train vs validation behavior, fold variance, learning curve, runtime and failure evidence.
3. **Outer structural proposal:** choose topology/capacity parameters relevant to that family.
4. **Validator gate:** reject nonexistent, incompatible, unsafe, or unbudgeted parameters.
5. **Inner regularization/optimization search:** tune only parameters compatible with the chosen structure.
6. **Multi-fidelity race:** prune configurations that cannot plausibly catch the incumbent.
7. **Space adaptation:** contract around stable regions or expand one boundary only when trials pile up at that boundary.
8. **Stability check:** rerun finalists with full folds and additional seed only when justified.
9. **Promotion or stop:** require minimum improvement, uncertainty/stability evidence, and budget compliance.

Allow no more than two agent feedback loops per family in the first implementation. More “reasoning” must mean better evidence use, not an unbounded conversation.

## 14. Family-specific structural maps

### 14.1 CatBoost

Tune in groups:

- topology: `grow_policy`, `depth`, conditional `max_leaves`/`min_data_in_leaf`;
- boosting dynamics: `iterations`, `learning_rate`, early stopping, optional boosting mode where supported;
- regularization: `l2_leaf_reg`, `random_strength`, `bagging_temperature` or sampling controls;
- categorical handling: border/count complexity controls only through vetted adapter rules;
- loss/task options: task-valid loss and class weighting, not arbitrary metric changes.

Agent diagnosis examples:

- train rises while validation stalls -> reduce topology capacity or increase regularization;
- both train and validation low -> increase capacity/iterations or repair feature mismatch;
- high fold variance -> reduce depth, strengthen leaf minimums/sampling, inspect group leakage or rare categories;
- trials always stop too early -> inspect learning rate/round coupling before widening unrelated parameters.

CatBoost documents depth, grow policy, leaf estimation, bootstrap and regularization as distinct parameter groups; the adapter should encode their conditional validity rather than exposing one flat space.

### 14.2 LightGBM

Tune in groups:

- topology: `boosting_type`, `num_leaves`, `max_depth` with a validator relation;
- leaf support: `min_data_in_leaf`, `min_sum_hessian_in_leaf`;
- discretization: `max_bin` only when feature distribution and budget justify it;
- sampling: feature and row fractions plus their frequencies;
- regularization: L1/L2 and minimum gain;
- dynamics: estimators, learning rate, early stopping.

The agent must know that LightGBM is leaf-wise. `num_leaves` is a primary capacity control and should generally remain below the naive `2^max_depth` bound when a positive depth cap is used. A generic “increase depth” instruction is not sufficient.

### 14.3 XGBoost

Tune in groups:

- booster/topology: `gbtree` versus optional `dart`, `grow_policy`, `max_depth` or `max_leaves`;
- split/leaf constraints: `min_child_weight`, `gamma`/`min_split_loss`;
- histogram: tree method and `max_bin` through the device-aware adapter;
- sampling: row and column subsampling;
- regularization: `reg_alpha`, `reg_lambda`;
- dynamics: estimators, learning rate, early stopping;
- DART controls only when `booster=dart`.

The validator must prevent duplicate aliases and invalid conditional combinations. Deep trees increase overfit and memory risk; the agent must justify them from underfitting evidence.

### 14.4 ExtraTrees / Random Forest diagnostic family

These are not the main “advanced” candidate, but they remain valuable for diversity and diagnosis. Tune:

- number of trees versus convergence/runtime;
- `max_features`;
- depth and minimum leaf/split size;
- bootstrap/max-sample policy;
- class weighting and criterion when task-valid.

They should not consume the same specialist budget as CatBoost/LightGBM/XGBoost unless the pilot demonstrates competitive OOF performance or ensemble diversity.

## 15. Structural search without combinatorial explosion

Use hierarchical conditional search, not nested exhaustive grids.

### Level 0 — conservative pilot

- one safe default;
- a few low-discrepancy/random structural probes;
- reduced rounds with pruning where supported;
- equal minimum budget across routed families.

### Level 1 — topology branch

Select at most two plausible topology regimes per surviving family. Examples:

- shallow/regularized versus medium-depth CatBoost;
- conservative leaves versus higher-capacity LightGBM;
- depth-wise versus loss-guided XGBoost when compatible.

### Level 2 — local continuous refinement

Use TPE on learning rate, regularization, sampling, and leaf constraints within the selected topology branch.

### Level 3 — finalist stability

Run full folds and, only if necessary, a second seed. Stop if expected improvement is below the configured minimum, confidence intervals overlap without diversity benefit, or the budget is exhausted.

Recommended initial compute allocation:

- 20%: family pilots;
- 50%: model-specific structural and conditional refinement;
- 30%: finalist full-fold/stability confirmation;
- Stage 3: a separate budget that is never reserved or consumed unless escalation occurs.

## 16. Deeper reasoning signals available to agents

Give the agents observable summaries, not private chain-of-thought and not raw holdout information:

- train/validation and per-fold metrics;
- OOF confusion/residual summaries;
- learning-curve slope and best iteration;
- parameter importance and boundary saturation;
- generalization gap;
- fold variance and seed variance;
- trial runtime, memory and failure class;
- feature importance stability where supported;
- class-wise metrics beside locked primary accuracy;
- preprocessing recipe identity and lineage;
- remaining compute budget.

Do not give them raw terminal-holdout results, unrestricted web text, secrets, file paths, or permission to edit scores.

## 17. Browser Agent trigger for model tuning

The Browser Agent remains on-demand. A Stage 2 specialist may request it only when:

- an installed library version changed a parameter/API behavior;
- a documented conditional constraint is unclear;
- repeated local trials contradict the registered model anatomy;
- a concrete model-specific failure requires an external primary reference;
- a vetted capability appears relevant but is missing from the local registry.

A low score alone is not a research trigger. Research returns a source-backed proposal; the local validator remains authoritative. Unknown packages remain research-only until separately vetted and explicitly approved.

## 18. Agent prompt contracts

### 18.1 Model Anatomy Strategist

> You are Vixana's Stage 2 Model Anatomy Strategist. Work on exactly one installed model family. Use only the supplied DatasetProfile, ModelCapabilityProfile, fold-safe preprocessing identity, completed development trials, learning curves, failure summaries, and remaining budget. Diagnose whether the current limitation is capacity, overfit, regularization, optimization, preprocessing mismatch, instability, or resource failure. Propose at most one primary structural experiment and one fallback. Use only registered parameter names and valid conditional relationships. Do not alter the split, folds, primary metric, holdout policy, package registry, or observed scores. Do not call tree topology a neural layer. Return schema-valid JSON only.

Required output:

```json
{
  "model_id": "...",
  "diagnosis": "underfit|overfit|unstable|optimization|preprocessing|resource|unclear",
  "evidence_trial_ids": ["..."],
  "structural_hypothesis": "...",
  "parameter_changes": [{"name": "...", "direction_or_range": "...", "reason": "..."}],
  "expected_observation": "...",
  "max_budget": {"trials": 0, "seconds": 0},
  "fallback": "...",
  "research_request": null,
  "confidence": 0.0
}
```

### 18.2 Trial Evidence Analyst

> Compare the proposed experiment with the incumbent using OOF development evidence. Check fold variance, generalization gap, learning-curve behavior, parameter-boundary saturation, resource failures, and minimum improvement. Recommend `promote`, `continue_local`, `switch_family`, `request_research`, or `stop_family`. Do not infer success from training score or a single fold. Cite trial IDs for every claim and return JSON only.

### 18.3 Stage 2 Outcome Supervisor

> Decide the next workflow state after Stage 2. `promote_and_stop` means no Stage 3 work is allowed. `escalate_stage3` is allowed only if correctness passed, the minimum strong-family search completed, stable OOF evidence shows a plateau, a bounded neural hypothesis exists, and resources/model eligibility pass. A crash, invalid manifest, leakage suspicion, missing dependency, or incomplete budget must never be labeled as a model failure; return `abort_correctness` or `insufficient_evidence`. Never use terminal-holdout data.

## 19. Required deterministic contracts

Add or extend these versioned objects:

- `CanonicalDataContract`;
- `ModelCapabilityProfile`;
- `StructuralTuningProposal`;
- `ValidatedSearchSpace`;
- `TrialEvidenceSummary`;
- `Stage2Outcome`;
- `Stage2FailureSummary`;
- `Stage3EligibilityDecision`;
- `NeuralPreparationRecipe`;
- `Stage3Result`.

Every decision must record artifact IDs, code/profile versions, accepted/rejected parameter changes, reason codes, budget consumed, and provenance.

## 20. Workflow states and events

Recommended states:

```text
stage1_preparing_classical
stage2_routing
stage2_pilot
stage2_structural_tuning
stage2_finalist_validation
stage2_decision
stage2_complete
stage3_dormant
stage3_preparing
stage3_training
stage3_comparing
development_winner_frozen
terminal_audit
```

Important invariant: `stage3_dormant` performs no preparation, model import, browser request, agent call, GPU allocation, or cache creation.

## 21. Implementation sequence for Codex

### Phase 1 — inspect and map, no rewrite

1. Preserve the dirty V5 worktree and completed Phase 0 QA changes.
2. Map current Stage 1 preparation, Stage 2 council/HPO, supervisor transitions, model schemas, and Stage 3 entry points.
3. Identify any existing transformer preparation currently running before escalation.
4. Add characterization tests before moving behavior.

### Phase 2 — introduce the lazy boundary

1. Add `CanonicalDataContract` and exact fold artifact references.
2. Extract only shared deterministic safety logic into `PreparationKernel`.
3. Keep `ClassicalPreparationRecipe` on the existing Stage 1 path.
4. Put `NeuralPreparationRecipe` and all neural imports behind the Stage 3 trigger.
5. Add `Stage2Outcome` and workflow transition validation.

### Phase 3 — implement model anatomy registry

1. Add `ModelCapabilityProfile` and validators.
2. Implement profiles first for CatBoost, LightGBM, XGBoost, and ExtraTrees.
3. Separate structural, regularization, dynamics, and resource parameter groups.
4. Encode aliases, version support, conditional constraints, and safe ranges.

### Phase 4 — model-aware agent loops

1. Add the three prompt contracts and strict JSON schemas.
2. Feed agents compact evidence summaries, not full transcripts.
3. Implement deterministic proposal validation and rejection reasons.
4. Bound agent feedback to two loops per family initially.
5. Persist every proposal and decision in the existing append-only QA artifacts.

### Phase 5 — hierarchical HPO

1. Keep Optuna persistent studies and random warm-start.
2. Add outer topology branches and inner conditional TPE refinement.
3. Add pruning/multi-fidelity only for adapters with valid intermediate signals.
4. Add family-fair pilots, parameter-boundary analysis, and explicit stop rules.

### Phase 6 — Stage 3 preparation and training

1. Implement model-specific lazy neural recipes.
2. Start with TabPFN native input, TabM, and small FT-Transformer adapters according to eligibility.
3. Add neural structural/training search and fold-local early stopping.
4. Compare Stage 2 and Stage 3 by identical OOF folds.

### Phase 7 — controlled rollout

1. Run deterministic fixtures first.
2. Run a development-only ablation: old Stage 2 versus model-aware Stage 2.
3. Verify that successful Stage 2 runs perform zero Stage 3 work.
4. Trigger Stage 3 only on a fixture with a valid plateau decision.
5. Perform one terminal audit only after all decisions are frozen.

## 22. Acceptance and QA tests

### Lazy Stage 3 tests

- `promote_and_stop` causes zero Stage 3 imports, files, GPU allocation, worker startup, or agent events.
- `abort_correctness` never routes to Stage 3.
- a single failed model or low score does not open Stage 3.
- only a schema-valid `escalate_stage3` event starts preparation.
- Stage 3 uses the exact same development rows and locked fold assignments.
- every vocabulary, scaler, embedding preprocessing object, augmentation, pretraining step, and retrieval index is fitted on training-fold rows only.
- cache keys reject any dataset/fold/recipe/adapter mismatch.
- direct-run and session-worker paths produce equivalent workflow events and artifact contracts.

### Model-aware Stage 2 tests

- every proposed parameter exists in the installed adapter version.
- conditional parameters are rejected when their parent choice is inactive.
- aliases cannot be supplied twice.
- LightGBM topology constraints are enforced.
- XGBoost DART-only parameters are rejected for `gbtree`.
- agents cannot change splits, metric, holdout, score, package registry, or trial results.
- agent loops, trials, time, memory, and model count are bounded.
- trial evidence cites real trial IDs and cannot invent measurements.
- model failure, infrastructure failure, and correctness failure produce different reason codes.
- Stage 2 outcome is reproducible from the persisted evidence contract.

### Leakage and evaluation tests

- target encoding is OOF only;
- all learned transforms live inside folds;
- OOF stacking/blending never trains a meta-model on in-fold predictions;
- no holdout value, prediction, metric, or aggregate enters an agent prompt or development artifact;
- no loop-back is permitted after terminal evaluation.

## 23. Success criteria

This architecture is complete when:

1. ordinary Stage 2 success incurs no transformer preparation cost;
2. Stage 3 can start independently from the canonical contract without replaying Stage 2 activity;
3. Stage 2 agents make family-specific structural proposals grounded in local evidence;
4. deterministic code validates every proposal and owns all trials;
5. compute is spent through routing, pilots, pruning, and explicit stopping—not flat model grids;
6. neural layer tuning occurs only inside the Stage 3 escalation branch;
7. identical folds and OOF evidence support all Stage 2/Stage 3 comparisons;
8. the terminal holdout remains untouched until one frozen final audit.

---

## 24. Ready-to-send instruction to Codex / Antigravity

> Revise Vixana V5 with the architecture in `Vixana_Compute_Aware_Lazy_Stage3_and_Model_Aware_Stage2_Plan.md`. Preserve all dirty V5 and Phase 0 QA work. Do not rewrite the orchestrator. First map the current symbols and add characterization tests.
>
> Make Stage 3 a dormant escalation sub-pipeline. Stage 1 must prepare only the canonical contract and classical Stage 2 view. Do not import neural libraries, allocate GPU memory, build transformer inputs, or invoke Stage 3 agents unless a validated `Stage2Outcome.escalate_stage3` decision is emitted. Stage 3 must run its own fold-safe `Stage3Preparation` followed by `Stage3Training`, starting from the repaired canonical development data and exact locked folds. Share a deterministic preparation kernel with Stage 1, but do not duplicate Stage 1 source or reuse its entire classical feature matrix. Stage 3 must not replay the full Stage 2 trace; give it only a compact failure/outcome summary.
>
> Upgrade Stage 2 with versioned `ModelCapabilityProfile` contracts for CatBoost, LightGBM, XGBoost, and ExtraTrees first. Separate topology, regularization, training dynamics, resource controls, conditional constraints, pruning signals, and failure signatures. Implement model-anatomy strategist, trial-evidence analyst, and outcome-supervisor prompts with strict JSON outputs. Agents propose; deterministic validators and Optuna execute. Use hierarchical conditional search, equal-budget pilots, pruning, parameter-boundary analysis, explicit stopping, and no more than two agent feedback loops per family initially. Tree models receive structural tuning, not fictional neural-layer tuning. True layer/embedding/attention tuning belongs in Stage 3.
>
> Add tests proving successful Stage 2 runs perform zero Stage 3 work, correctness failures never escalate, all transforms remain fold-local, model parameters/conditions match installed APIs, budgets are bounded, agents cannot alter evaluation contracts, and the holdout is unavailable until one terminal audit. Do not start the accuracy campaign until these architecture and safety tests pass.

## 25. Primary references

- CatBoost parameter tuning and training parameters: https://catboost.ai/docs/en/concepts/parameter-tuning and https://catboost.ai/docs/en/references/training-parameters/
- LightGBM parameter tuning: https://lightgbm.readthedocs.io/en/latest/Parameters-Tuning.html
- XGBoost tree-booster parameters: https://xgboost.readthedocs.io/en/stable/parameter.html
- Optuna conditional search and pruning: https://optuna.readthedocs.io/ and https://optuna.readthedocs.io/en/stable/tutorial/10_key_features/003_efficient_optimization_algorithms.html
- FT-Transformer: https://arxiv.org/abs/2106.11959
- Numerical feature embeddings: https://arxiv.org/abs/2203.05556
- TabM: https://openreview.net/forum?id=Sd4wYYOhmY
- TabPFN official repository: https://github.com/PriorLabs/TabPFN
- SAINT: https://arxiv.org/abs/2106.01342

