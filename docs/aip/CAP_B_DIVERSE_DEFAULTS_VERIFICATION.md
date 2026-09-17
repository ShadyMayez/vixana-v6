# Competitive Accuracy Plan, Phase B — diverse defaults before tuning

Dispatch contract, written during the Codex outage (see [[P9G]]). This is a
**verification, not a build** contract — §0 recon found the capability already fully
implemented and exercised.

## §0 recon, derived from bytes

`WARM_STARTS` (`backend/brain/v5/hpo_spaces.py:80`) defines literature-default
hyperparameter sets per model family. `stage2_hpo.py:364`, inside `_suggestions()`, reads
`WARM_STARTS.get(family, {})` and guarantees these run as trials before any search-driven
suggestion — for every Stage 2 HPO run, unconditionally, no flag. This is not a gap.

## §0 recon, re-derived 2026-09-02 — corrects the premise above

`WARM_STARTS[family]` is **one dict per family**, not multiple warm-start sets — the
"literature defaults" plural in the original recon note is imprecise. The 4 trials that
actually run first (`warm_start`, `warm_start_conservative`, `warm_start_high_capacity`,
`warm_start_imbalance_aware`/`warm_start_boundary_probe`) are derived *programmatically*
inside `_suggestions()` (`stage2_hpo.py:363-397`) from that single base dict:
- `warm_start` = `WARM_STARTS[family]` verbatim.
- `warm_start_conservative` = base with every float/int param in `HPO_SPACES[family]`
  pinned to its space-low bound (float_log uses the geometric mean of low/high instead).
- `warm_start_high_capacity` = base with every float/int param pinned to its space-high
  bound.
- `warm_start_imbalance_aware` (LightGBM/CatBoost/RandomForest/ExtraTrees) or
  `warm_start_boundary_probe` (others) = base with the *first* int or float/float_log
  param nudged by +1 (int) or ×1.05 (float), plus `use_class_weight: True` in
  `recipe_overrides` for the imbalance-aware case.

Ordering is confirmed structural, not just claimed: `run()` (`stage2_hpo.py:566`) walks
`suggestions[: self.config.max_trials]` as a plain Python `for` loop in list order — the
Optuna `study` object is created for storage/logging only and never used to pick trial
order. There is no reordering path between `_suggestions()`'s list and execution.

A fingerprint-based dedup (`stage2_hpo.py:411-426`) drops any derived variant whose
`(family, parameters, recipe_overrides)` canonical fingerprint exactly matches one already
seen — this already partially self-guards against *exact* duplicate trials, but says
nothing about near-duplicates (e.g. a family with only one tunable float/int param, where
conservative/high_capacity/imbalance-aware all perturb the same single value).

**Consequence for test 2 as originally scoped:** "for each family with ≥2 warm starts,
report distance between them" is vacuous under a literal reading — `WARM_STARTS` has
exactly 1 entry per family, always, by construction (it's `dict[str, dict[str, Any]]`,
not `dict[str, list[dict]]`). Every family would hit the "name it as a finding" branch,
which is not the measurement the phase intent ("defaults being diverse enough to matter")
actually wants. **Corrected test 2 target: diversity across the 4 *derived* trial
variants per family**, not across `WARM_STARTS` entries directly — that is the actual
warm-start population Optuna sees. No existing test in the repo covers either the
ordering guarantee or this diversity measurement (`grep -rl warm_start tests/backend/`
finds only `test_imbalance_warm_start_is_a_real_recipe_override`, which checks
`recipe_overrides` shape, not ordering or diversity).

## Scope

**No new implementation.** This contract's only deliverable is a report: confirm (via a
real or near-real run, UNGATED) that the 4 warm-start trials per family actually execute
first in trial ordering, and quantify how diverse `WARM_STARTS`'s configured defaults
actually are relative to each other (e.g. parameter-space distance across the family's
warm-start set) — the plan's phase intent ("diverse defaults before tuning") is about the
*defaults being diverse enough to matter*, which the current implementation has never
measured, only implemented.

## Closed test list

1. `test_warm_start_variants_run_first_in_suggestion_order` — GATED, calls
   `AgentGuidedHPOExecutor._suggestions()` directly (no mocked Optuna needed — ordering is
   a property of the returned list, confirmed above to be consumed by a plain `for` loop,
   not reordered), asserts the first ≤4 entries' `source` values are exactly
   `{"warm_start", "warm_start_conservative", "warm_start_high_capacity",
   "warm_start_imbalance_aware"/"warm_start_boundary_probe"}` in that order, before any
   `source == "random"` entry, for every family in `HPO_SPACES`.
