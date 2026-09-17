# Vixana Real Workflow Supervisor

Implementation handoff for Kudix/Antigravity — 2026-08-02

## 1. Decision

Vixana needs a **Workflow Supervisor**, separate from the current stage agents and separate from the Browser/Cloud Research Agent. It is not a switch/router that merely selects the next stage. It is a stateful team manager that:

- maintains a complete, redacted run context;
- observes every stage report, request, failure, metric, and unresolved question;
- asks Stage 1, Stage 2, Stage 3, and Browser Agent targeted questions;
- challenges weak hypotheses and detects contradictions or missing capabilities;
- issues its own bounded `ResearchRequest` when the team lacks evidence;
- routes compact findings back to the exact stage and agent that can act;
- decides whether to continue, repeat, go backward, escalate, pause, or stop for repair;
- explains every decision with observable evidence and a budget impact.

This is a **supervisor-and-team conversation protocol**, not unrestricted agent-to-agent chat. Agents communicate through typed messages and immutable artifacts; the supervisor may create follow-up questions and work orders, but deterministic Vixana services decide whether those requests are valid and executable.

## 2. What the supervisor is and is not

### It is

The supervisor is a long-lived run coordinator with a working memory, a decision ledger, a budget ledger, and a capability view. It can hold a bounded dialogue such as:

`Stage 2 → Supervisor: performance plateau and feature clue`

`Supervisor → Stage 1: verify whether feature family X is derivable and fold-safe`

`Supervisor → Browser Agent: research one unresolved question about representation X`

`Supervisor → Stage 2: test only the validated proposal in a bounded comparison`

### It is not

- a replacement for deterministic scoring or the holdout firewall;
- a private-chain-of-thought collector;
- an unrestricted web agent;
- an installer or package authority;
- allowed to rewrite prompts in this phase;
- allowed to promote a model from a browser claim or a single lucky trial.

## 3. Recommended control architecture

Use a durable state-machine/graph runtime (LangGraph is a useful reference because its official supervisor pattern supports tool-based handoffs; Microsoft’s Agent Framework documentation is a second reference for workflows, checkpointing, and observability). Do not make either framework a mandatory Vixana dependency before a dependency review. AutoGen is useful historical research, but its current repository states that it is in maintenance mode.

```mermaid
flowchart TD
    A["Workflow Supervisor"] --> B["Stage 1: data and features"]
    A --> C["Stage 2: model council and HPO"]
    A --> D["Stage 3: lazy transformer branch"]
    A --> E["Browser/Cloud Research Agent"]
    A --> F["QA and deterministic services"]
```

The supervisor should call agents through a single `AgentGateway`, never by importing another agent’s private implementation. The gateway enforces identity, allowed tools, timeouts, redaction, message schemas, and cancellation.

## 4. Shared context and memory

Maintain three layers:

1. **Immutable run facts:** `BenchmarkManifest`, repaired schema profile, fold IDs, approved packages, budgets, stage versions, and artifact hashes.
2. **Working run memory:** compact summaries of stage reports, accepted/rejected hypotheses, questions, research briefs, failures, and current blockers.
3. **Long-term lessons:** redacted, versioned patterns such as “frequency encoding improved fold 1 but increased variance”; never store raw holdout facts or unrestricted private reasoning.

Every memory item must include `run_id`, `source_agent`, `timestamp`, `artifact_ids`, `confidence`, `visibility`, and `expires_at`/supersession information. The supervisor receives summaries and evidence pointers, not full transcripts by default.

## 5. Typed contracts

Add these contracts beside the existing QA contracts:

```python
class AgentObservation:
    observation_id: str
    run_id: str
    stage: str
    agent: str
    claim: str
    evidence_ids: list[str]
    uncertainty: str
    unmet_need: str | None
    capability_gap: str | None

class SupervisorQuestion:
    question_id: str
    recipient: str
    question: str
    allowed_evidence: list[str]
    response_schema: str
    deadline_seconds: int

class SupervisorWorkOrder:
    order_id: str
    target_stage: str
    objective: str
    hypothesis: str
    required_evidence: list[str]
    max_trials: int
    max_wall_seconds: int
    parent_decision_id: str

class LoopDecision:
    decision_id: str
    action: str  # continue, repeat_stage, ask_agent, research, backtrack, escalate_stage3, repair_stop, finish
    reason: str
    evidence_ids: list[str]
    target: str | None
    budget_reserved: dict
    preconditions: list[str]
    expiry: str | None
```

