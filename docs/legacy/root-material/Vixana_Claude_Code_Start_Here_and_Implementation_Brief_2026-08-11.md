# Vixana — Claude Code Start-Here Brief and Implementation Mandate

**Prepared:** 11 August 2026  
**Audience:** A fresh Claude Code session with no prior knowledge of Vixana  
**Repository expected at:** `/home/shady/Vixana`  
**Hard classification fixture:** `/home/shady/Vixana/test/nada test/train.csv`  
**Companion execution authority:** `Vixana_Enhanced_Agent_First_V1_V8_Execution_Plan_2026-08-11.md`

---

## 1. Read this first

You are entering an existing project called **Vixana**. Do not infer its purpose from isolated source files, old work-package names, or a conventional AutoML architecture. Its direction was recently corrected and is now settled.

Read these two documents completely, in this order:

1. **This document** — the product purpose, architectural meaning, current situation, non-negotiable rules, dataset role, and implementation mandate.
2. **`Vixana_Enhanced_Agent_First_V1_V8_Execution_Plan_2026-08-11.md`** — the controlling V-0 through V-8 package definitions, contracts, gates, tests, comparison design, and claim limits.

The second document is the detailed implementation plan. This document explains why that plan exists and how to interpret it. If an older roadmap conflicts with the enhanced V1–V8 plan, the enhanced plan controls.

After reading both documents:

- inspect the real repository in read-only mode as V-0 requires;
- reconcile the plan with actual repository bytes, tests, Git state, and runtime capabilities;
- create `V0_RECON_REPORT.md`;
- then implement V-1 through V-8 sequentially, package by package;
- do not produce another broad architecture proposal;
- do not postpone agents to a later phase;
- do not wait for routine approval between packages unless a gate fails, a destructive action is required, a necessary product choice is genuinely missing, or the requested action exceeds the authority granted here.

This document supersedes only the earlier instruction to remain read-only after V-0 and wait for a separate V-1 authorization. The owner is now authorizing implementation of the approved V1–V8 plan. It does **not** supersede the plan's architecture, package boundaries, scientific rules, negative tests, or acceptance gates.

If V-0 discovers that a package assumption is factually wrong, adjust the smallest implementation detail necessary and record the discrepancy. Do not use a normal repository discrepancy as an excuse to reopen the product architecture.

---

## 2. What Vixana is

Vixana is a **general-purpose, local-first, agent-led machine-learning research system for difficult supervised tabular classification and regression**.

It should operate like a disciplined team of AI research agents working through governed tools. The agents are the system's reasoning and coordination brain. They understand an unfamiliar dataset, frame the scientific problem, form hypotheses, choose experiments, interpret evidence, challenge weak conclusions, revise strategy, and decide when further work is or is not justified.

Deterministic services are the team's tools and scientific authority boundary. They compute profiles, own row and split commitments, fit transformations inside folds, train models, calculate metrics, enforce budgets, apply legal state transitions, protect confirmation data, sign evidence, and verify outcomes.

The central operating rule is:

> **Agents decide what to investigate and why. Deterministic tools establish what happened. Policy and custody determine what is allowed.**

This is not ordinary AutoML with an LLM chat layer added on top. It is an agentic scientific workflow in which prompts, context construction, role boundaries, shared state, handoffs, evidence, critique, budgets, tool permissions, and stopping rules are first-class product components.

### 2.1 The intended product

Given a new supervised tabular problem and a bounded compute budget, Vixana should:

1. understand the explicit study request and identify missing or unsafe assumptions;
2. inspect the dataset through deterministic profiling tools;
3. determine or validate task type, metric, split strategy, group/time semantics, and uncertainty policy;
4. create falsifiable data, feature, model, and experiment hypotheses;
5. execute only legal, fold-safe, budgeted experiments through typed tools;
6. learn from measured observations rather than from imagined self-reflection;
7. use an independent critic and deterministic validators to reject leakage, invalid framing, weak evidence, unsupported claims, or illegal actions;
8. prioritize subsequent experiments based on expected information and value;
9. freeze a reproducible finalist and its entire recipe;
10. perform protected evaluation only through the custodian after the cohort and criterion are committed;
11. produce a connected evidence bundle that another process can verify offline;
12. explain what was tried, what failed, why the winner was chosen, how resources were spent, and what limitations remain.

