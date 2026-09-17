# Vixana — Enhanced Agent-First V-1 to V-8 Execution Plan

**Prepared:** 11 August 2026  
**Status:** approval-ready amendment to Claude Code's `Pasted markdown(20260811-171739).md` proposal  
**Purpose:** turn the corrected agent-first direction into a short, implementable route to a real agentic ML loop and fair pilot evidence without reopening the architecture.

## 0. Controlling decision

Vixana is a general-purpose, local-first, agent-led ML research system for difficult supervised tabular classification and regression.

Its product objective is fixed:

> Build an agent-first ML research system that can outperform strong non-agent baselines on difficult datasets under fair compute budgets, while producing trustworthy, reproducible, and independently verifiable evidence.

Agents are the operating brain. They interpret tasks, form hypotheses, choose experiments, diagnose observations, challenge conclusions, revise strategy, and coordinate the study. Deterministic services are their governed tools and the scientific authority boundary. They own data custody, splits, transformations, training, scoring, budgets, state transitions, protected evaluation, signing, and verification.

An agent-free path remains permanently, but only as:

- a deterministic control arm;
- a reproducibility harness;
- an infrastructure diagnostic;
- a fail-safe fallback.

It is not Vixana's intended product path.

This plan accepts Claude's V-series direction, incorporates the required amendments below, and authorizes no further architectural replan before V-6 unless a verified P0 contradiction makes the slice impossible.

## 1. Amendments incorporated

This version makes eight binding corrections to Claude's proposal:

1. The initial slice has six logical roles, adding a combined **Model and Experiment Strategist**. The slice must test agent reasoning across feature construction, model-family choice, experiment prioritization, diagnosis, and strategy revision—not feature generation alone.
2. Protected evaluation is moved out of V-4 and V-5. Those packages use development/OOF evidence only. All comparison arms are frozen before a single atomic protected comparison event in V-6.
3. `absolute_floor` is replaced by a metric-aware, direction-aware `ConfirmationCriterion` committed after development closure and before protected access.

   > ⛔ **CORRECTED 2026-08-15 — the commitment mechanism is the BENCHMARK MANIFEST, not custody.**
   > Derived: `CustodyBoundary.issue_authorization` takes
   > `immutable_lineage_digest=compute_artifact_digest(result)` — it **requires a result** and is
   > constitutionally a **post-result** mechanism. It could not commit a criterion before results
   > exist even if instructed to.
   >
   > The pre-result commitment device already exists and is the one confirmation reads:
   > `write_immutable_manifest` at `v5_pipeline.py:489`, using `x`-mode atomic creation with a
   > fail-closed pre-check, with `criterion_ref` inside `compute_manifest_hash` so a
   > post-commitment swap invalidates the manifest. Line 489 precedes the first model fitting
   > (`S1↔S2 LOOP 1`, line 580) by the entire search phase, and confirmation reads the criterion
   > back at line 1396.
   >
   > **So §5's requirement — the floor is committed before results exist — is already satisfied,
   > by a different mechanism than this plan named.** Same class of error as the plan's V-1 gate
   > figure: **a design ruling describing the mechanism it expected rather than the one that
   > exists.** The requirement stands; the named mechanism was wrong.
   >
   > What is genuinely absent is a **producer**: nothing constructs a `ConfirmationCriterion` on
   > the governed path. See `docs/TICKET-B1-confirmation-cannot-rule.md`.
4. V-6 uses four arms: deterministic Vixana policy, consolidated single agent, full agent team, and a strong external AutoML baseline.
5. Generality means one engine and one command schema, not zero run-specific configuration. Every run must carry an explicit `StudyRequest`/`TaskEnvelope`; the target is never silently guessed.
6. V-2 implements only the smallest bounded retrieval and evidence discipline required by the slice. It cannot become a retrieval-platform project.
7. Until V-8, runtime scientific actions are restricted to allowlisted deterministic tools and transformations. V-4/V-5 are prototype development evidence. V-6 requires a minimum isolated protected scorer before any confirmation access; V-8 completes the authority and code-execution boundary.
8. Package gates are change-aware across prompts, schemas, policies, contracts, retrieval, and runtime—not keyed only to `backend/` changes.

Two datasets and limited seeds produce pilot evidence only. They cannot prove the agent hypothesis universally.

## 2. Execution rules

### 2.1 Think first, then implement one finite package

Each V-package follows:

