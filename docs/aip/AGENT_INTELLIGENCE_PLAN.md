# Vixana — Agent Intelligence Plan (AIP)

> PERSISTED VERBATIM 2026-08-23. A prior plan was lost to context compaction because it
> lived only in chat. This file is the authority; memory notes point at it, never replace it.

**Status:** proposed. Extends the realignment plan with the agent reasoning layer that
V-1→V-5 built contracts for and nothing has yet exercised.
**Scope:** how Stage 1/2/3 agents reason, research, debate, propose experiments, remember
results, and learn from failed experiments — plus search policy, budget controller,
termination rules.
**Mode:** Claude plans, recons, writes attacks and pre-commitments. Codex implements.
Every phase has an acceptance gate. Read-only until each phase is ruled.

## Part 0 — The benchmark report cannot be used as evidence, and must be reconciled first
**Phase 0. Nothing else starts until it closes.**

### 0.1 The report's root-cause analysis is falsified by published baselines
Report attributes `bank-marketing` (AUC 0.5002) and `blood-transfusion` (0.5264) to
"an empirical Bayes error ceiling ≈0.50–0.65 AUC" from duplicate rows with opposing labels.
**That claim is false.**

| dataset | Vixana | published tuned baseline | gap |
|---|---|---|---|
| bank-marketing (#1461) | 0.5002 | CatBoost ~0.766, LightGBM ~0.765, XGBoost ~0.765 | -0.27 |
| blood-transfusion (#1464) | 0.5264 | FastAIMLP ~0.754-0.756, MNCA ~0.756, TabPFNv2 ~0.755; best AutoML ~0.756; best human ~0.802 | -0.23 |
| concrete (#1480) | R2 0.0848 | GBM-class ~0.90 | -0.8 |
| california_housing (#540) | R2 -31.2 | ~0.85 achievable | catastrophic |

AUC 0.5002 is chance. **These are pipeline defects the audit rationalised as data
properties** — a wrong explanation closes the investigation.
**Action:** every "noise ceiling"/"Bayes error" claim retracted pending re-derivation.

### 0.2 Two results are above what the data admits — a leakage signature
`vehicle` (#1504) seeds: `[0.5938, 0.9871, 0.9974, 0.8582, 1.0000]`. Vehicle silhouette
does not admit 1.0000. A 0.59→1.00 spread on 846 rows is two different computations.
**Treat 1.0000 as a leakage detector firing.** Same shape in `car` (0.5578→0.9072) and
`bank-marketing` (0.3827→0.7234). **Seed spread of 0.3+ AUC is a defect signature.**

### 0.3 The report's provenance is unestablished
1. **What harness ran it.** B-1 established the governed path cannot complete a study
   (`criterion_ref` None, confirmation INCONCLUSIVE). A 19-dataset benchmark therefore did
   NOT run on the governed path. Derive which module ran it, as the `v6_arms` bypass was
   derived. If it bypasses the reasoning plane, every agent-contribution claim is about
   something else.
2. **Seeds versus folds.** Report says "5-fold CV" and reports 5-element seed arrays.
   Different quantities. Derive which ran.
3. **Secondary metrics have no seed arrays.** Accuracy reported for AUC-primary datasets
   and vice versa, no per-seed values. Under the report's own "Zero Estimation" policy an
   unbacked number is not admissible. Derive or retract.

### Phase 0 acceptance gate
- Every score re-derived, or report marked superseded.
- `vehicle` 1.0000 explained by a NAMED mechanism.
- Harness identified and its relationship to the reasoning plane stated.
- Every "Bayes ceiling" claim measured or retracted.

## Part 1 — Search policy
MLE-bench: tree-search agents earned ~4x the medal rate of the best linear agent, credited
to scaffolding (planning, backtracking, learning from failure) not model capability.
Vixana's loop is linear: Stage 1→2→3→4→5, each once, no backtracking.

### 1.1 Adopt the search-policy tuple explicitly
```
StudySearch = (F, pi_sel, O, pi_op, tau)
F       fitness      — how a candidate is scored, and how noisily
pi_sel  selection    — which existing node to expand next
O       operators    — transformations producing a child
pi_op   operator     — which operator to apply
tau     termination  — when to stop, including stopping because it is futile
```
**Node = a complete candidate pipeline specification**, not a code string: framing (target
transform, restriction, metric), feature recipe, model family + hyperparameters, validation
scheme. Typed, hashable, reproducible. A node is a `Proposal`; deterministic services fit
and score it; nothing an agent emits executes.

### 1.2 F — fitness must carry its own uncertainty
Score + dispersion + fold profile. OOF, fold-local, per-fold values retained. Selection must
consider dispersion (0.80±0.01 != 0.80±0.15). **Generalisation gap is first-class**:
search score − confirmation score. A search improving OOF while the gap widens is
overfitting the search partition.

### 1.3 pi_sel — selection, and the end of linearity
Best-first with an exploration term. NOT full MCTS (search algorithm is not the bottleneck).
Must be able to: return to an earlier node; abandon a subtree; refuse to expand.

### 1.4 O — the operators are the bottleneck (highest leverage)
| operator | owner | produces |
|---|---|---|
| reframe | framing agent | different target transform, metric, or subpopulation |
| add_feature | feature agent | typed feature expression over the closed grammar |
| drop_feature | feature agent | removal justified by residual/importance observation |
| change_family | model agent | different family with a stated reason |
| retune | model agent | hyperparameter refinement within the family |
| change_validation | framing agent | different fold construction/stratification/grouping |
| repair | any | targeted fix for a NAMED failure, not a redraft |
| ensemble | ensemble agent | combine nodes with a stated complementarity claim |
| ablate | critic | remove one component to measure its contribution |

- **`repair` is distinct from `redraft`.** Abandoning failed solutions wastes the budget
  that produced the failure.
- **Targeted refinement beats stage-hopping.** An operator states WHICH component and why.

### 1.5 pi_op — where agent reasoning actually pays
Given this node, its residuals, failures, and column semantics: which operator is most
informative next? Measurable against a random operator policy at equal budget.

## Part 2 — Termination and budget
`blood-transfusion` is 748 rows x 4 features. Six hours without stopping is **the absence
of tau**.

### 2.1 tau as an object, four independent triggers
```
1. BUDGET_EXHAUSTED   wall-clock or evaluation-count limit
2. PLATEAU            no node improved best-fitness by > MDE in K expansions
3. FUTILITY           best fitness below floor and trend flat
4. CEILING_REACHED    best fitness within MDE of a MEASURED achievable ceiling
```
Each produces a DISTINCT recorded outcome. "Budget ran out" != "problem solved".

### 2.2 Budget derived from the problem (n x p, task type), committed before the run.
### 2.3 Every evaluation has a hard timeout; a timeout is `Observation(outcome=timed_out)`.
### 2.4 `STUDY_INCONCLUSIVE_INTRACTABLE` is a first-class outcome with a reason code.
### 2.5 Model-routing tax: ~60s lost to phi4-mini warmup timing out twice at 20s before
falling back to qwen3:4b-q4_K_M. Probe availability ONCE per process, cache, never retry an
UNAVAILABLE model. Routing failures are Observations. On 4GB VRAM: one generative model
resident, explicit lock against ML/GPU work.

### Phase 2 gate
blood-transfusion bounded with a recorded tau trigger; all four triggers demonstrated by
injection; a hung fit killed and surfaced as timed_out; budget in the committed manifest
before any result exists.

## Part 3 — Agent reasoning: prompt architecture
Versioned, hashed, reviewed, tested, bound to the executing model. Layered: constitution →
role contract → study contract → task envelope → evidence bundle → tool schemas → output
schema. Narrow prompts per role.

### 3.1 Semantic, not procedural (highest-leverage change)
| procedural (weak) | semantic (strong) |
|---|---|
| "Propose a feature transform." | "These columns describe donation recency, frequency, volume. Identify exposure denominators and rate-like quantities; state which pairs are semantically ratio-meaningful." |
| "Choose a model family." | "Target heavily imbalanced, rare positive, features all monotone counts. State which families exploit monotonicity and which will be dominated by the majority class." |
| "Improve the score." | "Residuals concentrate in low-frequency donors. Propose one hypothesis why, and one feature testing it." |

**Generality rule, enforced by a detector:** prompts name semantic CONCEPTS, never column
names. Extend the dataset-constant detector to `prompts/`.

### 3.2 Required output structure
Evidence IDs per factual claim; a falsifiable hypothesis; an expected observation and stop
rule; a reason per tool call. `ABSTAIN`, `INSUFFICIENT_EVIDENCE`, `REQUEST_REPAIR` must be
valid outcomes. **A prompt that cannot express "I don't know" manufactures confidence.**

### 3.3 Reflection requires external evidence (schema rejection, test failure, OOF result,
residual diagnostic, resource trace). Self-criticism of an unsupported answer is not
verification.

### 3.4 The structured-output circuit breaker is the binding constraint
Last production run: Stage 4 rejected 8/8 iterations on `Code body is empty` because
"OllamaBrain structured circuit is open; using deterministic fallback." **No prompt
improvement matters while structured output is failing.** Derive: how often the circuit
opens, on which models, with what error, and what the fallback produces. Mitigations
(constrained decoding, grammar sampling, smaller schema, bounded repair-retry) need
measuring, not guessing.

### 3.5 Prompt reachability
For every prompt trace: does output become a typed Proposal, does that reach a tool call,
does the observation reach a decision. **A brilliant answer nothing consumes is worth
nothing.** `agent_loop` had no production caller; expect the same at prompt level.

## Part 4 — Debate and critique that is not theatre
### 4.1 Routing already ruled: critic → supervisor, never through the critiqued party.
`AgentDecision.verifier_result_ids` are REFERENCES. Settled; not re-litigated.
### 4.2 Debate must be able to change an outcome
`verdict` from a finite enum; `fail` BLOCKS admission. Rejections counted and classified
(leakage, overfitting, invalid inference, insufficient evidence, budget waste). **Zero
rejections across a study means the critic is not working.** Critic gets its own evidence
access — residuals, fold profiles, the gap.
### 4.3 Depth limit binding: one critique round; a second requires a NEW external observation.
### 4.4 Disagreement is a trigger for escalating reasoning budget (H3/H4), and the cheapest
signal for where the study is genuinely uncertain.

## Part 5 — Memory
### 5.1 Episodic (within a study)
Every node, operator, observation, verdict, failure = the search tree, substrate for pi_sel
and pi_op. Queryable by agents. **Failed experiments are first-class** — retrievable with
diagnosis, visible to the operator policy so it does not re-propose them.
### 5.2 Semantic (across studies)
Durable validated transferable facts. A `MemoryFact` is validated before storage: supporting
evidence IDs, a scope, falsifiable. **Contradiction and supersession explicit** — a newer
fact contradicting an older SUPERSEDES it. Facts are scoped; a fact learned on one dataset
is a HYPOTHESIS on another. No dataset column names.
### 5.3 Procedural — skill library, operator sequences indexed by problem characteristics.
Start narrow; comes AFTER P0 and P2 (a library populated from a broken executor learns
broken skills).
### 5.4 Retrieval bounded and traced. Typed indexing, BM25 or equivalent, scoped by role and
stage. `retrieval_trace` and `missing_evidence` populated on every bundle.

## Part 6 — The generalisation gap
Track `search_score − confirmation_score` per node, not just the finalist. A widening gap
across expansions is a STOP signal. Selection prefers smaller gaps at equal fitness.

## Part 7 — Measurement
### 7.1 Per-dataset targets (floors, from published baselines — VERIFY EACH before committing)
| dataset | current | must reach | stretch |
|---|---|---|---|
| bank-marketing | 0.5002 | >= 0.75 AUC | >= 0.766 |
| blood-transfusion | 0.5264 | >= 0.72 AUC | >= 0.756 |
| concrete | R2 0.085 | >= 0.85 | >= 0.90 |
| california_housing | R2 -31.2 | >= 0.75 | >= 0.84 |
| credit-g | 0.7801 | >= 0.78 | >= 0.80 |
| wilt | 0.9919 | >= 0.99 | >= 0.995 |
| car | 0.7750 | >= 0.97 acc | >= 0.99 |
| kr-vs-kp | 0.9453 | >= 0.99 AUC | >= 0.995 |
| vehicle | 0.8873 (contaminated) | re-derive after Phase 0 | — |

### 7.2 System-level metrics
Score vs strong baseline at equal budget; gain per evaluation; gain per compute-second;
fraction of expansions improving best-fitness; generalisation gap per node and at finalist;
proposals rejected by class (critic vs validator); tau trigger distribution; re-proposal
rate of already-failed nodes; per-role marginal contribution (ablation).

### 7.3 Control arms, always run
Deterministic mock brain (zero generative calls, byte-reproducible, PERMANENT);
random operator policy at equal budget; best-of-N blind at equal budget.

## Part 8 — Ordered implementation with acceptance gates
Each phase: recon → pre-commitment (closed test list, committed) → attack written and
committed RED → Codex dispatch → re-derive from bytes → gate → land or report.

| phase | content | gate |
|---|---|---|
| P0 | Reconcile the report. Trace vehicle 1.0000. Identify the harness. Retract unmeasured ceilings. | Every score re-derived or report superseded; leak mechanism named |
| P1 | Fix the executor defects P0 finds. | bank-marketing and blood-transfusion >= 0.72 AUC with an UNCHANGED agent layer |
| P2 | tau + budget controller. | blood-transfusion bounded with recorded trigger; all four triggers by injection |
| P3 | Structured-output reliability. | Schema-valid emission rate measured, above a committed threshold |
| P4 | Node representation + episodic memory. | Re-proposal rate of failed nodes = 0; tree reconstructible from artifacts |
| P5 | F, pi_sel, operator set O. | Loop demonstrably returns to an earlier node and improves from it |
| P6 | pi_op — agent operator selection, semantic prompts. | Agent policy vs random operator policy at equal budget, both datasets |
| P7 | Critic with blocking verdicts, rejection classification, disagreement escalation. | Non-zero classified rejections; a rejection demonstrably prevents a bad admission |
| P8 | Semantic + procedural memory with supersession and scoping. | A fact learned on one dataset measurably helps on another, or is recorded as not transferring |
| P9 | Full benchmark re-run, all arms, against Part 7 targets. | Targets met or missed with a named reason |
| P10 | Role ablation. | Per-role marginal contribution measured; null-value roles improved or removed |

**P0 → P3 are not agent work and must come first.**

## Part 9 — Ceilings carried, unsoftened
- Typed-proposal boundary is ADVISORY by convention, not enforced, until process isolation
  lands. A2 and C2b open: anything in-process can mint authorizations and sign payloads.
- Routing the critic to the supervisor is a design that RESISTS agent-mediated verification.
  It is not enforcement.
- The predicate is fixed; the custody is not. A committed criterion is only as binding as
  the process holding it.
- Every binary confirmation and terminal figure V5 produced before `6097018` is
  unattributable for a mechanism distinct from the row-identity one.
- Confirmation cannot rule on any production run until B-1 closes.
- **The 19-dataset report's ceiling claims are RETRACTED pending measurement.**
- Deliberation improves selection within a closed set, on one study of two, thin margin
  (1.58x dispersion against the honest control). **Nothing has yet tested whether an agent
  can propose something the harness did not contain.**
- Permanently agent-free: Stage 5a audit, finalist selection, confirmation, terminal
  evaluation. If an agent reaches any of these, the governance claim is void.

## Part 10 — Standing rules
Derive from bytes never recall (0f). Enumerate the class by AST; never re-spell a set (0ai);
an enumeration is only as complete as its filter (0al). A hardcoded absence is not a
derivation (0-BLIND); unresolvable enumeration reports unresolved, never absent. A check
searching for a NAME passes on every mention (0-NAME); a check on a check is subject to the
rule it enforces. **"What legitimately satisfies this, outside tests?"** — standing detector,
run against every new guard, judge and required input. Step 7a: trace the fix's own symbols
through the passing instrument. Step 7b: perturb something you predict will move the
instrument, before its output becomes a claim. A collection abort is a measurement failure,
not an environment failure. Prefer eliminating the gap a guard is guarding over widening the
guard. Pre-register predictions before every measurement, and report which held.