### 2.2 The goals

Vixana has three simultaneous goals. Do not force the owner to choose only one:

1. **Predictive performance:** improve the quality of solutions through agentic reasoning, semantic feature hypotheses, model-family strategy, experiment selection, diagnosis, ensembling, calibration, and revision.
2. **Scientific trustworthiness:** ensure that improvements are leakage-safe, fold-local, reproducible, attributable, fairly compared, and protected from confirmation feedback.
3. **Generality:** make the engine, agents, prompts, contracts, and tools work beyond the current competition-derived dataset.

The product objective is:

> Build an agent-first ML research system that can outperform strong non-agent baselines on difficult datasets under fair compute budgets, while producing trustworthy, reproducible, and independently verifiable evidence.

This is an objective to pursue and measure, not an accuracy promise. The system must report losses and null results honestly.

### 2.3 The research question

Vixana should measure whether a governed agent team makes better scientific decisions than:

- a fixed deterministic policy using the same Vixana tools;
- one consolidated generalist agent using the same tools;
- a strong external AutoML system under a comparable budget.

The research question is not limited to whether one feature agent invents one useful transform. Agent value may appear in:

- dataset and semantic interpretation;
- target, metric, validation, group, and time-risk framing;
- leakage and identity-risk detection;
- feature and representation hypotheses;
- model-family and legal search-space selection;
- experiment prioritization and stopping;
- failure, residual, slice, and instability diagnosis;
- strategy revision;
- ensemble, calibration, and threshold reasoning;
- critic rejection of invalid proposals;
- cross-dataset transfer of validated methods;
- efficient use of compute and experimental budget.

An individual role may later prove unhelpful and be repaired, consolidated, or deactivated. That does not redefine Vixana as an agent-optional product. The deterministic path exists as a control, reproducibility harness, diagnostic, and fallback—not as the intended operating architecture.

---

## 3. What Vixana is not

Vixana is not:

- a model or pipeline specialized to one CSV;
- a fixed preprocessing recipe with decorative agent narration;
- unrestricted autonomous code generation;
- a promise to reach a predetermined score;
- an LLM trusted to calculate its own metrics or certify its own work;
- a system that repeatedly looks at a holdout until a score improves;
- a microservice rewrite for architectural aesthetics;
- a permanent swarm with one physical model per logical role;
- an excuse to spend indefinitely on contracts without connecting the agentic research loop;
- an excuse to chase accuracy without custody, fold safety, or reproducibility.

Do not hardcode current row counts, ratios, labels, columns, target names, thresholds, metric direction, dataset paths, class balance, competition assumptions, or expected scores into static prompts or engine logic.

Dataset-specific values belong in a committed study manifest and evidence bundle. The executable, schemas, role contracts, and static prompt templates must remain general.

---

## 4. Why agents are central

The agents are not optional enhancements scheduled after a conventional pipeline is complete. They are the operating architecture.

A deterministic optimizer can search a space that humans already defined. Vixana's agents must help decide what space is scientifically sensible, what the columns may mean, what split can be trusted, what evidence is missing, which model family is compatible, which experiment will be informative, why a result failed, whether an apparent gain is credible, and when the strategy should change.

That intelligence must be bounded. An agent is allowed to propose and reason; it is not allowed to silently mutate authoritative state or declare its own score true.

The architecture therefore separates three forms of authority:

| Plane | Responsibility | Examples |
|---|---|---|
| Agent reasoning | Decide what question or action should be proposed and why | hypotheses, experiment strategy, diagnosis, critique, stop/continue recommendations |
| Deterministic execution | Measure what actually occurred | profiling, folds, transformations, training, scoring, residuals, resource accounting |
| Policy and custody | Decide what is permitted and commit protected state | split commitments, budgets, legal transitions, frozen cohorts, confirmation access, receipts |

No plane substitutes for the others.

---

## 5. The initial agent team

The first connected slice uses six logical roles. Logical roles may share one local model sequentially; they are separated by distinct profiles, prompts, evidence scopes, schemas, context resets, and authority rules.

### 5.1 Workflow Supervisor

