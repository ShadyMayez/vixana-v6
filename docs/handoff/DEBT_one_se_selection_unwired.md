# Deliberate unwired capability — logged at creation, with a deadline

Created 2026-09-08: `backend/brain/v5/one_se_selection.py` + 7 passing tests.
**It has no production caller yet. That is intentional, and this file is the receipt.**

## Why it was built

Live finalist selection is naive argmax on a point estimate, at five sites:
- `v5_pipeline.py:1245`, `v5_pipeline.py:1353`
- `stage2_model_council.py:1012`, `:1121`, `:1460`

On credit-g the search partition is 640 rows and a fixed model swings sd ~0.03 AUC across seeds,
so the argmax across six families routinely selects noise. Observed: the CatBoost finalist
(val 0.7375) scored 0.7837 on holdout while an untuned RandomForest scored 0.8017 on the identical
partition.

`finalist_selection.select_finalist` already models dispersion (fold_std gate, max_fold_std) but
has **zero production callers** — its only reference is a comment in `benchmark_manifest.py:51`
claiming it is consumed. That is the 4th instance of this codebase's characteristic defect
(built, declared, never connected); the others found this session are `FeatureOperatorKind` /
`selection_policy` (execution-traced: never runs) and `agent_code_snippets` (consumer with no
producer).

## Why it was NOT wired immediately

Wiring it changes which model the pipeline promotes — measurement-affecting, on a live path, with
no baseline to compare against. This session has already made two unmeasured live-path changes
(Stage 1 fit() switch, pruner exemption). Adding a third before any of them has a number would
make the eventual credit-g delta uninterpretable: several changes, one measurement, no attribution.

## Deadline and PRE-STATED finding

**Deadline: the next packaged change to finalist selection, or the Section 3 re-verification run,
whichever comes first.**

**Pre-stated finding: if that milestone passes and `select_one_se` still has no production caller,
that is a DEFECT, not an oversight — and it means this module should be deleted rather than left
sitting as a fifth instance of the pattern it was written to correct.**

## How to wire it when the baseline exists

Replace the argmax at the five sites above, passing the candidate dicts they already build.
Requires `fold_std` to be populated on those dicts; if it is absent the selector falls back to
argmax and logs a warning (deliberately loud — a silent fallback would recreate the defect).

Acceptance: a paired multi-seed comparison (`scripts/paired_arm_evaluation.py`) of one-SE
selection vs argmax across >=5 seeds, with the MDE stated. Do not promote on a single seed —
per `P0_detection_floor_finding.md` the single-split MDE (+/-0.068) exceeds any plausible effect.