1. read-only reconnaissance;
2. exact pre-commitment of scope, touched contracts, tests, and acceptance evidence;
3. one focused red/attack case;
4. implementation by the authorized implementer;
5. independent re-derivation from repository bytes and test output;
6. gate decision: `PASS`, `FAIL`, or `INCOMPLETE`.

Claude Code remains read-only while planning and reviewing unless the owner explicitly authorizes Claude to edit. If implementation is dispatched to Codex, Claude supplies a finite package specification and later audits the resulting diff and evidence.

### 2.2 Depth limit

- One critique/repair cycle is the default.
- A second repair requires a genuinely new observation and supervisor approval.
- A newly found non-blocking defect becomes a ticket with severity, evidence, owner, and trigger; it does not recursively expand the current package.
- Only a P0 contradiction that invalidates the package's acceptance claim may stop the V-number.
- Approximate registry or reference counts are forbidden in gates. Derive exact counts mechanically.

### 2.3 No unsafe generative execution before V-8

Before V-8, agents may invoke only:

- registered, typed, allowlisted tool calls;
- registered model families and legal parameter schemas;
- allowlisted feature-transform primitives or a declarative transform DSL;
- deterministic scoring, diagnostics, and artifact services.

Agent-generated Python, shell, SQL, package installation, arbitrary imports, dynamic `eval`/`exec`, unrestricted file access, network access, and secret access are prohibited. A proposed new capability must be implemented and reviewed as an ordinary repository change; it is not executed directly from model output.

## 3. V-0 — bounded preflight, not a new work package

Before V-1, Claude performs one read-only preflight. It must finish in one session and may not become another audit campaign.

### Required checks

- Record branch, HEAD, worktree state, remote URL, Python/runtime versions, and verified hardware.
- Re-run the current focused conformance and contract tests.
- Record the exact current conformance-registry counts by category.
- Derive all production references to `target_metric` by AST or another syntax-aware method; do not trust the previously reported count of four.
- Re-derive importers of `agent_kernel.py` and `hardcore_controller.py`.
- Confirm the current fields of `Proposal`, `TaskEnvelope`, `AgentProfile`, `AgentDecision`, and `EvidenceBundle`.
- Confirm that `Observation` and `VerifierResult` are absent or locate their real definitions.
- Verify the mock brain and `BaseStageAgent.__init__(brain)` injection seam.
- Probe availability and versions of the candidate external baseline, model libraries, and test tooling. Do not install anything.
- Record the existing test baseline: collected, passed, failed, skipped, xfailed, duration, and known unrelated failures.

### Output and gate

Produce a compact `V0_RECON_REPORT.md` containing facts, commands, outputs/digests, and discrepancies from this plan.

V-0 passes when the repository map is exact enough to scope V-1. Discrepancies update implementation details; they do not reopen the product architecture.

## 4. Repository disposition

The following disposition is provisional until V-0 re-derives it.

### 4.1 Preserve

| Asset | Agent-first role |
|---|---|
| WP0 contract pack and validator | Normative and runtime conformance boundary |
| WP1 canonical identity and signing | Provenance for decisions, prompts, evidence, and bundles |
| WP2 content-hash partition custody | Scientific data-authority boundary |
| WP3 state machine and confirmation-before-terminal rule | One-shot protected-evaluation guarantee |
| Stage 0 `IntakeFinding` pattern | Typed, loud, non-silent failure pattern |
| `Proposal` and `TaskEnvelope` | Existing spine contracts, amended only where the controlling spec requires |
| Conformance registry | Exact executable gap ledger |
| Deterministic mock brain | Permanent reproducibility adapter and harness |
| Brain injection seam | Adapter boundary for mock, local, and later provider models |
| Existing attack/audit files | Change-aware package instruments |

### 4.2 Refactor in scope

| Asset | Required action |
|---|---|
| `AgentProfile` | Add authority, evidence visibility, tool allow/deny, verifier, fallback, prompt digest, and capability fields |
| `AgentDecision` | Reconcile to one authoritative schema and reference verifier results by ID |
| `Observation` | Create before any new caller can normalize untyped dictionaries into a de facto contract |
| `VerifierResult` | Create as an immutable critic/verifier verdict routed directly to the supervisor |
| `EvidenceBundle` | Add retrieval trace, contradictions, missing evidence, visibility/protection facts, and boundedness metadata |
| `hardcore_controller.py` | Harvest only H0-H4 budget concepts and any useful pure verifier logic; do not preserve unreachable orchestration for its own sake |
| `agent_kernel.py` | Do not extend the superseded path. Retire it only after V-3 proves the replacement and exact importer checks allow deletion |
| `target_metric` | Convert to advisory metadata and remove every use as protected acceptance authority |

