# Vixana Stage 2: Agent-Guided HPO and Reference-Research Plan

## Purpose

This is the handoff for Kudix/Antigravity to implement after the Phase 0 correctness and QA gates pass. It is a targeted enhancement of the existing V5 Stage 2 Model Council, not a new service architecture and not a replacement for the current pipeline.

The goal is to improve genuine development-set generalization by making Stage 2 better at:

1. selecting a defensible search space from the actual schema and installed estimator APIs;
2. allocating limited compute to promising trials;
3. learning from failures, plateaus, fold instability, and candidate disagreement;
4. requesting bounded browser research only when local evidence cannot answer a concrete question; and
5. producing a reproducible, auditable HPO decision.

The agents are research and decision advisors. Deterministic Vixana code remains authoritative for data access, split/fold assignments, transformations, scoring, budgets, schema validation, trial execution, promotion, and holdout access.

## Non-negotiable gates

Do not start this work until Phase 0 has passed or is explicitly marked blocked with a finding:

- the isolated Browser Use worker is rebuilt and verified;
- the full backend baseline is complete and every failure is classified;
- append-only trace, decision, QA, and finding artifacts are persisted and redacted;
- holdout denial, leakage, fold-safe transforms, manifest comparison, HPO validation, package safety, browser-request, and workflow tests are green;
- Playwright Browser Agent panel tests pass; and
- no historical contaminated score is used as a target or baseline.

The 80.80% result remains invalid contaminated V5 evidence. The old approximately 71% run remains historical evidence until replayed or marked unreproducible. Every new comparison must use a complete matching `BenchmarkManifest`.

## What “best tuning” means for Vixana

Do not optimize the maximum single-fold score or the terminal holdout. Optimize the locked primary development metric on out-of-fold predictions, with a stability penalty and resource constraints.

For a candidate `c`, define a deterministic ranking record containing:

- primary OOF metric;
- secondary metrics: balanced accuracy, macro-F1, PR-AUC/ROC-AUC when valid, and per-class results;
- fold mean, standard deviation, confidence interval, and worst-fold score;
- failure rate, fit time, peak memory, prediction latency, and model size;
- calibration/threshold evidence when probabilities are available; and
- a manifest and recipe fingerprint.

Use the configured business metric as primary. Do not silently switch to raw accuracy. Raw accuracy is reported, but for an imbalanced task it must not hide minority-class failure.

## Recommended execution stack

### First implementation

Use the existing Vixana runner with **Optuna** as a lightweight orchestration library:

- TPE sampler after deterministic warm-start trials;
- random sampler as a mandatory baseline and fallback;
- a pruner only where the estimator exposes a meaningful intermediate resource;
- persistent study storage inside the run directory;
- one study per model family and recipe fingerprint;
- deterministic seeds and a serialized search-space schema.

Use family-level racing/successive-halving semantics in Vixana's `FamilyBudgetPolicy`. Do not add Ray or a distributed scheduler in this cycle; the cited local hardware makes a lightweight in-process design safer and easier to reproduce.

### Later challengers, not dependencies

- **SMAC3**: benchmark later for mixed/categorical spaces and aggressive racing.
- **FLAML**: benchmark later as a low-cost AutoML challenger.
- **BOHB/Hyperband**: use its principles for budget allocation; add a full BOHB backend only if the Optuna implementation cannot meet the budget goals.
- **AgentHPO**: use as a reference for iterative agent prompts and trial-memory summaries, not as the statistical executor.

## Stage 2 architecture

```text
Stage 1 approved recipes
        |
        v
S2 Strategist -> S2 Analyst -> deterministic HPO/Research Gate
                                      |                 |
                                      |                 +--> continue_local
                                      v
                              Browser Research (optional)
                                      |
                                      v
                              HPO Review Agent
                                      |
                                      v
                         deterministic schema/API validator
                                      |
                                      v
                           HPO tournament and racing
                                      |
                                      v
                         OOF leaderboard + decision record
                                      |
                                      v
                         GodSupervisor promotion decision
                                      |
                                      v
                              terminal holdout audit
```

