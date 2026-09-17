# Vixana — Agent-First Architecture and Execution Master Plan

**Prepared:** 11 August 2026  
**Primary audience:** Claude Code, the Vixana owner, and future implementation/review agents  
**Purpose:** Correct the architectural direction, preserve valid governance work, and define how Vixana should be planned, implemented, tested, and evaluated from this point forward.

> **Controlling product decision:** Vixana is an agentic system. Agents are the reasoning, hypothesis, diagnosis, critique, research, and coordination brain of the product. Deterministic services are the agents' governed capabilities, actuators, validators, and scientific authority boundary. An agent-free pipeline may exist only as a test fixture, control arm, emergency fallback, or infrastructure diagnostic. It is not the target product architecture.

> **Current-state caution:** The latest conversational report says WP0, WP1, and WP2 are complete and WP3 is at step 4 of 5. Earlier independent review could not freeze WP0 because the final archive bytes were not transferred. Claude Code has direct repository access and must settle the actual state from repository bytes, tests, Git history, and artifacts before relying on either account.

---

## 1. Executive correction

The previous roadmap placed bounded local agents at WP11, after a complete deterministic WP0–WP10 spine. That ordering was suitable for proving isolated governance primitives, but it is not suitable as the product roadmap for Vixana. It encouraged the false conclusion that agents were optional decoration added to a conventional AutoML pipeline.

That interpretation is rejected.

The corrected architecture is a **dual-plane agentic system**:

1. **Reasoning and coordination plane:** bounded agents understand the task, interpret the dataset, form hypotheses, choose which tools to use, diagnose evidence, request research, critique proposals, and decide what question should be tested next.
2. **Deterministic authority and execution plane:** typed services own data custody, fold construction, metrics, trial execution, budgets, state transitions, protected evaluation, signing, and acceptance evidence.

The planes are complementary, not competitors. Without the agent plane, Vixana loses its intended intelligence and becomes a rigorous but conventional AutoML workflow. Without the deterministic plane, it becomes an untrustworthy LLM experimenter that can leak data, fabricate evidence, overfit protected results, or make irreproducible decisions.

The correct slogan is:

> **Agents decide what to investigate and why. Tools determine what actually happened. Policy services determine what is allowed.**

The roadmap must therefore change in four ways:

- Keep and finish the valid WP0–WP3 governance foundation; do not throw it away.
- Insert the universal agent kernel, supervisor, typed prompt contracts, evidence retrieval, and critic path before building the rest of the connected study.
- Integrate agents into every scientific stage from intake through export; do not postpone all agent work to a late package.
- Retain an agent-free control path only to test governance and measure the value added by agents under equal budgets.

This is not permission to let agents own protected data, scores, or state. The product is agent-first in reasoning and deterministic-first in authority.

---

## 2. What Vixana is

Vixana is a **local-first, verifiable, agent-led system for difficult supervised tabular classification and regression**. Its purpose is not to optimize one competition dataset. The current dataset is a hard test fixture that should expose weaknesses in the engine. The architecture, agents, prompts, schemas, and tools must transfer to other datasets, domains, task types, class balances, row counts, and compute conditions.

Vixana should behave like a disciplined scientific team:

- a supervisor maintains the objective and assigns work;
- a schema/intake scientist understands the data contract;
- a dataset detective identifies quality, identity, leakage, and split risks;
- a feature scientist proposes semantic and statistical hypotheses;
- a skeptic challenges leakage, overfitting, and unsupported assumptions;
- model strategists choose compatible model families and search spaces;
- trial analysts diagnose real evidence rather than staring at the best score;
- a research broker retrieves external evidence only when it can change a decision;
- an ensemble/calibration analyst studies complementary errors and uncertainty;
- a scientific-integrity agent checks the evidence chain;
- deterministic services execute all measurements and protected actions;
- an audit/export role explains the frozen result without changing it.

Vixana's differentiator is not “LLM text around Optuna.” It is the closed, governed loop through which a team of agents can understand a new hard dataset, produce testable hypotheses, use tools, learn from observations, transfer validated lessons, and stop without contaminating scientific evaluation.

### 2.1 Product objective

Given a new supervised tabular problem and a bounded local resource budget, produce the strongest valid, reproducible, auditable solution the system can find while preserving data custody, fold locality, protected evaluation, and honest failure accounting.

### 2.2 Research objective

Measure when agent reasoning improves:

- valid experiment yield;
- search efficiency;
- hypothesis quality;
- diagnosis quality;
- generalization across datasets;
- leakage and defect detection;
- use of external knowledge;
- reproducibility and auditability;
- compute allocation and stopping quality.

The claim is not that agents always improve accuracy. The claim to test is that governed agents can make better scientific decisions than fixed heuristics or unguided search under equal evidence and budgets.

### 2.3 Binding scope

- Supervised tabular classification and regression.
- Local-first operation on the reported target machine: Intel i5-11300H, GTX 1650 4 GB, 16 GB RAM, unless Claude verifies different hardware.
- Patch and evolve the existing V5/V6 application rather than replacing it with an unrelated platform.
- Preserve public run, UI/status, ledger, and export contracts unless a documented migration is required.
- Use external APIs only through a later provider-neutral, privacy-controlled escalation gate.
- Treat the current competition-derived dataset as one fixture, never as the definition of the engine.

### 2.4 Explicit non-goals for the current cycle

- No microservice rewrite for architectural aesthetics.
- No swarm of permanently resident models.
- No one physical LLM per logical agent.
- No arbitrary agent-generated package installation.
- No unrestricted code execution from prompts or browser content.
- No target-specific hardcoding of row counts, ratios, columns, thresholds, metrics, or achievable scores.
- No terminal-holdout feedback into development.
- No accuracy promise such as 80% or 90% without valid evidence.
- No expansion into computer vision, NLP, or unsupervised learning before the tabular core is accepted.

---

## 3. The non-negotiable architectural model

### 3.1 Agent-first does not mean agent-authoritative

Agents must be central to the scientific workflow, but they must not be trusted as the source of truth. A reasoning model can be intelligent while still being nondeterministic, mistaken, vulnerable to prompt injection, or unaware of a version-specific API.

Therefore:

| Concern | Agent responsibility | Deterministic responsibility |
|---|---|---|
| Problem understanding | Interpret objective, ambiguity, semantic roles, risks | Validate required fields and permitted task types |
| Dataset analysis | Form quality/leakage hypotheses | Compute profiles, identities, overlaps, statistics, and tests |
| Feature work | Propose semantic transformations and falsification tests | Validate schema, fit inside folds, execute, score, and record lineage |
| Model search | Choose families, search hypotheses, and bounded spaces | Validate installed APIs, issue trials, enforce budget, calculate metrics |
| Diagnosis | Explain plateau, instability, or failure | Produce trial tables, residual slices, variance, resource telemetry |
| Research | Ask bounded questions and synthesize supported evidence | Enforce egress policy, collect sources, validate citations/capabilities |
| Promotion | Recommend with evidence and uncertainty | Apply frozen selection policy and commit promotion |
| State | Propose a typed command | Authorize and apply legal state transition |
| Protected evaluation | Never inspect protected rows or outcomes | Custodian/evaluator owns data, scoring, receipt, and consumption |
| Memory | Propose a lesson | Store only validated, scoped, evidence-linked facts |

### 3.2 Logical agents are role contracts

A logical agent is not necessarily a separate model, operating-system process, or GPU-resident instance. It is a versioned role contract consisting of:

- purpose;
- allowed inputs;
- evidence scope;
- allowed tools;
- output schema;
- authority limits;
- reasoning budget;
- stop conditions;
- verifier set;
- fallback behavior;
- prompt version;
- model capability requirement.