Maintains the study objective, delegates one bounded next task, allocates budgets, routes verifier results, and decides whether to continue, stop, repair, abstain, or escalate.

It cannot calculate metrics, see protected labels, sign evidence, or force illegal state transitions.

### 5.2 Data and Split-Risk Agent

Interprets deterministic profiles and proposes semantic roles, identifiers, possible leakage, group structure, time structure, prediction-unit ambiguity, and split risks.

It cannot modify the dataset, silently choose the target, commit rows, or create a protected partition.

### 5.3 Framing Agent

Proposes task type, primary metric, direction, validation policy, uncertainty assumptions, and later a metric-aware `ConfirmationCriterion`.

It cannot commit the manifest, folds, criterion, or protected result.

### 5.4 Feature Scientist

Proposes semantic and statistical transform hypotheses with requirements, expected observations, costs, leakage risks, and falsification tests.

It cannot run arbitrary generated code, fit outside folds, score itself, or inspect protected outcomes.

### 5.5 Model and Experiment Strategist

Selects a bounded model portfolio, proposes legal search spaces, prioritizes experiments, reads OOF/trial/residual evidence, diagnoses plateaus and failures, revises strategy, and recommends stopping when marginal value is low.

It cannot invoke unregistered libraries or parameters, exceed budget, calculate authoritative metrics, or promote a candidate by declaration.

### 5.6 Independent Critic

Attacks leakage, invalid framing, weak evidence, overfitting, capability mismatch, dataset coupling, and unsupported conclusions. It sends an immutable `VerifierResult` directly to the supervisor and ledger.

It cannot edit the criticized proposal, execute the experiment, suppress its verdict, or certify itself.

Future roles may specialize research, ensembling, calibration, audit, or export, but the V1–V8 plan defines what belongs in this cycle. Do not broaden the first slice unless a failing gate proves the need.

---

## 6. How the system should think and act

Every logical role uses one universal, bounded loop:

1. The supervisor issues a typed `TaskEnvelope`.
2. The retrieval layer produces a bounded `EvidenceBundle` with provenance, contradictions, missing evidence, and visibility controls.
3. A specialist produces a typed, falsifiable proposal and legal tool requests.
4. Schema and policy guards validate the proposal and requested authority.
5. A deterministic tool executes and produces an immutable `Observation`.
6. The specialist may revise once if the new observation justifies revision.
7. The critic receives an independent evidence view and emits `VerifierResult` directly to the supervisor.
8. The specialist emits an `AgentDecision` linked to evidence and verifier results.
9. The supervisor accepts, rejects, requests one bounded repair, escalates, or stops.
10. The ledger records the decision. Reusable memory is promoted only through a separate validation path.

Long chat transcripts are not handoffs. Free-form prose may explain a decision for the user, but only validated typed records can drive execution.

The default depth is one critique/repair round. A second round requires genuinely new evidence. Otherwise create a bounded ticket, reject, abstain, or stop. Do not let one package become endless recursive investigation.

---

## 7. Prompts, context, and memory are product components

Do not scatter giant prompts through source files. Each role prompt must be versioned, hashed, tested, and assembled from:

1. a global Vixana constitution;
2. the bounded role contract;
3. the explicit study contract;
4. the current task envelope;
5. a bounded evidence bundle;
6. only the tools permitted for that role;
7. the exact output schema.

Prompts must require:

- evidence-linked factual claims;
- falsifiable hypotheses;
- an expected measurable observation;
- cost and risk declarations;
- stop and falsification conditions;
- explicit uncertainty;
- legal `ABSTAIN`, `INSUFFICIENT_EVIDENCE`, and `REQUEST_REPAIR` outcomes.

Static prompts must not include fixture-specific column names or competition tricks. Dynamically rendered dataset facts may include actual column names only when they come from a committed manifest or cited evidence and are treated as untrusted data, not as instructions.

Memory must distinguish immutable events, current validated facts, superseded facts, contradictions, failures, and proposals. Protected confirmation or terminal results must never enter proposal-visible retrieval or memory.

---

## 8. Deterministic capabilities are agent tools

The Vixana tool layer should expose typed capabilities such as:

- dataset profiling and fingerprinting;
- task and metric validation;
- identity, group, time, overlap, and leakage analysis;
- split proposal and custody commitment;
- fold-safe feature validation and execution;
- model capability and parameter-schema queries;
- OOF experiment execution and scoring;
- residual, slice, stability, and uncertainty reports;
- budget and resource accounting;
- candidate freezing;
- protected cohort scoring;
- evidence-bundle construction and offline verification.

Each tool must declare input/output schema versions, authority requirements, side effects, timeouts, resource accounting, error codes, and emitted evidence.

Before V-8, agents may use only registered model families, typed tools, and allowlisted transformations or a declarative transform language. Do not execute agent-generated Python, shell, SQL, package installation, arbitrary imports, `eval`, `exec`, unrestricted files, network requests, or secrets.

V-8 may introduce a hardened code-lab boundary if the approved plan and tests require it. Generated code must never run inside the agent or protected-scoring process.

---

## 9. Scientific rules that cannot be weakened

### 9.1 Explicit study request

Every run needs a typed study request containing at least:

- dataset reference and digest;
- explicitly provided target column;
- prediction unit and objective;
- task type or `AUTO_WITH_VALIDATION`;
- primary metric and direction;
- class/cost semantics when applicable;
- explicit group/time fields or explicit absence;
- development-validation policy;
- protected-partition policy;
- compute and experiment budget;
- allowed capabilities and seeds;
- privacy and export policy.

Vixana must never silently guess the target. If the repository does not contain an authoritative manifest for a dataset, ask one concise blocking question or mark the study `INCOMPLETE`.

### 9.2 Fold locality

All learned preprocessing, feature fitting, encoding, imputation, selection, calibration, and model fitting must occur inside the legal development folds. Agents may propose transforms; deterministic execution proves fold safety.

### 9.3 Protected evaluation

V-4 and V-5 use development/OOF evidence only. They must not inspect confirmation labels, outcomes, or row-level protected predictions.

Before V-6:

1. every comparison arm completes development under committed budgets;
2. experiment pools close;
3. finalists and recipes freeze;
4. one comparison cohort and its order freeze;
5. a metric-aware `ConfirmationCriterion` is validated and committed;
6. only then may an isolated custodian perform one atomic protected comparison;
7. only aggregate results and receipts are returned after the full cohort finishes;
8. the entitlement is consumed and cannot be reused for strategy revision.

`target_metric` is advisory metadata only. It must never determine confirmation, promotion, or terminal eligibility.

### 9.4 Fair comparison

V-6 compares four preregistered arms:

| Arm | Meaning |
|---|---|
| A | Fixed deterministic Vixana policy using the same legal capability set |
| B | One consolidated agent using the same Vixana gateway and budget |
| C | Full six-role agent team |
| D | AutoGluon or one preregistered strong available external AutoML alternative |

Primary fairness uses the same development data, metric, hardware class, and wall-clock budget. LLM inference time counts against the agent arm. Trials, failures, model calls, tokens, CPU/GPU time, peak RAM, and timeouts must be reported rather than hidden.

The mock brain remains permanently as a regression and reproducibility fixture. It is a fair ML control only if its deterministic policy receives the same deterministic capabilities and an equivalent experiment budget.

### 9.5 Honest claim limits

Two datasets and limited seeds are pilot evidence, not proof of universal generality. Do not claim that agents always improve accuracy, that one role's failure invalidates the agent architecture, or that a mock harness is equivalent to a strong baseline.

---

## 10. The hard test dataset

The owner has provided this local path:

```text
/home/shady/Vixana/test/nada test/train.csv
```

The space in `nada test` is part of the path. Quote the path correctly in commands and configuration.

This dataset is deliberately difficult and is derived from a competition context. It exists to expose weaknesses in Vixana. It is **not** the product, the target market, or the architecture specification.

### 10.1 Correct use

- Resolve and fingerprint the actual file during V-0 without modifying it.
- Find the authoritative target, task, metric, group/time semantics, and any existing custody commitments from repository evidence.
- Do not silently infer the target from filename, column order, cardinality, or old hardcoded entry points.
- Bind every dataset-specific value through a study manifest.
- Use it as the difficult classification fixture for V-4 when its study contract and custody state permit.
- Keep protected data outside the agent and ordinary tool processes.
- After V-8, use it for a fresh governed deployment/acceptance run only under the plan's custody, freeze, criterion, and evidence rules.
- Add a materially different regression study at V-5. Passing only this CSV is not generality.