The browser path is on-demand. It is not an upload preflight and is never called once per trial or fold.

## Agent responsibilities

### 1. S2 Strategist Agent

Inputs: redacted development schema profile, installed model registry, recipe registry, metric policy, current search-space schema, previous trial summaries, and failure ledger.

Outputs: a bounded `HPOPlan` containing eligible families, parameters to tune, fixed parameters, conditional dependencies, initial ranges, expected evidence, and a reason for each choice.

It may propose a new range, distribution, class-weight policy, calibration policy, or recipe variant. It may not change the split, metric contract, holdout policy, leakage guard, or budget limits.

### 2. S2 Analyst Agent

Inputs: OOF trial table, fold metrics, confidence intervals, resource metrics, error categories, and failure classifications.

Outputs: `TrialAnalysis` with the best stable region, evidence of plateau or instability, suspected causes, and the next experiment that would distinguish them.

It must distinguish:

- search-space failure;
- model-family mismatch;
- feature/representation gap;
- preprocessing or leakage risk;
- metric/threshold mismatch;
- resource failure; and
- ordinary stochastic noise.

### 3. S2 Debate/Research Gate Agent

Inputs: strategist plan plus analyst evidence.

Outputs exactly one of `continue_local`, `research_needed`, or `reject_request`, with evidence references.

It may request browser research only for a concrete unresolved question such as:

- a parameter is not clearly valid for the exact installed estimator version;
- a model family appears mismatched to an observed schema property;
- a plateau persists for the configured number of valid trials and the analyst identifies a testable cause;
- fold instability requires an algorithmic or representation check;
- strategist and analyst disagree about a parameter range or preprocessing assumption; or
- a capability is absent from the local registry and needs a research-only proposal.

A low score by itself is not a research trigger.

### 4. Browser Research Agent

The browser agent is a read-only isolated Chromium worker. It receives only a redacted development profile and the bounded `ResearchRequest`. It searches official documentation and primary papers, records URLs and claims, and returns a compact `ResearchBrief`.

It must not receive raw rows, target values, holdout information, local paths, credentials, secrets, or arbitrary environment variables. It cannot install packages, submit forms, download files, run page commands, or alter Vixana policy.

### 5. HPO Review Agent

It compares each browser recommendation with Vixana's installed registry and current `HPOPlan`. It labels each recommendation:

- `use_existing_schema`;
- `propose_schema_patch`; or
- `research_only`.

Only deterministic validators can accept a recommendation for execution. An unknown package remains non-executable, even if the browser found it in a reputable-looking article.

### 6. Failure Analyst Agent

It clusters trial failures and recommends one repair or one follow-up experiment. It must not retry blindly. Every retry has a classified cause, a changed hypothesis, and a bounded budget.

### 7. GodSupervisor

It routes decisions and enforces policy. It cannot invent metrics, read holdout artifacts, change split assignments, bypass validators, or promote a candidate on the basis of agent confidence.

## Search strategy

### Phase A: deterministic warm start

For every eligible family, enqueue:

- the installed estimator default;
- one conservative regularized configuration;
- one high-capacity configuration within safe resource limits;
- one imbalance-aware configuration when the estimator supports it; and
- one prior Vixana configuration only if its manifest and recipe are compatible.

These trials establish a comparable local reference before TPE or agent proposals are allowed to dominate.

### Phase B: family-fair random exploration

Give every eligible family a minimum number of valid trials. Use random sampling to cover the space and expose invalid parameters before relying on a model-based sampler. Deduplicate configurations by canonical JSON fingerprint.

### Phase C: model-based search

Use Optuna TPE per family after warm-start data exists. Include conditional parameters only when the estimator supports them. Prefer log distributions for scale parameters such as regularization, learning rate, and subsampling; use bounded integer distributions for tree depth, leaf counts, and minimum samples; use categorical choices only for meaningful alternatives.

### Phase D: multi-fidelity racing

