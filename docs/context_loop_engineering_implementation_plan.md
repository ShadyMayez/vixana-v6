# Vixana Brain V2 — Context Engineering and Loop Engineering Implementation Plan

## 1. Purpose

This plan defines how Vixana Brain V2 will implement Context Engineering and Loop Engineering.

The implementation is inspired by the paper:

**Context Engineering: From Prompts to Corporate Multi-Agent Architecture**  
arXiv:2603.09619

The paper argues that prompt engineering is necessary but insufficient for autonomous multi-step agents. In agentic systems, the real control surface becomes the agent’s informational environment: what it knows, sees, remembers, retrieves, forgets, compresses, hides, and uses at each decision step.

For Vixana, this means:

```text
Prompt engineering = how to ask
Context engineering = what the agent sees at decision time
Loop engineering = how the agent repeatedly updates, compiles, checks, and improves that context across steps
Intent engineering = what goal and trade-off hierarchy the agent should optimize
Specification engineering = the machine-readable rules and standards that govern the whole system
```

---

## 2. Important Interpretation

The paper formally introduces:

* Prompt Engineering
* Context Engineering
* Intent Engineering
* Specification Engineering

The term “Loop Engineering” is not presented as a formal separate discipline in the paper.

In Vixana, Loop Engineering will be implemented as the operational control layer that runs the context cycle:

```text
write → select → compress → isolate → compile → evaluate → update
```

This is Vixana’s practical mechanism for making Context Engineering executable.

---

## 3. Main Design Principle

Vixana should stop treating context as “extra text added to a prompt.”

Instead, context becomes a structured runtime object.

Every agent step should receive a compiled context package with:

```text
goal
stage
task state
selected facts
selected memory
selected skills
selected KB cards
selected tool results
constraints
visibility rules
budget limits
provenance metadata
quality score
rot warnings
next-loop decision
```

The compiled context must be:

* relevant
* sufficient
* isolated
* economical
* provenance-backed

---

## 4. Context OS Concept

The paper frames context as the agent’s operating system.

For Vixana, Context OS means:

```text
Context OS
├── Memory Manager
├── Context Selector
├── Context Compressor
├── Context Isolation Guard
├── Context Budget Optimizer
├── Provenance Ledger
├── Context Quality Auditor
├── Context Rot Detector
├── Context Compiler
├── Loop Controller
├── Intent Governor
└── Specification Corpus
```

The Context OS does not train models.

It does not promote models.

It does not export models.

It prepares the decision environment for Brain V2 agents.

---

## 5. Five Context Quality Criteria

Vixana must score every compiled context using five criteria.

### 5.1 Relevance

The context includes only what is needed for the current step.

Bad signs:

* too many unrelated previous attempts
* irrelevant tool logs
* old candidate summaries
* noisy KB cards
* unneeded full documents
* duplicated instructions

### 5.2 Sufficiency

The context contains enough information to make a decision without guessing.

Bad signs:

* missing target semantics
* missing metric
* missing validation strategy
* missing best score
* missing failed attempts
* missing data quality evidence
* missing Stage 3 gate evidence

### 5.3 Isolation

Each agent sees only the context needed for its role.

Bad signs:

* Stage 3 sees raw data it does not need
* sub-agent receives unrelated tool outputs
* test/submission information leaks into modeling context
* local terminal logs leak into modeling prompts
* search results contain private data

### 5.4 Economy

The context is compressed and cost-aware.

Bad signs:

* repeated full logs
* repeated full plans
* huge context with low signal
* stale artifacts kept forever
* tool outputs not summarized

### 5.5 Provenance

Every context element has a source, timestamp, trust level, and reason for inclusion.

Bad signs:

* “fact” with no source
* score without fold/metric/source
* context fragment copied from unknown prior step
* tool result with no artifact ref
* user requirement without user-source label

---

## 6. Context Rot Detection

Vixana must detect four context degradation modes.

### 6.1 Context Poisoning

A false or unverified claim enters the context and keeps influencing future steps.

Example:

```text
“CatBoost reached 0.92” appears in memory, but no artifact proves it.
```

### 6.2 Context Distraction

