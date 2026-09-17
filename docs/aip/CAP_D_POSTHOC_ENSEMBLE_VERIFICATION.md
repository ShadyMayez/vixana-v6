# Competitive Accuracy Plan, Phase D — post-hoc ensembling over the full config pool

Dispatch contract, written during the Codex outage (see [[P9G]]). Verification, not a
build contract — §0 recon found the capability already fully implemented and exercised.

## §0 recon, derived from bytes

`ensemble_selector.py:60`'s `VixanaEnsembleSelector` implements Caruana-style greedy
forward selection plus weighted selection. Called unconditionally from
`v5_pipeline.py:997`'s `_attempt_stacking`, itself called at 3 production sites
(`v5_pipeline.py:695, 841, 863` — S1↔S2 loop exit, S3 escalation, final assembly). Fully
implemented, fully exercised. No unchecked feature flag was found in `ensemble_selector.py`
on re-grep this session (an earlier-session note claiming one existed did not reproduce —
correcting that here rather than carrying it forward unverified).

## §0 recon, re-derived 2026-09-02 — corrects the line citations above

`_attempt_stacking` is actually defined at `v5_pipeline.py:995` (not 997) and its 3 call
sites are `v5_pipeline.py:711, 839, 861` (not 695/841/863) — off-by-small-N in the earlier
session's citations, re-confirmed directly via `grep -n`. Traced each call site: all 3 are
preceded by a direct `candidates = <stage_result>.get("candidates", [])` assignment with no
intervening filter (`grep -n "candidates = "` across the file finds exactly these 3 sites
plus 2 unrelated names — a constructor assignment and `all_candidates` — confirming no
fourth, undiscovered narrowing point). `_attempt_stacking` itself filters to
`valid_candidates = [c for c in candidates if c.get("oof_predictions") and
c.get("pipeline")]` and requires `len(valid_candidates) >= 2` before calling
`VixanaEnsembleSelector.select_ensemble`. One layer further up: what populates the
`"candidates"` key inside `Stage2ModelCouncil` depends on `fidelity_ladder_enabled`
(`stage2_model_council.py:705`, default `False` in production) — the default
`_run_candidates_flat` path can itself return fewer models than attempted via a legitimate,
intentional anchor-first early exit (`_CandidateLoopEarlyExit`, raised on
`DEVELOPMENT_OOF_EVIDENCE` or `NEAR_CEILING` diagnostics after the first model). This is a
real bound on "full configuration pool" but not a defect — a documented, intentional
compute-saving guard, not a silent filter.

## Scope

**No new implementation expected.** Deliverable is a report confirming, on a real run, that
`_attempt_stacking`'s candidate pool at each of its 3 call sites is actually "the full
configuration pool" the phase name implies — i.e. that `valid_candidates` (the `>= 2`
check at the top of `_attempt_stacking`) isn't being starved by upstream filtering before
it ever sees the full candidate set. This is the one open question §0 recon did not
resolve: whether "full pool" is true today or narrower than intended.

## Closed test list

1. `test_attempt_stacking_first_arg_is_unfiltered_candidates_var` — GATED, AST-structural:
   parses `v5_pipeline.py`'s source, asserts all 3 `_attempt_stacking(...)` call sites pass
   a bare variable as their first argument (not a filtered/sliced expression).
2. `test_candidates_variable_assigned_directly_from_stage_result_get` — GATED,
   AST-structural: asserts each of the 3 `candidates = ...` assignments feeding a stacking
   call is a direct `.get("candidates", ...)` call, and that no reassignment to `candidates`
   occurs between that assignment and the call. Perturbation-proven to discriminate: a
   manually-injected `[:1]` top-K cap on one assignment flips this test red (verified, then
   reverted — zero `git diff` against the committed tree afterward).
3. `test_ensemble_selector_receives_full_screened_candidate_pool` — GATED, boundary
   injection: calls the real `_attempt_stacking` with a 4-candidate Stage2-shaped pool (3
   complete, 1 missing `oof_predictions`/`pipeline`) and a monkeypatched
   `VixanaEnsembleSelector.select_ensemble` that captures its `candidates` argument; asserts
   all 3 complete candidates reach the selector — the `>= 2`-valid-candidates and
   completeness checks inside `_attempt_stacking` are the only gates, not a silent upstream
   cap.
