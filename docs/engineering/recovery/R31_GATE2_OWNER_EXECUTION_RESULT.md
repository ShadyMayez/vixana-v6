# R31 Gate 2 — owner-led real zero-fit constructor result

The owner governance authorization is recorded in
`R31_GATE2_OWNER_GOVERNANCE_DECISION.md` (decision ID
`R31-GATE2-OWNER-SCIENCE-20261018-1`, SHA-256
`6036eeec5227c5c24df379bac52794ba6662e25c616eb7b9617ab8dc4f12c14e`).
It is `OWNER_SCIENTIFIC_SELF_REVIEW`, **not independent review**. The direct
owner instruction SHA-256 is
`c03ba146774ae178d164addf0aa13797091efc9920e259618ba4aa9c36aba80c`.
The predecessor Gate 1 proposal
`c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69`
completed successfully, its one-attempt reservation was consumed, and it is
preserved as historical evidence.

The authorized owner-led Gate 2 proposal is
`a265fa4d5724c0c38f2119358c30c44d97efd708e7ff13975d7a68b63afe3374`.
It pins source commit `c34eeb691fd0b96dd02a87366e2fa2dfb5b6de42`,
tree `0c9b595b5d383d2913570c750e2340d2aec492ab`, the accepted R29
13-file source set (byte-identical to baseline `f624a5a8d7247b741ed6757d573b2f00f6ff07a1`),
five executing launcher/security files, the 2,495-entry Ubuntu 24.04.5 runtime manifest
`f050aeea01bbfcafbd928bb735b08c8ccad2a108c2a722a23502f053c2e2c68e`,
Python 3.12.3 interpreter
`e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f`,
Bubblewrap binary
`6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`
and RFC 8785 0.1.4 installed files. The Gate 1 package and artifacts were not modified.
The launcher extensions, child constructor harness, and contract tests are in commit
`c34eeb691fd0b96dd02a87366e2fa2dfb5b6de42`.

All **20 synthetic attempts passed**, ten fixed modes in normal and
optimized Python, without importing the real controller. The qualification
summary SHA-256 is
`40553e612f2a9a5bdc6c8f112b92dd419bdf20cb59b4a1026e80f1763ac44f86`.
The full host test gate passed in normal and optimized Python: **414 passed,
0 failures, 0 errors**. The preflight reverified package/runtime bytes,
committed launcher/source, all synthetic receipts and the committed owner decision.
The owner explicitly accepted the trusted/quiescent-host premise, isolated symlink,
and ephemeral in-memory simulation secrets.

## Single real attempt

The launcher consumed the create-only reservation **before** invoking
Bubblewrap. Its file SHA-256 is
`45fda3d44774688a2e13af6584bf4aca61611d8e063848d8159d1d8051db1ccd`;
it records `attempt_spent: true` for the proposal and binds the committed
owner decision SHA-256 (`6036eeec5227c5c24df379bac52794ba6662e25c616eb7b9617ab8dc4f12c14e`).
Attempting to run a second time is strictly refused by the launcher with
`PermissionError: reservation already consumed for proposal a265fa4d5724c0c38f2119358c30c44d97efd708e7ff13975d7a68b63afe3374`.

