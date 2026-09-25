# Vixana V6.0 — approved architecture and implementation brief

Status: **FROZEN — architecture approved; implementation authorized; experiments pending.**

Brief version: `1.0.0`

Approval recorded: 2026-09-17

Implementation authorization recorded: 2026-09-17

This document consolidates the approved CPU-first architecture, the reconciled
ChatGPT/Claude review amendments, and the user's final four implementation locks.
It governs new Vixana V6.0 work. Architectural changes require explicit user
agreement and a new brief version; do not silently change the accepted design.

`VIXANA_V6_SPEC.md` is superseded as an implementation specification. Preserve it
as historical input, not as a second source of requirements. The historical
`docs/v6/` study is a different, closed experiment: do not reopen it, reset its
entitlements, or reuse its identity for Vixana V6.0.

## 1. Authorization and non-negotiable constraints

- Build a Vixana-owned engine, not a wrapper around another AutoML framework.
- **No AutoGluon dependency, import, wrapper, invocation, or benchmark execution.**
  Only a later explicit user instruction can reverse this restriction. A reviewer
  recommending an external baseline is not that authorization.
- Predictive learners train and predict on CPU. Reserve GPU capacity for local
  Ollama agents. No automatic cloud routing, model downloading, or GPU learner
  fallback.
- Default quality preset: approximately one hour per run. Initial scope is
  tabular binary classification, multiclass classification, and regression.
- Preserve V5 as the historical/control implementation. Do not rewrite it while
  constructing V6 or claim that an old test result verifies new V6 behavior.
- Gate 0 and implementation are authorized. Training, comparative experiments,
  benchmarks, live Ollama execution, commits, and pushes still require their
  separate authorizations described in this brief.

### Experiment guard

Implementation authorization permits building the machinery; it does not grant
permission to run training, comparative experiments, or benchmarks. Those require
separate explicit authorization with a declared scope and resource budget.

Enforce authorization at the execution boundary before fitting, training-worker
launch, or experiment dispatch. Unit-test or smoke-test naming is not an exemption
for real fitting. Real Ollama integration experiments also require authorization;
use scripted responses for ordinary orchestration tests. Static checks and mocked
tests must not secretly start training or contact a live model.

An intentional product run request can authorize its declared workload; agents
cannot expand that workload or mint their own experiment permission. Record the
authorization and effective limits. No existing benchmark is resumed implicitly.

## 2. Competitive strategy and architecture

Improve prediction quality through model-specific preprocessing, efficient search,
complete validation predictions, weighted ensembles, and bounded semantic feature
discovery. Auditing makes these mechanisms trustworthy; it does not establish
predictive superiority.

```text
Dataset + TaskSpec + immutable policies + execution authorization
                              |
                    Validate and partition
                              |
                 +------------+-------------+
                 |                          |
          CPU prediction engine       GPU / local Ollama
                 |                          |
          Model-specific views        Semantic analysis
                 |                          |
          Portfolio search            Typed feature proposals
                 |                          |
          Prediction store <----- CPU feature evaluation
                 |
          Frozen complete-pipeline shortlist
                 |
          Untouched one-shot Promotion
                 |
          Locked refit -> freeze artifact -> one-shot Terminal
                 |
          ModelBundle + explicit completion and evidence status
```

Create the isolated engine under `backend/automl/v6/`, not `backend.brain`.
The legacy brain initializer eagerly imports old agent infrastructure. Avoid
that import graph rather than copying it into the new engine.

Use a modular application with isolated worker processes, not distributed
microservices:

- Coordinator: scheduling, authorization, cancellation, resources, checkpoints.
- CPU workers: preprocessing, fitting, feature evaluation, prediction.
- Ollama adapter: local structured generation and explicit attempt outcomes.
- Evaluation authority: protected partitions, commitments, terminal access.

Deterministic learners, transforms, scoring, and selection must not import agent
or Ollama modules. The coordinator lazily activates the optional agent subsystem.
Agent-off runs must work without Ollama installed or available.

## 3. Contracts and the four implementation locks

### Completion states

Define the completion-state enum before implementing orchestration:

| State | Meaning |
|---|---|
| `COMPLETED` | The declared run policy and required finalization completed. |
| `COMPLETED_DEGRADED` | Required finalization completed, but a declared recovery reduced the intended work; record the reason. |
| `INCOMPLETE_FINALIZATION` | A usable intermediate artifact may exist, but required finalization or evaluation did not finish. |
| `CANCELLED` | The run was cancelled; record any preserved artifact and its evidence scope. |
| `FAILED` | The run could not satisfy its required execution contract. |

