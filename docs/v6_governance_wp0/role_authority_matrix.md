# Vixana Baseline 2.1 — Role & Authority Matrix

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  

---

## Authority & Decision Mapping

| System Role / Component | Category | Permitted Actions | Prohibited Actions | Authority Level |
|---|---|---|---|---|
| `System Authority` | Deterministic Code | Issue `StudyAuthorization`, sign receipts, enforce protocol versions. | Modify dataset rows, alter evaluation scores. | `FULL GOVERNANCE` |
| `RunStateMachine` | Deterministic Code | Enforce state transitions, validate state preconditions, log history. | Bypass gates, permit illegal transitions. | `ENFORCER` |
| `select_finalist()` | Deterministic Code | Filter candidates via multi-criteria gates, apply `TOP_K_V1`, emit winner or `NO_PROMOTION`. | Accept un-audited candidates, override thresholds. | `GATEKEEPER` |
| `LockedConfirmationEvaluator` | Deterministic Code | Score candidate on confirmation partition, apply absolute floor predicate, emit `ConfirmationReceipt`. | Fit/transform models, tune thresholds, perform retry. | `EVALUATOR` |
| `ProtectedTerminalEvaluator` | Deterministic Code | Score candidate on holdout, compute 95% CI, sign `TerminalEvaluationReceipt`. | Expose predictions/labels, evaluate twice. | `EVALUATOR` |
| `ExclusiveGPULeaseBroker` | Deterministic Code | Allocate GPU leases, poll NVML free memory, clean up orphan processes. | Grant lease to unauthorized processes. | `RESOURCE MANAGER` |
| `GodSupervisor` | LLM Agent | Propose backtracking queries, request external search information. | Decide loop stopping, select finalist, trigger escalation. | `PROPOSAL ONLY (0 Authority)` |
| `Stage1DataCouncil` | LLM Agent | Propose feature engineering transformers (`FeatureCandidate`). | Admit features without validation, execute un-sandboxed code. | `PROPOSAL ONLY (0 Authority)` |
| `Stage2ModelCouncil` | LLM Agent | Propose model hyperparameters (`HPOCandidate`). | Override search CV evaluation, select finalist model. | `PROPOSAL ONLY (0 Authority)` |
| `AdversarialCritic` | LLM Agent | Formulate objections, challenge candidate validity hypotheses. | Veto finalist selection, alter candidate scores. | `PROPOSAL ONLY (0 Authority)` |
| `ResearchQueryFormulator` | LLM Agent | Formulate web research queries (`ResearchRequest`). | Execute web requests directly, bypass `ResearchGate`. | `PROPOSAL ONLY (0 Authority)` |
| `PostDecisionNarrator` | LLM Agent | Generate human-readable narrative summaries post-freeze. | Precede freeze, alter numeric audit values. | `NARRATOR ONLY (0 Authority)` |

---

## Core Authority Invariants

1. **Zero LLM Authority:** No LLM agent has decision or stopping authority over pipeline execution, candidate selection, or evaluation state.
2. **Deterministic Checkpoint Isolation:** Exactly one deterministic code checkpoint MUST sit between every agent proposal and any consequential state change.