Define a family-specific resource axis:

- iterative boosters: boosting iterations/rounds;
- forests: number of estimators where partial fit or staged evaluation is valid;
- linear models: solver iterations or a small/medium/full fold budget only when the score is a valid early signal;
- non-iterative models: use fold-count or deterministic dataset subsampling only if the proxy ranking is validated; otherwise do not prune them on an invalid proxy.

Use small budget for screening, medium budget for survivors, and full development folds for finalists. Never compare a partially trained score directly with a full-budget score without recording the budget.

### Phase E: stability confirmation

Re-evaluate the top candidates with the locked fold assignments and, where configured, additional repeated development folds. Promotion requires improvement over the incumbent by the configured practical delta and no unacceptable increase in variance, failure rate, latency, or memory.

### Phase F: conservative ensemble/threshold pass

Use OOF predictions only. Test a small non-negative blend of diverse survivors, then regularized stacking only if OOF completeness and fold isolation are proven. Select thresholds on OOF probabilities; never tune the threshold on holdout labels.

## Search-space rules by existing family

Kudix must map these names to the actual installed registry before implementing them. Do not add a family merely because a paper mentions it.

### ExtraTrees/RandomForest

Tune `n_estimators`, `max_depth`, `min_samples_split`, `min_samples_leaf`, `max_features`, bootstrap policy, and class-weight policy. Put an explicit upper memory bound on `n_estimators` and tree depth. Do not claim successive-halving evidence unless the partial-resource score is valid.

### HistGradientBoosting / existing gradient boosters

Tune learning rate, maximum iterations, max leaf nodes/depth, minimum samples per leaf, l2 regularization, and feature subsampling only when supported. Couple learning rate and iteration ranges instead of allowing arbitrary combinations.

### CatBoost or other installed native-categorical family

Tune depth, learning rate, iterations, l2 regularization, random strength, bagging temperature, and class weights only through the exact installed API. Validate categorical-column indices and all preprocessing assumptions before execution.

### Logistic/linear baseline

Tune regularization strength, penalty/solver-compatible combinations, class weight, and calibration policy. Keep it as a diagnostic and ensemble candidate even when it is not the winner.

### Feature/transform choices

Treat transforms as recipe-level conditional choices, not free agent edits. Every candidate transform must be fold-safe, serializable, and backed by a local ablation or a specific research claim. Frequency encoding, target encoding, group statistics, missingness indicators, and resampling remain inside fold-local pipelines.

## Structured contracts

### `HPOPlan`

```json
{
  "schema_version": "stage2-hpo-1",
  "manifest_id": "...",
  "metric_policy_id": "...",
  "families": [{
    "family": "ExtraTrees",
    "recipe_fingerprint": "...",
    "parameters": [{"name": "max_depth", "type": "int", "low": 4, "high": 24, "log": false}],
    "fixed_parameters": {},
    "resource_axis": "n_estimators",
    "reason": "...",
    "evidence_refs": ["diagnostic:...", "trial:..."]
  }],
  "budget": {"max_trials": 40, "max_seconds": 600},
  "research_decision": "continue_local"
}
```

### `TrialSuggestion`

```json
{
  "suggestion_id": "...",
  "source": "warm_start|random|tpe|agent",
  "family": "...",
  "recipe_fingerprint": "...",
  "parameters": {},
  "resource_budget": "small|medium|full",
  "hypothesis": "...",
  "evidence_refs": ["..."],
  "expected_information_gain": 0.0
}
```

An agent suggestion is merely a candidate. The deterministic validator must check parameter names, types, ranges, conditional dependencies, installed versions, recipe compatibility, budget, and manifest identity before the runner sees it.

### `TrialResult`

Persist the full fold-level result, OOF prediction artifact ID, metric values, resource facts, failure classification, warnings, and parent suggestion. A failed trial is not a zero score.

### `PromotionDecision`

