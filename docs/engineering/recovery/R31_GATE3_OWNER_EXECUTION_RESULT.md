# R31 Gate 3 — owner-led real non-fitting controller execution result

The owner governance authorization is recorded in
`R31_GATE3_OWNER_GOVERNANCE_DECISION.md` (decision ID
`R31-GATE3-OWNER-SCIENCE-20261018-1`, SHA-256
`46dccda5f24ddf827c4717a8d92ce3d1d928bd7e63ae0e61f640a2ec30ae2385`).
It is `OWNER_SCIENTIFIC_SELF_REVIEW`, **not independent review**. The direct
owner instruction SHA-256 is
`074a7f50b1f7766531844243ff73ac04d8a82c7fac4b0adf4ff43dbec150842a`.
The predecessor Gate 1 proposal
`c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69`
and Gate 2 proposal
`a265fa4d5724c0c38f2119358c30c44d97efd708e7ff13975d7a68b63afe3374`
completed successfully, their one-attempt reservations were consumed, and they
are preserved as historical evidence.

The authorized owner-led Gate 3 proposal is
`9e6d0f2c8407fedd03eea25edcfdc828788059ee9aec723ba6411b4b474a2576`.
It pins source commit `c9e360ad4fae3b6ebf4b0d01ca5d82fe1a8a29b4`,
tree `70c683cabeab278a47693652c177b3a221c0f969`, the accepted R29
13-file source set (byte-identical to baseline `f624a5a8d7247b741ed6757d573b2f00f6ff07a1`),
five executing launcher/security files, the 2,495-entry Ubuntu 24.04.5 runtime manifest
`f050aeea01bbfcafbd928bb735b08c8ccad2a108c2a722a23502f053c2e2c68e`,
Python 3.12.3 interpreter
`e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f`,
Bubblewrap binary
`6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`
and RFC 8785 0.1.4 installed files. The Gate 1 and Gate 2 packages and artifacts were not modified.
The launcher extensions, child non-fitting harness, and contract tests are in commit
`c9e360ad4fae3b6ebf4b0d01ca5d82fe1a8a29b4`.

All **20 synthetic attempts passed**, ten fixed modes in normal and
optimized Python, without importing the real controller. The qualification
summary SHA-256 is
`aa92a79f761ef163807c29af8d81818e1be32bd870e977438c2e09c3c3ac1b1b`.
The full host test gate passed in normal and optimized Python: **18 passed,
0 failures, 0 errors, 0 controller imports**. The preflight reverified package/runtime bytes,
committed launcher/source, all synthetic receipts and the committed owner decision.
The owner explicitly accepted the trusted/quiescent-host premise, isolated symlink,
and ephemeral in-memory simulation secrets.

## Single real attempt

The launcher consumed the create-only reservation **before** invoking
Bubblewrap. Its file SHA-256 is
`cb5480b0cad6b6bc2d206eb0b70cc83c11963d18a80cb6cd447ff181df1f0401`;
it records `attempt_spent: true` for the proposal and binds the committed
owner decision SHA-256 (`46dccda5f24ddf827c4717a8d92ce3d1d928bd7e63ae0e61f640a2ec30ae2385`).
Attempting to run a second time is strictly refused by the launcher with
`PermissionError: reservation already consumed for proposal 9e6d0f2c8407fedd03eea25edcfdc828788059ee9aec723ba6411b4b474a2576`.

The one `gate3-normal` attempt succeeded with return code 0, elapsed wall time
**0.5105 s**, output **5,912 bytes**, empty stderr (0 bytes, SHA-256
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`),
and no watchdog termination or post-check error. Its receipt SHA-256 is
`3d0bc16a91f4083736a3f35af0225cbf3a5564a788d2757680dc9b03c52bbb5f`.
Its stdout log SHA-256 is
`71c5874353c8b87d424ff98e77bf01c811d02b70d4090e0d5be23640163a9cc1`.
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

## Observed Non-Fitting Controller Behavior & Invariants

Inside the hardened child container, the real controller was constructed and
exercised through the eight authorized non-fitting operations.
All operations succeeded with strict invariant adherence:

1. **Invalid simulated-token refusal:** `adapter.verify_token(bad_token) == False` verified for empty string, bad token string, and non-token dict.
2. **Zero-fit budget reservation refusal:** `budget.reserve_fits(1)` correctly raised `FitBudgetExhaustedError` under `fit_budget_max == 0`.
3. **Protected test-row refusal:** `controller.query_row_for_evaluation(99)` correctly raised `ProtectedPartitionAccessError` protecting test partition row 99.
4. **Real `controller.initialize()` transition:** Controller transitioned from `CONTROLLER_INITIALIZING` to `INITIAL_FRONTIER_PROPOSING`. Emitted 2 decision events:
   - Event 0: Topic `DATASET_INTAKE` under stage `DATASET_VALIDATION`. Note: its narrative message records dataset intake logging, not scientific split validation.
   - Event 1: Topic `STATE_TRANSITION` under stage `BUDGET_ALLOCATION`.
5. **Repeated `initialize()` refusal:** Second call to `initialize()` correctly raised `InvalidStateTransitionError` preventing illegal re-initialization.
6. **Explicit pre-proposal halt:** `controller.transition_to(ControllerState.CONTROLLER_HALTED_ERROR, "Explicit pre-proposal halt")` transitioned controller state to terminal `CONTROLLER_HALTED_ERROR` and emitted Event 2: Topic `STATE_TRANSITION`.
7. **In-memory decision ledger integrity verification:** `ledger.verify_integrity() == True` verified Merkle integrity over the exact topic sequence `['DATASET_INTAKE', 'STATE_TRANSITION', 'STATE_TRANSITION']` with Merkle root present.
8. **Zero-fit budget conservation verification:** `budget.verify_conservation()` confirmed conservation with `attempted_physical_fits_count == 0`, `reserved_fits_count == 0`, and `physical_fits_count == 0`.
9. **Zero Prohibited Operations:** Zero physical fitting, zero candidate evaluation, zero genuine trial tokens, zero protected data/key/ledger disk access, no workers, no network and no unauthorized filesystem writes.

The Python audit hook recorded 46 file-open events and six directory-list events.
Every recorded file-open path is in the approved source, standard library or
RFC 8785 set; no unexpected access was reported. All 13 source hashes matched
both before and after. The parent package/runtime post-readback also passed.
Fixed limits were CPU 2 s, address space 256 MiB, 32 FDs, wall clock 6 s and
combined output 64 KiB. Python audit is not complete native syscall tracing.
