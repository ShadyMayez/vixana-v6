# Vixana Baseline 2.1 — State Transition Table

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  

---

## State Transition Matrix

| From State | Trigger / Condition | To State | Action Executed | Receipt / Log Emitted |
|---|---|---|---|---|
| `S_INTAKE` | `StudyAuthorization` verified & manifest frozen | `S_SEARCH` | Execute initial deterministic CPU-only `SEARCH_ONLY` slice; initialize 3-way split & search ledger | `RegisteredManifestReceipt` |
| `S_INTAKE` | Confirmation-less pipeline completes (`reason_code=RUN_COMPLETED_UNGOVERNED`) | `S_END_UNGOVERNED` | Record an ungoverned completion directly from intake; no confirmation guarantee is asserted | `UngovernedCompletionReceipt` |
| `S_SEARCH` | Candidate trials complete & search budget remains | `S_STABILITY_CHECK` | Lock `ClosedTrialPoolRecord` | `ClosedTrialPoolRecord` |
| `S_SEARCH` | Search wall-time or max trials exhausted | `S_STOP_BUDGET` | Terminate search run | `SearchBudgetExhaustionLog` |
| `S_STABILITY_CHECK` | Alternate fold seed evaluation complete | `S_FINALIST_SELECT` | Compute sample std dev ($s$, `ddof=1`) | `StabilityCheckReceipt` |
| `S_FINALIST_SELECT` | Candidate passes all gates (`TOP_K_V1` winner) | `S_FINALIST_FROZEN` | Lock finalist candidate recipe | `FinalistBindingReceipt` |
| `S_FINALIST_SELECT` | `BIND_FINALIST` on an existing `StudyAuthorization` after deterministic winner selection | `S_FINALIST_FROZEN` | Atomically record the one-time finalist binding; return the stored result only on an identical retry and fail closed on a distinct retry for the same `(study_digest, event_type)` | `StudyAuthorizationBindingReceipt(BIND_FINALIST)` |
| `S_FINALIST_SELECT` | Zero candidates pass gates (`NO_PROMOTION`) | `S_END` | Terminate run with zero candidate promotion | `PromotionOutcomeReceipt` |
| `S_FINALIST_FROZEN` | Restricted builder refits finalist on dev set | `S_CONFIRMATION` | Construct `ConfirmationArtifact` | `ArtifactBuildReceipt` |
| `S_CONFIRMATION` | Confirmation evaluator returns `PASS` | `S_TERMINAL_ELIGIBLE` | Emit `PASS` confirmation receipt | `ConfirmationReceipt(PASS)` |
| `S_CONFIRMATION` | Confirmation evaluator returns `FAIL` | `S_END` | Terminate study immediately; deny terminal | `ConfirmationFailureReceipt(FAIL)` |
| `S_CONFIRMATION` | Evaluation raises unhandled exception | `S_END` | Terminate study without terminal claim | `ConfirmationFailureReceipt(INCONCLUSIVE)` |
| `S_TERMINAL_ELIGIBLE` | Authorization permits terminal evaluation | `S_TERMINAL_EVAL` | Dispatch to protected evaluator boundary | `TerminalEvalDispatchLog` |
| `S_TERMINAL_ELIGIBLE` | `BIND_TERMINAL_ARTIFACT` on an existing `StudyAuthorization` with a trusted, verified `ConfirmationReceipt(PASS)` | `S_TERMINAL_EVAL` | Atomically record the one-time terminal-artifact binding; return the stored result only on an identical retry and fail closed on a distinct retry or absent, `FAIL`, `INCONCLUSIVE`, or unrecognised confirmation outcome | `StudyAuthorizationBindingReceipt(BIND_TERMINAL_ARTIFACT)` |
| `S_TERMINAL_EVAL` | Terminal holdout scoring complete | `S_REPORT_FROZEN` | Write signed `TerminalEvaluationReceipt` | `TerminalEvaluationReceipt` |
| `S_REPORT_FROZEN` | Final summary artifact generated | `S_END` | Freeze run output bundle & exit | `FinalReportReceipt` |
| `S_STOP_BUDGET` | Terminal state reached | `S_END` | Log budget exhaustion exit | `StateTransitionRecord` |
| `S_END` | Pipeline completed | — | None (Terminal state) | — |
| Any non-terminal state | Unrecoverable failure recorded (`reason_code=RUN_FAILED`) | `S_FAILED` | Terminate run; preserve the distinct failure reason code | `FailedOutcomeReceipt` |
| Any non-terminal state | Cancellation recorded (`reason_code=RUN_CANCELLED`) | `S_CANCELLED` | Terminate run; preserve the distinct cancellation reason code | `CancelledOutcomeReceipt` |
| Any non-terminal state | Execution blocked recorded (`reason_code=RUN_BLOCKED`) | `S_BLOCKED` | Terminate run; preserve the distinct blocked reason code | `BlockedOutcomeReceipt` |
| `S_INTAKE` | Review pause requested; record `pre_suspension_state=S_INTAKE` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_SEARCH` | Review pause requested; record `pre_suspension_state=S_SEARCH` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_STABILITY_CHECK` | Review pause requested; record `pre_suspension_state=S_STABILITY_CHECK` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_FINALIST_SELECT` | Review pause requested; record `pre_suspension_state=S_FINALIST_SELECT` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_FINALIST_FROZEN` | Review pause requested; record `pre_suspension_state=S_FINALIST_FROZEN` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_CONFIRMATION` | Review pause requested; record `pre_suspension_state=S_CONFIRMATION` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_TERMINAL_ELIGIBLE` | Review pause requested; record `pre_suspension_state=S_TERMINAL_ELIGIBLE` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_TERMINAL_EVAL` | Review pause requested; record `pre_suspension_state=S_TERMINAL_EVAL` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_REPORT_FROZEN` | Review pause requested; record `pre_suspension_state=S_REPORT_FROZEN` | `S_PAUSED_FOR_REVIEW` | Persist suspension provenance | `SuspensionReceipt` |
| `S_PAUSED_FOR_REVIEW` | Resume requested and recorded pre-suspension state is one from which `S_SEARCH` is reachable (`S_INTAKE` or `S_SEARCH`) | `S_SEARCH` | Validate suspension provenance before resuming; deny a resume that would undo a finalist freeze | `SuspensionResumeReceipt` |
| `S_FAILED` | Terminal state reached | — | None (Terminal state; no outgoing transitions) | — |
| `S_CANCELLED` | Terminal state reached | — | None (Terminal state; no outgoing transitions) | — |
| `S_BLOCKED` | Terminal state reached | — | None (Terminal state; no outgoing transitions) | — |
| `S_END_UNGOVERNED` | Terminal state reached | — | None (Terminal state; no outgoing transitions) | — |