Several logical roles may use the same local model sequentially. A small independent model may serve as critic. Retrieval may be BM25-first. ML work and LLM work should normally be scheduled sequentially to fit the machine.

### 3.3 The architecture in one diagram

```mermaid
flowchart TD
    U["User objective"] --> S["Workflow Supervisor"]
    S --> A["Specialist agent team"]
    A --> T["Governed tool gateway"]
    T --> D["Deterministic ML and data services"]
    D --> E["Evidence and event ledger"]
    E --> A
    E --> V["Scientific integrity verifier"]
    V --> S
    D --> P["Protected custodian and evaluator"]
    P --> R["Signed receipts and acceptance bundle"]
```

The loop between specialist agents, tools, and evidence is the working brain. The protected path is deliberately outside that loop.

---

## 4. System layers

### Layer 1 — Product and orchestration interface

Preserve the existing Electron → FastAPI → V5/V6 orchestration shape where repository evidence confirms it. The interface should accept a typed `StudyRequest`, expose status/events, allow explicit approvals where required, and render evidence and final results.

The UI must not expose hidden chain-of-thought. It should expose concise decisions, evidence references, uncertainty, tool results, budget usage, and state.

### Layer 2 — Agent control plane

This is the core product brain. It contains:

- Workflow Supervisor;
- universal agent gateway/kernel;
- specialist role registry;
- prompt and policy registry;
- task-envelope builder;
- context/evidence retriever;
- tool-call dispatcher;
- critic/verifier routing;
- decision aggregator;
- retry and reasoning-budget controller;
- model router;
- cancellation and timeout handling.

No stage should bypass this plane merely because a deterministic pipeline can run by itself. The deterministic path remains callable for tests and controls, but the product path is agent-led.

### Layer 3 — Evidence, state, and memory plane

Keep separate stores for:

1. immutable events and artifact lineage;
2. typed agent decisions and proposals;
3. tool observations and statistical evidence;
4. validated reusable facts;
5. superseded or contradicted facts;
6. episodic failures and lessons;
7. proposal-visible development memory;
8. confirmation and terminal protected reports.

Protected results must never be indexed into proposal-visible memory. A summary is not automatically a fact. An agent reflection becomes reusable only after deterministic or independent validation.

### Layer 4 — Deterministic capability plane

This plane provides tools to agents:

- dataset fingerprinting and semantic profiling;
- task-type validation;
- row identity and split commitments;
- leakage and overlap scanners;
- fold planner and fold-safe transformer executor;
- feature candidate validator;
- model/capability registry;
- HPO/trial service;
- OOF prediction and metric service;
- residual and slice diagnostics;
- ensemble, calibration, and threshold tools;
- budget/resource scheduler;
- code sandbox and test runner;
- research broker;
- artifact builder;
- receipt verifier;
- export generator.

Each tool must have typed inputs, typed outputs, declared side effects, authority requirements, timeouts, resource estimates, and evidence emission.

### Layer 5 — Data custody and protected evaluation

The custodian owns canonical row commitments, reservations, confirmation, and terminal data. Agents and the main pipeline do not receive terminal labels, row-level terminal evidence, or raw terminal predictions.

Confirmation and terminal evaluation are separate protected events. Terminal evaluation is unavailable until the same study has a valid confirmation `PASS` and the required artifact bindings.

### Layer 6 — Runtime and resource control

The target machine is small enough that architecture must be resource-aware:

- one generative model resident at a time;
- explicit resource locks between local LLM inference and ML/GPU work;
- bounded context retrieval rather than entire-run prompts;
- process isolation for untrusted code and protected scoring;
- cancellation, orphan cleanup, heartbeat, and restart recovery;
- CPU-first operation and GPU use only through an admission-controlled broker;
- measured model selection rather than choosing a larger model by reputation.

### Layer 7 — Evidence, audit, and export

Every consequential output should be reproducible from a connected artifact graph. The final export must explain:

- what problem was solved;
- which data and splits were used;
- which agents made which typed decisions;
- which tools produced which evidence;
- what failed or was rejected;
- how budgets were spent;
- how the winner was selected;
- what protected events occurred;
- what limitations remain;
- how to verify all hashes, signatures, and receipts offline.

---

## 5. The universal agent kernel

All logical agents should use the same runtime loop. Do not implement twenty unrelated chat wrappers.

```text
TaskEnvelope
  -> retrieve bounded EvidenceBundle
  -> generate typed Proposal
  -> validate proposal schema and authority
  -> call allowed tools
  -> receive typed Observations
  -> revise once when external evidence justifies it
  -> run role-specific verifiers/critic
  -> emit typed AgentDecision
  -> supervisor accepts, rejects, escalates, or requests repair
  -> record event and validate any reusable MemoryFact
```

### 5.1 Required kernel contracts

#### Amendment — agent kernel contracts

> The typed-proposal boundary is ADVISORY BY CONVENTION, NOT ENFORCED, until process isolation lands. A2 and C2b are open: anything in-process can mint authorizations and sign payloads. No governance claim about agent authority limits may rest on anything before then.

> Routing the critic to the supervisor is a DESIGN that resists agent-mediated verification. It is NOT enforcement. Anything in-process can still construct a VerifierResult and hand it to the supervisor directly. The routing decision makes the honest shape available; isolation is what makes it binding.

> context_packet.AgentDecision being AUTHORITATIVE settles which shape wins. It does NOT make it conformant — it is missing 7 of the spec's 9 fields, including verifier_results, evidence_ids, proposal_ids_considered and reason_code, making the authoritative contract the second-least conformant of the three.

#### `AgentProfile`

```yaml
agent_id: stable role identifier
role_version: semantic version
purpose: bounded responsibility
allowed_input_schemas: []
allowed_evidence_classes: []
allowed_tools: []
forbidden_tools: []
output_schema: schema id
authority_scope: advisory or command-proposal only
reasoning_budget: policy id
verifiers: []
fallback: deterministic or abstain route
prompt_digest: content digest
model_capability: capability name
envelope_exempt: true — AgentProfile is a ROLE DEFINITION, not a handoff artifact, so study/stage/parent_decision_id are category errors on it rather than omissions
```

#### `TaskEnvelope`

```yaml
task_id: typed digest-bound id
study_digest: immutable study identity
parent_decision_id: nullable
schema_version: semantic version
objective: precise question
stage: current stage
allowed_actions: finite enum
evidence_query: retrieval constraints
tool_budget: time/calls/compute
reasoning_budget: tokens/branches/revisions
stop_conditions: []
privacy_scope: local, redacted, or protected-denied
deadline_or_cancellation: explicit
```

#### `EvidenceBundle`

```yaml
bundle_id: digest
study_digest: immutable study identity
stage: current stage
parent_decision_id: nullable typed decision id
schema_version: semantic version
manifest_summary: immutable facts
current_state: state id and version
artifacts: compact referenced items
trial_tables: summarized, lossless where needed
known_constraints: []
contradictions: []
missing_evidence: []
retrieval_trace: source ids and filters
protected_fields_present: false
```

#### `Proposal`

```yaml
proposal_id: typed id
study_digest: immutable study identity
stage: current stage
parent_decision_id: nullable typed decision id
schema_version: semantic version
hypothesis: falsifiable statement
rationale_claims: evidence-linked claims
proposed_action: finite action enum
tool_requests: typed calls
expected_observation: measurable outcome
falsification_test: explicit
estimated_cost: resource units
risk_flags: leakage, privacy, capability, provenance, compute
stop_condition: explicit
confidence: calibrated categorical or numeric policy
```

#### `Observation`