The agent relies too much on accumulated history instead of the current evidence.

Example:

```text
The agent keeps retrying neural networks because an old run mentioned them,
even though Stage 2 evidence says classical models are better.
```

### 6.3 Context Confusion

Irrelevant context degrades the decision.

Example:

```text
Physics/math feature notes are included for a dataset with no physical-domain evidence.
```

### 6.4 Context Clash

Contradictory context fragments coexist.

Example:

```text
One artifact says Stage 3 is locked.
Another says Stage 3 is active.
No gate decision exists.
```

---

## 7. Loop Engineering Definition for Vixana

Loop Engineering is the control discipline that manages agent iteration.

It asks:

```text
What happened in the last step?
What changed in the evidence?
What context should be written?
What context should be selected?
What context should be compressed?
What context should be isolated?
What context should be forgotten?
What context should be compiled for the next agent?
Should the loop continue, retry, branch, escalate, or stop?
```

Loop Engineering prevents Vixana from becoming a blind retry machine.

---

## 8. Vixana Loop Cycle

Every Brain V2 loop should follow:

```text
1. Observe current state
2. Write new evidence
3. Select relevant context
4. Compress stale or long context
5. Isolate context by role/stage/tool
6. Compile working context package
7. Score context quality
8. Detect context rot
9. Run next tool/agent/modeling step
10. Interpret result
11. Update evidence ledger
12. Decide loop action
```

Possible loop actions:

```text
continue_stage_1
continue_stage_2
continue_stage_3
retry_with_better_context
compress_context
remove_poisoned_context
request_more_evidence
request_user_approval
loop_to_stage_1
enter_stage_3
stop_target_met
stop_budget_exhausted
stop_safety_blocked
```

---

## 9. Stage Integration

### 9.1 Stage 1 — Data Reasoning

Context Engineering responsibilities:

* compile dataset profile context
* compile target semantics context
* compile leakage risk context
* compile missingness context
* compile domain evidence context
* select relevant skills and KB cards
* avoid overloading context with raw rows
* preserve privacy

Loop Engineering responsibilities:

* decide whether more profiling is needed
* decide whether context is sufficient for modeling
* detect contradictions in target/data quality assumptions
* write a clean Stage 1 handoff package

Expected artifact:

```text
stage_1_context_manifest.json
compiled_stage_1_context.json
context_quality_report.json
context_rot_report.json
```

---

### 9.2 Stage 2 — Modeling Lab

Context Engineering responsibilities:

* compile modeling strategy context
* include best model evidence
* include validation strategy
* include ablation results
* include HPO budget state
* include failed candidates with reason
* exclude raw predictions and row-level data
* keep BestModelKeeper state as source of truth

Loop Engineering responsibilities:

* decide whether to continue candidate search
* decide whether to run HPO
* decide whether to ablate features
* decide whether to retry with changed context
* detect repeated low-value loops
* prevent premature Stage 3 escalation

Expected artifact:

```text
stage_2_context_manifest.json
compiled_stage_2_context.json
modeling_loop_state.json
loop_progress_report.json
loop_termination_report.json
```

---

### 9.3 Stage 3 — Advanced Lab

Context Engineering responsibilities:

* compile only Stage 3 gate evidence
* compile advanced recovery reason
* compile protected candidate policy
* compile search/LLM/Hermes summaries only
* exclude raw rows, raw targets, raw predictions, local secrets, and file paths
* include safety constraints and approval requirements

Loop Engineering responsibilities:

* run only after Stage 3 gate
* prevent uncontrolled advanced loops
* stop if no meaningful improvement
* preserve protected candidate safety
* keep BestModelKeeper as the only promotion authority

Expected artifact:

```text
stage_3_context_manifest.json
compiled_stage_3_context.json
advanced_loop_state.json
advanced_loop_termination_report.json
```

---

## 10. Intent Engineering Layer

Intent Engineering tells Vixana what to optimize when trade-offs conflict.

For Vixana, intent includes:

```text
1. Valid score improvement beats impressive-looking complexity.
2. Leak-safe validation beats leaderboard chasing.
3. BestModelKeeper is the only promotion authority.
4. Stage 2 must be exhausted before Stage 3.
5. Privacy and safety beat automation speed.
6. Local-first/free/low-cost solutions are preferred.
7. User approval is required for local terminal mutation, install, clone, or network actions.
8. Reports must be honest and show partial/early/final status clearly.
```

Intent Engineering artifacts:

```text
intent_manifest.json
tradeoff_hierarchy.yaml
intent_alignment_report.json
```

---

## 11. Specification Engineering Layer

Specification Engineering converts Vixana’s rules into machine-readable policies.

Examples:

```text
BestModelKeeper policy
Stage 3 gate policy
terminal safety policy
dependency management policy
GitHub repo intake policy
privacy/redaction policy
context quality policy
loop termination policy
model promotion policy
reporting honesty policy
```

Specification Engineering artifacts:

```text
specification_corpus_index.json
specification_validation_report.json
policy_conflict_report.json
```

---

## 12. Skills to Create

Create these skills:

```text
backend/skills/context_os_architect.yaml
backend/skills/context_quality_auditor.yaml
backend/skills/loop_engineering_controller.yaml
backend/skills/intent_engineering_governor.yaml
backend/skills/specification_engineering_curator.yaml
```

Purpose:

| Skill                                    | Purpose                                                           |
| ---------------------------------------- | ----------------------------------------------------------------- |
| `context_os_architect.yaml`              | Defines context as Vixana’s operating system                      |
| `context_quality_auditor.yaml`           | Applies relevance/sufficiency/isolation/economy/provenance checks |
| `loop_engineering_controller.yaml`       | Governs iterative context loops and stop/retry decisions          |
| `intent_engineering_governor.yaml`       | Encodes goals, values, and trade-off hierarchy                    |
| `specification_engineering_curator.yaml` | Maintains machine-readable policy/spec corpus                     |

---

## 13. KB Method Cards to Create

Create these KB cards:

```text
backend/knowledge_base/method_cards/context_engineering_from_prompts_to_mas.yaml
backend/knowledge_base/method_cards/loop_engineering_control_policy.yaml
backend/knowledge_base/method_cards/intent_tradeoff_hierarchy.yaml
```

Purpose:

| KB Card                                        | Purpose                                         |
| ---------------------------------------------- | ----------------------------------------------- |
| `context_engineering_from_prompts_to_mas.yaml` | Captures the paper’s CE concepts for Vixana     |
| `loop_engineering_control_policy.yaml`         | Defines loop cycle, retry/escalation/stop rules |
| `intent_tradeoff_hierarchy.yaml`               | Defines Vixana’s optimization priorities        |

---

## 14. Tools to Create

Create these tools:

```text
backend/brain/tools/context_manifest_builder_tool.py
backend/brain/tools/context_quality_scorer_tool.py
backend/brain/tools/context_compiler_tool.py
backend/brain/tools/context_isolation_guard_tool.py
backend/brain/tools/context_budget_optimizer_tool.py
backend/brain/tools/context_provenance_ledger_tool.py
backend/brain/tools/context_rot_detector_tool.py
backend/brain/tools/agent_loop_state_machine_tool.py
backend/brain/tools/loop_progress_evaluator_tool.py
backend/brain/tools/loop_termination_guard_tool.py
backend/brain/tools/specification_corpus_validator_tool.py
backend/brain/tools/context_loop_capability_catalog.py
```

Purpose:

| Tool                                     | Purpose                                                     |
| ---------------------------------------- | ----------------------------------------------------------- |
| `context_manifest_builder_tool.py`       | Builds structured context inventory before compiling        |
| `context_quality_scorer_tool.py`         | Scores context quality using five criteria                  |
| `context_compiler_tool.py`               | Compiles selected context into role/stage-specific packages |
| `context_isolation_guard_tool.py`        | Prevents context leakage between agents/stages/tools        |
| `context_budget_optimizer_tool.py`       | Controls context size, token budget, and compression        |
| `context_provenance_ledger_tool.py`      | Tracks source/trust/timestamp for each context fragment     |
| `context_rot_detector_tool.py`           | Detects poisoning, distraction, confusion, and clash        |
| `agent_loop_state_machine_tool.py`       | Tracks loop state and allowed transitions                   |
| `loop_progress_evaluator_tool.py`        | Detects useful progress vs repeated weak loops              |
| `loop_termination_guard_tool.py`         | Decides continue/retry/escalate/stop safely                 |
| `specification_corpus_validator_tool.py` | Validates machine-readable policy/spec corpus               |
| `context_loop_capability_catalog.py`     | Registers tools as safe capabilities without auto-execution |

