# Competitive Accuracy Plan, Phase E — multi-layer stacking with overfitting detection

Dispatch contract, written during the Codex outage (see [[P9G]]). Real gap, two
independent sub-parts.

## §0 recon, derived from bytes

Single-layer stacking with correctly cross-fitted OOF construction is fully wired and
exercised (`_attempt_stacking`, `v5_pipeline.py:997`, same code path as [[CAP_D]]). The
only overfitting protection today is one inequality, `stack_val_score >=
best_candidate["val_score"]` (`v5_pipeline.py:1157`) — the stack is accepted iff it beats
the single best candidate on validation score; nothing else. No multi-layer stacking
(deeper than one base→meta layer) exists anywhere in the codebase. Both sub-parts are real
gaps.

## Scope

**Sub-part 1 — multi-layer stacking.** Extend `_attempt_stacking` (or a new sibling method)
to support a second stacking layer: layer-1 meta-predictions (from the existing greedy/
weighted selector) become features for a layer-2 meta-learner, itself validated via
cross-fitted OOF at that layer (not just reusing layer-1's OOF indices — that would leak).
Flag-gated (manifest-committed, Item 4 pattern), default off — this is a live-loop change
with no isolated baseline (trigger 5 shape).

**Sub-part 2 — stacking-specific overfitting detection.** Beyond the single `>=` gate,
add a check that distinguishes "the stack beat the best candidate because it's genuinely
better" from "the stack beat the best candidate because its OOF construction leaked" —
e.g. comparing stack val_score improvement magnitude against the spread of individual
candidate val_scores (an improvement far outside that spread, with only 2-3 diverse base
candidates, is a leak signal, not a capability signal). This sub-part does NOT require the
multi-layer capability from sub-part 1 — it applies to today's single-layer stack too and
can land independently.

## Closed test list

1. `test_two_layer_stack_flag_default_off_matches_single_layer` — flag off, byte-identical
   to today's `_attempt_stacking` output.
2. `test_two_layer_stack_layer2_oof_does_not_reuse_layer1_indices` — the leak-discrimination
   fixture: an "obvious wrong implementation" that reuses layer-1's OOF fold indices for
   layer-2 training must FAIL this test (inflated apparent val_score vs a held-out check).
3. `test_two_layer_stack_flag_is_manifest_field_not_env_var` — mirrors Item 4 test 5.
4. `test_overfit_detector_flags_improbable_improvement` — synthetic fixture: a stack with
   near-zero real predictive diversity among base candidates but an artificially inflated
   val_score (simulating a leak) is flagged; a stack with a small, plausible improvement
   among genuinely diverse candidates is NOT flagged. Both directions tested, not just the
   positive case.
5. `test_overfit_detector_applies_to_existing_single_layer_stack_too` — sub-part 2 wired
   into the existing (unflagged) single-layer path, confirming it's not gated behind
   sub-part 1's flag.

## Predicted gate outcome

Failing set unchanged, 5 new tests passing.

## Stop conditions

Any leak in layer-2 OOF construction that test 2 doesn't catch on first landing (rerun test
2 against the actual landed implementation, not just the fixture, before accepting). The
overfitting detector flagging the existing production single-layer stack's real historical
results as suspicious — if it does, that's a finding about the current stack, not a bug in
the detector, and licenses a report, not a silent detector-loosening (escalation trigger 7:
never weaken a guard in response to it firing correctly).
