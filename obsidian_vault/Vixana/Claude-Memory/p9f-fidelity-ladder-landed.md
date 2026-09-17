---
name: p9f-fidelity-ladder-landed
description: "Item 4 (fidelity ladder) LANDED — mechanism gate-verified (5/5 new tests), but the ungated item-6 comparison found the ladder's cheaper screening-fold count suppresses a pre-existing anchor-first early exit, so on the one measured dataset it trained MORE configs at MORE wall-clock than the flag-off path, not fewer. Implemented under the 2026-09-02 self-implement override, no Codex."
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# P9-f — fidelity ladder LANDED

Implemented without Codex, under the explicit owner override dated 2026-09-02
([[codex-outage-self-implement-override]]), during the outage ending ~2026-09-27.
Contract: `docs/aip/P9F_FIDELITY_LADDER_PRECOMMITMENT.md`. Files: `stage2_model_council.py`
(new `LADDER_SCREENING_FOLDS=3`/`LADDER_ETA=3`, `configure_fidelity_ladder`,
`_run_candidates_flat`/`_run_candidates_with_ladder` split, `_CandidateLoopEarlyExit`),
`v5_pipeline.py` (manifest `fidelity_ladder_policy` block + wiring call),
`tests/backend/test_fidelity_ladder.py` (7 tests, closed-list items 1-5, all passing
in isolation).

## Gate mismatch, derived and closed as environmental

First full-gate run showed 19 failed + 11 errors against a 9-failure baseline
(`/tmp/gate_baseline_post_p9e_fix_ed2e438.txt`, `ed2e438`). Per Step 7, stopped rather
than amending the prediction. **Control: stashed the P9-f diff, reran the full gate at
clean HEAD** (moving the new untracked test file aside first — it broke collection
against the stashed-out implementation on the first attempt). Result: clean HEAD showed
the SAME 11 errors byte-for-byte (all `test_phase0_harness_receipt.py`, root cause
`ModuleNotFoundError: No module named 'rfc8785'` — the module IS installed in the venv
(`pip show` confirms 0.1.4) but the failing test spawns a subprocess via `/usr/bin/python`,
a *different* interpreter than the venv running pytest — an interpreter-resolution drift,
not a P9-f defect) plus a highly overlapping but not identical failure set (13 of 18-19
common; ~5 tests flip between the two consecutive clean-HEAD-adjacent runs — order/resource
-dependent flakiness, present with or without the P9-f diff). **Conclusion: fully
environmental, unrelated to the fidelity-ladder change.** Old baseline retained; new
reality is the environment has drifted since `ed2e438` (rfc8785 interpreter mismatch +
pre-existing test flakiness), independent of this package.

## Item 6 — the real finding

The precommitment's actual acceptance criterion (not the pytest mechanism tests) is the
ungated flag-off-vs-flag-on comparison. Ran in-process against
`data/openml_benchmark/blood-transfusion.csv` (748 rows, locally cached, no network),
real `_train_with_hpo` (not mocked), 8 model families, real `StratifiedKFold`-derived
`fold_assignments` (first attempt used `fold_assignments=None`, which silently makes
`_train_with_hpo` recompute its own fold count and ignore the `n_folds` argument — caught
before trusting the result, redone with real precomputed assignments).

**Flag off:** exits after 1 candidate (XGBoost) — pre-existing "Stage 2.1 Anchor Model"
early exit (`oof_evidence_complete`, an Optuna budget-exhaustion/diminishing-returns
signal that fires almost unconditionally once a family's HPO campaign concludes) fires
on the very first family, 11.6s, finalist XGBoost @ 0.7620.

**Flag on:** did NOT early-exit at all — all 8 families completed the screening rung
(3-fold), eta=3 narrowed to 3 survivors (5-fold) then 1 finalist (5-fold), 12
`_train_with_hpo` calls total (8+3+1, matches the successive-halving arithmetic exactly),
235s, finalist RandomForest @ 0.7968 (a real accuracy improvement over the flag-off
finalist).

**Stated reason (this is the "different finalist WITH a stated reason" branch of the
precommitment's licensing table, not the "no stated reason" branch):** the ladder's
cheaper screening fold count (3 vs the flat path's 5) changes the CV score
distribution enough that the same per-candidate anchor-exit diagnostics
(`oof_evidence_complete` diminishing-returns/budget-exhaustion, `NEAR_CEILING`) do not
fire for XGBoost at 3 folds where they do fire at 5 folds on this dataset. This is an
emergent interaction between P9-f and a pre-existing Stage-2.1 mechanism, not anticipated
in the precommitment's design.

**This inverts the ladder's own stated purpose on this measured case**: successive
halving is supposed to reduce compute by screening cheap and only promoting survivors;
here it trained 12 configs across 8 families at real cost (235s) versus the flag-off
path's accidental 1-config, 11.6s stop. The "savings" the ladder is designed to produce
(narrowing candidate count at 2 promotion points) only matters once you're already past
the anchor-first gate — and the anchor-first gate is *itself* what makes the pre-existing
flat path cheap in the common case. The ladder made the anchor-first exit not fire,
which is the whole cost story on this dataset. Landing per the precommitment's licensing
table (stated reason present), but this is the single finding most worth keeping from
this package, and it directly qualifies any future "ladder saves compute" claim: **not
proven true in general** — proven true only for the sub-population of runs where the
flat path's own anchor-exit would NOT have fired anyway. Needs re-measurement across
more of the P9 cohort before this is trusted as a real regression or accepted as
"expected, ladder trades speed for depth on easy anchors."

## What licenses landing

Gate: environmental mismatch closed via control (Step 7's own escape clause — "if it is
external, prove it with a control"). Mechanism tests: 7/7 pass, all discrimination
fixtures (obvious-wrong-implementation controls) fail as required. Item 6: different
finalist with a stated, derived reason — the precommitment's explicit licensing table
covers this branch as "land, report both numbers," which is what this record does.

See also [[active-task]], [[codex-outage-self-implement-override]].
