# P0-X / AF3R-P — Canonical-path portability package notes

## Owner-ruled Phase-0 receipt re-mint

The Phase-0 harness receipt was deliberately re-minted on 2026-08-20 after the
owner accepted the canonical-path portability correction.

- Changed bound source: `backend/accuracy/phase0_run.py`.
- Reason: remove the legacy owner-home filesystem dependency, derive the declared
  project root generically, and issue a typed root-mismatch refusal when the
  declared root is wrong.
- Authority: owner-ruled corrective package P0-X / AF3R-P.
- Changed receipt component: `code_revision` only.
- Generation path: `backend.accuracy.phase0_harness.build_harness_receipt` against
  the current repository tree and locked environment. The receipt JSON was not
  hand-edited.
- Discrimination requirement: every top-level bound component must continue to
  produce a distinct digest under controlled mutation, and an altered component
  must continue to fail receipt-integrity validation.

The re-mint updates evidence to the accepted source; it does not alter Phase-0
datasets, custody, split identities, metric policy, seeds, candidate registry,
budget, entitlement, or model behavior.
