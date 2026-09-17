# Task Awareness Reference Research

## Summary
Vixana should implement a native evidence-aware task awareness layer rather than importing an external agent framework. The strongest design reference is **Bayesian-Agent**, with supporting architectural ideas from **LangGraph**, **Voyager**, **Tree of Thoughts**, **LATS**, **Letta**, and optional organizational inspiration from **CrewAI** and **MetaGPT**.

## Repositories Inspected
- `DataArcTech/Bayesian-Agent`
- `langchain-ai/langgraph`
- `MineDojo/Voyager`
- `princeton-nlp/tree-of-thought-llm`
- `lapisrocks/LanguageAgentTreeSearch`
- `letta-ai/letta`
- optional references:
  - `crewAIInc/crewAI`
  - `FoundationAgents/MetaGPT`

## Accepted Patterns
### Bayesian-Agent
- skills and SOPs as reusable hypotheses
- verified trajectories as evidence
- failure-mode-aware repair
- posterior-like evidence weighting for activation vs retirement
- patch / split / compress / retire / explore actions
- token-aware context discipline
- catalog-first failure taxonomy

### LangGraph
- explicit graph/state thinking
- durable execution and checkpoint mindset
- controlled state transitions
- human-inspectable intermediate artifacts
- short-term vs long-term memory separation

### Voyager
- skill library as reusable strategy memory
- curriculum-like sequencing based on environment feedback
- self-verification before reusing learned strategies

### Tree of Thoughts / LATS
- bounded proposal-evaluate-select planning
- action path scoring instead of model-zoo wandering
- feedback-aware backtracking and narrowing

### Letta
- stateful agent memory layering
- API separation between working memory and durable memory

## Rejected Or Limited Patterns
- no direct runtime dependency on any reference framework
- no vendoring reference code into Vixana core
- no rewrite of Vixana around LangGraph, Letta, or CrewAI
- no AutoGen foundation in production runtime
- no heavy probabilistic stack such as PyMC or SciPy just to maintain strategy beliefs

## Mapping to Vixana
### Bayesian-Agent -> Vixana
- skill / hypothesis / agent strategy = skill hypothesis
- run result = verified trajectory
- metric delta / validation delta = evidence
- repeated failure = failure mode
- TaskAwarenessGovernor = evidence-aware strategy governor
- Boostables = strategy patches
- PostgreSQL memory = durable structured evidence
- Redis memory = runtime working state
- Obsidian = human-readable long-term lessons

### LangGraph -> Vixana
- `TaskAwarenessContext`
- `StageTransitionState`
- `AgentActionState`
- `TrafficDecisionState`
- `AwarenessMemorySnapshot`
- `AwarenessTrace`

### Voyager -> Vixana
- automatic curriculum = dataset-aware search schedule
- skill library = skills + boostables + reusable awareness hypotheses
- environment feedback = validation metrics + plateau evidence + candidate failures
- self-verification = leakage checks + metric validators + BestModelKeeper discipline

### Tree of Thoughts / LATS -> Vixana
- generate next actions
- evaluate by evidence/cost/risk
- select one bounded move
- avoid uncontrolled breadth

### Letta -> Vixana
- Redis = working memory
- PostgreSQL = durable evidence store
- Obsidian = human-readable memory layer

## Why Native Awareness Instead Of Importing A Framework
- Vixana already has domain-specific evidence, memory, stage-gate, and keeper-safety rules.
- Importing a generic framework would add runtime complexity without replacing those domain constraints.
- The awareness layer needs to be tightly aligned with Vixana’s metric truth, stage gating, privacy rules, and BestModelKeeper authority.
- A native implementation keeps the policy deterministic, auditable, lightweight, and easy to test.

## Decision Table
| Reference | Use in Vixana? | How to use | Runtime dependency? | Risk | Implementation mapping |
| --- | --- | --- | --- | --- | --- |
| Bayesian-Agent | Yes | Primary design reference for evidence-backed skill beliefs and failure-aware strategy governance | No | Low | Awareness evidence, skill hypothesis registry, failure taxonomy |
| LangGraph | Yes | Architecture inspiration for explicit state and durable checkpoints | No | Low | Context/build/report/trace dataclasses and artifacts |
| Voyager | Yes | Skill-library and feedback-loop inspiration | No | Low | Reusable strategy hypotheses and curriculum-like scheduling |
| Tree of Thoughts | Yes | Planning inspiration for bounded candidate action search | No | Low | Proposal-evaluate-select policy in awareness scoring |
| LATS | Yes | Feedback-aware planning inspiration, especially for escalation paths | No | Medium | Stage-3-aware bounded planning and action scoring |
| Letta | Yes | Memory layering inspiration only | No | Low | Working vs durable vs human-readable awareness memory |
| CrewAI | Optional | Role-boundary inspiration only | No | Medium | Agent responsibility boundaries |
| MetaGPT | Optional | SOP and flow organization inspiration only | No | Medium | Policy and role separation language |
| AutoGen | No as core | Mention only as a rejected core foundation | No | Medium | Avoid as runtime base |