### 10.2 Prior exposure caution

V-0 must determine whether this exact file or its rows have already been used in earlier development, confirmation, terminal evaluation, or manually inspected scoring.

- If an untouched committed protected partition still exists, preserve it exactly.
- If a confirmation entitlement was consumed, do not reset or reuse it.
- If protected labels or outcomes were already exposed, the dataset may still be used for functional/deployment testing, but it cannot support a claim of fresh unbiased protected performance.
- A fresh protected-performance claim then requires genuinely fresh held-out data or another scientifically valid untouched commitment.

Do not manufacture a clean scientific history by creating a new identifier for previously exposed rows.

---

## 11. Current project situation

The repository has undergone substantial governance and planning work. Earlier reports claimed WP0, WP1, and WP2 were complete and WP3 was near completion. A separate receiving environment could not independently freeze WP0 because an archive was never transferred there. Therefore, neither the optimistic status nor the earlier rejection should be treated as the current repository truth.

Claude Code has direct access to `/home/shady/Vixana`, so V-0 must settle the real state from:

- repository bytes;
- Git branch, HEAD, worktree, and history;
- tests and conformance registry;
- actual schemas and importers;
- runtime/library capability probes;
- data custody and entitlement records;
- existing artifacts and receipts.

The valid governance work should be preserved where verified. The plan must not throw away canonical identity, signing, partition custody, state-machine rules, confirmation-before-terminal controls, typed intake patterns, conformance tests, or deterministic mock seams merely because the architecture is now explicitly agent-first.

At the same time, do not continue deepening foundation work indefinitely. The correction is to connect the agentic scientific loop now while retaining the minimum trusted substrate.

Earlier roadmaps that placed agents around WP11 or described them as optional are superseded. Use their verified code and useful evidence, not their obsolete sequencing.

---

## 12. The approved implementation route

The companion document contains the binding details. The intended sequence is:

### V-0 — Read-only bounded preflight

Map the repository, tests, contracts, hardcoded `target_metric` uses, runtime capabilities, relevant importers, dataset identity, and current failures. Produce `V0_RECON_REPORT.md`. This is not a new research campaign.

### V-1 — Complete the typed evidence spine

Implement or reconcile `Observation`, `VerifierResult`, `AgentProfile`, and `AgentDecision`; canonicalize them; bind digests and references; prevent untyped mappings from crossing the kernel boundary.

### V-2 — Bounded evidence and retrieval

Complete the minimum `EvidenceBundle` and deterministic retrieval behavior needed by the slice: provenance, visibility, protected denial, stale/superseded handling, contradictions, missing evidence, bounded context, and replay trace. Do not build a retrieval platform.

### V-3 — Supervisor and permanent control harness

Implement finite supervisor actions, H0–H4 effort budgets, stop/abstain/escalate behavior, bounded repair, timeout/cancel/orphan handling, the deterministic mock loop, and the fair deterministic/single-agent control definitions.

### V-4 — Connected six-role classification development slice

Connect the verified local model through the existing adapter seam. Run the full team on the hard fixture using only development/OOF evidence. The team must materially control at least one feature decision and one model/experiment decision. Produce an offline-verifiable `DevelopmentBundle`.

### V-5 — Same engine on materially different regression

Use the same executable, schemas, agent kernel, and role contracts with a new explicit study manifest. Include lower-is-better metrics, changed data characteristics, outliers, identifiers, group/time risk, and weak/no-signal stopping cases.

### V-6 — Frozen four-arm protected pilot

After all arms, budgets, finalists, criteria, and cohorts are frozen—and after minimum scorer isolation passes negative tests—run the first atomic protected comparison on classification and regression. Release aggregate results only after the cohort completes.

### V-7 — Role and mechanism diagnosis

Use development OOF/repeated-CV evidence to ablate roles and mechanisms under equal tool and compute budgets. Repair, consolidate, or bound unhelpful roles. Do not repeatedly reuse protected confirmation.

### V-8 — Enforced process and authority isolation

