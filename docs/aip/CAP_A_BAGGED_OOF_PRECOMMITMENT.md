# Competitive Accuracy Plan, Phase A — bagged OOF infrastructure

Dispatch contract, written during the Codex outage (see [[P9G]] for outage detail).
Sequenced after Items 5-6.

## §0 recon, derived from bytes

Multi-seed OOF averaging exists at the meta-learner/stacking layer
(`v5_pipeline.py:997`'s `_attempt_stacking`, via `VixanaEnsembleSelector`,
`ensemble_selector.py:60`) and in Stage 3's neural seed-blend — but **not for base-model
configs**: a single Stage 2 candidate trains on one fold assignment, one seed, no bagging.
`backend/brain/v5/stability_check.py` (`run_stability_check`, line 45) does closely-related
repeated-seed evaluation but is **test-only** — no production call site references it
(confirmed by grep across `backend/brain/v5/*.py`, zero hits outside its own module and
tests). This is a real gap requiring implementation, not wiring — either `stability_check`
gets a real caller, or base-model bagged OOF is built fresh; this contract chooses the
former, since building fresh would duplicate logic `stability_check.py` already has,
tested.

## §0 recon, re-derived 2026-09-02 — corrects the premise above

Premise held on the caller question (re-confirmed: `grep -rn "stability_check" backend/
brain/v5/*.py` outside its own module finds only an unused `run_state.py` enum member,
zero real callers). **Premise did not hold on the mechanism.** `run_stability_check`'s own
docstring (`stability_check.py:6-11`) is explicit: it re-evaluates a candidate "under N
alternate fold-assignment seeds (same search rows, **different fold partitions**)" — its
`eval_fn` contract is "(1) Generates new fold assignments using the given seed, (2)
Re-runs the candidate's pipeline with those folds." This measures **fold-assignment
sensitivity** (same data, varying how it's split), the opposite axis from classic bagged
OOF, which is **same fold assignment, varying model random-seed**, averaging predictions
to reduce training-noise variance before handoff to the meta-learner. This contract's own
Scope section describes the latter ("N seeds × the *same* fold assignment... averaged
predictions") — `stability_check` cannot satisfy that as written; wiring it in unmodified
would silently deliver fold-sensitivity testing while the tests/docs call it "bagged OOF."

This is a mechanism mismatch, not a stale number — corrected here rather than escalated,
consistent with how Phase C's "wired" claim was reclassified to "wiring gap" earlier in
this session (§0, [[competitive-accuracy-plan-recon]]): both are re-derivations from
bytes, not scope/custody/authority rulings (vixana-loop §6 filter). **Revised scope:**
build a small, genuinely new function alongside (not replacing) `stability_check` —
same signature shape (`candidate_result`, `eval_fn`, `n_seeds`) but its `eval_fn` contract
holds `fold_assignments` fixed and varies only the training call's `random_state`/seed,
averaging the resulting OOF predictions (not just the scalar score) per row before
handoff to `_attempt_stacking`. `stability_check` itself is untouched — it already does
its own (different, real, useful) job correctly and is out of scope to change.

## Scope

Wire `run_stability_check` (or an adaptation of it) into Stage 2's per-candidate training
path as an **opt-in, flag-gated** capability — following the Item 4 pattern (manifest-
committed study-level flag, not an env var), since this is a measurement-affecting change
to a live loop with no isolated baseline, matching escalation trigger 5's shape. Bagged OOF
means N seeds × the same fold assignment, per candidate, averaged predictions and averaged
val_score, reported alongside the single-seed result rather than replacing it by default.

## Closed test list

1. `test_bagged_oof_flag_default_off_matches_single_seed` — flag off, byte-identical
   results to today's single-seed path.
2. `test_bagged_oof_averages_across_seeds` — flag on, N distinct seeds actually used
   (assert seed values differ across the N training calls, not just call count — a stub
   that reuses one seed N times would pass a naive call-count check and fail this one).
3. `test_bagged_oof_reports_variance` — the per-candidate result includes a
   stability/variance figure derived from `stability_check`'s existing
   `degradation_from_original` / `is_stable` properties, not silently discarded.
4. `test_bagged_oof_flag_is_manifest_field_not_env_var` — mirrors Item 4's test 5
   (negative control against `os.environ` mutation).

## Predicted gate outcome

Failing set unchanged from the baseline active at dispatch time (re-derive fresh), 4 new
tests passing.

## Stop conditions

Any change to default (flag-off) Stage 2 behavior. Bagging that doesn't vary the seed
across repeats (the exact discrimination case in test 2).