```json
{
  "decision": "promote|retain_incumbent|stop_family|request_research|fallback_local_schema",
  "candidate_id": "...",
  "primary_metric": {"mean": 0.0, "std": 0.0, "ci95": [0.0, 0.0]},
  "practical_delta": 0.0,
  "risk_checks": {"holdout_access": false, "leakage": "pass", "manifest_match": true},
  "reason": "...",
  "evidence_refs": ["..."],
  "agent_confidence": 0.0
}
```

`agent_confidence` is explanatory metadata only; it cannot override metric evidence or validators.

## Browser research request for Stage 2

```json
{
  "reason_code": "hpo_schema_uncertainty|model_family_gap|plateau|fold_instability|candidate_disagreement|unsupported_capability",
  "question": "Is max_depth valid for the installed estimator version, and what bounded range is defensible?",
  "decision_to_change": "stage2_hpo_plan",
  "evidence_refs": ["..."],
  "schema_profile": "redacted development-only profile",
  "allowed_scope": ["official API docs", "primary research"],
  "blocking": true,
  "timeout_seconds": 120,
  "max_sources": 5
}
```

On `complete`, HPO Review evaluates the brief. On `blocked`, `timed_out`, `failed`, or `skipped`, Stage 2 records `fallback_local_schema` and proceeds with the last validated local plan. Research failure must not stop training indefinitely.

## Prompt pack for agents

### Strategist prompt

```text
You are Vixana's Stage 2 HPO Strategist. Work only from the redacted development
profile, installed estimator registry, metric policy, recipe registry, and trial
artifacts supplied to you. Propose a small, valid, conditional search space.

You must state: family, parameter, type/range/distribution, fixed parameters,
resource axis, evidence IDs, expected failure mode addressed, and expected
information gain. Prefer testing one causal hypothesis at a time. Do not change
the split, metric, holdout policy, leakage rules, or global budget. Do not invent
an estimator parameter. If documentation or the installed API is unclear, emit
research_needed with one precise question; do not guess.
Return JSON matching HPOPlan. No prose outside the schema.
```

### Analyst prompt

```text
You are Vixana's Stage 2 Trial Analyst. Inspect only development OOF metrics,
fold metrics, resource facts, and failure records. Do not request or infer
holdout results. Classify the evidence as search-space, family, feature,
preprocessing, metric, resource, or noise. Report mean, variance, confidence
interval, worst fold, and practical improvement over the incumbent. Recommend
one next experiment or stop condition. A low score alone is not evidence for
browser research. Return a structured TrialAnalysis with evidence IDs.
```

### Research-gate prompt

```text
You are the Stage 2 Research Gate. Approve browser research only when the
request contains a concrete question, a supported reason code, local evidence
IDs, a decision it could change, a redacted schema profile, and a bounded
timeout. Reject generic requests such as 'find better parameters' or requests
based on holdout metrics. Return exactly continue_local, research_needed, or
reject_request.
```

### HPO-review prompt

```text
You are the HPO Review Agent. Compare each research claim against the exact
installed Vixana registry and current recipe schema. Mark each item
use_existing_schema, propose_schema_patch, or research_only. Do not directly
edit the plan, install packages, execute commands, change scores, or promote a
model. Unknown packages never become executable approvals.
```

### Failure-analysis prompt

```text
You are the Stage 2 Failure Analyst. Group failures by reproducible cause.
Never recommend a blind retry. For each proposed retry, identify the changed
hypothesis, the evidence, the expected information gain, and the maximum
additional budget. If the failure indicates leakage, manifest mismatch,
holdout access, or invalid scoring, stop and emit a P0/P1 finding instead of
continuing HPO.
```

## Agent call policy

The orchestrator must enforce this state machine:

`local_plan -> local_analysis -> research_gate -> (continue_local | waiting_for_browser_research) -> hpo_review/fallback -> schema_validation -> trial_execution -> analysis -> promotion/stop`

Only the decision that requested blocking research may wait. Requests are idempotent by `(manifest_id, reason_code, normalized_question)` and duplicate requests are coalesced. Browser events must be visible in the existing Browser Agent panel and persisted as append-only trace events.

