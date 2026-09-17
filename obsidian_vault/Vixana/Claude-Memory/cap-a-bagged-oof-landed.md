---
name: cap-a-bagged-oof-landed
description: Competitive Accuracy Plan Phase A (bagged OOF) landed 18c0e83 — two real defects caught pre-land by discriminating tests
metadata: 
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

Competitive Accuracy Plan **Phase A LANDED `18c0e83`** — `backend/brain/v5/bagged_oof.py`'s
`run_bagged_oof` holds fold assignment fixed and varies only the training seed, averaging
per-row OOF predictions. This is the opposite axis from `stability_check.py`'s fold-assignment
sensitivity check (rows fixed, fold split varied) — `stability_check` was confirmed
test-only (zero production callers) during recon and is left untouched, not repurposed.
Wired opt-in via a manifest-committed flag (`stage2_bagged_oof_enabled`), following the
Item 4 fidelity-ladder pattern exactly: config dict key → manifest recipe embed →
`Stage2ModelCouncil.configure_bagged_oof()` setter → `AgentGuidedHPOExecutor.run()` kwargs.

**Two real defects caught before landing, both because a test discriminated on values, not
just counts or presence:**

1. `HPOValidator.validate()` whitelists parameter keys against `HPO_SPACES[family]`.
   Injecting `random_state` into `suggestion.parameters` (the obvious way to thread a seed
   through) gets rejected as `unknown_parameters:random_state` for every family — this
   would have silently broken bagged OOF in production for every family, not just the
   test. Fixed by threading the seed through a wrapped `build_pipeline` callback instead,
   preserving `_build_candidate_pipeline`'s arity-dispatch semantics.

2. `oof_predictions` values from `stage2_hpo.py`'s `_evaluate` are per-class probability
   **lists** whenever the estimator supports `predict_proba` (`probs[position].tolist()`),
   not scalars. `run_bagged_oof`'s per-row averaging loop called `float(pred)` on these,
   threw `TypeError`, and the surrounding broad `except Exception` silently swallowed it —
   `seed_scores` still got populated (the exception fired mid-row-loop, after the score was
   recorded), leaving `averaged_oof_predictions` with only whatever rows processed before
   the first list-valued row, the rest missing or `nan`. **The test that was supposed to
   catch this (`test_bagged_oof_averages_across_seeds`) passed anyway** — it only asserted
   `n_seeds` and the set of seed keys, never inspected the averaged prediction values
   themselves. Caught by manually inspecting a `RuntimeWarning: Mean of empty slice` that
   surfaced only under `-W error::RuntimeWarning`, not the default pytest run. Fixed to
   average element-wise (`np.mean(axis=0)`) for list-valued predictions, scalar mean
   otherwise. Strengthened the test afterward to assert full row coverage + no-NaN, since
   it was the coverage gap that let the defect through.

**Why this pattern recurs**: this is the same shape as [[v8b-mint-surface]]'s false green —
a test whose success condition (`assert "bagged_oof" in result`) can be satisfied without
the actual mechanism (correct per-row averaging) being exercised correctly. Re-check any
test that asserts key-presence/count rather than the value it's supposed to guarantee.

**Scope note**: `result["bagged_oof"]["averaged_oof_predictions"]` is reported *alongside*
`result["oof_predictions"]`, not substituted into it — `_attempt_stacking` in
`v5_pipeline.py` still consumes the single-seed `oof_predictions` even when the flag is on.
This matches the pre-committed Scope section verbatim ("reported alongside the single-seed
result rather than replacing it by default") — confirmed not a gap, by re-reading the
precommitment doc before treating it as one.

**Gate**: failing set byte-for-byte identical to `gate_baseline_post_t081.txt` (9 named
failures, unrelated to this change), +6 new tests, 1481→1487 passed. New baseline saved at
`/tmp/gate_baseline_post_capA.txt` (tail-only capture — full dot-progress lines not
preserved, but failure names + counts are, which is what byte-diffing actually checks).

See [[t081-holdout-crash-fixed]] for the immediately-preceding package.
