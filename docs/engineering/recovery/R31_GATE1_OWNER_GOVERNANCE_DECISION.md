# R31 Gate 1 — owner scientific self-review decision

Decision ID: `R31-GATE1-OWNER-SCIENCE-20261018-1`.

This record transcribes the project owner's direct instruction dated
2026-10-18. The supplied instruction file has SHA-256
`b70aace60c0b93bef56c2da0bb4a8c0f83327646b5a20ba25cb0e8aa4bdad35b`.
The instruction identifies **Shady Mayez** as both project owner and
scientific reviewer, amends the R31 Gate 1 requirement for a separate second
human Science reviewer, and accepts responsibility for one bounded import
attempt after qualification. This is `OWNER_SCIENTIFIC_SELF_REVIEW` with
independence status `NOT_INDEPENDENT`; it must never be described as an
independent Science approval or external verification. The identity claim is
attributable to the current owner communication, not authenticated by the
launcher's JSON field checks.

The previous frozen proposal
`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`
is preserved as historical evidence. The revised owner-led proposal is
`c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69`.
This decision is conditional on a passing exact-byte synthetic qualification,
verified committed launcher and source, trusted/quiescent host-writer
assumption, immediately repeated source/runtime readback, and all sandbox
controls. It authorizes **one fresh-process import only** of
`backend.automl.v6.bounded_improvement_controller`. The one-attempt
reservation must be consumed before launch and must not be reset or retried
automatically after failure.

The owner explicitly accepts the unobserved real successful-import path,
the trusted/quiescent host-writer assumption, the documented absolute Ubuntu
`sitecustomize.py` symlink behavior, and limited native syscall observations.
The concurrent-writer risk is an accepted assumption, not a claim that hashes
or read-only child mounts provide atomic host custody. The original residual
risk analysis remains in `R31_GATE1_RESIDUAL_RISK_ASSESSMENT.md`.

Construction, controller methods, coordinator/modeling execution, workers,
fitting, genuine tokens, protected keys, ledgers, real datasets, filesystem
writes from the child, networking, release activation and R25 are excluded.
This amendment does not authorize Gate 2 or Gate 3 and does not alter their
future review requirements. Earlier independent-review documents remain
unaltered as historical evidence of the prior governance state.

The machine-readable block below binds the decision to the new proposal. It
is a parser input, **not** a signature or independent identity proof.

```json
{
  "accepted_residual_risks": [
    "unobserved successful real import",
    "trusted quiescent host writers",
    "absolute sitecustomize symlink",
    "limited native syscall observations"
  ],
  "decision": "CONDITIONAL_AUTHORIZE_ONE_ATTEMPT",
  "decision_id": "R31-GATE1-OWNER-SCIENCE-20261018-1",
  "gate": "GATE_1_IMPORT_ONLY",
  "gate2_authorized": false,
  "gate3_authorized": false,
  "independence_status": "NOT_INDEPENDENT",
  "owner": "Shady Mayez",
  "previous_proposal_sha256": "1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32",
  "proposal_sha256": "c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69",
  "review_type": "OWNER_SCIENTIFIC_SELF_REVIEW",
  "schema": "vixana.r31.owner-scientific-decision/1",
  "scope": "single controller import; no construction or method calls",
  "scientific_reviewer": "Shady Mayez",
  "source_instruction_sha256": "b70aace60c0b93bef56c2da0bb4a8c0f83327646b5a20ba25cb0e8aa4bdad35b"
}
```