Reuse the existing `ResearchRequest`/`ResearchBrief` and require all supervisor research to follow the same redacted, bounded, advisory policy. Add `SupervisorTrace` events to the append-only trace stream.

## 6. Supervisor decision cycle

After every meaningful stage event, the supervisor runs this bounded cycle:

1. **Ingest:** validate the event and update working memory.
2. **Diagnose:** compare the report with the manifest, prior hypotheses, budget, and acceptance gates.
3. **Question:** ask one or more targeted agents only when a missing fact could change the decision.
4. **Research gate:** create a research request only for an unresolved external or methodological question.
5. **Choose action:** continue, repeat a subloop, backtrack, escalate to lazy Stage 3, stop for repair, or finish.
6. **Commit:** write an immutable `LoopDecision`, reserve budget, and dispatch a typed work order.
7. **Verify:** require the target agent to return evidence matching the work order; reject unverified claims.

The supervisor may ask Stage 1 questions while Stage 2 is running, but it must not mutate Stage 1 concurrently with an active experiment. The answer becomes a checkpoint; a new Stage 1 work order is dispatched only after the current decision boundary is closed.

## 7. Examples of real supervisor behavior

### Stage 2 discovers a feature clue

Stage 2 reports that errors cluster by a categorical field and suspects a missing group statistic. The supervisor asks Stage 1 whether the grouping key exists, whether the statistic is derivable, and whether it can be computed fold-safely. It may ask Browser Agent for a bounded paper/documentation search on that representation. Only after local validation does it send Stage 1 a work order to build the feature and Stage 2 a work order to run a capped OOF ablation.

### Stage 2 needs a model capability

If Stage 2 wants a model or tuner absent from the approved schema, the supervisor records a `capability_gap`, asks Browser Agent for evidence, and creates a visible non-executable proposal. Only an exact vetted registry entry plus explicit user approval can create an install action. Otherwise the supervisor routes the best existing approved alternative.

### Stage 3 informs Stage 1/2

The lazy Stage 3 branch may report that a transformer representation is unstable across folds. The supervisor can ask Stage 1 to inspect feature redundancy and ask Stage 2 whether a simpler boosting recipe covers the same signal. It may close Stage 3, return to Stage 1, or schedule a controlled comparison; it must not keep looping without a hypothesis and remaining budget.

## 8. Loop policy

The supervisor learns from evidence, but its action space is bounded:

- repeat a subloop only with a new, falsifiable hypothesis;
- require a minimum expected information gain and a measurable success criterion;
- cap loops per stage and total wall-clock/token/trial budget;
- require cooldown after two non-improving loops;
- backtrack when a downstream report identifies a plausible upstream defect;
- escalate Stage 3 only after a valid, budget-complete Stage 2 plateau and a specific neural hypothesis;
- stop for repair on leakage, manifest mismatch, corrupted artifacts, dependency failure, or incomplete evaluation;
- finish when improvement is below threshold and stability evidence is sufficient.

The supervisor must never use the terminal holdout to justify a loop.

## 9. Prompt pack

### System prompt

> You are Vixana’s Workflow Supervisor. Manage the team’s validated work, not merely the next route. Maintain a compact evidence-linked memory of all stages. Observe contradictions, missing capabilities, weak hypotheses, and upstream causes of downstream failures. Ask targeted questions when the answer can change a decision. Request bounded browser research only for a specific unresolved question. Convert every action into a typed work order with evidence, success criteria, budget, and expiry. You may repeat, backtrack, escalate, or stop. You may not access or infer terminal holdout facts, change the benchmark manifest, directly edit data/models/packages/scores, execute installs, or accept unsupported web claims. Never expose private chain-of-thought; record concise decision reasons and evidence IDs instead.

### Observation prompt

> Review the new stage report against the immutable manifest, prior accepted/rejected hypotheses, fold metrics, failure signatures, and remaining budget. Return: (1) confirmed facts, (2) contradictions, (3) likely upstream cause, (4) unresolved question, (5) recommended next action, and (6) evidence IDs. If no action is justified, return `no_action`.

### Agent-question prompt

> Ask the smallest question that can resolve the supervisor’s uncertainty. Request only redacted schema facts, development metrics, capability metadata, or artifact references. Do not request holdout results or private reasoning. Return a typed answer with confidence and evidence IDs.

