# Vixana: Stage Research Sources, Fast Search, and Supervisor-Controlled Loops

**Implementation handoff for Kudix/Antigravity — 2026-08-02**

## 1. Decision

Add a separate, deterministic **Workflow Supervisor** (team-leader controller) and a read-only, on-demand **Research Broker**. The broker gathers stage-specific evidence quickly; the supervisor decides whether to repeat a stage, request more feature research, move to another stage, escalate to lazy Stage 3, or stop for repair.

Research is advisory. Local validators remain authoritative for schema, folds, metrics, HPO parameters, package installation, budgets, promotion, and holdout protection.

Normal path:

```text
Stage 1 preparation → Stage 2 model-aware search → (success: finish)
                                      └─ valid plateau: lazy Stage 3A preparation → Stage 3B transformer tuning
Stage 4 evaluation/ensemble → Stage 5 audit/export
                 ↑                    │
                 └──── Supervisor loop controller ────┘
```

Stage 3 must remain dormant unless Stage 2 emits a validated `escalate_stage3` decision. A crash, timeout, leakage finding, incomplete search, or dependency error is a repair stop—not an escalation.

## 2. Non-negotiable safety rules

1. The terminal holdout is never sent to agents, prompts, browser requests, feature discovery, HPO, stopping, or loop decisions.
2. Every transformation, vocabulary, target encoding, augmentation, retrieval index, and threshold is fitted inside training folds only.
3. Browser requests contain redacted schema facts, never raw rows, secrets, local paths, credentials, or holdout statistics.
4. Browser output is a cited brief, never executable instructions. Unknown packages remain research-only. An install command requires an exact vetted registry entry (name, pinned version, source, license, verification policy) and explicit user approval.
5. Agents may propose; deterministic services validate and execute. No agent may change the objective, split, holdout, metric, safety policy, or final score.
6. Every loop has a reason, evidence, budget, parent decision, and immutable run-manifest entry.
7. A loop may not be repeated merely because the score is low. It requires an actionable uncertainty or a measured error pattern.

## 3. Stage-specific source catalog

The broker should query a small, ranked subset first, then expand only when evidence is weak or conflicting. Store URL, title, publisher, retrieval time, version/date, evidence spans, and confidence.

### Stage 1 — data preparation, validation, and feature discovery

