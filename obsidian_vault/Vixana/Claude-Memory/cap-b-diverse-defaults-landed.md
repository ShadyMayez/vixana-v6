---
name: cap-b-diverse-defaults-landed
description: "Competitive Accuracy Plan Phase B LANDED `ead30e3` — verification-only, mechanism already implemented; real finding T-080 (4th warm-start variant is a near-duplicate of the base in every family); gate count discrepancy derived to a phantom deselection in the prior baseline, not a real regression"
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Competitive Accuracy Plan Phase B — diverse defaults, LANDED `ead30e3`

Verification-only per `docs/aip/CAP_B_DIVERSE_DEFAULTS_VERIFICATION.md`. §0 recon
(pre-existing, from the full CAP recon session) claimed `WARM_STARTS` "defines
literature-default hyperparameter sets per model family" and the diversity target was
"≥2 warm starts" per family — **wrong on inspection**: `WARM_STARTS: dict[str, dict[str,
Any]]` holds exactly one dict per family. The 4 trials that actually run first
(`warm_start`, `warm_start_conservative`, `warm_start_high_capacity`,
`warm_start_imbalance_aware`/`warm_start_boundary_probe`) are derived programmatically
inside `AgentGuidedHPOExecutor._suggestions()` (`backend/brain/v5/stage2_hpo.py:363-397`)
from that single base dict — corrected the contract's own premise before writing tests,
per vixana-loop Q1/Q2/Q3 recon discipline, not escalated (a derivable correction, not a
design ruling).

## What was verified

- **Ordering**: `run()` (`stage2_hpo.py:566`) walks `_suggestions()`'s output via a plain
  sequential `for` loop — the Optuna `study` object is created for storage/logging only,
  never consulted for trial order. All 8 `HPO_SPACES` families' warm-start-derived trials
  precede any random trial, confirmed directly (not via mocked Optuna).
- **Diversity**: computed normalized parameter-space distance between the 4 derived
  variants per family, directly from `_suggestions()`'s output (no model call).

## Real finding (T-080, not fixed — out of scope for a verification-only contract)

The 4th warm-start variant (`warm_start_imbalance_aware`/`warm_start_boundary_probe`) is a
near-duplicate of the base `warm_start` trial in **every one of the 8 families**, no
exceptions — normalized distance ≈0.0–0.002, roughly two orders of magnitude below the
other 5 pairwise distances per family (0.22–1.0). By construction it only nudges the first
int/float/float_log param by +1 or ×1.05. For the 4 `warm_start_boundary_probe` families
it's additionally recipe-identical to the base. `warm_start_conservative` and
`warm_start_high_capacity` are genuinely diverse. Filed as T-080 in `tickets.md`.

## Gate — a discrepancy derived, not amended

Predicted: FAILED set unchanged, 2 new passing tests. Actual FAILED set
(`/tmp/gate_baseline_post_cap_b.txt`): byte-for-byte identical to
`/tmp/gate_baseline_post_p9h_0b880c4.txt` (9/9 match, zero new failures) — but raw counts
diverged (1476 passed not 1474, 3 deselected not 4, warnings 887 not 5583). Per
vixana-loop Step 7, stopped and derived before landing rather than amending the
prediction: `pytest tests/ --collect-only -q -m "integration"` deterministically
enumerates exactly 3 tests carrying `@pytest.mark.integration` in source (all static,
unconditional decorators — not runtime-dependent, not subject to flakiness). This proves
the P9H baseline run's "4 deselected" was a one-run collection anomaly (phantom-deselected
one ordinary passing test), not something Phase B caused — Phase B touched no
test-collection or marker logic. Arithmetic reconciles exactly: `1473 + 1(phantom) +
2(new) = 1476`, `4 − 1(phantom) = 3`. A source-level deterministic check, not a rerun, was
the cleanest available control for this specific figure.

## What's next

Dispatch order per [[active-task]]: Phase D (post-hoc ensembling, also
verification-only) next, then Phase A/C/E (real builds), Phase F last.
