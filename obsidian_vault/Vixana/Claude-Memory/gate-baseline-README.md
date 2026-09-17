# Gate baseline — 9 failures, from 2026-08-25

**`gate-baseline-9.txt` is the current comparison artifact.**
Retained, never deleted: `gate-baseline-10.superseded.txt`, `gate-baseline-12.superseded.txt`,
`gate-baseline-14.superseded.txt`. Deleting a superseded baseline makes every gate that used
it unverifiable.

## Why 10 -> 9
`8eb8884` repaired an indentation defect that had made the group percentile-rank/z-score
construct reachable ONLY inside the min-max block's `except` suite. One test moved:
`test_accuracy_upgrades::TestAccuracyUpgrades::test_kinetic_momentum_and_pos_zscore`, which had
asserted `Sprint_40yd_z_by_Position` BY NAME since `6230d3d` (2026-08-09) and failed
continuously for sixteen days.

## The discipline that produced the number
Gate ran BEFORE this file was written. Predicted **10 -> 9, zero new**; returned exactly that
and named the same test. A baseline updated before its gate is a baseline fitted to its result.

## Provenance
Gate `d16474c4`, HEAD `8eb8884`, `9 failed / 1349 passed / 3 skipped / 2 deselected`,
digest `c4f35adf...` stable before==after, requested_head == observed_head.

## Environment (REQUIRED for this baseline)
python **3.12.13** (`python3.12-3.12.13-2.fc44`), held by `dnf versionlock` (verified
behaviourally: `dnf upgrade python3.12` -> "Nothing to do"). A patch bump invalidates the
Phase 0 receipt and adds 12 non-defect failures.
Never change the interpreter while a gate runs -- it is not in the source tree, so the digest
guard cannot catch a mid-run swap (GATE-INTERPRETER-BINDING-001).

## MEASUREMENT BOUNDARY — 2026-08-25, `8eb8884`
V5 studies on the `DataTransformExecutor` path now emit **ten additional** group-relative
features (25 -> 35 columns on the seed-7 reference fixture; purely additive, no pre-existing
column changed name, order or value). **V5 runs after `8eb8884` are NOT comparable with runs
before it.** A comparison across this boundary must be caught, not silently made.
The accuracy program is unaffected: `v6_arms.py` does not use `DataTransformExecutor`.

### The growth is CONDITIONAL on the input frame — verified, not assumed
On the reference fixture all ten added columns are FIRST-ORDER (`0` of `10` contain more than
one `_by_` marker). That fixture contains no marker-named input column.

⛔ A study whose INPUT already contains a marker-named column (`*_pct_by_*` / `*_z_by_*`) gets
MORE than ten: the synthesis keys on name markers and iterates numeric columns, so such a
column becomes an input to itself. Measured on a 4-column frame seeded with one supplied
`score_pct_by_group`: **12 of 22 output columns were second-order** — a percentile-rank of a
percentile-rank, or a z-score of one. Bounded per call by `num_cols[:5]`, so not an explosion.

So "ten added columns" is the floor for a clean input, not a universal figure. See
SECOND-ORDER-FEATURES-001 in [[tickets]].