```yaml
observation_id: typed digest-bound id
evidence_id: immutable evidence artifact id
tool_request_id: typed tool request id
task_id: typed task id
payload_summary: compact outcome payload summary
outcome: finite enum: succeeded | failed | timed_out | refused
privacy_scope: local, redacted, or protected-denied
immutable: true
study_digest: immutable study identity
stage: current stage
parent_decision_id: nullable typed decision id
schema_version: semantic version
```

**Owner ruling — added by this amendment:** `Observation.outcome` adds a field to the spec; it was not previously present. A tool that times out still produces an artifact, and without a finite outcome a failure is indistinguishable from a missing observation.

#### `VerifierResult`

```yaml
verifier_result_id: typed digest-bound id
verifier_id: stable verifier role identifier
role_version: semantic version
proposal_id: typed proposal id
verdict: finite enum: pass | fail | inconclusive | repair_requested
evidence_ids: immutable evidence artifact ids
findings: typed verifier findings
uncertainty: stated
reason_code: controlled vocabulary
study_digest: immutable study identity
stage: current stage
parent_decision_id: nullable typed decision id
schema_version: semantic version
```

#### `AgentDecision`

```yaml
decision_id: typed id
study_digest: immutable study identity
stage: current stage
parent_decision_id: nullable typed decision id
schema_version: semantic version
proposal_ids_considered: []
selected_action: enum or abstain
evidence_ids: []
verifier_result_ids: references to VerifierResult artifacts, not embedded results; §8.1 routes the critic to the supervisor, because an agent carrying its own verification could filter, reorder or summarise it, so “verification passed” would be satisfiable without verification having been adversarial
uncertainty: stated
reason_code: controlled vocabulary
next_task: nullable typed envelope seed
memory_candidates: []
```

Free-form explanation may accompany these records for the user, but only the typed fields can drive execution.

### 5.2 Reasoning budget levels

Use adaptive effort, not maximum reasoning everywhere:

| Level | Behavior | Typical use |
|---|---|---|
| H0 | No generative call | validation, scoring, hashes, state guards |
| H1 | One fast structured call | routing, summarization, simple schema interpretation |
| H2 | One deep call with tools | feature, model, HPO, and diagnostic hypotheses |
| H3 | Two or three meaningfully different proposals plus independent checks | stage changes, high-risk features, conflicting evidence |
| H4 | Strongest local attempt and optional redacted API escalation | unresolved high-value architecture/scientific decision |

H3/H4 should activate only on measurable triggers: agent disagreement, high leakage risk, conflicting folds/slices, repeated failure with a concrete diagnostic, insufficient local evidence, or a decision whose expected value exceeds the reasoning cost.

### 5.3 Reflection rule

Reflection is allowed only after external evidence exists: a schema rejection, test failure, OOF result, residual diagnostic, resource trace, or research observation. Do not ask the model to invent criticism of its own unsupported answer and call that verification.

### 5.4 Depth limit

One critique/revision round is the default. A second round requires a new observation and supervisor authorization. Otherwise the item is rejected, deferred, or escalated. This prevents recursive investigation from keeping a work package open indefinitely.

---

## 6. Prompts are first-class architecture

The prompts are part of the product, not prose hidden inside source files. They must be versioned, reviewed, tested, hashed, and associated with the model/capability that executed them.

### 6.1 Prompt stack

Construct prompts from explicit layers:

1. **Global constitution:** Vixana purpose, truth/authority separation, privacy, no protected feedback, evidence rules.
2. **Role contract:** one bounded responsibility, allowed actions/tools, prohibited actions, output schema.
3. **Study contract:** task, target, metric, split policy, resource budget, manifest digest.
4. **Task envelope:** the precise current question and stop conditions.
5. **Evidence bundle:** compact retrieved evidence, never the entire run.
6. **Tool schemas:** only tools allowed for this role.
7. **Output schema:** exact typed response with abstention and uncertainty.

Do not write giant prompts that tell every role the whole architecture. Narrow prompts reduce hallucination, leakage, token use, and role confusion.

### 6.2 Prompt design principles

- Require evidence IDs for factual claims.
- Require falsifiable hypotheses, not vague advice.
- Require a reason to use each tool.
- Require an explicit expected observation and stop rule.
- Make `ABSTAIN`, `INSUFFICIENT_EVIDENCE`, and `REQUEST_REPAIR` valid outcomes.
- Prohibit direct code/state/promotion instructions outside the typed action enum.
- Avoid dataset-specific examples that become accidental templates.
- Describe semantic concepts, not current column names. For example, say “identify exposure denominators” rather than “divide by minutes_played.”
- Separate observation from interpretation and interpretation from action.
- Never include protected results in development prompts.
- Never request private chain-of-thought. Store concise rationale claims and evidence links.

### 6.3 Prompt registry

Each prompt release should record:

```text
prompt_id
role_id
semantic version
full content digest
schema digest
model capability requirement
allowed tool registry digest
fixture-suite version
known limitations
approval status
created_by / reviewed_by
```

A prompt change is a behavior change and must run the role regression suite. Do not silently edit prompts in production.

### 6.4 Prompt evaluation

Build 20–40 labeled cases for every consequential role, using synthetic and recorded-safe evidence. Score:

- schema validity;
- correct abstention;
- evidence grounding;
- invented fact rate;
- legal tool selection;
- leakage-risk recognition;
- unsupported parameter rate;
- decision stability across reruns;
- ability to distinguish missing evidence from negative evidence;
- token, latency, and memory cost.

Prompt quality is measured by behavior, not by how intelligent the text sounds.

---

## 7. Agent team and role contracts

Implement roles in priority order, but define the complete architecture now.

### 7.1 Workflow Supervisor

**Purpose:** Maintain the study objective, state, plan, evidence coverage, budgets, and assignment of the next bounded task.

**Inputs:** immutable study manifest, current state, decision ledger, resource status, unresolved risks, specialist results.

**Allowed actions:** assign task, accept proposal for deterministic validation, request one repair, invoke critic, request bounded research, stop branch, close stage, escalate for approval.

**Forbidden:** calculating metrics, changing folds/targets/primary metric, accessing protected data, declaring success without acceptance evidence.

**Output:** `SupervisorDecision` with finite action, evidence, budget impact, and next task.

**Important design:** The supervisor is hierarchical coordination, not an omniscient chat agent. It must receive compact typed summaries and use deterministic guards.

### 7.2 Intake and Schema Interpreter

**Purpose:** Understand the user objective and map columns into provisional semantic roles.

**Questions:** What is the prediction unit? What is known at prediction time? What is the target? Are groups/time/order involved? Which metrics and error costs matter? Which columns may be IDs, proxies, post-outcome data, or free text?

**Tools:** schema profiler, type inference, cardinality/missingness profiler, semantic metadata editor, task-type validator.

**Output:** `DatasetInterpretationProposal`, not a final schema. Ambiguity must be explicit.

### 7.3 Dataset Detective and Split-Risk Agent

**Purpose:** Form and test hypotheses about row identity, duplicates, corrupted targets, leakage, groups, time, imbalance, target proxies, and split policy.

**Tools:** duplicate/near-duplicate scanner, target integrity checks, group/time detector, mutual information/proxy scanner, overlap tests, row-commitment service.

**Output:** risk findings with evidence, severity, required resolution, and proposed split contract.

This agent should prevent a recurrence of dataset-specific mistakes such as hardcoded counts, position-based leakage, target encoding leakage, or corrupted label/index mixtures.

### 7.4 Stage 1 Feature Scientist

**Purpose:** Propose bounded semantic and statistical feature hypotheses that can transfer across datasets.

**Method:** Inspect semantic roles, missingness, distributions, domain hints, residuals, interactions, exposure/opportunity variables, monotonicity, ratios, counts, temporal structure, and grouped statistics.