---

## 15. Safety Rules

All Context/Loop tools must follow:

```text
can_train_models: false
can_promote_model: false
can_export_model: false
can_mutate_best_model_keeper: false
can_mutate_scores: false
promotion_rule: BestModelKeeper only
```

They may prepare, score, compile, audit, or route context.

They must not directly promote model candidates.

---

## 16. Privacy Rules

Context/Loop tools must block or redact:

```text
raw rows
raw target values
raw predictions
row-level probabilities
submission predictions
dataset filenames
absolute local paths
secrets
API keys
tokens
passwords
private emails
private phone numbers
unredacted terminal logs
raw search pages
full scraped pages
```

Allowed safe context:

```text
aggregate profile
schema summary
missingness summary
metric name
stage name
tool name
skill name
KB card id
artifact name
best score summary
candidate id
validation strategy summary
redacted terminal result
safe repo slug
safe package name
provenance metadata
```

---

## 17. BestModelKeeper Rule

Context Engineering can improve decision quality.

Loop Engineering can improve process quality.

Intent Engineering can improve strategic alignment.

Specification Engineering can improve governance.

But none of them can promote or export a model.

Final model authority remains:

```text
BestModelKeeper only
```

---

## 18. Request Sequence

Create the requests in this order:

```text
61. docs/context_loop_engineering_implementation_plan.md
62. backend/knowledge_base/method_cards/context_engineering_from_prompts_to_mas.yaml
63. backend/skills/context_os_architect.yaml
64. backend/skills/context_quality_auditor.yaml
65. backend/brain/tools/context_manifest_builder_tool.py
66. backend/brain/tools/context_quality_scorer_tool.py
67. backend/brain/tools/context_compiler_tool.py
68. backend/brain/tools/context_isolation_guard_tool.py
69. backend/brain/tools/context_budget_optimizer_tool.py
70. backend/brain/tools/context_provenance_ledger_tool.py
71. backend/brain/tools/context_rot_detector_tool.py
72. backend/skills/loop_engineering_controller.yaml
73. backend/knowledge_base/method_cards/loop_engineering_control_policy.yaml
74. backend/brain/tools/agent_loop_state_machine_tool.py
75. backend/brain/tools/loop_progress_evaluator_tool.py
76. backend/brain/tools/loop_termination_guard_tool.py
77. backend/skills/intent_engineering_governor.yaml
78. backend/knowledge_base/method_cards/intent_tradeoff_hierarchy.yaml
79. backend/skills/specification_engineering_curator.yaml
80. backend/brain/tools/specification_corpus_validator_tool.py
81. docs/context_loop_engineering_integration_checklist.md
82. backend/brain/tools/context_loop_capability_catalog.py
```

---

## 19. Final Acceptance Criteria

This implementation batch is accepted when:

* context is represented as structured runtime state, not just prompt text
* every compiled context has quality scores
* every context fragment has provenance
* context rot is detectable
* context isolation is enforced
* loop progress can be evaluated
* loop termination can prevent endless retries
* Stage 3 cannot be entered just because context is noisy
* intent trade-offs are machine-readable
* specifications are machine-readable and auditable
* BestModelKeeper remains the only promotion/export authority

---

## 20. Final Statement

Vixana Brain V2 should evolve from prompt-driven automation into context-engineered agentic architecture.

The goal is not to write better prompts only.

The goal is to engineer the complete decision environment and the loop that updates it.

Final rule:

```text
Better context improves decisions.
Better loops improve learning.
Better intent improves strategy.
Better specifications improve scale.
Only BestModelKeeper promotes models.
```