Track agent availability/outcome separately: disabled, available, unavailable,
or failed. Optional agent failure does not automatically imply run failure or
degraded completion. Record candidate failures, recovery reasons, completed work,
omitted work, and whether Promotion and Terminal actually occurred.

Reaching a planned search deadline is normal. It is not automatically degraded.
An unevaluated checkpoint must never appear to be a fully audited final result.

### Immutable, versioned policies

Define `SplitPolicy`, `ShortlistPolicy`, `ProbabilityPolicy`, `ResourcePolicy`,
`PromotionPolicy`, and `ProvenancePolicy` as immutable/versioned objects. Their
contents, including nested configuration, must not mutate after commitment.

Each policy has an identity, schema/version information, canonical serialized
content, and a digest in the run manifest. Keep changing measurements separate
from immutable policy configuration. Record any policy-authorized adaptation;
do not silently alter effective policy through environment changes mid-run.

### Legacy reuse decisions

Gate 0 assigns every considered legacy component exactly one reuse decision:

- `REUSE_AS_IS`
- `PORT_WITH_FIXES`
- `REIMPLEMENT`
- `DO_NOT_PORT`

Attach rationale, source location, callers/consumers, current test evidence,
known defects, dependency costs, and the verification needed for V6. A reuse
decision does not itself certify a capability as verified.

### Public contracts

- `TaskSpec` / `MetricSpec`: immutable task identity, target, classes, objective,
  reporting metric, direction, and split semantics. Never re-infer the task inside
  an adapter from target cardinality.
- `LearnerAdapter`: resource-aware fitting, prediction, persistence, and explicit
  availability. Never substitute another estimator under the same learner name.
- `FeatureProgram`: typed, validated transformation graph and grammar version.
- `PredictionBlock`: row/class alignment, fit provenance, completeness, and
  prediction/evaluation scope.
- `TrialOutcome`: scored, rejected, timed out, or failed; failures are not numbers.
- `AgentArtifact`: required typed provenance, execution status, model digest,
  prompt/response identities, attempt identity, completion reason, and usage.
- `ModelBundle`: fitted preprocessing, actual learners, weights, calibration,
  schema, policy identities, manifest, and prediction entrypoints.

## 4. CPU prediction engine

### Preprocessing and learners

Maintain distinct feature views:

- Native categorical handling for compatible tree learners.
- Fold-fitted encodings and bounded interactions for enhanced boosting.
- Imputation, scaling, and sparse encoding for linear learners.
- Explicit missingness indicators and deterministic datetime decomposition.

Cross-fit target encoding. Fit group statistics only on the authorized training
rows and replay that state. Missing fitted state or required input columns must
fail explicitly. Do not recompute statistics on validation data or silently pad
missing engineered features. Encoder-defined unseen-category handling remains
valid and must be explicit.

Initial learners: CatBoost, LightGBM, XGBoost, ExtraTrees, RandomForest,
HistGradientBoosting, and LogisticRegression/Ridge. Use a small, versioned
bootstrap portfolio of defaults and bounded complexity variants. Distinguish
native from enhanced-preprocessing configurations.

Do not require portfolio mining before V6 works. Later offline mining must use
development tasks disjoint from locked evaluation tasks and requires experiment
authorization. Do not automatically apply global PCA, polynomial expansion,
synthetic resampling, or dataset-name-specific rules.

TabPFN is an optional future CPU learner, not a V6.0 dependency. Admission requires
version/license/weight checks and measured CPU memory and prediction cost. Legacy
TabPFN-labelled results require actual backend provenance: the existing wrapper
can run another estimator as a fallback.

### Scheduling, predictions, and resources

- Produce an inexpensive valid incumbent before spending heavily on search.
- Screen cheaply, then promote configurations at compatible evaluation fidelity.
- Preserve useful predictive diversity; allow bounded local hyperparameter
  refinement after initial portfolio screening.
- Reserve the final 20% of the deadline budget for finalization and export.
- Store row IDs, class ordering, fold/training identities, and completeness masks.
  Incomplete predictions never receive invented values.
- Cache preprocessing by data, training membership, recipe, and fitted-state
  identity. Reuse completed work only when these identities match.
- Default hardware policy: one ML fitting worker, four CPU threads, and a 6 GiB
  worker-memory ceiling reduced when available memory requires it. Explicitly
  select CPU in every learner.