**Output:** typed `FeatureCandidate` records with required columns by semantic role, transform graph, expected signal, leakage risk, compute cost, and falsification test.

**Rule:** The proposal can be dataset-specific in its selected columns, but the method and transform definition must be general.

### 7.5 Feature Skeptic / Leakage Critic

**Purpose:** Independently attack feature proposals.

**Checks:** prediction-time availability, target derivation, fold leakage, pre-split aggregation, identity shortcuts, unstable rare categories, unsupported domain assumptions, and non-replayable code.

**Output:** approve for deterministic execution, request one bounded repair, or reject with reason.

The critic should preferably use a different model profile or at least an isolated prompt and evidence view.

### 7.6 Model-Anatomy Strategist

**Purpose:** Map dataset properties to a small compatible model portfolio.

**Evidence:** rows/features, sparsity, missingness, categorical cardinality, imbalance, monotonicity, nonlinearity, sample-to-feature ratio, compute budget, installed capabilities, earlier valid results.

**Output:** ranked family hypotheses, exclusions, preprocessing expectations, resource envelope, and measurable success criteria.

It must not produce fictional model parameters. All proposed capabilities pass through the installed model registry.

### 7.7 Family Expert Roles

Logical roles may exist for tree boosting, linear/sparse models, bagged trees, and later neural/foundation models. They share the universal kernel and are activated only when the model-anatomy strategist identifies a plausible family.

Each family role proposes:

- compatible preprocessing;
- bounded conditional search space;
- coupled parameters;
- expected failure modes;
- early-stopping/pruning evidence;
- resource estimate;
- diagnostic signals.

### 7.8 HPO Planner

**Purpose:** Convert hypotheses into a legal, conditional, bounded search plan.

**Tools:** installed API signatures, historical safe trial summaries, search-space validator, resource estimator, Optuna/search backend.

**Output:** `SearchPlan` with distributions, conditions, seeds, attempt budget, pruning, concurrency, and stop rule.

The agent designs the experiment; deterministic code owns trials and scores.

### 7.9 Trial-Evidence Analyst

**Purpose:** Diagnose completed search evidence.

**Required competing diagnoses:** plateau, under-search, boundary saturation, instability, family mismatch, preprocessing defect, data defect, metric defect, or resource failure.

**Tools:** trial table, parameter importance with caveats, fold variance, residual slices, failure ledger, resource telemetry, boundary-saturation report.

**Output:** one next hypothesis or a stop recommendation, never an open-ended list.

### 7.10 Outcome Supervisor

**Purpose:** Decide between a finite set of stage actions after evidence and critic checks.

**Allowed:** continue bounded branch, revise search space, stop family, request research, return to Stage 1, promote candidate into deterministic selection, request Stage 3 eligibility analysis, or stop for repair.

### 7.11 Research Gate and Browser Research Agent

The gate decides whether a precise unresolved question justifies external research. The browser role searches and synthesizes evidence using a strict, redacted action grammar. A reviewer separately checks source support and compatibility with locally installed versions.

Research never installs packages, mutates schemas, changes policy, or promotes a model directly.

### 7.12 Stage 3 Eligibility and Neural Roles

Stage 3 is not “agents are optional.” Stage 3 means expensive neural/foundation modeling is optional. The eligibility agent must explain why Stage 2 evidence supports a neural hypothesis and why expected information gain justifies compute.

If eligible, data-preparation and training-analysis roles propose fold-safe vocabularies, embeddings, architectures, schedules, and bounded revisions. Deterministic workers execute training and own curves/metrics.

### 7.13 Ensemble and Calibration Analyst

**Purpose:** Interpret OOF error diversity, calibration, threshold behavior, and ensemble risk.

**Tools:** exact OOF alignment validator, correlation/diversity analysis, deterministic blender/stacker, calibration and threshold service.

**Rule:** No in-sample or protected-result ensemble selection. Every learned blender/calibrator is fold-safe.

### 7.14 Code-Lab / Implementation Agent

**Purpose:** Produce bounded repository patches when the scientific team identifies a missing capability or defect.

**Flow:** inspect → plan → patch in sandbox/worktree → targeted tests → diff review → one repair → human/supervisor gate.

**Forbidden:** unrestricted commands, secret access, package installation, production merge, protected data access, or self-certification.

An AST check alone is not a security sandbox. Untrusted code requires a separate unprivileged, networkless process with strict mounts, IPC, limits, and output schemas.

### 7.15 QA / Scientific Integrity Agent

**Purpose:** Independently inspect evidence grounding, statistical validity, leakage, artifact lineage, tool legality, unsupported actions, failure accounting, and reproducibility.

Each aspect returns a separate typed verdict. A deterministic aggregator decides pass, fail, or incomplete.

### 7.16 Memory Curator

**Purpose:** Consolidate only validated lessons.

Every memory item needs scope, dataset-profile fingerprint, evidence IDs, confidence, expiry/revalidation rule, supersession links, and visibility class. Failed ideas remain available as failures, not promoted to facts.

### 7.17 Audit and Export Agent

**Purpose:** Explain the frozen run and limitations. It may not reopen search, change the winner, or access hidden protected content beyond the approved report schema.

---

## 8. Agent-to-agent handoff protocol

Agents do not pass long chat transcripts to each other. They exchange typed, digest-bound artifacts through the supervisor and evidence store.

### 8.1 Handoff sequence

```mermaid
sequenceDiagram
    participant S as Supervisor
    participant A as Specialist
    participant T as Tool service
    participant C as Critic
    participant L as Ledger
    S->>A: TaskEnvelope + EvidenceBundle
    A->>T: Typed tool request
    T-->>A: Observation + evidence ID
    A->>C: Proposal + evidence references
    C-->>S: VerifierResult
    A-->>S: AgentDecision
    S->>L: Guarded command and decision record
```

### 8.2 Handoff rules

- The receiver gets the minimum sufficient context.
- Every artifact names its study, stage, parent decision, schema version, and digest.
- Claims cite evidence IDs; raw narrative is non-authoritative.
- Contradictions are preserved, not overwritten.
- The sender states uncertainty and missing evidence.
- The receiver may reject stale or incompatible context.
- Tool observations are immutable; interpretations may be superseded.
- No agent can manufacture the authority token needed for a protected action.

### 8.3 Context builder

The context builder should retrieve:

- the immutable manifest summary;
- the current state and parent decision;
- the current task;
- 5–10 relevant artifacts or validated lessons by default;
- compact trial/residual tables;
- relevant capability/API records;
- active constraints and contradictions.

Use BM25 first because it is deterministic, cheap, and inspectable. Add embeddings only after retrieval benchmarks show material gain. Never place the entire run ledger into every prompt.

---

## 9. End-to-end agentic workflow

Agents must be present from the first product run, even while deterministic services retain final authority.

### Stage 0 — Intake, task interpretation, and canonicalization

1. User creates a `StudyRequest`.
2. Supervisor asks Intake Agent to interpret objective, prediction unit, target, task type, semantic roles, and unknowns.
3. Dataset Detective requests deterministic profiles and quality/leakage scans.
4. Intake Agent and Detective produce typed proposals.
5. Scientific Integrity Agent checks unresolved ambiguity and data risks.
6. Deterministic policy validates or rejects the `StudyManifest`.
7. Custodian registers canonical row identities and split commitments.

**Exit evidence:** immutable dataset/study manifest, target/task/metric contract, row identities, split policy, risks, unresolved items, and no target-specific constants.

### Stage 1 — Data understanding and feature science