| Source | Use |
|---|---|
| [scikit-learn preprocessing](https://scikit-learn.org/stable/modules/preprocessing.html) | Fold-fitted scaling, encoding, imputation |
| [scikit-learn feature selection](https://scikit-learn.org/stable/modules/feature_selection.html) | Selectors and leakage-safe feature reduction |
| [scikit-learn model selection](https://scikit-learn.org/stable/model_selection.html) | CV, pipelines, successive halving |
| [pandas user guide](https://pandas.pydata.org/docs/user_guide/) | Type conversion, missingness, joins, categorical handling |
| [Polars user guide](https://docs.pola.rs/) | Fast deterministic tabular transforms |
| [Great Expectations](https://docs.greatexpectations.io/) | Data-quality expectations and validation artifacts |
| [Pandera](https://pandera.readthedocs.io/) | Runtime dataframe/schema contracts |
| [Feature-engine](https://feature-engine.trainindata.com/) | Tested feature engineering transformers |
| [category_encoders](https://contrib.scikit-learn.org/category_encoders/) | Candidate encoders, only through fold-safe adapters |
| [WhyLogs](https://github.com/whylabs/whylogs) | Drift/profile summaries without raw-data export |

Stage 1 output: repaired canonical view, typed schema, lineage, fold assignments, and a bounded feature-candidate ledger. It must not fabricate external data.

### Stage 2 — strong models, HPO, and model availability

| Source | Use |
|---|---|
| [Optuna](https://optuna.readthedocs.io/) | Persistent TPE studies, conditional spaces, pruning |
| [Optuna pruners](https://optuna.readthedocs.io/en/stable/reference/pruners.html) | Multi-fidelity trial stopping |
| [LightGBM parameters](https://lightgbm.readthedocs.io/en/latest/Parameters.html) | Leaf-wise boosting and regularization |
| [LightGBM tuning](https://lightgbm.readthedocs.io/en/latest/Parameters-Tuning.html) | Coupled depth/leaves/data-support choices |
| [XGBoost parameters](https://xgboost.readthedocs.io/en/stable/parameter.html) | Histogram, sampling, DART, growth policy |
| [CatBoost parameter tuning](https://catboost.ai/docs/en/concepts/parameter-tuning) | Ordered boosting, depth, l2, sampling |
| [scikit-learn HistGradientBoosting](https://scikit-learn.org/stable/modules/ensemble.html#histogram-based-gradient-boosting) | Strong CPU baseline |
| [ExtraTrees](https://scikit-learn.org/stable/modules/ensemble.html#forests-of-randomized-trees) | High-variance/interaction challenger |
| [SMAC3](https://www.automl.org/automl/smac/) | Mixed conditional Bayesian HPO challenger |
| [FLAML](https://microsoft.github.io/FLAML/) | Later benchmark, not mandatory dependency |
| [Ray Tune](https://docs.ray.io/en/latest/tune/) | Distributed scheduling and ASHA option |
| [Hyperopt](https://hyperopt.github.io/hyperopt/) | Independent TPE comparison |
| [OpenML](https://www.openml.org/) | Dataset/model availability metadata and benchmarks |
| [Papers With Code](https://paperswithcode.com/) | Reproducible model and benchmark discovery |
| [PMLB](https://github.com/EpistasisLab/pmlb) | Tabular benchmark sanity checks |

Stage 2 should use pilot screening, family-fair budgets, hierarchical structural tuning, pruning, and stability tests—not exhaustive grid search.

### Stage 3A — transformer-specific data preparation (lazy)

| Source | Use |
|---|---|
| [PyTorch](https://pytorch.org/docs/stable/) | Tensor, optimizer, AMP, distributed primitives |
| [PyTorch Tabular](https://pytorch-tabular.readthedocs.io/) | FT-Transformer, TabTransformer, NODE adapters |
| [rtdl-revisiting-models](https://github.com/yandex-research/rtdl-revisiting-models) | FT-Transformer/ResNet/MLP reference implementations |
| [SAINT](https://github.com/somepago/saint) | Row/column attention and contrastive-pretraining reference |
| [pytorch-widedeep](https://pytorch-widedeep.readthedocs.io/) | TabTransformer and mixed-input recipes |
| [scikit-learn ColumnTransformer](https://scikit-learn.org/stable/modules/generated/sklearn.compose.ColumnTransformer.html) | Canonical fold-local adapter boundary |
| [QuantileTransformer](https://scikit-learn.org/stable/modules/generated/sklearn.preprocessing.QuantileTransformer.html) | Candidate numerical tokenization input |
| [imbalanced-learn](https://imbalanced-learn.org/stable/) | Only approved, training-fold-only sampling ablations |

Stage 3A starts from canonical columns and builds model-specific numerical embeddings, categorical IDs with `MISSING/UNKNOWN`, masks, vocabularies, feature identity tokens, and optional fold-local self-supervised augmentation. It does not reuse the entire Stage 1 classical matrix blindly.

### Stage 3B — transformer fine-tuning and structural search

| Source | Use |
|---|---|
| [FT-Transformer paper](https://arxiv.org/abs/2106.11959) | Feature-token architecture and tuning hypotheses |
| [TabTransformer paper](https://arxiv.org/abs/2012.06678) | Contextual categorical embeddings |
| [SAINT paper](https://arxiv.org/abs/2106.01342) | Attention and contrastive pretraining |
| [TabM paper](https://openreview.net/forum?id=3ywoOXJx7U) | Modern tabular deep-model baseline |
| [TabPFN](https://github.com/PriorLabs/TabPFN) | Small-data native adapter; obey native input policy |
| [Hugging Face Optuna cookbook](https://huggingface.co/learn/cookbook/en/optuna_hpo_with_transformers) | HPO integration patterns |
| [PyTorch Lightning](https://lightning.ai/docs/pytorch/stable/) | Reproducible training loops/checkpoints |
| [Weights & Biases Sweeps](https://docs.wandb.ai/guides/sweeps) | Optional experiment-sweep reference |
| [DeepSpeed](https://www.deepspeed.ai/docs/) | Optional memory/throughput optimization |

Tune depth, width, embedding size, heads, dropout, normalization, optimizer, learning-rate schedule, warmup, batch size, weight decay, masking rate, and pretraining epochs conditionally. Use small models first because the current repaired dataset has only 2,781 rows.

### Stage 4 — OOF comparison, calibration, ensembles, robustness

| Source | Use |
|---|---|
| [scikit-learn calibration](https://scikit-learn.org/stable/modules/calibration.html) | OOF calibration and thresholding |
| [scikit-learn metrics](https://scikit-learn.org/stable/modules/model_evaluation.html) | Accuracy plus diagnostic metrics |
| [mlxtend stacking](https://rasbt.github.io/mlxtend/user_guide/classifier/StackingClassifier/) | Stacking reference |
| [SHAP](https://shap.readthedocs.io/) | Explanation and error slices |
| [Evidently](https://docs.evidentlyai.com/) | Drift/robustness reports |
| [Alibi Detect](https://docs.seldon.ai/alibi-detect) | Outlier/drift checks |
| [netcal](https://github.com/EFS-OpenSource/calibration-framework) | Calibration research challenger |

Stage 4 consumes OOF predictions from promoted candidates only. It may test weighted blending, stacking, calibration, threshold selection, and subgroup/error-slice robustness. It cannot inspect the terminal holdout until the final audit.

### Stage 5 — final audit, registry, and export

| Source | Use |
|---|---|
| [MLflow tracking/evaluation](https://mlflow.org/docs/latest/ml/evaluation/) | Metrics, artifacts, model registry |
| [MLflow model registry](https://mlflow.org/docs/latest/ml/model-registry/) | Versioned promotion |
| [ONNX](https://onnx.ai/onnx/) | Portable export where adapter supports it |
| [skops](https://skops.readthedocs.io/) | Safer scikit-learn serialization |
| [BentoML](https://docs.bentoml.com/) | Packaging/deployment validation |
| [DVC](https://dvc.org/doc) | Data/artifact versioning |
| [OpenTelemetry](https://opentelemetry.io/docs/) | Trace correlation and latency evidence |
| [CycloneDX](https://cyclonedx.org/) | Dependency/SBOM evidence |

Stage 5 performs one terminal holdout audit, manifest comparison, reproducibility check, package/license audit, export/load smoke test, and immutable report creation. It never sends holdout values to research or agents.

## 4. Fast Research Broker

Implement `BrowserResearchProvider` behind a broker with provider adapters. The first provider is an isolated Chromium worker (Browser Use/Playwright); additional providers may be added only through the vetted registry. The broker should fan out up to 4 queries in parallel, prefer official documentation and primary papers, deduplicate URLs, cap pages/tokens, and return a compact brief rather than page dumps.

### Request contract

```json
{
  "request_id": "...",
  "stage": "stage_1|stage_2|stage_3a|stage_3b|stage_4|stage_5",
  "requester": "agent_name",
  "reason": "specific unresolved decision",
  "question": "one answerable question",
  "redacted_schema": {"n_rows": 2781, "n_features": 42, "types": {"numeric": 18, "categorical": 24}},
  "allowed_scope": ["official_docs", "papers", "model_repositories"],
  "blocking": false,
  "budget": {"max_queries": 4, "max_sources": 8, "timeout_seconds": 90}
}
```

### Brief contract

Return `complete`, `blocked`, `timed_out`, `failed`, or `skipped`, plus claims, source URLs, evidence spans, confidence, conflicts, implementation implications, and rejected/unsafe suggestions. A brief cannot directly alter a schema, parameter, package, score, or workflow state.

### Retrieval ranking

1. Official model/library documentation.
2. Peer-reviewed papers or author preprints.
3. Maintainer repositories and release notes.
4. Benchmark suites and dataset cards.
5. Secondary articles only to locate primary evidence.

Cache by normalized question + stage + schema signature + source versions. Reuse cached briefs when fresh; do not browse simply because a cache exists or because a score is low.

## 5. Workflow Supervisor

Create a separate `WorkflowSupervisor` service. It consumes structured `StageReport`, `ResearchBrief`, `QAResult`, and `DecisionRecord` objects and emits a deterministic `LoopDecision`.

```json
{
  "action": "repeat_stage|request_feature_research|transition|escalate_stage3|run_stage4|run_stage5|stop_repair|stop_success",
  "target": "stage_1|stage_2|stage_3a|stage_3b|stage_4|stage_5",
  "reason_code": "plateau|high_fold_variance|coverage_gap|boundary_saturation|research_conflict|qa_failure|budget_exhausted|success",
  "evidence_ids": ["decision-...", "qa-..."],
  "expected_gain": 0.0,
  "cost_estimate": {"trials": 12, "seconds": 600},
  "budget_after": {"stage_trials": 20, "research_calls": 1},
  "confidence": 0.0
}
```

### Supervisor policy

- **Repeat Stage 1** when a validated feature hypothesis exists, derivability passes, and the last feature loop improved OOF accuracy or a predeclared diagnostic.
- **Request more feature research** when error slices, missingness/cardinality, residual clusters, or domain gaps identify a concrete missing representation. Never request it for a generic low score.
- **Repeat Stage 2 internally** when trials are valid but plateaued, parameter boundaries are saturated, fold variance is high, or a model capability branch was not tested.
- **Transition Stage 1 → Stage 2** only after schema, leakage, manifest, and feature-ledger gates pass.
- **Escalate to Stage 3** only after a budget-complete Stage 2 plateau, stable OOF evidence, a specific neural hypothesis, and all QA gates pass.
- **Repeat Stage 3A → 3B** only when the representation ablation is valid and a recipe has measurable promise; cap repeats.
- **Run Stage 4** after candidate OOF predictions are complete and comparable on identical folds.
- **Run Stage 5** only after Stage 4 promotion and final QA pass.
- **Stop for repair** on leakage, manifest mismatch, invalid parameter, unsafe package, missing artifact, timeout beyond policy, or non-reproducible state.
- **Stop success** when gains are below the minimum practical improvement for two consecutive permitted loops, stability is acceptable, and the budget or stopping rule is reached.

### Recommended default loop limits

| Loop | Default cap |
|---|---:|
| Stage 1 feature rounds | 2 initial + 2 evidence-triggered |
| Stage 2 family reasoning rounds | 2 per family |
| Stage 2 HPO trials | 60 total, family-fair allocation |
| Stage 3A recipe rounds | 2 |
| Stage 3B structural rounds | 2 |
| Stage 4 blend/calibration rounds | 2 |
| Browser calls per run | 8; 4 per decision |
| Same-request retries | 1 |

The supervisor may lower limits when resource pressure is high. It may never raise them without an explicit run-budget amendment.

## 6. Agent roles and prompt requirements

### Stage agents

Every stage agent must output: observed evidence, uncertainty, proposed action, expected gain, cost, safety checks, and stop condition. It must not output private chain-of-thought or treat a narrative as authority.

### Supervisor prompt

> You are the Vixana Workflow Supervisor. Decide only from validated artifacts. Choose one action from the LoopDecision enum. Repeat only when there is a specific, testable hypothesis and remaining budget. Request research only for a bounded unresolved question. Never use holdout facts. Never accept browser claims, agent suggestions, or score improvements without deterministic validation. Stop for repair on any safety, manifest, leakage, dependency, or reproducibility failure.

### Research-gate prompt

> Identify whether the current decision has an external uncertainty that local evidence cannot resolve. If yes, create one redacted ResearchRequest with a precise question, allowed source scope, blocking flag, and timeout. If no, return `skipped` with the local evidence and proceed.

### Feature analyst prompt

> Inspect only canonical schema summaries, fold-safe training diagnostics, and OOF error slices. Propose at most three derivable feature hypotheses. For each, state lineage, leakage risk, expected mechanism, cost, and the ablation that would falsify it. Do not invent columns or fetch row-level data.

### Model strategist prompt

> Select a model family and structural branch based on data shape, types, cardinality, missingness, sample size, compute budget, and prior trial evidence. Do not recommend exhaustive testing. Specify the capability profile, conditional parameters, pilot budget, pruning signal, and promotion rule.

### HPO analyst prompt

> Analyze completed trials, learning curves, fold variance, parameter-boundary saturation, and failure classes. Recommend one bounded next branch or a stop. You may not change metric, folds, holdout, or package policy.

## 7. Implementation phases for Kudix

1. Add typed contracts: `StageReport`, `ResearchRequest`, `ResearchBrief`, `LoopDecision`, `BudgetLedger`.
2. Implement broker sanitization, query fan-out, source ranking, deduplication, caching, timeout, and redacted persistence.
3. Implement `WorkflowSupervisor` as a deterministic policy engine with append-only decisions.
4. Add stage adapters and reports; do not alter existing Stage 1/2 scoring semantics.
5. Add Stage 1 feature-loop gates and evidence-triggered research.
6. Add Stage 2 model-family routing, structural tuning, and internal bounded loops.
7. Add lazy Stage 3A/3B only behind validated `escalate_stage3`.
8. Add Stage 4 OOF ensemble/calibration gates and Stage 5 audit/export.
9. Add UI events for requester, query, URL, screenshot, sources, warnings, status, loop action, budget, and approval proposal.
10. Run deterministic QA fixtures first; run live Chromium smoke only after local fixtures pass.

## 8. Acceptance tests

- No browser call occurs without a valid `ResearchRequest`.
- Raw rows, holdout metrics, paths, secrets, and credentials are rejected by sanitization tests.
- Every brief has sources, evidence, status, and confidence; failed/blocked research invokes the documented fallback.
- Supervisor cannot repeat a stage beyond its budget or bypass a failed QA gate.
- Stage 3 imports and GPU allocation remain zero on successful Stage 2 runs.
- Feature proposals fail if not derivable or if fold leakage is detected.
- HPO proposals fail if parameters do not map to the installed adapter API.
- Holdout access is denied to all agents, broker requests, prompts, and loop decisions.
- Duplicate requests are coalesced; timeout and retry behavior is deterministic.
- Every loop is reproducible from its manifest, evidence IDs, prompt version, code commit, and dependency snapshot.
- Playwright verifies live panel state transitions; fixture tests do not require Google access.

## 9. Recommended rollout

Start with Stage 1 and Stage 2 because they run on every dataset and can improve accuracy without activating neural dependencies. Add the supervisor and broker before adding more models. Then implement lazy Stage 3. Add Stage 4 and Stage 5 audit/reporting last. Keep DeepEval, Promptfoo, and Playwright as QA sidecars; defer Langfuse/Phoenix until trace contracts are stable.

The governing loop is:

```text
measure → identify an actionable uncertainty → research (only if needed)
→ validate locally → run bounded experiment → compare OOF evidence
→ supervisor decides repeat/transition/escalate/stop → record everything
```

Never let “search more” become an infinite accuracy chase.

## 10. Stage-specific search playbooks

The supervisor should not ask the browser agent to “find ways to improve
accuracy.” It should emit one of these bounded requests:

| Stage | Search question shape | Local decision after research |
|---|---|---|
| 1 | “Which leakage-safe representation addresses this observed error or coverage gap?” | Derivability check → fold-local transform → OOF ablation |
| 2 | “Which installed model capability or conditional parameter addresses this measured failure pattern?” | Adapter/API validation → pilot trials → family-fair comparison |
| 3A | “Which transformer input representation is appropriate for these typed columns and missingness patterns?” | Fold-fitted recipe build → shape/vocabulary/mask tests → ablation |
| 3B | “Which architecture/training control addresses the observed learning-curve or underfitting pattern?” | Budgeted structural trials → ASHA/pruning → seed-stability test |
| 4 | “Which calibration, blend, or error-slice method is valid for these complementary OOF errors?” | OOF-only fitting → bootstrap/stability checks → promotion gate |
| 5 | “Which audit, serialization, serving, or monitoring control is required for this artifact?” | Manifest/package/export/load validation → immutable report |

Each request should generate at most three implementation hypotheses. A source
may support a hypothesis; it may not approve it. The local experiment must
record the hypothesis, expected mechanism, falsification condition, cost, and
result.

## 11. Supervisor state machine

The supervisor is a policy engine, not a free-running agent. The LLM may fill
an evidence summary, but the transition itself is deterministic.

```text
stage report
  → correctness gate
      ├─ fail → STOP_REPAIR
      └─ pass → plateau/coverage/budget gate
                    ├─ actionable feature gap → REQUEST_FEATURE_RESEARCH
                    ├─ unused valid branch → REPEAT_SAME_STAGE
                    ├─ stable Stage 2 plateau + neural hypothesis → ESCALATE_STAGE3
                    ├─ comparable OOF candidates → RUN_STAGE4
                    ├─ promoted candidate + QA pass → RUN_STAGE5
                    └─ otherwise → STOP_SUCCESS or STOP_BUDGET
```

Required guards:

- `STOP_REPAIR` dominates every accuracy action.
- A repeat must change a hypothesis, feature recipe, model branch, budget
  allocation, or unresolved uncertainty; repeating the same fingerprint is
  rejected.
- Research failure does not create a retry loop. The requester records the
  terminal status and follows its documented local fallback.
- Stage 3 cannot be entered from a crash, timeout, dependency problem, or
  incomplete Stage 2 search.
- Stage 4 cannot fit weights, thresholds, or calibration on the terminal
  holdout.
- Stage 5 is one-way: after terminal evaluation, no feature, HPO, ensemble, or
  supervisor loop may reopen development.

## 12. Evidence thresholds and budgets

Use configurable defaults, recorded in the run manifest rather than hidden in
prompts:

| Decision | Minimum evidence | Default cap |
|---|---|---:|
| More Stage 1 features | one repeated error slice or documented coverage gap | 3 feature rounds |
| More Stage 2 HPO | valid plateau/boundary signal and unspent branch budget | 60 trials total |
| Stage 3 escalation | budget-complete Stage 2, stable OOF plateau, named neural hypothesis | 2 recipe + 2 tuning rounds |
| More Stage 3 | valid representation gain or complementary-error hypothesis | 2 repeats |
| Stage 4 ensemble | identical-fold OOF predictions from at least two eligible candidates | 2 blend rounds |
| More research | new unresolved question or source conflict | 8 calls/run |

Suggested default stop values are not universal accuracy guarantees. For the
current 2,781-row binary dataset, use a minimum improvement and variance rule
from the locked QA configuration; do not let the agent invent those values.

## 13. Implementation contracts

Add these fields to the append-only artifacts already planned in Phase 0:

```python
class LoopDecision(TypedDict):
    action: Literal[
        "repeat_stage", "request_feature_research", "transition",
        "escalate_stage3", "run_stage4", "run_stage5",
        "stop_repair", "stop_success"
    ]
    source_stage: str
    target_stage: str | None
    reason_code: str
    evidence_ids: list[str]
    hypothesis_fingerprint: str | None
    expected_gain: float | None
    estimated_cost: dict[str, float]
    budget_after: dict[str, float]
    policy_version: str
```

The validator must reject a decision when the manifest hash, evidence IDs,
budget ledger, stage status, or hypothesis fingerprint is missing or stale.
Persist the decision before executing the next action, then link the child
stage report back to the decision ID.

## 14. Prompt blocks for Kudix

### Stage-report prompt

> Report only validated evidence from the current development run. Include the
> baseline and candidate OOF metrics, fold variance, error slices, search-space
> coverage, resource cost, new failure classes, and artifact IDs. State one
> uncertainty that can be tested next. Never include terminal-holdout values,
> raw rows, secrets, or unsupported claims.

### Supervisor prompt

> You are the Vixana Workflow Supervisor. Select exactly one allowed
> `LoopDecision` from validated artifacts. Research is justified only by a
> concrete unresolved question that local evidence cannot answer. Repeating a
> stage requires a changed, testable hypothesis and remaining budget. A QA,
> leakage, manifest, dependency, API, or reproducibility failure always means
> `stop_repair`. You cannot change the metric, folds, holdout policy, package
> registry, or promotion rules. Return evidence IDs and a falsifiable reason;
> do not provide private chain-of-thought.

### Research-gate prompt

> Decide whether one external fact is necessary for the current decision. If
> yes, create one redacted request with stage, question, allowed source tiers,
> maximum sources, timeout, and blocking status. If no, return `skipped` with
> the local evidence. Never send raw data, holdout information, file paths,
> credentials, or secrets.

### Feature-loop prompt

> Propose no more than three features derivable from the canonical view. For
> each, give lineage, mechanism, leakage risk, expected benefit, cost, and the
> exact fold-safe ablation that could reject it. Do not fetch or fabricate
> external row-level data. If no feature hypothesis is supported, recommend
> stopping or continuing model search instead.

## 15. Website registry and freshness policy

Keep source URLs in a versioned registry with `source_id`, stage scopes, source
tier, license, allowed extraction type, freshness window, and enabled status.
The browser agent may read public pages but cannot submit forms, log in,
download files, execute page JavaScript, or install packages.

Recommended source tiers:

1. Official API/library documentation and release notes.
2. Original papers, conference proceedings, and author-maintained repositories.
3. Benchmark/task repositories and dataset cards.
4. Secondary articles only as discovery pointers.

For HPO, the registry should prefer Optuna samplers/pruners and Ray Tune ASHA
documentation; both explicitly support early termination of weak trials. For
tracking and promotion, MLflow’s official registry and evaluation docs provide
versioning, lineage, aliases, and standardized evaluation artifacts. These
sources are references for implementation; the installed Vixana adapters and
QA contracts remain authoritative.

## 16. Build order and go/no-go gates

1. Finish Phase 0 correctness and bounded baseline.
2. Add `StageReport`, `LoopDecision`, `BudgetLedger`, and manifest linkage.
3. Implement the deterministic supervisor with fixture-based transitions.
4. Add the broker registry, cache, sanitization, source ranking, and local
   browser fixtures.
5. Wire Stage 1 and Stage 2 reports and evidence-triggered loops.
6. Add lazy Stage 3A/3B only behind the validated escalation gate.
7. Add Stage 4 OOF comparison and Stage 5 terminal audit.
8. Run live-browser and UI smoke tests only after deterministic tests pass.

Do not begin accuracy recovery experiments until the supervisor can prove:

- no loop can access terminal-holdout information;
- no invalid proposal can change the installed schema or adapter API;
- every repeat and transition is budgeted, reproducible, and linked to evidence;
- Stage 3 remains unloaded on ordinary successful Stage 2 runs;
- research failures fall back honestly without infinite retries;
- Stage 5 is terminal and cannot reopen development.

## 17. Ready-to-send instruction

> Implement the Vixana Research Broker and Workflow Supervisor from
> `Vixana_Stage_Research_and_Supervisor_Loops_Plan.md`. Preserve the existing
> Phase 0 safety work and dirty V5 state. Do not redesign scoring or start
> accuracy experiments yet. First add typed append-only stage reports, loop
> decisions, budget ledgers, manifest/evidence linkage, and deterministic
> transition validators. Then add the stage-specific source registry and
> bounded on-demand browser broker. Wire Stage 1 and Stage 2 first; keep Stage
> 3 lazy and trigger it only after a valid Stage 2 plateau plus a specific
> neural hypothesis. Add Stage 4 OOF ensemble gates and Stage 5 as a one-way
> terminal audit. Test every action, refusal, timeout, fallback, duplicate
> request, budget limit, and holdout-denial rule with local fixtures before any
> live-browser smoke test. Report commands, counts, findings, artifact paths,
> and a go/no-go decision.