- Feature evaluation shares the ML CPU budget. Account for Ollama's CPU/RAM
  overhead; one concurrent LLM request does not make its cost zero.
- Preserve the last complete usable artifact on interruption, with the explicit
  completion/evidence status described above.
- Place runtime models, caches, logs, and temporary files in ignored per-run
  directories, never loose training folders at the repository root.

### Ensemble, calibration, and selection contracts

Implement Vixana-owned greedy weighted ensemble selection with replacement,
nonnegative normalized weights, and a best-individual-model comparison. Score
the averaged predictions directly, not the average of constituent scores.

Centralize uncertainty-aware, direction-aware shortlisting and final selection.
Require complete comparable candidates; preserve the no-agent incumbent and
consider uncertainty, predictive diversity, and complexity rather than naked
top-four Search scores. Freeze at most four distinct complete pipelines. The
one-standard-error rule is a regularization heuristic, not an equivalence test.
Do not ban legitimate optimizer mathematics such as all uses of `argmax`.

Include identity, temperature, and binary sigmoid calibration. For cross-fitted
diagnostics, the evaluated row must be excluded from relevant preprocessing,
base-model, ensemble-weight, and calibrator fitting. Merely splitting a global
OOF matrix does not prove that exclusion: its generating models may have seen
held-out labels. Track fit lineage and bound the additional work to shortlisted
candidates. If the budget is insufficient, omit the diagnostic/candidate or label
its actual scope; never relabel an in-sample score as cross-fitted evidence.

Search-selected recipes remain adaptively selected even when parameter fitting
is cross-fitted. Their Search scores are not independent performance evidence.

`ProbabilityPolicy` validates class order, finite values, range, and normalization
before any numerical protection. Invalid outputs fail explicitly. Record any
numerical floor and its activation frequency; use consistent prediction behavior
in evaluation and deployment. A universal `1e-6` floor is not an approved fix:
stronger smoothing changes the predictor and needs separate evaluation. Do not
claim calibration explains old losses without prediction-level evidence.

Multilayer stacking is deferred from V6.0. Reintroducing it requires evidence of
value and proper nested-evaluation safeguards, not dormant placeholder modules.

## 5. Protected evaluation and reproducibility

### Search -> Promotion -> Terminal

1. Search contains all adaptive model search, feature search, and agent feedback.
2. Freeze a small complete-pipeline shortlist and the comparison/refit policy.
3. Promotion evaluates that shortlist once on untouched data. Account for
   multiple comparisons and retain the no-agent incumbent when agent improvement
   is unresolved. Promotion results never feed back into adaptive Search.
4. Apply only the preregistered selected-recipe refit. Search plus Promotion may
   be released for that refit, but not for further recipe selection.
5. Freeze the actual final artifact, then evaluate it once on Terminal.

If refitting cannot finish, the declared recovery policy may retain the selected
pre-refit artifact; record what happened. Access to Terminal still requires the
actual artifact to be frozen and all required evaluation prerequisites to hold.

The initial versioned IID policy is 64% Search, 16% Promotion, 20% Terminal.
For benchmark tasks preserve the official Terminal split and split its supplied
training data 80/20 into Search/Promotion. These are initial policies, not claims
of statistical optimality. Group/temporal policies preserve their boundaries;
never silently replace them with random splitting.

Assess promotion support and precision. On insufficient evidence, return
`UNRESOLVED` and retain the incumbent. Do not reuse Search rows as independent
Promotion merely because the shortlist is now frozen. A later small-data nested
research protocol must repeat the entire adaptive search inside each outer
training split and requires separate authorization.

### Preregistration and power planning

Before protected access, commit task/data identity, policy digests, metrics,
comparison procedure, multiplicity handling, effect of interest, significance
level, power target, refit rules, and the variance source/assumptions used for
planning. Initial planning targets are alpha 0.05 and 80% power, with the
appropriate declared adjustment for multiple comparisons.

MDE is a power-planning quantity, not a substitute for a confidence interval or
significance test. An exact task-specific MDE is not generally known at intake
without variance information. Label estimates and their assumptions, or mark
them unavailable. Do not fabricate a precise value from row count alone.

Nadeau-Bengio correction applies to the relevant correlated-resampling design,
not universally to single-holdout comparisons. Use metric- and design-appropriate
methods. An observed difference exceeding MDE is not itself a significance test;
a difference below MDE establishes neither equivalence nor absence of benefit.
Do not remove difficult tasks from evaluation because their power is inadequate.