1. Supervisor selects the highest-value dataset question.
2. Feature Scientist proposes a small candidate batch with falsification tests.
3. Skeptic challenges leakage and prediction-time validity.
4. Deterministic feature service validates transform schemas and fold locality.
5. Trial service executes cheap screens and OOF evaluation.
6. Trial-Evidence Analyst interprets results and residuals.
7. Supervisor continues, revises, or stops under budget.

**Exit evidence:** validated feature graph, rejected-feature ledger, OOF provenance, residual findings, and transferable lessons.

### Stage 2 — Model strategy and adaptive search

1. Model-Anatomy Strategist proposes a small portfolio.
2. Family Expert and HPO Planner define bounded legal searches.
3. Deterministic search issues trials and records every terminal outcome.
4. Trial-Evidence Analyst diagnoses evidence after planned checkpoints.
5. Outcome Supervisor chooses one finite next action.
6. External research is requested only if a concrete evidence gap could change the action.
7. Search closes under deterministic budget and pool rules.

**Exit evidence:** complete trial ledger, failures/timeouts retained, search closure receipt, validated candidates, and selection inputs.

### Stage 3 — Expensive neural/foundation escalation

This is a lazy branch. The Stage 3 Eligibility Agent compares stop, return upstream, and escalate. Deterministic eligibility policy checks prerequisites, plateau evidence, resource availability, and budget. Low score alone is not a reason.

**Exit evidence:** disabled/ineligible decision or bounded neural plan with fold-safe preparation, resource admission, and training receipts.

### Stage 4 — Ensemble, calibration, and robustness

1. Ensemble Analyst inspects aligned OOF errors.
2. It proposes only complementary, evidence-backed blends.
3. Deterministic services fit and score fold-safe ensembles/calibrators/thresholds.
4. Scientific Integrity checks lineage and selection leakage.
5. Non-improving or unstable blends are rejected.

**Exit evidence:** aligned OOF artifact graph, calibration/threshold provenance, robustness slices, and deterministic candidate selection inputs.

### Stage 5 — Finalist, confirmation, terminal evaluation, and export

1. Deterministic closure/selection validates all candidates and freezes one finalist or `NO_PROMOTION`.
2. Audit Agent explains the frozen recipe and evidence.
3. Restricted builder creates the confirmation artifact and signed receipt.
4. Custodian performs one confirmation event.
5. Only a delivered `PASS` permits terminal artifact construction.
6. Restricted builder creates/refits the terminal artifact under the frozen policy.
7. Custodian performs one terminal event.
8. Verifier checks the connected acceptance bundle offline.
9. Export Agent creates the final user report without reopening development.

Agents do not see terminal row-level results or use the terminal score to revise the product.

---

## 10. Generalization beyond the current dataset

The existing hard dataset is a diagnostic fixture, not the product specification. Generality must be enforced mechanically.

### 10.1 Dataset-independence sweep

At every package close, scan code, prompts, configs, fixtures, and tests for:

- hardcoded row counts such as 1,780/445/556 outside a named synthetic fixture;
- hardcoded split ratios or seeds outside policy defaults;
- hardcoded target names or feature names;
- thresholds derived from one file's distribution;
- assumed class labels, positive class, or number of classes;
- classification-only metric or API assumptions;
- assumed numeric/categorical representation;
- assumed identifier format or row order;
- hardcoded achievable score such as `target_metric` used as confirmation truth;
- assumptions about missingness, imbalance, groups, or time;
- logic keyed to the current filename, path, shape, or competition.

Any unavoidable domain-specific behavior must live in an explicit plugin/profile, never the generic engine.

### 10.2 Multi-dataset fixture ladder

Do not wait until the first complete production run. Add early fixtures with different properties:

1. small binary classification with mixed types and imbalance;
2. multiclass classification with rare classes;
3. regression with continuous target and outliers;
4. grouped data where random splits would leak entities;
5. time-ordered data where future-to-past leakage must be denied;
6. high-cardinality categoricals and IDs;
7. duplicated/near-duplicated rows and conflicting labels;
8. adversarial target proxy/post-outcome columns;
9. changed row counts and split policies;
10. no-signal data to test stopping and honest failure.

The initial second dataset should be a regression fixture because the current path is heavily exercised by binary classification and task-type inference has already shown risk.

### 10.3 General prompts

Prompts should teach transferable reasoning patterns:

- prediction-time availability;
- entity identity;
- exposure/opportunity normalization;
- aggregation scope;
- causal timing;
- target proxy risk;
- fold locality;
- stability across groups/slices;
- cost-sensitive error tradeoffs.

They should not teach a list of current dataset tricks.

### 10.4 General tools

Tool schemas should accept semantic roles and policies, not magic columns. Feature transforms must declare required semantic properties and generate lineage. Metrics must be registered with direction, parameters, supported task types, and failure rules.

---

## 11. Deterministic governance and scientific integrity

The agent correction does not weaken Baseline 2.1. It makes that baseline more important because the reasoning layer is powerful.

### 11.1 Authority separation

Only deterministic, fail-closed services may:

- register protected partitions;
- issue/reserve entitlements;
- create folds and row commitments;
- fit learned transformations;
- calculate metrics;
- allocate enforceable budgets;
- close candidate pools;
- select/promote artifacts;
- build protected artifacts;
- score confirmation/terminal data;
- sign/verify receipts;
- commit state transitions.

Agents may propose a command, but policy validates and commits it.

### 11.2 Protected partition model

Keep confirmation and terminal evaluation as separate event transactions keyed by `(study_digest, event_type)`. Enforce atomic reservation, exact row commitments, overlap denial, idempotent retry, crash recovery, and one committed outcome.

The current fixture's 1,780/445/556 counts may remain in a named test vector. Production code must use policy and manifest values.

### 11.3 Evaluation firewall

- Main agents do not receive terminal labels or score.
- Main pipeline does not receive terminal prediction arrays.
- Browser and external models receive no raw rows, secrets, protected results, or local paths.
- Confirmation/terminal results never enter proposal-visible memory.
- Terminal evaluation cannot reopen development.
- A failed or inconclusive confirmation is consumed according to the frozen contract.

### 11.4 Typed evidence and canonicalization

Use strict JSON parsing, duplicate-key rejection, non-finite number rejection, canonical RFC 8785/JCS encoding where required, domain-separated digests, typed identifiers, signed receipts, and explicit schema versions.

Never sign ambiguous free-form serialization. Never accept a self-reported validator pass as independent evidence.

### 11.5 Safe artifacts

Prefer evaluator-owned safe adapters and explicit safe formats. Do not load arbitrary `pickle`/`joblib` in a privileged evaluator. Any future arbitrary inference runs in a separate unprivileged, networkless, label-blind process with strict IPC and resource limits.

### 11.6 Browser and research isolation

Browser research is read-only, redacted, bounded, and advisory. Web content is untrusted data, never instructions. Store source URL/title/time/version, supported claim spans, conflicts, and confidence. Validate locally installed API compatibility before a research suggestion becomes executable.

---

## 12. Failure and recovery design

Vixana must be useful when agents or tools fail.

### 12.1 Agent failure classes

| Failure | Required response |
|---|---|
| Invalid JSON/schema | One constrained repair, then quarantine/abstain |
| Unsupported tool/parameter | Deterministic rejection; record capability mismatch |
| Uncited factual claim | Reject claim or request evidence |
| Illegal authority request | Deny, raise security event, no retry with rewording |
| Hallucinated artifact/evidence ID | Reject and count groundedness failure |
| Contradictory agents | Run one independent aspect check; supervisor decides or abstains |
| Repeated non-improvement | Stop branch under budget; do not keep asking for ideas |
| Prompt injection from research/data text | Treat as data; deny instruction following and record incident |
| Resource overrun | Cancel worker, recover lock, record failed attempt, reconsider plan |
| Stale evidence | Reject decision and rebuild bounded context |