Separate reasoning, tools, custody/scoring, signing, and any future code lab into least-privilege processes. Prove denial, crash recovery, idempotency, tamper evidence, secret isolation, mount/IPC restrictions, and protected-memory exclusion. Then run a fresh connected governed acceptance study before claiming production-grade deployment.

Progress is measured by passed V-gates and working connected evidence—not ticket count, document size, or the appearance of activity.

---

## 13. Implementation discipline

For every V-package:

1. state the exact finite scope;
2. identify the contracts and files that must change;
3. commit focused tests and attack cases first;
4. implement only the package;
5. run change-aware local tests;
6. run expensive integration gates only at the milestones required by the plan or by affected surfaces;
7. independently re-derive the acceptance evidence from bytes and outputs;
8. issue `PASS`, `FAIL`, or `INCOMPLETE`;
9. continue only after `PASS`;
10. ticket non-blocking discoveries instead of recursively expanding the package.

Do not weaken a failing test to make a gate pass. Do not trust approximate counts. Derive exact references and registries mechanically. Preserve unrelated user changes in a dirty worktree. Do not rewrite the repository, delete history, reset protected state, or install packages without explicit need and authority.

Use focused tests during implementation. The full gate should run at defined integration points and when relevant surfaces change; do not waste hours rerunning an unchanged global suite after every small edit.

---

## 14. Required implementation outputs

Keep the repository's existing conventions where verified, but ensure the cycle ultimately produces:

- `V0_RECON_REPORT.md`;
- versioned schemas for the agent/evidence spine;
- role profiles and prompt digests;
- a bounded evidence retrieval trace;
- immutable observations and verifier results;
- supervisor decisions and budget ledger;
- complete experiment ledger including failures;
- development closure and frozen-candidate receipts;
- classification and regression `DevelopmentBundle`s;
- four-arm comparison registrations and resource commitments;
- isolated aggregate-only protected scorer receipts;
- V-6 pilot comparison tables;
- V-7 role/mechanism contribution report;
- V-8 security/authority negative-test evidence;
- a fresh post-isolation governed acceptance bundle;
- concise operator instructions for running the deployed system on a new explicit study manifest.

Every consequential artifact should be digest-bound and connected. An offline verifier should detect mutation, missing parents, schema incompatibility, illegal state, or incomplete evidence.

---

## 15. Definition of done

This cycle is not done because classes exist, tests are numerous, an agent produced text, or one CSV obtained a score.

It is done when all of the following are true:

1. A user can provide an explicit unfamiliar supervised-tabular study.
2. A bounded supervisor and specialist team can reason through typed evidence and governed tools.
3. The team can execute, critique, revise, and stop using measured OOF evidence.
4. The engine works on the difficult classification fixture and a materially different regression study without fixture-specific code changes.
5. A fair four-arm pilot is frozen before protected evaluation and scored atomically.
6. Role/mechanism effects are diagnosed without redefining the product around one result.
7. Protected data, signing, and authority are separated from the agent process by executable boundaries.
8. A fresh governed post-isolation run produces a verifiable acceptance bundle.
9. The deployment can be invoked on `/home/shady/Vixana/test/nada test/train.csv` through an explicit manifest without treating the path or its columns as hardcoded architecture.
10. Claims remain limited to the evidence actually produced.

---

## 16. Your immediate mandate

Do the following now:

1. Read this entire document.
2. Read `Vixana_Enhanced_Agent_First_V1_V8_Execution_Plan_2026-08-11.md` in full.
3. Enter `/home/shady/Vixana` and perform V-0 read-only reconnaissance.
4. Create `V0_RECON_REPORT.md` with exact facts and discrepancies.
5. If no genuine blocker invalidates V-1, begin implementing V-1 immediately.
6. Continue sequentially through V-8, respecting every package gate and stopping on `FAIL` or `INCOMPLETE` until corrected.
7. Use `/home/shady/Vixana/test/nada test/train.csv` only under the dataset rules in this brief and the companion plan.
8. At completion, run the fresh governed post-isolation acceptance/deployment test and produce operator instructions plus the final evidence bundle.

Do not answer with another high-level roadmap. Do not debate whether agents are necessary. Do not demote the agent team to an optional feature experiment. Do not replace the approved V-series with the older WP sequence.

Implement the approved plan carefully, preserve verified existing work, and make every claim earn its evidence.