Reuse verified receipt, commitment, and one-shot machinery under new V6.0
identities. Do not claim hashes, signatures, or same-user processes provide
adversarial isolation from equally privileged processes.

### Execution and provenance policies

- Deadline mode is the approximately one-hour product default and is explicitly
  timing-dependent.
- Fixed-work mode fixes candidate/proposal budgets and integration order for
  controlled research. Record/replay model outputs when exact orchestration
  reproduction is required; seeds do not guarantee identical live LLM outputs.
- Model CV workers make no LLM calls. Each outer evaluation training split has
  its own isolated adaptive search; do not reuse label-informed programs across
  outer splits.
- Required typed provenance distinguishes deterministic computation, live model
  output, model cache, and model replay. A central `ProvenancePolicy` decides
  which origins/modes are admissible for the declared experiment.
- A failed agent call never becomes a successful proposal. Conversely, a blanket
  `require_live()` on every score-affecting operation is prohibited: legitimate
  deterministic, cached, and replayed computation must remain possible when the
  declared policy permits it. Never report replay as a fresh model call.

## 6. Bounded Ollama feature discovery

Use a semantic analyst and a feature proposer as logical roles sharing one local
model. Deterministic services validate and accept proposals. No per-fold councils,
LLM voting, or supervisor deliberation loops.

Inputs contain Search-only schema/semantic information, bounded examples where
permitted, error slices, residual diagnostics, and prior proposal outcomes.
Dataset text is untrusted data, not execution authority. LLM leakage suspicions
are advisory proposals, not authority to change task identity or drop columns.

Initial quality-mode ceilings, subject to separately authorized development
feasibility checks before production defaults are finalized:

- One semantic analysis; three proposal rounds of at most four programs each.
- Beam width three; at most two repair calls across the run.
- One concurrent local request; five minutes cumulative generation time.
- Feature evaluation at most 15% of the Search CPU budget.

These are ceilings, not promised achievable work. Fixed-work experiments commit
their work counts; deadline-mode admission follows the resource policy. Retain
the inspected local `qwen3:4b-q4_K_M` as the initial model choice, record its exact
digest, and disable thinking for structured proposals by default.

Extend the typed operator grammar with bounded composition: arithmetic, safe
ratios, logs, conditions, missingness, categorical crosses, and fitted statistics.
Bind canonical column identifiers and input types. Exclude target/protected-data
references, arbitrary imports, file access, and executable Python strings.
Version the grammar and explicitly define domain errors, including logarithms
of negative values. Grammar expressiveness remains an empirical question.

The adapter uses an explicit ordered ladder of model/thinking/budget attempts,
each with its own outcome and ledger entry. Success, cancellation, or exhausted
budgets can stop attempts; record skip reasons. Parse, schema, and length failures
do not trip the transport/service-availability breaker. Never silently retry an
unsupported schema as an equivalent unconstrained request.

Unavailable Ollama disables the optional path explicitly. It does not fabricate
a proposal or invalidate a valid CPU incumbent. Raw generated Python is outside
V6.0; a future code-versus-grammar experiment requires separate approval and a
real execution sandbox.

## 7. Development gates and required evidence

| Gate | Deliverable and acceptance boundary |
|---|---|
| 0 — Truth audit | Current architecture/caller/consumer inventory; source and test evidence; defect matrix; per-component reuse decisions; no training or benchmark resumption. |
| 1 — Contracts and isolated vertical slice | Immutable policies, typed outcomes/provenance, completion states, experiment guard, coordinator, one learner path, checkpoints, and API-to-export scripted tests. Real-fit verification remains pending authorization. |
| 2 — Competitive CPU engine | Feature views, bootstrap portfolio, scheduler, indexed predictions, central selection, weighted ensembles, calibration, and explicit fit-lineage checks. |
| 3 — Protected evaluation | Preregistration, shortlist commitments, one-shot Promotion, locked refit, artifact freeze, one-shot Terminal, versioned manifests and receipts. |
| 4 — Bounded agents | Typed feature grammar, scripted generation/fault tests, bounded CPU evaluation, and Ollama adapter. Live execution evidence requires separate authorization. |
| 5 — Migration | Explicit V6 dispatch, compatibility checks, evidence-backed maps, preserved V5 control, and documented rollback to V5. |
| 6 — Authorized experiments | Separately approved training, live-model studies, comparisons, and benchmarks under frozen scopes and budgets. |

