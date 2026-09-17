# Claude Handoff — Second Request With Skills, Tools, Knowledge Bases, And Live Run Evidence

## Why This Note Exists
This is the second, more detailed request for Claude.

The first diagnosis was helpful, but we now have a real live V4 run plus a richer view of the architecture. Please use that evidence to tell us how to implement the next layer correctly, not just what sounds plausible in theory.

What we want now:

- a sharper diagnosis of the remaining bottleneck
- a concrete implementation path for the next V4 layer
- guidance on how Vixana’s internal skills, tools, memory, and knowledge bases should actually be wired into experiment selection

## Ground Rules

- Treat Vixana as **V4-first**
- Do not reframe this as mainly a V3 system
- Do not propose a framework rewrite around LangGraph, AutoGen, Letta, or similar external runtime frameworks
- Keep target semantics as a hard intake gate
- Keep awareness advisory and evidence-based
- Prefer deterministic or semi-deterministic execution for critical ML actions
- Assume this is a real competition-style tabular dataset where feature engineering, categorical handling, validation, and search policy can materially improve score

## What Has Already Been Implemented

### 1. Target semantics hard gate
We implemented target validation / repair before training.

Observed on the real dataset:

- target column: `Drafted`
- rows before repair: `3477`
- rows after repair: `2781`
- invalid rows dropped: `696`
- task subtype: `binary_classification`

So the earlier bad behavior around the `0.66` range was not just model weakness. It was strongly influenced by broken target semantics.

### 2. Stage-0 template dispatcher and model-specific preprocessing
The current V4 path now has a template-driven preprocessing dispatcher.

Relevant ideas already present in the repo:

- raw cleaning is separated from model-family preprocessing
- train-only fitting is used for branch-specific transforms
- explicit branches exist for:
  - `count_safe_tree`
  - `native_categorical_hgb`
  - `linear_safe`
  - `target_encoder_linear_safe`
- template metadata is used to drive baseline execution instead of one shared preprocessing path for everything

### 3. Awareness and evidence plumbing
The repo already has an awareness package with evidence, skill belief, failure classification, and supervisor-bridge concepts.

### 4. Structured LLM hardening
The Ollama layer now has schema-aware structured reasoning behavior and fallback handling.

But the live run still showed that local structured output is not fully reliable in practice.

## What The Live Run Actually Showed

We ran the real V4 pipeline on:

- `/home/shady/Vixana/test/nada test/train.csv`

The run completed after several minutes, not in a quick smoke-test time.

### Final result

- `status`: `completed`
- `target_met`: `false`
- `best_score`: `0.7917414721723519`
- `baseline_score`: `0.7827648114901257`
- `improvement_over_baseline`: `0.009`
- `best_model`: `HistGradientBoosting`
- `best_threshold`: `0.35`
- `rounds_completed`: `3`
- `experiments_run`: `6`
- `experiments_successful`: `6`

### Why the judge rejected the final winner

The judge rejected the best model because of severe overfitting:

- train-val gap: `0.217`
- verdict: `REJECTED`
- recommendation: reduce complexity / add regularization

### What the experiment loop learned

- the best baseline was already strong: HistGradientBoosting at `0.7828`
- threshold tuning only improved the score modestly to `0.7917`
- the strongest tree path overfit hard
- the linear path was more stable but not strong enough on raw score
- the system is no longer blocked by target corruption, but it is still blocked by generalization and search policy

### LLM reliability observation from the same run

The local reasoning model path failed on structured output:

- `qwen3:4b-q4_K_M` returned non-JSON
- OllamaBrain fell back
- all models eventually failed for that request path and a fallback response was used

So the planner path is still too fragile to rely on as the source of truth.

## Fresh Architectural Diagnosis

Our current belief is:

**V4 now has enough diagnostic awareness, but not a strong enough execution compiler.**

More concretely:

- V4 can explain the weakness
- V4 can identify candidate improvements
- V4 can repair broken targets
- V4 can run a few good templates
- but the system still does not reliably compile:
  - dataset personality
  - skill hypotheses
  - knowledge-base hints
  - dependency availability
  - prior run evidence

into the right deterministic experiment family

That is the remaining gap.

## Current V4 Architecture, As We See It

### Main pipeline

Primary file:

- `backend/brain/v4/v4_pipeline.py`

Main flow:

1. read CSV
2. run target intake / repair
3. Sherlock observe
4. Sherlock reason
5. build runtime profile
6. prepare split-aware preprocessing
7. run baselines
8. tune binary threshold when appropriate
9. run awareness governor
10. generate / rank experiments
11. execute experiment loop
12. analyze outcomes
13. adapt / escalate
14. judge / finalize

### Shared LLM / router layer

Relevant files:

- `backend/llm/model_router.py`
- `backend/llm/shared_ollama.py`
- `backend/llm/openrouter_client.py`
- `backend/brain/v4/ollama_brain.py`

Current behavior:

- local default reasoning model: `qwen3:4b-q4_K_M`
- local coder model: `qwen2.5-coder:7b-instruct-q4_K_M`
- hidden thinking trace is not stored
- schema-sensitive JSON reasoning exists, but local output is still fragile
- fallback behavior is essential and must remain safe

### Data-intake / target semantics layer

Relevant file:

- `backend/brain/v4/data_intake.py`

Current role:

- enforce `TargetGuard.inspect()`
- auto-repair only when corruption is high confidence
- block ambiguous targets before training
- write:
  - `target_guard.json`
  - `target_repair_report.json`
  - `data_intake_contract.json`
  - `dependency_capability_report.json`

### Sherlock layer

Relevant file:

- `backend/agents/sherlock_agent.py`

Current role:

- inspect numeric / categorical / datetime / text-like structure
- detect high-cardinality columns
- detect leakage suspects
- estimate imbalance
- infer task profile
- produce clues and structured reasoning
- fall back deterministically if LLM reasoning fails

### Awareness layer

Relevant package:

- `backend/awareness/`

Important files:

- `backend/awareness/task_awareness_governor.py`
- `backend/awareness/skill_hypothesis_registry.py`
- `backend/awareness/failure_mode_catalog.py`
- `backend/awareness/awareness_policy.py`
- `backend/awareness/local_agent_awareness.py`
- `backend/awareness/god_supervisor_awareness_bridge.py`

Current role:

- build task awareness context
- infer dataset personality
- classify failure modes
- recommend bounded next actions
- update belief states from run evidence
- write awareness artifacts
- remain advisory, not final authority

### Run-memory layer

Relevant files:

- `backend/brain/v4/run_memory.py`
- `backend/awareness/awareness_memory.py`
- `backend/memory/*`

Current role:

- store prior run outcomes
- expose memory hints to planning
- persist awareness evidence and snapshots

## Internal Vixana Skills, Agents, Tools, And Knowledge Bases

When we say “skills” here, we mean Vixana runtime capabilities and reusable strategy components, not Codex chat skills.

### Core runtime actors

- `TargetGuard`
  - target semantics validation and repair
- `SherlockAgent`
  - dataset understanding, clue extraction, task framing
- `TaskAwarenessGovernor`
  - task context builder and bounded-action recommender
- `SkillHypothesisRegistry`
  - reusable strategy-memory / belief updater
- `StrategistAgent`
  - experiment planning and template ranking
- `AnalystAgent`
  - experiment outcome diagnosis
- `AdaptAgent`
  - follow-up experiment generation
- `EscalationAgent`
  - heavier proposals when stuck
- `JudgeAgent`
  - final approval / validation path
- `QuickBaseline`
  - first-pass benchmark runner
- `ThresholdOptimizer`
  - binary threshold search
- `FeatureEngineer`
  - richer preprocessing and transformation layer
- `RunMemory`
  - run-level evidence persistence
- `KnowledgeRegistry`
  - prompt and registry access layer

### Tools and dependency path

We also care about:

- dependency capability reporting
- install planning / approval gating
- safe fallback if optional libraries are unavailable

### Knowledge-base and prompt layer

We want you to explicitly consider these assets:

- prompt files under `backend/prompts/`
- registries under `backend/registries/`
- method cards under `backend/knowledge_base/`
- hypothesis / strategy catalogs under `backend/hypotheses/`

The question is not whether these exist. They do.
The question is how they should influence the actual template selection and execution path.

## Skill Selection Problem We Need Help Solving

The current runtime can describe a lot of the right ideas, but the queue is still too generic.

What we want is a clean contract like:

- dataset personality tag -> eligible strategy skills
- eligible strategy skill -> deterministic experiment-template family
- experiment-template family -> preprocessing branch + estimator family + dependency need + validation rule + stop condition
- LLM -> selector / ranker / explainer only, not the sole experiment-config generator

This is the main design question we want you to answer.

## Current Skill-Hypothesis Registry View

The skill registry already contains concepts like:

- `calibrated_logistic_anchor_first`
- `threshold_tuning_required_for_f1`
- `missingness_indicator_before_complexity`
- `limited_feature_repair_before_model_zoo`
- `high_cardinality_catboost_native`
- `boosting_after_linear_plateau`
- `stage3_only_after_plateau`
- `avoid_wide_feature_expansion_on_noisy_small_data`

Those are useful, but we still need a better bridge from these hypotheses into actual deterministic template families.

## Dependency Observations

At the time of the broader inspection, the optional dependency state looked roughly like:

- `imblearn`: installed
- `catboost`: not installed
- `category_encoders`: not installed
- `feature_engine`: not installed
- `cleanlab`: not installed
- `flaml`: not installed
- `pandera`: not installed

This matters because the current dataset profile may benefit from some of these, but the default path should still work without them.

## What We Think The Real Remaining Failure Modes Are

### 1. The repaired binary task still plateaus
The target fix was necessary, but it did not solve the whole problem.

### 2. The strongest model overfits
HistGradientBoosting is currently strong, but its gap is too large.

### 3. The linear path is too weak under the current shared prep
The target-encoding / linear path looks more stable, but not yet competitive enough.

### 4. The planner is still too fragile
Local structured reasoning can fail on JSON.
That means the runtime should not depend on the LLM being perfect for template selection.

### 5. The system still lacks a true deterministic execution compiler
This is the strongest current diagnosis.

## What We Want From Claude Now

Please do not just re-diagnose the problem.

We want you to tell us **how to implement the next layer correctly** given everything above.

## Specific Questions For Claude

1. Based on the richer picture above, what is now the most important missing implementation layer in V4?
2. Which current V4 components are worth preserving as-is, and which should be refactored first?
3. How should we redesign the path from:
   - awareness diagnosis
   - skill-hypothesis recommendation
   - knowledge-base hints
   - dependency availability
   into real executable experiments?
4. How should V4 decide when to use:
   - shared generic preprocessing
   - model-specific preprocessing
   - native categorical paths
   - encoding bake-offs
5. Should V4 use deterministic experiment templates keyed by dataset personality? If yes, what should the first template families be?
6. How should the skill-hypothesis registry connect to those templates in a clean way?
7. How should the strategist change so it becomes a selector / ranker over deterministic templates rather than a raw config generator?
8. How should the knowledge bases, prompts, and registries be used more concretely in V4-first runs?
9. Which dependencies should become first-class for this dataset profile and at what stage should they be requested?
10. How should we restructure scoring / validation so the search loop trusts results more than it does now?
11. How should we treat stage-3 unlocking after plateau in a way that is evidence-based but not over-conservative?
12. If you were implementing the next high-leverage step yourself, what exact files would you change first and in what order?

## What Kind Of Answer We Want

Please answer with:

1. a concise architecture diagnosis
2. the most important implementation gap
3. a proposed target design for the next V4 layer
4. a prioritized implementation plan
5. file-by-file change suggestions
6. the deterministic templates you would add first
7. how to wire skills, tools, knowledge bases, and dependency requests into those templates
8. the safest rollout order so we do not destabilize V4

## Useful Files

- `backend/brain/v4/v4_pipeline.py`
- `backend/brain/v4/quick_baseline.py`
- `backend/brain/v4/data_intake.py`
- `backend/brain/v4/strategist_agent.py`
- `backend/brain/v4/adapt_agent.py`
- `backend/brain/v4/escalation_agent.py`
- `backend/brain/v4/ollama_brain.py`
- `backend/agents/sherlock_agent.py`
- `backend/agents/knowledge_registry.py`
- `backend/agents/feature_engineer.py`
- `backend/agents/hypothesis_orchestrator.py`
- `backend/evaluation/threshold_optimizer.py`
- `backend/llm/model_router.py`
- `backend/llm/shared_ollama.py`
- `backend/llm/openrouter_client.py`
- `backend/awareness/task_awareness_governor.py`
- `backend/awareness/skill_hypothesis_registry.py`
- `backend/awareness/failure_mode_catalog.py`
- `backend/knowledge_base/physics_math_kb.py`
- `backend/knowledge_base/neural_network_kb.py`
- `docs/architecture/task_awareness_reference_research.md`

## Final Ask

Please tell us how to implement this right.

We are especially looking for:

- the missing execution layer
- the right template families
- the right way to connect skills / tools / KBs to those templates
- the safest path to higher validation performance without destabilizing the rest of V4