### 4.3 Defer

Existing non-blocking tickets stay visible and retain owners. Deferral is not resolution. However, any ticket that directly blocks a V-package gate is promoted into that package; any ticket fully discharged by a V-package is closed with evidence.

Do not retain contradictory classifications such as both “deferred” and “required by V-3.” V-0 must reconcile T-049/T-050 and similar overlaps.

## 5. Smallest credible agentic vertical slice

The slice is:

> One explicit study request, one agent supervisor, five bounded specialist/critic roles, governed deterministic tools, iterative OOF-based development, a frozen development finalist, and an offline-verifiable development bundle.

The first protected comparison occurs later in V-6 after every arm is frozen.

### 5.1 Six logical roles

| Role | Main responsibility | Forbidden authority |
|---|---|---|
| Workflow Supervisor | Assign next bounded task, allocate budgets, choose continue/stop/escalate, route critic results | Calculate metrics, access protected data, commit state, select protected outcomes |
| Data and Split-Risk Agent | Interpret schema evidence; propose semantic roles, identity/leakage hypotheses, and split risks | Modify data, commit rows/splits, silently choose target |
| Framing Agent | Propose task type, metric, validation policy, uncertainty assumptions, and later a `ConfirmationCriterion` | Commit study manifest, criterion, folds, or protected outcome |
| Feature Scientist | Propose typed, fold-safe semantic/statistical transform hypotheses with falsification tests | Fit, score, execute arbitrary code, see protected results |
| Model and Experiment Strategist | Choose a bounded model portfolio; prioritize experiments; propose legal search spaces; diagnose trial/residual evidence; revise or stop strategy | Run unregistered models, invent parameters, score, promote, or exceed budget |
| Independent Critic | Attack leakage, invalid framing, weak evidence, overfitting, capability mismatch, and unsupported conclusions | Mutate the proposal, execute the experiment, self-route through the criticized agent |

Several roles may use one local model sequentially. Logical separation is enforced through distinct role profiles, prompts, evidence scopes, output schemas, and context resets. Before V-8 this is logical isolation, not a claim of process-level independence.

### 5.2 Role outputs

- Data Agent → `DatasetInterpretationProposal` and `SplitRiskFinding[]`.
- Framing Agent → `StudyFramingProposal` and, at development closure, `ConfirmationCriterionProposal`.
- Feature Scientist → `FeatureCandidate[]` with semantic requirements, transform graph, leakage risks, expected observation, cost, and falsification test.
- Model/Experiment Strategist → `PortfolioProposal`, `ExperimentPlan`, and `StrategyRevision`.
- Critic → `VerifierResult` only.
- Supervisor → `SupervisorDecision` with one finite next action.

No free-text response can drive execution. Narrative may explain a typed record, but the validated typed fields are authoritative.

### 5.3 Tool set for the slice

Minimum governed capabilities:

- `profile_dataset`
- `validate_task_and_metric`
- `detect_identity_group_time_risks`
- `propose_split`, with custody alone allowed to commit
- `validate_feature_candidate`
- `fit_transform_oof`
- `model_capability_query`
- `validate_experiment_plan`
- `run_oof_experiment`
- `score_oof`
- `residual_and_slice_report`
- `leakage_probe`
- `budget_query`
- `freeze_development_candidate`
- `build_development_bundle`

Each tool declares schema versions, side effects, authority requirements, timeout, resource accounting, error codes, and emitted evidence. Unauthorized calls return a typed refusal observation and verifier finding; they do not disappear as generic exceptions.

## 6. Typed state and handoff contracts

### 6.1 Shared state

`StudyState` is a collection of digest-bound records, not a mutable conversation blob:

```text
StudyState
  TaskEnvelope
  StudyManifest
  EvidenceBundle
  Proposal[]
  Observation[]
  VerifierResult[]
  AgentDecision[]
  SupervisorDecision[]
  ExperimentLedger
  BudgetLedger
  DevelopmentCandidateSet
  ConfirmationCriterion
  ProtectedEventReceipt[]
```

Every record binds:

- study digest;
- stage and state version;
- parent decision/task;
- schema ID and version;
- producer role/tool and version;
- content digest;
- visibility class;
- creation event ID.

### 6.2 Minimum contract requirements

#### `Observation`

Required fields:

- observation ID;
- tool-call ID and tool/version;
- request digest;
- outcome: `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `REFUSED`, or `CANCELLED`;
- typed payload reference or error code;
- evidence IDs;
- declared side effects;
- start/end logical timestamps;
- resource usage;
- retryability;
- schema version and digest.

#### `VerifierResult`

Required fields:

- verifier-result ID;
- subject ID and digest;
- verifier ID/version;
- verdict: `PASS`, `FAIL`, `INCOMPLETE`, or `ABSTAIN`;
- controlled reason code;
- structured findings with severity;
- evidence IDs;
- missing evidence;
- optional bounded repair request;
- schema version and digest.

The critic emits this directly to the supervisor/evidence ledger. The criticized agent cannot edit, summarize away, or suppress it.

#### `AgentProfile`

Must include:

- stable agent and role versions;
- bounded purpose;
- allowed input schemas and evidence classes;
- allowed and forbidden tools;
- output schema;
- advisory/command-proposal authority scope;
- H0-H4 reasoning budget policy;
- verifier set;
- fallback/abstain route;
- stop conditions;
- prompt digest;
- model capability requirement.

#### `AgentDecision`

Must include:

- considered proposal IDs;
- selected finite action or abstention;
- evidence IDs;
- `verifier_result_ids` as references;
- uncertainty;
- controlled reason code;
- next-task seed;
- memory candidates;
- schema version and digest.

Embedding mutable verifier bodies inside decisions is prohibited.

### 6.3 Handoff sequence

1. Supervisor issues `TaskEnvelope` plus bounded `EvidenceBundle`.
2. Specialist emits typed proposal and tool requests.
3. Policy/schema guard validates authority and request.
4. Deterministic tool emits immutable `Observation`.
5. Specialist may revise once only when that new observation justifies it.
6. Critic receives the proposal, observations, and independent evidence view.
7. Critic sends `VerifierResult` directly to supervisor.
8. Specialist sends `AgentDecision`.
9. Supervisor accepts, rejects, requests one repair, escalates, or stops.
10. Ledger records the guarded result; validated memory candidates are promoted separately.

Long agent transcripts are never the handoff.

## 7. Prompts and context

### 7.1 Prompt stack

Every role prompt is composed from:

1. global constitution;
2. role contract;
3. explicit study contract;
4. current task envelope;
5. bounded evidence bundle;
6. permitted tool schemas;
7. exact output schema.

Prompts require evidence IDs, falsifiable hypotheses, expected observations, stop conditions, uncertainty, and legal abstention. They prohibit invented facts, direct protected actions, and untyped executable instructions.

### 7.2 Correct generality rule

Static prompt templates and role-contract source must not contain fixture-specific:

- column names;
- filenames or paths;
- row counts;
- class labels;
- target names;
- score thresholds;
- competition-specific tricks.

Dynamic rendered context may contain actual dataset column names because agents must reason about the current study. Those values are allowed only when they:

- originate from the committed `StudyManifest` or a cited `EvidenceBundle`;
- are encoded as data, not instructions;
- retain provenance and visibility labels;
- cannot alter the constitution, role contract, tools, or output schema.

A static-template linter checks forbidden fixture tokens. A separate rendered-context test checks provenance and prompt-injection containment. Rejecting every rendered column name would make the Data and Feature roles unusable and is not the intended rule.

### 7.3 Minimal V-2 retrieval

V-2 provides:

- deterministic metadata filters;
- bounded lexical ranking; BM25 only if already available or justified without widening the package;
- explicit maximum items and token/byte budget;
- visibility-class filtering;
- exact stale/superseded handling;
- a small explicit contradiction set;
- protected-field denial recorded in `missing_evidence`;
- a replayable retrieval trace.

It does not add embeddings, a general knowledge graph, autonomous memory synthesis, elaborate contradiction inference, or a large retrieval benchmark. Those wait until connected evidence demonstrates need.

## 8. Explicit study envelope

The same engine and command schema must run every study. The run values are necessarily dataset-specific.

Minimum `StudyRequest`/`TaskEnvelope` fields:

- dataset artifact reference and digest;
- target column, explicitly provided;
- prediction unit/objective;
- task type or explicit `AUTO_WITH_VALIDATION`;
- primary metric and constraints;
- positive class/cost semantics when relevant;
- optional group key, time key, and ordering semantics, explicitly null when absent;
- protected-partition policy;
- development validation policy;
- resource budget;
- allowed capability profile;
- reproducibility seeds;
- privacy/export policy.

Vixana must never silently guess the target. Ambiguous group/time/prediction semantics fail to a clarification or `INCOMPLETE` state. Task-type inference may be proposed, but deterministic validation and the committed manifest decide it.

“Same command on two datasets” means the same executable and schema with two explicit run manifests—not the same literal target, metric, or split settings.

## 9. Confirmation and protected-evaluation design

### 9.1 `ConfirmationCriterion`

Replace `absolute_floor` with a committed object containing at least:

- criterion ID and schema version;
- study digest;
- metric ID/version and parameters;
- direction: `MAXIMIZE` or `MINIMIZE`;
- comparison mode: `ABSOLUTE`, `BASELINE_RELATIVE`, or `NONINFERIORITY`;
- threshold/delta value;
- baseline artifact digest when relative;
- uncertainty method, confidence level, and margin;
- aggregation and slice policy;
- derivation method and evidence IDs;
- development-closure receipt;
- committed-by custodian identity;
- commitment digest.

The Framing Agent proposes the criterion. Deterministic policy validates metric compatibility, direction, values, baseline binding, and uncertainty rules. Custody commits it.

It must be committed:

1. after development evidence is complete enough to derive a scientifically meaningful criterion;
2. after all candidates in the comparison cohort are frozen;
3. before any protected label, score, prediction, or outcome is accessed.

`target_metric` may remain only as advisory UI/planning metadata. It cannot determine confirmation, promotion, or terminal eligibility.

### 9.2 Correct sequence

```text
Development data only
  -> run all arms under committed budgets
  -> close experiment pools
  -> freeze every finalist and recipe
  -> freeze comparison cohort and evaluation order
  -> commit ConfirmationCriterion per study
  -> authorize one protected comparison transaction
  -> score every frozen arm atomically
  -> release the permitted aggregate report only after all arms finish
  -> consume entitlement