---

## Transition Authorization Invariants

1. **No Skip Transitions:** Transitions from `S_SEARCH` directly to `S_CONFIRMATION` or `S_TERMINAL_EVAL` are STRICTLY PROHIBITED.
2. **Confirmation Failure Lock:** Transition from `S_CONFIRMATION` on `FAIL` or `INCONCLUSIVE` back to `S_SEARCH` is STRICTLY PROHIBITED.
3. **`NO_PROMOTION` Exit:** Transition from `S_FINALIST_SELECT` on `NO_PROMOTION` back to `S_SEARCH` or mapping to `S_STOP_BUDGET` is STRICTLY PROHIBITED.
4. **Distinct Operational Terminals:** `S_FAILED`, `S_CANCELLED`, and `S_BLOCKED` are terminal and have no outgoing transitions. Their required reason codes are respectively `RUN_FAILED`, `RUN_CANCELLED`, and `RUN_BLOCKED`; none may be represented by `S_STOP_BUDGET`, whose meaning remains budget exhausted.
5. **Ungoverned Completion:** `S_END_UNGOVERNED` is terminal, has no outgoing transitions, and requires reason code `RUN_COMPLETED_UNGOVERNED`. It is **NOT reachable from `S_CONFIRMATION`** — a run that reached confirmation MUST use `S_TERMINAL_ELIGIBLE` (PASS) or `S_END` (FAIL/INCONCLUSIVE). Conversely, `S_END` is **NOT reachable from any pipeline lacking a confirmation event**. The two terminal vocabularies are disjoint by construction. Evidence bearing `S_END_UNGOVERNED` MUST NOT be compared against evidence bearing `S_END`.
6. **Suspension Provenance and Resume:** Every `S_PAUSED_FOR_REVIEW` entry records its source state. It has no direct transition to `S_TERMINAL_ELIGIBLE` or `S_TERMINAL_EVAL`; its only resume transition is to `S_SEARCH`, and that transition is legal only when the recorded pre-suspension state is itself one from which `S_SEARCH` is reachable.