4. **Report only** (no code change, since tests 1-3 passed): confirm greedy selection
   actually improves over `best_candidate` in at least one real cohort dataset, citing the
   existing `stack_val_score >= best_candidate["val_score"]` gate at `v5_pipeline.py:1155`
   as the mechanism, with a real number, UNGATED.

## Predicted gate outcome

Failing set unchanged, 3 new tests passing.

## Stop conditions

If test 1 fails — the candidate pool reaching `_attempt_stacking` is narrower than "all
valid Stage 2 candidates" — this reclassifies Phase D from verification to a real fix
(remove or widen the upstream filter) and the package stops for re-scoping rather than
silently patching.

## Result

Tests 1-3 GREEN (`tests/backend/test_cap_d_posthoc_ensemble.py`), all 3 call sites confirmed
unfiltered. Test 2 was perturbation-proven to actually discriminate (Step 5b): a manually
injected `[:1]` top-K cap on one of the 3 `candidates = ...` assignments flipped it red
(1 failed / 2 passed); the injection was reverted immediately after, confirmed by a clean
`git diff` on `v5_pipeline.py`.

**Test 4 (UNGATED, real number).** `micro_dataset` (the repo's standard 50-row fast-test
fixture) could not answer this — `VixanaEnsembleSelector.select_ensemble`
(`ensemble_selector.py:212-220`) has its own `min_n=250` sample-size floor and returns the
single best candidate unconditionally below it; both loop exits in
`test_full_v5_pipeline_fast_run` logged "Ensemble selection returned a single model.
Skipping stacking." — not a bug, an intentional guard, but it means the repo's only
integration-scale fixture is structurally too small to exercise stacking at all. Re-ran
`V5Pipeline.run()` (DummyBrain, `n_trials=1` Optuna, governance signing material
self-provisioned matching `tests/conftest.py`'s pattern) on `backend/data/v4_hard_test.csv`
(800 rows, real data, no mocking below Stage2) instead. Real result: Stage2 produced 5
trained candidates, `VixanaEnsembleSelector` pre-filtered to 4, then accepted a 3-model
stack (RandomForest + LightGBM + CatBoost) with cross-fitted accuracy **0.8340 vs the
single best model (RandomForest) at 0.8300** — stacking genuinely won on this real run,
confirming the `stack_val_score >= best_candidate["val_score"]` mechanism functions
end-to-end as designed. n=1, UNGATED, not gate-reproducible (real host run, not
digest-bound).

**T-081, found incidentally while sourcing this number — not from the closed test list.**
Immediately after accepting the stack, holdout evaluation crashed:
`UnboundLocalError: cannot access local variable 'X_holdout' where it is not associated
with a value`, cascading into `ConfirmationFailedError: CONFIRMATION_UNCOMPUTABLE` at the
top level. Root cause: the `is_stacked` branch (`v5_pipeline.py:1334-1336`) never assigns
`X_holdout`; only the non-stacked `else` branch does (line 1343/1345); both branches fall
through ~20 lines later to `probabilities = pipeline.predict_proba(X_holdout)`
(line 1369), referenced unconditionally. **Consequence: whenever post-hoc stacking
succeeds and is accepted — the exact capability this phase verifies — holdout validation
and confirmation are guaranteed to crash.** Filed as T-081 in `tickets.md`, not fixed:
outside this contract's closed test list (candidate-pool narrowing, not holdout
evaluation), and fixing it would be scope enlargement (vixana-loop §6 trigger 9) rather
than a derivable in-scope correction. This is the single most important finding of this
package — the mechanism this phase set out to verify works, but the pipeline currently
cannot complete a run in which it wins.

## Gate

Predicted: failing set unchanged, 3 new tests passing. Actual
(`/tmp/gate_post_cap_d.txt` vs. baseline `/tmp/gate_baseline_post_cap_b.txt`): exact match.
FAILED set byte-for-byte identical (`comm -23`/`comm -13` both empty, 9/9). Passed
1476→1479 (+3, exactly the 3 new tests — no reconciliation needed this time, unlike Phase
B). Deselected unchanged at 3. Zero new failures.