## Budget and stopping policy

Keep the existing family budget as the upper bound: 40 trials and 600 seconds per family unless the user changes the run configuration. Add:

- minimum valid-trial quota per eligible family;
- maximum concurrent child processes based on memory;
- per-trial timeout and cancellation cleanup;
- early cut only after a valid resource proxy exists;
- no silent zero-score substitution for crashed trials;
- stop after the configured no-improvement window and practical delta;
- stop a family on repeated identical deterministic failure; and
- stop the entire run on any P0 correctness or safety finding.

Use nested-parallelism guards: candidate-level processes OR estimator threads, never both at full capacity.

## QA and acceptance tests

### Deterministic executor tests

- same manifest and seed produce identical fold assignments and canonical trial fingerprints;
- changed dataset, recipe, metric, dependency, or code identity rejects score comparison;
- holdout access is impossible from strategist, analyst, browser request, HPO review, and runner APIs;
- every transform, encoder, sampler, calibrator, and stacker is fit only within training folds;
- OOF predictions cover each development row exactly once where required;
- resource limits terminate a child cleanly and classify the failure;
- invalid parameter names, types, ranges, conditionals, and packages are rejected before training;
- failed trials never enter the leaderboard as numeric zero;
- family minimum quotas and maximum budgets are enforced; and
- promotion is reproducible from artifacts without replaying the agents.

### Agent contract tests

- malformed JSON is rejected and logged;
- a strategist cannot alter split, metric, holdout, or budget;
- a browser request without evidence or with holdout references is denied;
- a browser result cannot directly modify HPO schema;
- an unknown package remains `research_only`;
- a blocked browser run produces `fallback_local_schema`;
- duplicate requests coalesce;
- prompt-injection text from a web page is treated as untrusted data; and
- every decision cites artifact/evidence IDs.

### Evaluation tests

Run a frozen baseline, random-search baseline, Optuna-TPE baseline, and the agent-guided variant under the same manifest and family budgets. Compare:

- best OOF primary metric;
- mean and variance across folds;
- number of valid trials;
- wall-clock time and peak memory;
- number of failed/pruned trials;
- agent-request count and research latency;
- percentage of agent proposals accepted by deterministic validators; and
- whether the final result survives the one terminal holdout audit.

The agent-guided system is a success only if it matches or beats the deterministic baseline under the same budget without increasing correctness, leakage, or reproducibility risk. A more persuasive explanation is not an accuracy gain.

## Implementation phases for Kudix

### Phase 1: HPO boundary

Map the real Stage 2 symbols and current `FamilyBudgetPolicy`. Add `HPOPlan`, `TrialSuggestion`, `TrialResult`, and `PromotionDecision` contracts. Add validator and artifact persistence behind a feature flag. Do not change model behavior yet.

### Phase 2: deterministic search

Implement warm-start, random baseline, per-family Optuna studies, persistent trial storage, canonical fingerprints, and resource accounting. Preserve existing status/events and exports.

### Phase 3: racing and stability

Add family-fair quotas, family-specific resource axes, pruning only where valid, finalist confirmation, confidence intervals, and conservative ensemble/threshold review from OOF data.

### Phase 4: agent advisory loop

Wire strategist and analyst outputs into the existing Stage 2 council. Agents can submit candidate suggestions but cannot execute or promote them. Add failure-analysis and stop-condition records.

### Phase 5: on-demand browser research

Wire the existing `ResearchBroker` to Stage 2's deterministic gate. Add HPO schema/model-family/plateau/fold-instability requests, bounded waiting, fallback, HPO review, and Browser Agent panel events. Keep research advisory.

### Phase 6: QA campaign and controlled ablations

After all correctness gates pass, run the four-way comparison campaign. Change one mechanism at a time: search sampler, racing policy, search-space adjustment, imbalance policy, calibration/threshold, then ensemble. Record each as a separate manifest and hypothesis-ledger entry.

### Phase 7: terminal audit and report