```

V-4 and V-5 cannot inspect or consume confirmation data. They produce OOF/development evidence only.

If any historical study has already consumed confirmation or terminal entitlement, V-6 must register a fresh benchmark study and fresh protected-event commitment. It may not reset, recreate, or reuse the historical event merely to make the comparison possible.

### 9.3 Minimum isolation before V-6

Before V-6 touches protected data, the protected scorer/custodian must run outside the agent/main orchestration process with:

- protected labels unavailable to agents and ordinary tools;
- one request schema accepting only frozen artifact digests and cohort receipt;
- atomic entitlement consumption;
- aggregate-only response;
- no raw protected predictions or row-level results returned;
- separate signing/receipt key access;
- denial tests for unauthorized paths;
- crash/idempotency tests.

This is the minimum scientific firewall needed for V-6. V-8 later hardens the complete authority, IPC, mount, secret, and generated-code boundary.

## 10. Fair comparison design

### 10.1 Four required arms

| Arm | Description | Tools/data/budget |
|---|---|---|
| A — Deterministic Vixana policy | Fixed, versioned policy choosing from the Vixana tool set with zero generative calls | Same Vixana deterministic capabilities and experiment budget as C |
| B — Consolidated single agent | One generative planner performs data/framing/feature/model strategy through the same typed gateway; deterministic validators remain, but there is no separate generative critic | Same Vixana capabilities and total budget as C |
| C — Full agent team | The six-role slice in this plan | Same Vixana capabilities and total budget as A/B |
| D — External AutoML | AutoGluon preferred, or one preregistered strong available alternative if capability probing rejects it | Same development data, metric, hardware class, and primary wall-clock cap |

The mock brain is the deterministic adapter used to test orchestration and may drive Arm A, but Arm A is fair only if its policy has access to the same deterministic Vixana capability set and equivalent experiment budget. A 24-line mock that merely returns canned answers is a reproducibility fixture, not automatically an ML baseline.

### 10.2 Budget commitment

Before any arm runs, commit:

- input dataset and development/protected partition digests;
- metric;
- primary wall-clock cap;
- CPU/GPU concurrency and hardware;
- maximum experiment/trial count;
- memory limit;
- preprocessing inclusion rules;
- cache/warm-start policy;
- random-seed schedule;
- timeout/failure policy;
- whether LLM inference time counts—it must count in Arm C's wall clock;
- allowed model families/capabilities for A/B/C;
- external-baseline preset and version for D.

Primary fairness uses equal wall-clock and data access. Secondary reporting includes CPU time, GPU time, peak RAM, trials, model calls, tokens, and failures. Every arm runs in an isolated evidence namespace and cannot see another arm's results before freeze.

### 10.3 Comparison cohort

For each dataset, create one `ComparisonCohort` binding:

- the four arm IDs;
- finalist artifact digests;
- development-closure receipts;
- budgets and resource receipts;
- metric and criterion;
- protected partition commitment;
- evaluation order/policy;
- cohort digest.

The protected evaluator scores the entire frozen cohort in one transaction. Partial arm results are not released mid-event. A failed arm remains in the report; it is not silently dropped.

## 11. Ordered V-series

### V-1 — Complete the spine contracts

**Scope**

- Implement/reconcile `Observation`, `VerifierResult`, `AgentProfile`, and `AgentDecision`.
- Add canonical serialization, schema versions, content digests, and ID/reference validation.
- Replace untyped dictionaries at the kernel positions with typed records.
- Preserve API compatibility only through explicit adapters with removal tickets; do not permit dual authoritative schemas.

**Required tests**

- schema round-trip and canonicalization;
- invalid enum/missing field rejection;
- digest mutation detection;
- stale/incompatible schema rejection;
- verifier-result reference integrity;
- unauthorized tool profile rejection;
- no untyped mapping crosses the new kernel boundary.

**Gate**

- Every V-1-scoped conformance entry is closed exactly.
- Global registry counts are reported exactly; no forced target such as “approximately 13.”
- T-043/T-045/T-046/T-047 close only if their own acceptance clauses are actually met.
- No new unexpected test failure relative to V-0.

### V-2 — Bounded evidence bundle and context retrieval

**Scope**

- Complete `EvidenceBundle` fields required by the controlling spec.
- Implement the minimal retrieval behavior in Section 7.3.
- Add visibility classes, protected denial, replayable trace, stale/superseded selection, contradictions, and missing-evidence reporting.
- Enforce context size limits.

**Required tests**

- protected evidence request yields typed denial and `missing_evidence`;
- proposal-visible memory cannot retrieve confirmation/terminal content;
- deterministic repeat returns the same ordered bundle;
- stale evidence is rejected or explicitly audit-scoped;
- contradictory records remain visible as contradiction, not silently overwritten;
- malicious dataset text cannot alter prompt constitution/tool schemas;
- whole-run prompt construction fails.

**Gate**

- Every V-2-scoped conformance entry closes exactly.
- Retrieval is bounded and replayable.
- No embeddings or platform expansion unless a failing slice test proves necessity.

### V-3 — Supervisor, mock loop, and control harness

**Scope**

- Implement finite supervisor actions and state guards.
- Harvest H0-H4 budgets without preserving superseded orchestration.
- Add one-critique default, stop/abstain/escalation, deduplication, timeout, cancellation, and fallback.
- Run the universal loop with the mock brain.
- Define Arm A's deterministic policy and Arm B's consolidated-agent profile so the comparison harness exists before model work.

**Required tests**

- legal and illegal state/action transitions;
- budget exhaustion and honest stop;
- critic fail/incomplete routing directly to supervisor;
- one repair maximum without new evidence;
- timeout/cancel/orphan behavior;
- deterministic logical clock and seeded IDs;
- same inputs produce byte-identical canonical content/digests, excluding explicitly non-canonical transport timestamps.

**Gate**

- A complete zero-generative loop executes through proposal, tool observation, verification, decision, and stop.
- The mock adapter remains a permanent regression fixture.
- Arm A is documented as a fair deterministic policy, not merely a canned brain.
- Superseded kernel/controller code is removed only after exact import and behavior checks.

### V-4 — Connected agentic development slice on the classification fixture

**Scope**

- Connect the verified local model through the existing adapter seam.
- Implement all six roles and their prompt/profile contracts.
- Add an explicit lock between LLM inference and ML/GPU work; one generative model resident at a time.
- Execute data interpretation, framing, feature hypotheses, model portfolio choice, prioritized OOF experiments, critic review, diagnosis, revision, and deterministic development closure.
- Use only allowlisted transforms and registered models.
- Convert `target_metric` to advisory metadata and remove all authoritative uses.

**Output**

One command produces a `DevelopmentBundle` containing:

- manifest and task envelope;
- prompt/model/tool/schema digests;
- decision/handoff graph;
- all experiments including failures;
- OOF metrics and uncertainty;
- frozen development candidate;
- rejected proposals and verifier findings;
- budget/resource ledger;
- limitations and proof that no protected event occurred.

**Gate**

- The six-role team materially controls at least one feature decision and one model/experiment decision.
- Critic or deterministic validators reject at least seeded invalid cases.
- No protected labels/results are accessed.
- The bundle verifies offline.
- This is the first connected agentic development milestone, not a production or protected-performance claim.

### V-5 — Same engine on an unfamiliar regression study

**Scope**

- Add a substantially different regression dataset/study.
- Supply a new explicit run manifest: target, objective, metric/direction, group/time semantics, and budget.
- Run the same executable, schemas, kernel, and role contracts without code changes.
- Fix only genuine generality defects or missing registered capabilities.

**Required adversarial fixtures**

- lower-is-better metric;
- continuous target with outliers;
- changed row count and feature types;
- irrelevant identifier;
- group or time field where random split is invalid;
- no-signal/weak-signal stop case.

**Gate**

- Same command schema completes development runs for classification and regression.
- No fixture-specific static prompt tokens.
- Dataset-specific values appear only through committed manifests/evidence.
- Any break list is classified as engine defect, explicit unsupported capability, or bad study configuration. “No code change” is the acceptance target; if it fails, V-5 stays open until blocking generality defects are fixed.
- Still no protected access.

### V-6 — Fair pilot comparison and first protected evidence

**Prerequisites**

- V-4/V-5 development paths pass.
- Four arms are implemented and preregistered.
- Minimum isolated protected scorer in Section 9.3 passes negative tests.
- All arm budgets, candidates, cohorts, criteria, and evaluation rules are frozen.
- Each dataset has a fresh registered benchmark study whose protected comparison entitlement is unconsumed.

**Execution**

1. Run A/B/C/D on development data for both studies under the committed budget.
2. Close all experiment pools.
3. Freeze every finalist and build cohort receipts.
4. Framing Agent proposes metric-aware criteria; policy validates; custodian commits.
5. Perform one atomic protected comparison event per study.
6. Produce aggregate arm scores, uncertainty, deltas, failures, and receipts only after the cohort completes.

**Gate**

- Four-arm comparison table exists for both datasets.
- Data, metric, partition, and budget fairness are evidenced.
- No arm was adapted using protected results.
- The full agent team is evaluated as a system, not only the Feature Scientist.
- Results are labeled a two-dataset pilot.
- A loss does not identify which role failed; it triggers V-7 diagnosis.
- No universal “agent hypothesis true/false” claim is permitted.
- V-6 stops at the preregistered confirmation comparison. It does not use those scores to revise candidates or select a new terminal artifact.

### V-7 — Role and mechanism ablation

**Scope**

- Remove or consolidate one role/mechanism at a time.
- Use development OOF/repeated-CV evidence on the existing studies; do not reuse consumed protected confirmation.
- At minimum ablate: Data Agent, Framing Agent, Feature Scientist, Model/Experiment Strategist, independent Critic, memory/retrieval, and multi-role separation versus the consolidated agent.
- Keep total budget and deterministic tool access constant.

**Measurements**

- OOF performance delta;
- valid experiment yield;
- performance per experiment and wall-clock;
- leakage/invalid-proposal rejection;
- experiment-selection quality;
- abstention and failure behavior;
- reproducibility;
- role cost.

**Gate**

- A per-role/mechanism pilot contribution table is produced.
- Null/negative pilot results create a bounded redesign, consolidation, or deactivation proposal.
- No role is permanently removed based on two datasets and one protected event alone.
- Stronger marginal claims require fresh preregistered studies or fresh protected partitions.

### V-8 — Full process and authority isolation

**Scope**

- Separate agent reasoning, tool execution, protected custody/scoring, signing, and any future code lab into least-privilege processes.
- Protect authorization creation, signing keys, protected labels, predictions, mounts, environment secrets, IPC, and network.
- Replace in-process convention with capability/identity checks rooted outside the agent process.
- Add crash recovery, replay/idempotency, tamper evidence, resource limits, orphan cleanup, and denial logging.
- If runtime-generated code is later enabled, run it unprivileged, networkless, secretless, with strict read-only inputs, write-only output staging, syscall/resource limits, and typed result extraction.

**Negative tests**

- in-process caller cannot mint authorization or sign payload;
- agent cannot read protected files, environment secrets, or raw scorer output;
- unauthorized IPC and mount traversal fail;
- replay/change attacks fail;
- crash after reservation cannot create a second outcome;
- tool/agent cannot self-certify;
- protected results cannot enter development retrieval/memory.

**Gate**

- A2/C2b and related authority-boundary gaps close with executable evidence.
- V-4/V-5 remain prototype development evidence; V-6 remains valid only to the minimum protected-scoring claim it actually enforced.
- Run a fresh connected governed study after isolation before claiming production-grade end-to-end governance or terminal acceptance.

## 12. Change-aware gate matrix

| Change class | Mandatory gates |
|---|---|
| Schema/contract/canonicalization | schema validation, round-trip, digest, compatibility/migration, negative vectors, conformance registry |
| Prompt/role profile/model adapter | prompt digest, static generality linter, rendered-context provenance/injection tests, role fixtures, schema output, tool legality, abstention |
| Authority/tool policy | allow/deny matrix, negative capabilities, state guards, side-effect evidence |
| Retrieval/memory | visibility, protected denial, boundedness, determinism, stale/supersession, contradiction, injection |
| Runtime/orchestrator | focused runtime tests, state/budget/cancel/orphan tests, full backend gate at V-3/V-4/V-6/V-8 |
| Data/split/metric | row identity, leakage/overlap, fold locality, metric direction, uncertainty, classification and regression fixtures |
| Protected evaluator | entitlement, atomic cohort, idempotency, crash recovery, aggregate-only return, secret/label denial |
| Packaging/export | connected digests, offline verification, mutation detection, limitation/claim ceiling |

The expensive full gate runs at defined integration milestones and when a change can affect those surfaces. Package-local focused gates run every time. Prompt, schema, and authority changes cannot bypass testing merely because `backend/` did not change.

## 13. Measurement

Every comparison reports:

- development OOF score and uncertainty;
- one-shot protected confirmation score where authorized;
- delta to deterministic Vixana policy;
- delta to consolidated single agent;
- delta to external AutoML;
- performance gain per experiment;
- performance per wall-clock, CPU/GPU time, and peak RAM;
- valid/useful experiment yield;
- invalid proposals rejected by critic and by deterministic validator, separately;
- failure/timeout/refusal counts without survivor deletion;
- reproducibility and bundle verification;
- model calls, tokens, latency, and role cost;
- cross-dataset consistency;
- role/mechanism marginal effects from V-7.

“Experiment selection quality” must use a preregistered threshold and metric direction; it cannot be defined after observing the results.

## 14. Claim ceilings

After V-4:

> A connected six-role agentic development loop ran on one classification fixture using OOF evidence and produced a verifiable development bundle.

After V-5:

> The same engine and command schema completed pilot development studies for classification and regression with explicit per-study manifests.

After V-6:

> Under the stated datasets, hardware, versions, seeds, and budgets, the four preregistered arms produced the reported one-shot protected pilot comparison.

After V-7:

> Development ablations provide preliminary evidence about role/mechanism contribution; they are not universal causal conclusions.

After V-8 and a fresh governed run:

> The tested deployment profile enforced the demonstrated agent/tool/custody authority boundaries and produced a connected verifiable study bundle.

Never claim:

- agents always improve accuracy;
- two datasets prove generality;
- a mock brain is a fair ML baseline without equal tool/budget access;
- typed schemas alone enforce isolation;
- a protected score can be reused for strategy revision;
- a role should be removed solely from one pilot;
- unverified historical competition scores are attributable.

## 15. Definition of success for this cycle

The cycle succeeds when:

1. V-1/V-2 establish the minimum typed evidence spine without building a platform.
2. V-3 proves bounded orchestration and a permanent deterministic control harness.
3. V-4 runs a real six-role agentic development loop on the current hard fixture.
4. V-5 runs the same engine on a materially different regression study.
5. V-6 produces the first fair, frozen, one-shot protected four-arm pilot.
6. V-7 diagnoses which roles/mechanisms add value under development evidence.
7. V-8 converts advisory in-process boundaries into enforced process boundaries and is followed by a fresh governed acceptance run.

Progress is measured by passing V-gates, not by ticket volume, document length, or repeated foundation audits.

## 16. Immediate instruction to Claude Code

Use this plan as the controlling amendment to your Vixana Agent-First Realignment Plan.

Do not produce another architecture proposal. Remain read-only and perform only V-0. Return:

1. the exact V-0 repository facts and discrepancies;
2. the finite V-1 implementation specification;
3. exact files expected to change;
4. exact tests and acceptance evidence;
5. blockers that truly prevent V-1.

Do not edit repository files until the owner approves V-1. Do not broaden V-1 into retrieval, supervisor, model integration, ticket cleanup, or unrelated refactoring.

The architecture is settled:

> Agents decide what to investigate and why. Deterministic tools establish what happened. Policy and custody determine what is allowed.