The one `gate2-normal` attempt succeeded with return code 0, elapsed wall time
**0.4501 s**, output **5,545 bytes**, empty stderr (0 bytes, SHA-256
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`),
and no watchdog termination or post-check error. Its receipt SHA-256 is
`44958173a5b7a23dfeea4eab7bdadca53996f7104dd13f9eb51599b364a3fc39`.
Its stdout log SHA-256 is
`7ca9f084235839f6a3425c9e3068925dd4be146fed43095fb59ba5a519a71ad9`.
No retry or optimized real attempt occurred.

The child reported `GUARDS_INSTALLED` and a final `PASS`. Its observed V6
inventory is exactly these 11 allowed modules:

```text
backend.automl.v6
backend.automl.v6.authorization
backend.automl.v6.bounded_improvement_controller
backend.automl.v6.canonical
backend.automl.v6.contracts
backend.automl.v6.decision_trace
backend.automl.v6.lineage
backend.automl.v6.metric_registry
backend.automl.v6.policies
backend.automl.v6.scientific_integrity
backend.automl.v6.trial_authority
```

## Observed Constructor State & Invariants

Inside the hardened child container, the real controller constructor was
invoked with zero fit and candidate budgets, in-memory simulated authority,
in-memory decision ledger, and synthetic partition commitments.
All post-construction assertions passed with zero exceptions:

1. **State:** `controller.current_state == ControllerState.CONTROLLER_INITIALIZING`.
2. **Decision Ledger:** `len(ledger.events) == 0`. No sink file, emitter, or disk writes.
3. **Rounds & History:** `len(controller.rounds) == 0`, `len(controller.historical_evaluations) == 0`.
4. **Budget Counters:** `budget.remaining_fits == 0`, `budget.remaining_candidates == 0`.
5. **Physical Fit Counts:** `budget.attempted_physical_fits_count == 0`, `budget.reserved_fits_count == 0`.
6. **Evaluator Absence:** `_active_evaluator`, `_empirical_evaluator`, and `_simulated_evaluator` are all `None`.
7. **Authority Invariant:** `adapter.is_test_authority == True`. No genuine trial authority created.
8. **Secrets & Lazy Proxy:** Ephemeral simulation secrets remained unlogged. The lazy authority proxy `GLOBAL_TRIAL_AUTHORITY` was never referenced, delegated, or reflected upon.
9. **Zero Prohibited Calls:** AST and runtime verification confirm zero calls to `initialize()`, `propose_candidates()`, `reserve_budget()`, `issue_trial()`, `record_trial_result()`, `transition_to()`, or any candidate evaluation/fitting methods.

The Python audit hook recorded 44 file-open events and six directory-list events.
Every recorded file-open path is in the approved source, standard library or
RFC 8785 set; no unexpected access was reported. All 13 source hashes matched
both before and after. The parent package/runtime post-readback also passed.
Fixed limits were CPU 2 s, address space 256 MiB, 32 FDs, wall clock 6 s and
combined output 64 KiB. Python audit is not complete native syscall tracing.

## Stage 2 Progression: Gate 3 Preview

Independent verification of the active source code in `backend/automl/v6/bounded_improvement_controller.py`
establishes the exact architectural behavior for Gate 3:

1. **State Transition:** Calling `controller.initialize()` transitions from `ControllerState.CONTROLLER_INITIALIZING`
   directly to `ControllerState.INITIAL_FRONTIER_PROPOSING` (there is no intermediate `CONTROLLER_INITIALIZED` enum state).
2. **Repeated Initialization Exception:** Calling `initialize()` from any state other than `CONTROLLER_INITIALIZING`
   raises `InvalidStateTransitionError` (specifically `InvalidStateTransitionError("initialize() can only be called from CONTROLLER_INITIALIZING")`).
   There is no `ControllerAlreadyInitializedError` class in the codebase.
3. **Decision Ledger Trace:** `initialize()` produces exactly two decision events in the ledger:
   - `DATASET_INTAKE` under stage `DATASET_VALIDATION`.
   - `STATE_TRANSITION` under stage `BUDGET_ALLOCATION`.
4. **Refusal Invariants:**
   - Empty or invalid tokens passed to `adapter.verify_token()` return `False`.
   - Requesting `budget.reserve_fits(num_fits > 0)` when `fit_budget_max == 0` raises `FitBudgetExhaustedError`.
   - Accessing quarantined row IDs via `controller.query_row_for_evaluation(row_id)` where `row_id in _protected_test_ids`
     raises `ProtectedPartitionAccessError`.
5. **Execution Boundaries:** No model fitting, genuine tokens, worker launch, production data,
   protected ledger/key access or coordinator execution will occur in Gate 3.

**Gate 3 remains unexecuted and unauthorized under this decision.**