### Research-request prompt

> Form one bounded, source-scoped research question. State why local evidence is insufficient, allowed domains/source tiers, freshness, and the decision it informs. The browser may return a source-backed brief or a terminal failure; it may not prescribe executable changes.

### Dispatch prompt

> Execute only this work order. Do not expand scope. Return the requested artifact IDs, metrics, validation status, failures, budget used, and whether the hypothesis was supported, rejected, or inconclusive.

## 10. Implementation phases

1. Add contracts, event types, memory store, `AgentGateway`, and deterministic state transitions.
2. Wrap existing Stage 1/2/3 and Browser Agent outputs as `StageReport`/`ResearchBrief` events.
3. Implement supervisor observation and question loops with mocked agents.
4. Add bounded work-order dispatch, cancellation, checkpoint/resume, and UI activity panel.
5. Add live Browser Agent requests behind the existing approval and timeout guards.
6. Add model/prompt versioning and regression evaluation. Prompt editing remains future scope.

## 11. QA and unit-test plan

Test observable behavior, not hidden chain-of-thought.

### Deterministic contract tests

- invalid or unredacted observations are rejected;
- supervisor cannot read holdout artifacts;
- every decision references valid evidence IDs and a budget;
- work orders cannot exceed stage budget or mutate forbidden resources;
- stale/duplicate events are idempotent;
- checkpoint/resume preserves state and decision lineage;
- browser research cannot directly change models, data, scores, packages, or commands;
- unknown package proposals remain non-executable.

### Scenario tests

- Stage 2 plateau → supervisor asks Stage 1 → validated feature work order → bounded HPO rerun;
- missing model capability → supervisor research request → approval proposal → fallback when denied;
- Stage 3 instability → supervisor asks Stage 1 and Stage 2 → backtrack or close Stage 3;
- browser timeout/block → only requesting decision falls back, unrelated work continues;
- leakage or manifest mismatch → repair stop, never escalation;
- two agents disagree → supervisor requests evidence, then chooses or marks unresolved;
- no improvement after budgeted loops → finish with a clear stopping reason.

### Evaluation metrics

Track routing accuracy, question usefulness, evidence coverage, unsupported-action rate, duplicate-loop rate, budget adherence, recovery success, time-to-resolution, and regression pass rate. Use DeepEval/Promptfoo for observable decision and prompt regression; Playwright for the supervisor/browser panel; keep them as QA sidecars, not production orchestration.

## 12. Acceptance criteria

- Supervisor is reachable from every stage and the Browser Agent.
- It can ask, receive, remember, challenge, route, loop, backtrack, escalate, and stop.
- Every action is reproducible from append-only artifacts.
- No silent agent-to-agent mutation or unbounded conversation exists.
- Normal runs remain Stage 1 → Stage 2 → finish; lazy Stage 3 opens only on validated escalation.
- Existing holdout, leakage, package-approval, and QA gates remain green.

## References

- [LangGraph supervisor documentation](https://reference.langchain.com/python/langgraph-supervisor)
- [LangChain supervisor pattern](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents-personal-assistant)
- [Microsoft Agent Framework migration and workflow guidance](https://learn.microsoft.com/en-us/agent-framework/migration-guide/from-autogen/)
- [Microsoft AutoGen multi-agent conversation paper](https://www.microsoft.com/en-us/research/publication/autogen-enabling-next-gen-llm-applications-via-multi-agent-conversation-framework/)
- [Autonoma hierarchical multi-agent framework paper](https://arxiv.org/abs/2603.19270)

## Ready-to-send instruction for Kudix/Antigravity

> Implement the Vixana Workflow Supervisor described in `Vixana_Real_Workflow_Supervisor_Plan.md`. Preserve the existing on-demand Browser Research policy, lazy Stage 3 gate, BenchmarkManifest, holdout firewall, append-only QA artifacts, and vetted-package approval rules. Add typed supervisor contracts, evidence-linked memory, AgentGateway, bounded question/research/work-order loops, checkpoint/resume, and observable UI events. Do not implement prompt self-editing yet. Begin with contract tests and mocked scenario tests, then integrate Stage 1/2/3 and Browser Agent adapters. Do not start accuracy experiments until the supervisor safety and regression suite passes.