Each gate records implementation, production caller, downstream consumer,
negative regression tests, integration evidence, commit/config identity, and
remaining verification gaps. Do not mark a capability verified solely because a
class exists or its unit test passes. When real-fit authorization is absent,
state that runtime verification is pending rather than bypassing the guard.

Build complete vertical paths, not a tree of empty stubs. Introduce an architecture
manifest and CI reachability report combining static analysis, dynamic adapter
registration, and runtime consumer traces. Dormant exceptions need an explicit
owner and reason; do not force the historical 21/92 census onto the new code.

Maintain a defect traceability matrix for all relevant S1/S2 legacy findings.
Every fitted operator receives an appropriate state-isolation/locality test.
Unary operators receive randomized replay tests, including constant, zero,
missing-heavy, and domain-edge inputs. Require exact replay where appropriate
and justified numerical tolerances elsewhere. Do not assert that cross-fitted
target-encoding `fit_transform()` equals inference `transform()`.

## 8. API, tests, and scientific claims

Add explicit `architecture_mode="v6_pipeline"` dispatch. Preserve existing V5 API
behavior; do not silently redirect it. Expose architecture/policy identity, stage,
completion status, separate agent status, resource usage, incumbent readiness,
and evaluation scope. Keep the existing UI; no redesign is required.

Required test coverage:

- Agent-off binary, multiclass, and regression paths.
- Metric direction, class order, row identity, and incomplete-prediction refusal.
- Fold-local preprocessing, target encoding, and fit lineage.
- Fit/save/load/predict equivalence when fitting is separately authorized.
- Shortlist freezing, protected-data isolation, and repeated-access refusal.
- Scripted invalid/truncated/schema-invalid/outage/repair agent outcomes.
- CPU-only learners, memory/time limits, cancellation, worker recovery, and
  checkpoint evidence scope.
- Policy immutability/digests, provenance admissibility, no learner substitution,
  and authorization refusal before work starts.

Keep fast static/mocked tests separate from actual training, live Ollama, and
benchmark suites. Record skipped or unexecuted verification honestly.

Engineering success means correct, auditable, reproducible within the declared
mode, bounded execution through intended production paths. Scientific success
means later experiments establish predictive benefit. Never merge these gates.

The primary scientific comparison is agent-off versus deterministic feature
search versus agent feature search, with matched declared budgets, verified
liveness, and independent outer evaluation. Report quality, uncertainty,
failures, runtime, memory, inference cost, and agent overhead, including null
results. Do not claim that the field has never measured LLM feature benefit.

Use the existing 19 datasets as historical regression cases, not an untouched
prospective evaluation suite. Keep portfolio-development and locked-evaluation
tasks disjoint. Any future approved external comparisons use isolated environments;
AutoGluon remains excluded under section 1. No guaranteed win counts, promotion
rates, or variance reductions are engineering acceptance criteria.

## 9. Research references and superseded proposals

These are methodological references, not runtime dependencies or authorization
to execute experiments:

- [Auto-sklearn 2.0](https://arxiv.org/abs/2007.04074),
  [FLAML](https://arxiv.org/abs/1911.04706), and
  [TabRepo](https://proceedings.mlr.press/v256/salinas24a.html): portfolios,
  resource-aware search, and reusable prediction evidence.
- [CAAFE](https://arxiv.org/abs/2305.03403),
  [OCTree](https://arxiv.org/abs/2406.08527),
  [LLM-FE](https://arxiv.org/abs/2503.14434), and
  [LATTEArena](https://arxiv.org/abs/2606.09004): semantic feature proposals and
  cost-aware search; no universal superiority claim is adopted.
- [Model-selection bias](https://www.jmlr.org/beta/papers/v11/cawley10a.html),
  [nested evaluation](https://scikit-learn.org/stable/auto_examples/model_selection/plot_nested_cross_validation_iris.html),
  and [calibration](https://scikit-learn.org/stable/modules/calibration.html):
  distinguish adaptive development from independent evidence.
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs):
  constrained responses still require validation and explicit failure handling.

Do not revive the old spec's empty module skeletons, mandatory stacking/neural
labs, generated-Python default, universal preprocessing chain, per-fold agent
councils, blanket argmax prohibition, special `car` selection rule, mandatory
portfolio mining, whole-run abort for optional agent failures, universal live-only
provenance rule, or unsupported calibration/benchmark-superiority claims.