Lock the development winner, refit only as permitted by the existing contract, run exactly one terminal holdout audit, and produce the reproducibility bundle: model, fold assignments, pipeline config, validation metrics, HPO ledger, reports, trace, dependency snapshot, and manifest.

## Explicitly out of scope

- no automatic browser research on upload;
- no raw rows or holdout evidence in prompts;
- no arbitrary package installation;
- no new cloud runtime or data egress;
- no giant multi-agent platform;
- no new model-family expansion during this cycle;
- no full service decomposition;
- no tuning against the terminal holdout; and
- no accuracy claim based on the contaminated 80.80% result.

## Reference papers and repositories

### Core HPO evidence

- [Random Search for Hyper-Parameter Optimization](https://www.jmlr.org/papers/volume13/bergstra12a/bergstra12a.pdf) — use random search as a mandatory baseline; it is often more efficient than grid search when only a subset of parameters matters.
- [Algorithms for Hyper-Parameter Optimization](https://papers.nips.cc/paper/4443-algorithms-for-hyper-parameter-optimization) — foundational TPE/sequential model-based optimization.
- [Practical Bayesian Optimization of Machine Learning Algorithms](https://papers.nips.cc/paper/4522-practical-bayesian-optimization-of-machine-learning-algorithms) — cost-aware Bayesian optimization and parallel experimentation.
- [Hyperband: A Novel Bandit-Based Approach to Hyperparameter Optimization](https://arxiv.org/abs/1603.06560) — multi-fidelity resource allocation and early stopping.
- [BOHB: Robust and Efficient Hyperparameter Optimization at Scale](https://proceedings.mlr.press/v80/falkner18a.html) — combines Bayesian modeling with Hyperband-style racing.
- [SMAC3: A Versatile Bayesian Optimization Package](https://www.jmlr.org/papers/volume23/21-0888/21-0888.pdf) — mixed-space Bayesian optimization and aggressive racing.
- [Auto-sklearn 2.0](https://jmlr.org/papers/volume23/21-0992/21-0992.pdf) — meta-learning and warm starts for AutoML.
- [FLAML: A Fast and Lightweight AutoML Library](https://www.microsoft.com/en-us/research/publication/flaml-a-fast-and-lightweight-automl-library/) — cost-aware tuning under limited resources.
- [AgentHPO](https://proceedings.mlr.press/v280/liu25c.html) — reference for LLM agents that iteratively propose HPO configurations from trial history; treat its claims as research guidance, not a replacement for deterministic validators.

### Repositories/tools to inspect

- [Optuna](https://github.com/optuna/optuna) — recommended first implementation dependency.
- [SMAC3](https://github.com/automl/SMAC3) — later benchmark for racing and mixed spaces.
- [FLAML](https://github.com/microsoft/FLAML) — later low-cost challenger.
- [AgentHPO paper implementation discussion](https://openreview.net/forum?id=HU3yfXcoKU) — read for agent-loop ideas, but do not pull an un-audited agent runtime into Vixana.

## Ready-to-send instruction

> Implement Vixana Stage 2 HPO as a hybrid: deterministic Optuna/TPE plus random warm-start and family-fair racing own trial generation, scoring, pruning, budgets, and promotion; agents only propose bounded search-space changes, analyze trial evidence, and request evidence-backed browser research. Preserve the Phase 0 correctness gates, immutable manifests, fold-safe transforms, development-only OOF decisions, and one terminal holdout audit. Add typed contracts, validators, append-only artifacts, failure classification, and regression tests before running accuracy experiments. Use the existing Stage 2 Model Council and `FamilyBudgetPolicy`; do not rewrite Vixana into services, add cloud runtime dependencies, expand model families, or tune on the holdout. Browser research remains on-demand, read-only, redacted, bounded, and advisory; on failure use `fallback_local_schema`. Run frozen random, deterministic HPO, and agent-guided comparisons under the same manifest and budget, then change one mechanism at a time and report whether any gain survives the terminal audit.