### 12.2 Tool failure classes

- timeout;
- out of memory;
- process crash;
- orphan process;
- malformed artifact;
- inconsistent row/fold identity;
- non-finite predictions/metrics;
- unavailable dependency/capability;
- partial write;
- signature or digest failure;
- concurrency conflict.

Every tool call needs idempotency semantics, terminal status, resource telemetry, and a recovery policy. Failed attempts stay in the ledger.

### 12.3 Supervisor stop rules

The supervisor stops or defers when:

- evidence is insufficient and no bounded test can resolve it;
- the expected information gain is below cost;
- stage or study budget is exhausted;
- every valid branch is rejected;
- repeated proposals are duplicates;
- disagreement persists after the allowed critique round;
- scientific validity cannot be preserved;
- required authority/service is unavailable;
- the user must make a material choice.

Stopping honestly is a successful behavior.

### 12.4 Crash recovery

The append-only event store and pure reducer must reconstruct state. Protected transactions resume or return the same committed result for identical requests. A changed artifact, study, event, protocol, or binding under the same idempotency key must fail.

---

## 13. Testing strategy

The current pace problem should be solved through test architecture, not reduced rigor.

### 13.1 Test pyramid

1. **Per-edit targeted tests:** seconds to a few minutes; touched unit/contracts only.
2. **Per-step integration tests:** affected service/agent/tool boundary.
3. **Per-package connected tests:** connected artifact graph for the work package.
4. **Nightly or explicit full regression:** complete suite, fuzz/property tests, fault injection.
5. **Milestone acceptance:** clean environment, cross-process replay, security/isolation, end-to-end study.

Do not run a 37-minute gate after every small edit. Do run it before declaring the package complete. If `pytest-xdist` is introduced, first prove the suite has no hidden ordering/shared-state dependence.

### 13.2 Agent tests

- golden structured outputs;
- invalid/missing evidence;
- abstention;
- invented IDs;
- illegal tools/actions;
- prompt injection;
- duplicated proposal detection;
- critic disagreement;
- model timeout/fallback;
- context truncation;
- deterministic replay of the surrounding workflow;
- bounded nondeterminism evaluation across repeated calls.

### 13.3 Tool-contract tests

Every tool should be tested for:

- schema acceptance/rejection;
- side-effect declaration;
- authority denial;
- timeout/cancellation;
- idempotency;
- concurrency;
- resource cleanup;
- evidence emission;
- digest/lineage preservation;
- malformed/non-finite data;
- cross-process golden vectors.

### 13.4 Scientific tests

- fold-local fitting for every learned component;
- exact OOF row/fold provenance;
- duplicate/group/time leakage denial;
- target encoding and aggregate leakage;
- metric direction and parameter correctness;
- calibration, threshold, stacking, feature selection, and resampling leakage;
- search closure including failed/timed-out/quarantined trials;
- exact tie/practical tie/NaN/`NO_PROMOTION` behavior;
- protected-result denial and one-shot evaluation;
- honest no-signal stopping.

### 13.5 Dataset-independence tests

Run the fixture ladder and automated constant/schema sweep at every relevant package close. The engine must not silently work only because the current dataset has a specific size, target, balance, or achievable accuracy.

---

## 14. Measuring whether the agents are valuable

The agent-free path remains important as a scientific control, not as the product vision.

### 14.1 Required comparison arms

| Arm | Purpose |
|---|---|
| A — deterministic baseline | Fixed heuristics/search under the same governance and budget |
| B — single-pass agent | Minimal reasoning without critic/memory |
| C — agent team | Narrow roles, typed contracts, governed tools, supervisor |
| D — agent team + hardcore | Adaptive branching and independent aspect verification |
| E — optional API escalation | Only high-value roles, same redacted evidence and budget accounting |

Call Arm A “Vixana-minus-agents” or “deterministic control,” not the final Vixana product.

### 14.2 Metrics

- best valid OOF metric under equal wall-clock, trial, and compute budgets;
- valid improvement yield per experiment;
- regret against the best valid candidate found;
- invalid proposal rate;
- leakage/unsupported-parameter/fabricated-evidence rate;
- schema and tool-call success;
- research precision: fraction of research requests that change a validated decision;
- wasted trials after true plateau;
- reproducibility across reruns;
- token, latency, RAM, VRAM, GPU-hours, and external cost;
- failure recovery and completion rate;
- audit completeness and human review quality.

### 14.3 Generality evidence

Run comparisons across multiple public or untouched development datasets spanning classification, regression, imbalance, groups, time, mixed types, and no-signal cases. Preregister folds, metrics, budgets, models, and failure handling. Keep all failed runs.

### 14.4 Promotion rule

A new prompt, agent role, local model, memory method, or API route is promoted only if it creates:

```text
zero new authority/privacy violations
+ no deterministic contract regression
+ credible improvement in valid decision quality or efficiency
+ acceptable resource cost on target hardware
+ preserved or improved reproducibility
```

---

## 15. Corrected roadmap

Do not renumber or delete completed work blindly. First create a mapping from current repository artifacts to this corrected roadmap. The following package names describe the required dependency order.

### Gate R0 — Repository truth and architecture amendment

**Purpose:** Settle what actually exists and formally correct the product direction.

**Tasks:**

1. Read-only repository discovery: root, remote, branch, `HEAD`, status, dirty changes.
2. Verify current WP0–WP3 claims from bytes, tests, artifacts, and commits.
3. Locate the v13 archive/source pack, reproduce hashes, and settle WP0 freeze.
4. Map current call graph, agents, prompts, tool wrappers, state reducer, custodian, trials, UI, exports, and tests.
5. Identify dataset-specific constants and unfinished tickets.
6. Write an Architecture Decision Record: “Agents are the central reasoning plane; deterministic services are the authority plane.”
7. Produce a keep/modify/retire table for current code and WP documents.

**Exit:** verified truth report, no unexplained contradiction, architecture amendment accepted, exact next patch scoped.

### WP-A1 — Canonical identity, custody, and deterministic state foundation

This corresponds largely to existing WP1–WP3. Finish only what is incomplete. Preserve typed IDs, canonical encoding, row commitments, reservation store, pure reducer, append-only events, guarded commands, replay, and invalid transitions.

**Agent integration:** Add schemas that let agents propose commands without applying them. Record agent/proposal IDs in events while policy owns commitment.

**Exit:** cross-process golden vectors, overlap/concurrency denial, replay, and illegal-agent-command tests.

### WP-A2 — Universal agent kernel and prompt registry

Implement `AgentProfile`, `TaskEnvelope`, `EvidenceBundle`, `Proposal`, `Observation`, `VerifierResult`, `AgentDecision`, prompt registry, gateway, timeouts, cancellation, schema repair, and quarantine.

Start with mock/deterministic agent adapters so orchestration can be tested without model variability, then connect the existing local model through a capability adapter.

**Exit:** one generic kernel runs at least three role profiles; illegal tools/actions fail; prompt/model/tool digests appear in evidence; no free-text authority.

### WP-A3 — Evidence retrieval, memory separation, and context builder

Implement typed evidence indexing, BM25 retrieval, scoped context building, contradiction/supersession, validated memory promotion, visibility classes, and protected-memory denial.

**Exit:** retrieval precision fixture, stale-evidence rejection, prompt-injection denial, confirmation/terminal memory invisibility, replayable context bundle.

### WP-A4 — Workflow Supervisor and bounded reasoning controller

Implement supervisor state view, finite action policy, task assignment, H0–H4 budgets, one-critique default, deduplication, stop rules, escalation, and fallback.

