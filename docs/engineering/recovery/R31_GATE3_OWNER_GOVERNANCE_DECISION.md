# R31 Gate 3 — owner scientific self-review decision

Decision ID: `R31-GATE3-OWNER-SCIENCE-20261018-1`.

This record transcribes the project owner's direct instruction dated 2026-10-18. The supplied instruction identifies **Shady Mayez** as both project owner and scientific reviewer, exercising owner-led Science governance under `OWNER_SCIENTIFIC_SELF_REVIEW` with independence status `NOT_INDEPENDENT`. It explicitly authorizes one bounded non-fitting controller execution attempt after qualification. The identity claim is attributable to the current owner communication, not authenticated by the launcher's JSON field checks.

The previous Gate 1 frozen proposal `c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69` and Gate 2 proposal `a265fa4d5724c0c38f2119358c30c44d97efd708e7ff13975d7a68b63afe3374` completed successfully and their one-attempt reservations were consumed; they are preserved as historical evidence. The authorized Gate 3 proposal is `9e6d0f2c8407fedd03eea25edcfdc828788059ee9aec723ba6411b4b474a2576`.

This decision is conditional on passing exact-byte synthetic qualification, verified committed launcher and source, trusted/quiescent host-writer assumption, immediately repeated source/runtime readback, and all sandbox controls. It authorizes **one fresh-process non-fitting controller execution attempt only** of `backend.automl.v6.bounded_improvement_controller.VixanaBudgetedImprovementController`, exercising solely the eight approved non-fitting operations: invalid simulated-token refusal, zero-fit budget reservation refusal, protected test-row refusal, initialize() transition, repeated initialize() refusal, explicit pre-proposal halt, decision-ledger integrity verification, and zero-fit budget conservation verification. The one-attempt reservation must be consumed before launch and must not be reset or retried automatically after failure.

The owner explicitly accepts the unobserved real non-fitting behavior path, the trusted/quiescent host-writer assumption, the documented absolute Ubuntu `sitecustomize.py` symlink behavior, limited native syscall observations, and ephemeral in-memory simulation secrets.

Physical fitting, candidate proposal and evaluation, empirical scoring, cache promotion, genuine trial tokens, protected keys, persistent ledgers, real datasets, filesystem writes from the child, networking, worker launch, release activation and coordinator/modeling execution are excluded.

The machine-readable block below binds the decision to the new proposal. It is a parser input, **not** a signature or independent identity proof.

```json
{
  "accepted_residual_risks": [
    "unobserved real non-fitting behavior",
    "trusted quiescent host writers",
    "absolute sitecustomize symlink",
    "limited native syscall observations",
    "ephemeral in-memory simulation secrets"
  ],
  "decision": "CONDITIONAL_AUTHORIZE_ONE_ATTEMPT",
  "decision_id": "R31-GATE3-OWNER-SCIENCE-20261018-1",
  "gate": "GATE_3_NON_FITTING_BEHAVIOR",
  "gate2_authorized": true,
  "gate3_authorized": true,
  "independence_status": "NOT_INDEPENDENT",
  "owner": "Shady Mayez",
  "previous_proposal_sha256": "a265fa4d5724c0c38f2119358c30c44d97efd708e7ff13975d7a68b63afe3374",
  "proposal_sha256": "9e6d0f2c8407fedd03eea25edcfdc828788059ee9aec723ba6411b4b474a2576",
  "review_type": "OWNER_SCIENTIFIC_SELF_REVIEW",
  "schema": "vixana.r31.owner-scientific-decision/1",
  "scope": "selected non-fitting controller behavior; no physical fitting or candidate evaluation",
  "scientific_reviewer": "Shady Mayez",
  "source_instruction_sha256": "074a7f50b1f7766531844243ff73ac04d8a82c7fac4b0adf4ff43dbec150842a"
}
```
