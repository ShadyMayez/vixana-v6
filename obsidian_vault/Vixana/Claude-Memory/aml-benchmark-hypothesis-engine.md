---
name: aml-benchmark-hypothesis-engine
description: "Alignment of Vixana with AMLB (JMLR 2024) benchmark contract, transition to Anchor-First Hypothesis-Driven ML Research Engine, Universal Logging Infrastructure, and Enhanced Agent Prompts"
metadata:
  node_type: memory
  type: project
---

## Summary of Architecture, Logging & Prompt Enhancements

1. **AMLB Benchmark Contract Alignment (JMLR 2024 paper 22-0493.pdf)**:
   - Fixed MetricPolicy to enforce canonical metrics: `roc_auc` for binary classification, `log_loss` for multi-class classification, and `rmse` for regression.
   - Standardized task contracts, 10-fold CV, and baselines (Constant Predictor, Tuned Random Forest).
   - Implemented Constant Predictor imputation for failed/crashed runs as mandated by AMLB paper.

2. **Anchor-First Hypothesis-Driven Research Engine**:
   - `DatasetPersonality`: Profiles structural meta-features ($n, p, n/p$, imbalance, cardinality, missingness) and evaluates fast Linear vs Tree anchor models to compute the non-linearity gap ($\Delta_{non\_linear}$).
   - `ResearchHypothesisEngine`: Formulates, ranks (by Expected Information Gain per cost ratio), and tracks scientific hypotheses ($H_{Linear}, H_{Categorical}, H_{Imbalance}, H_{NonLinear}, H_{Neural}$).
   - Replaced naive linear stage escalation with evidence-driven hypothesis execution and belief state updates.

3. **Universal Structured Logging Architecture (`VixanaLogger`)**:
   - Implemented `vixana_logging.py` defining `VixanaEvent` and `VixanaLogger` singleton.
   - Appends append-only structured events to `<run_dir>/execution_trace.jsonl`.
   - Instrumented AgentGateway (`dispatch_question`, `dispatch_work_order`), HPO trial loop (`AgentGuidedHPOExecutor`), stage/substage boundaries, and agent execution steps.

4. **Enhanced Agent System & Role Prompts**:
   - Upgraded `sherlock_system_prompt.md` with Dataset Personality rules ($\Delta_{non\_linear}$ gap), AMLB canonical metrics, and mandatory `<thinking>` CoT sections.
   - Upgraded `god_supervisor.txt` and `modeling_reasoner.txt` with anchor-first linear model prior rules and EIG cost rankings.
   - Upgraded `plateau_escape_prompt.md` with Counterfactual Diagnostic Protocols.
   - Updated `sherlock_agent.py` to parse `<thinking>` sections cleanly.

5. **Verification**:
   - Unit and integration test suites `test_prompt_templates.py`, `test_agent_reasoning_verification.py`, and `test_vixana_logging.py` passed 13/13 tests cleanly.