**Exit:** simulated study traces prove bounded loops, legal actions, deterministic commit guards, crash recovery, and honest stop.

### WP-A5 — Agentic Stage 0 and dataset-independence foundation

Implement Intake/Schema Interpreter, Dataset Detective, task-type validation, semantic roles, general split-risk analysis, fixture ladder, and dataset-independence sweep.

**Exit:** binary, multiclass, regression, grouped, temporal, and adversarial fixtures; no current-dataset constants; ambiguous task/schema fails safely.

### WP-A6 — Agentic Stage 1 feature science

Implement Feature Scientist, Feature Skeptic, feature schema/lineage, fold-safe executor, cheap screening, residual evidence, and bounded iteration.

**Exit:** connected feature proposal → critique → execution → OOF evidence → decision trace, with leakage rejections and transferable memory facts.

### WP-A7 — Agentic Stage 2 search and deterministic selection

Implement Model-Anatomy Strategist, family roles, HPO Planner, Trial-Evidence Analyst, Outcome Supervisor, installed capability validation, full failure ledger, deterministic closure, shortlist, stability, and finalist services.

**Exit:** equal-budget connected search across at least two fixture types; invalid parameters denied; failures retained; exact selection replay.

### WP-A8 — Research broker and capability reviewer

Implement research gate, redaction, bounded browser worker, evidence capture, citation verification, local capability/version review, prompt-injection defense, and offline fallback.

**Exit:** research is unreachable without a typed trigger; raw/protected data cannot leave; unsupported web suggestions cannot execute; research usefulness is measured.

### WP-A9 — Scientific integrity and code-lab isolation

Implement aspect verifiers, deterministic aggregation, restricted code view/patch/test flow, process isolation, network/secret/mount/IPC denials, and tamper evidence.

**Exit:** malicious and mistaken proposals are rejected; untrusted code cannot reach protected resources; no agent self-certifies.

### WP-A10 — First connected agentic vertical slice

Run one complete synthetic or public-development study through:

```text
StudyRequest
-> Supervisor
-> Intake/Detective
-> Feature Scientist/Skeptic
-> Model Strategist/HPO Planner
-> deterministic trials and OOF evidence
-> Trial Analyst/Outcome Supervisor
-> deterministic closure and finalist
-> restricted confirmation artifact/event
-> terminal artifact/event
-> signed AcceptanceBundle
-> Audit Agent export
```

Use CPU-only models and deterministic mock/local agents as needed. The goal is connected agent-tool-governance evidence, not maximum accuracy.

**Exit:** one command produces an offline-verifiable acceptance bundle and all negative proofs pass.

### WP-A11 — Ensemble, calibration, Stage 3, and GPU broker

Add OOF-first ensemble/calibration roles and deterministic services. Then implement GPU admission/isolation and lazy Stage 3 eligibility/training roles. These are enhancements inside the agentic system, not prerequisites for proving its basic identity.

**Exit:** aligned OOF lineage; no in-sample/protected selection; unauthorized/low-headroom/orphan/OOM/kill GPU tests; bounded neural escalation.

### WP-A12 — Production hardening and release acceptance

Clean install, UI integration, public pipeline, migration compatibility, performance, fault injection, secrets, packaging, receipt verification, documentation, and release artifact.

**Exit:** independently inspectable production acceptance report and release bundle.

### WP-A13 — Agent-value and governance experiments

Run preregistered control-versus-agent studies across the fixture/public dataset suite. Retain all failures and report descriptive/statistical evidence honestly.

**Exit:** evidence-backed statements about when agents help, fail, cost too much, or require escalation.

### WP-A14 — Provider-neutral external model escalation

Add a capability-based adapter, explicit redaction/egress policy, cost/budget records, and locked local-versus-API benchmark. External models should first target high-value supervisor, feature science, trial diagnosis, QA, and repository-scale code work.

**Exit:** role-specific `GO`, `NO_GO`, or shadow-only decisions. Local operation remains valid.

---

## 16. How to handle the currently reported WP3 progress

The latest report claims WP0–WP2 are complete and WP3 is at step 4 of 5. Treat that as `REPORTED`, not yet `VERIFIED` in this handoff.

Claude should:

1. Finish the read-only truth audit first.
2. If WP3's remaining step is required for the deterministic authority plane and its implementation is sound, finish it narrowly.
3. Do not proceed automatically to the old WP4–WP10 agent-free sequence.
4. Freeze the valid WP0–WP3 foundation.
5. Implement WP-A2 through WP-A4 so agents and the supervisor enter the connected spine.
6. Continue selection/builder/receipt/isolation work in parallel only where interfaces are already frozen and lanes merge through evidence gates.

Do not delete completed governance code because the roadmap changed. Reuse it as the safety skeleton of the agentic product.

---

## 17. First corrected vertical slice

The earlier vertical slice intentionally had no runtime agents. Replace it with a minimal **agentic** slice while keeping deterministic scientific guarantees.

### 17.1 Included

- one synthetic binary fixture and one small regression fixture;
- manifest-driven row counts and splits;
- Workflow Supervisor;
- Intake/Schema Interpreter;
- Dataset Detective;
- Feature Scientist and Skeptic;
- Model Strategist and HPO Planner;
- Trial-Evidence Analyst;
- Scientific Integrity Agent;
- Audit Agent;
- mock or local model adapter through the universal kernel;
- one simple CPU model plus one challenger per supported task;
- fixed attempt and reasoning budgets;
- deterministic OOF scoring, closure, and selection;
- restricted confirmation/terminal fixture path;
- complete connected acceptance bundle;
- GPU absent/disabled;
- browser research disabled or stubbed;
- no external API.

### 17.2 Required scenarios

1. Positive end-to-end classification study.
2. Positive end-to-end regression study.
3. Agent proposes an illegal target-derived feature; skeptic/tool rejects it.
4. Agent proposes an unavailable model parameter; registry rejects it.
5. Agent returns malformed schema; one repair succeeds or role quarantines.
6. Agents disagree; one aspect-verification round resolves or abstains.
7. No-signal data causes honest stop/`NO_PROMOTION`.
8. Tool crashes; state replay and retry do not duplicate commits.
9. Protected result query from an agent is denied.
10. Prompt injection in a column description/research snippet is ignored and recorded.

### 17.3 Acceptance bundle additions

In addition to governance receipts, include:

```text
agent_profile_digests
prompt_digests
model_profile_digests
task_envelopes
evidence_bundle_digests
proposal_and_decision_ledger
tool_call_and_observation_ledger
critic_verdicts
reasoning_budget_report
context_retrieval_report
memory_visibility_report
agent_failure_report
dataset_independence_report
```

Any change to an authoritative artifact, prompt version, model binding, or parent decision must be visible in the graph.

---

## 18. Development process from now on

### 18.1 Think first, then edit

For every work package, Claude Code should begin with a short read-only orientation and return:

- verified current behavior;
- relevant call graph;
- exact files/interfaces affected;
- contradictions and risks;
- smallest connected change;
- acceptance tests and evidence;
- stop/rollback conditions.

After approval, edit autonomously within that scope.

### 18.2 Vertical slices over document accumulation

Specifications are necessary, but each package must connect real code, agents, tools, state, and evidence. No package passes because documents and unit tests exist separately.

### 18.3 Severity and deferral policy

- **P0:** threatens data validity, protected evaluation, authority, security, or reproducibility. Blocks package.
- **P1:** breaks the connected slice, generality, recovery, or primary workflow. Usually blocks package.
- **P2:** useful improvement, performance, maintainability, or rare edge case. Ticket and defer if evidence is preserved.

Limit recursive depth. After one repair reveals another non-blocking layer, record it with evidence and continue toward the package exit unless it is P0/P1.