2. `test_warm_start_variant_diversity` — GATED, computable from `_suggestions()`'s output
   directly (no model call). For each family, compute normalized parameter-space distance
   (per-param min-max range from `HPO_SPACES[family]`) between the 4 derived variants'
   `parameters` dicts. Report per-family diversity; a family where all 4 variants collapse
   to the same fingerprint (post-dedup, fewer than 4 distinct trials survive) is named as a
   finding, not a silent pass.

## Predicted gate outcome

Failing set unchanged, 2 new tests passing. No production code changes expected unless the
diversity measurement finds a family effectively duplicating its own warm-start variants
(report first, ticket second — do not silently expand `WARM_STARTS`/`_suggestions` inside
this contract).

## Result

Both tests GREEN (`tests/backend/test_cap_b_diverse_defaults.py`). Ordering confirmed for
all 8 `HPO_SPACES` families: the 4 (or fewer, post-dedup) warm-start-sourced trials always
precede any `source == "random"` trial, and the executor consumes the list in that exact
order (no Optuna reordering — confirmed at the code level, §0 above).

**Diversity finding (UNGATED — computed directly from `_suggestions()`'s output, no model
call, but not gated as a numeric assertion because the exact distances are an artifact of
the arbitrary conservative/high-capacity/nudge formulas, not a contract):** for every
single one of the 8 families, `warm_start ~ warm_start_imbalance_aware` (or
`~warm_start_boundary_probe` for the 4 families outside the class-weight set) has
normalized parameter-space distance ≈0.0–0.002 — the smallest of all 6 pairwise distances
per family by roughly two orders of magnitude. `warm_start_conservative` and
`warm_start_high_capacity` are genuinely diverse from `warm_start` and from each other
(distances 0.22–1.0 across families). The 4th variant is not: by construction it nudges
exactly one parameter by ±5% (float) or ±1 (int), so it sits almost on top of
`warm_start` in parameter space for every family, with no exceptions. For the 4
`warm_start_boundary_probe` families (XGBoost, GradientBoosting, EBM, RegularizedLinear)
it is additionally recipe-identical to `warm_start` (`recipe_overrides == {}` for both) —
its only claim to being a distinct trial is that single near-imperceptible parameter
nudge. This is a real, structural finding, not noise: "diverse defaults before tuning"
as implemented delivers 3 diverse baselines and a 4th that is a near-duplicate probe in
every family, by the same mechanism each time. Filed as a ticket, not fixed here — this
contract is verification-only.

## Gate

Predicted: failing set unchanged, 2 new tests passing, everything else identical to
`/tmp/gate_baseline_post_p9h_0b880c4.txt`. Actual (`/tmp/gate_post_cap_b.txt`): FAILED set
byte-for-byte identical (comm -23/-13 both empty, 9/9 match). Raw counts diverged from the
naive reading of the prediction: 1476 passed (not 1474), 3 deselected (not 4).

**Derived, not landed on faith:** `pytest tests/ --collect-only -q -m "integration"`
deterministically enumerates exactly 3 tests carrying `@pytest.mark.integration` in
source (`test_full_v5_pipeline_fast_run`, one test each in
`test_bounded_loop_orchestrator.py`, `test_batch_containment.py`) — all 3 are static,
unconditional decorators, not runtime-dependent. This is a source-level fact, not subject
to run-to-run flakiness. The baseline run's "4 deselected" therefore mis-deselected one
ordinary (non-integration, normally-passing) test — a one-run collection anomaly in that
specific baseline capture, not something Phase B's changes caused (Phase B touched no
test-collection or marker logic). The arithmetic reconciles exactly: `1473 (baseline
passed) + 1 (the phantom-deselected test now correctly counted) + 2 (this package's new
tests) = 1476`, and `4 (baseline) − 1 (phantom) = 3`. Zero new failures either way. Landed
on the strength of the byte-identical FAILED set plus this exact reconciliation, not
despite the raw-count mismatch.

## Stop conditions

If test 1 fails — i.e. warm starts do NOT actually run first in practice despite the code
appearing to guarantee it — this reclassifies from verification to a real bug and the
package stops for re-scoping, not silent patching.