### 18.4 Ticket balance

A package should not create more unresolved P0/P1 work than it closes. Review deferred tickets at each merge gate. Bundle mechanical sweeps and low-risk fixes instead of creating a full review cycle per tiny issue.

### 18.5 Test cost control

Run targeted tests per edit, boundary integration tests per step, and the full suite per package/milestone. Parallelize only after proving isolation. Kill orphan workers and record resource cleanup automatically.

### 18.6 Change discipline

- Preserve dirty user work.
- Make small, coherent commits.
- Do not mix architecture migration with unrelated formatting.
- Update prompt/schema/version registries with behavioral changes.
- Update tests and evidence matrices in the same change.
- Never declare a ticket closed from prose; link it to executable evidence.

### 18.7 Communication discipline for Claude Code

Claude may reason and use tools fully, but should not spend the visible context on narration. During authorized execution it should remain silent unless blocked by a material decision, credential, permission, or destructive action. Its final report should summarize outcome, files changed, verification, and unresolved blockers.

---

## 19. Key architecture acceptance criteria

Vixana is not architecturally aligned until all of these are true:

1. The product entry path invokes the Workflow Supervisor and agent kernel.
2. Every consequential scientific stage has a bounded agent role and deterministic execution path.
3. Agents exchange typed artifacts, not raw chat histories.
4. Prompts, tools, schemas, models, and decisions are versioned and digest-bound.
5. Free text cannot directly mutate state, run protected evaluation, promote artifacts, or create memory facts.
6. The supervisor cannot change the frozen target, split, metric, or protected policy.
7. Feature/model/HPO agents can use evidence and tools, then receive real observations.
8. Critics are independent enough to catch role-specific failure modes.
9. Loops have explicit reasoning, tool, experiment, time, and compute budgets.
10. Generality is proven on multiple task/dataset fixtures.
11. Protected outcomes are invisible to development agents and memory.
12. One connected study produces a verifiable acceptance bundle.
13. The deterministic control can be run for ablation, but it is labeled as a control.
14. The UI/export shows agent decisions and evidence without exposing private chain-of-thought.
15. Failures, timeouts, quarantines, and abstentions remain part of the record.

---

## 20. Priority risks

| Risk | Why it matters | Required mitigation |
|---|---|---|
| Agent layer postponed again | Product becomes conventional AutoML | Insert kernel/supervisor before continuing old WP4–WP10 path |
| Agents receive too much authority | Leakage, irreproducibility, unsafe actions | Typed proposals and deterministic command guards |
| Current dataset overfits architecture | Silent failure on next dataset | Fixture ladder, constant sweep, semantic prompts |
| Prompt sprawl | Conflicting behavior and impossible regression | Layered prompt registry and role fixtures |
| Swarm/model sprawl | VRAM/RAM cost without intelligence gain | Logical roles, shared sequential models, measured routing |
| Critic theater | Same model approves itself without evidence | Aspect checks, separate context/model where valuable, external observations |
| Memory contamination | Old mistakes or protected results steer search | Visibility classes, validation, expiry, supersession |
| Research prompt injection | Web text changes tools/policy | Read-only isolated broker, strict grammar, citation/capability review |
| Code-lab escape | Secrets/data/process compromise | Real OS/process isolation, not AST alone |
| Endless recursive audits | Finish line does not move | P0/P1 rules, one critique round, depth limits, ticket discipline |
| Full-suite cost | Hours lost per small edit | Test pyramid and package-level full gates |
| Governance mistaken for product | Valid foundation but no intelligent workflow | Connected agentic slice as next visible milestone |
| Accuracy chase | Leakage or overfitting disguised as progress | OOF truth, frozen selection, no protected feedback |
| External API dependency | Privacy/cost/availability risk | Provider-neutral late gate and local fallback |

---

## 21. Definition of done

### Architecture realigned

- Repository truth settled.
- Agent-first ADR accepted.
- Existing WP work mapped to corrected roadmap.
- Universal kernel, prompt registry, supervisor, and context builder integrated.

### First agentic connected proof complete

- Classification and regression fixtures run through agents, tools, governance, selection, and protected fixture events.
- Negative cases prove illegal features, parameters, authority, memory, and prompt injection are denied.
- Acceptance bundle verifies offline.

### Production accepted

- Clean install and public UI/API workflow pass.
- Multiple real/public development datasets show generality.
- Resource limits and recovery are proven on target hardware.
- Isolation, security, concurrency, crash, and replay tests pass.
- Final report includes all failures and limitations.

### Scientific agent claim allowed

- Preregistered equal-budget comparisons across multiple datasets are complete.
- Vixana-minus-agents is treated as a control.
- Results support precise role/task-specific claims, not universal hype.

---

## 22. Immediate instruction for Claude Code

Paste the following into Claude Code together with this document:

```text
This document is the controlling architectural direction for Vixana.

Vixana is an agent-first system. Agents are the central reasoning, hypothesis,
diagnosis, critique, research, and coordination brain. Deterministic services are
their governed tools, validators, actuators, and scientific authority boundary.
Do not reinterpret Vixana as a conventional AutoML pipeline with optional agents.
An agent-free path is allowed only as a control, fallback, or infrastructure test.

First work in read-only planning mode. Inspect /home/shady/Vixana and produce a
Repository Truth and Realignment Report that:

1. records repository root, remotes, branch, HEAD, and dirty state;
2. verifies the actual WP0-WP3 status from bytes, tests, and artifacts;
3. settles the WP0 v13 archive/source-pack status and hashes;
4. maps the current call graph, agents, prompts, tools, state, custody, trials,
   protected evaluation, UI, export, and tests;
5. finds every dataset-specific constant or assumption;
6. maps existing deliverables into the corrected WP-A roadmap;
7. identifies what to keep, modify, or retire;
8. proposes the smallest file-by-file change that inserts the universal agent
   kernel, prompt registry, supervisor, typed handoffs, and evidence retrieval
   into the connected product spine;
9. lists targeted, integration, connected, and negative acceptance tests;
10. states stop conditions and preserves all existing user changes.

Do not edit during the first pass. Do not invent repository facts. Label claims
VERIFIED, REPORTED, PARTIAL, PLANNED, CONTRADICTED, RETIRED, or UNKNOWN.

After I approve the report, implement only the approved scope. Think and use tools
fully, but do not narrate progress. Contact me only for a genuinely blocking
decision, permission, credential, or destructive action. At completion, report
the outcome, files changed, tests/evidence, and unresolved blockers concisely.

Do not continue automatically into the old agent-free WP4-WP10 sequence. Preserve
valid WP0-WP3 governance work, then integrate the agent kernel and supervisor so
all later scientific stages are agent-led and tool-governed.
```

---

## 23. Final position

The earlier work was not wasted. Canonical identity, custody, state, protected evaluation, artifact lineage, signatures, and deterministic scoring are exactly what a serious agentic system needs. The mistake was the roadmap interpretation that treated those mechanisms as the product and agents as a late optional feature.

The right continuation is neither “discard the pipeline and build a chat swarm” nor “finish an agent-free AutoML system and add prompts later.” The right continuation is:

```text
preserve the deterministic governance skeleton
+ insert the universal agent brain and supervisor now
+ make prompts, handoffs, evidence, and memory first-class contracts
+ let agents lead every scientific stage through governed tools
+ prove generality across different datasets and task types
+ preserve a deterministic control only to measure agent value
+ ship only after one connected, replayable, protected evidence chain exists
```

That architecture matches Vixana's intended identity: an intelligent team that can understand unfamiliar hard tabular problems, use rigorous tools, challenge itself with evidence, and produce results that remain scientifically trustworthy.
