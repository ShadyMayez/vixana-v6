---
name: t081-holdout-crash-fixed
description: "T-081 CLOSED `d1ea686` — X_holdout unbound in the stacked-ensemble holdout branch, crashing every accepted stack's confirmation; fixed as its own package before Phase A per owner sequencing"
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# T-081 — stacked-holdout `X_holdout` unbound, LANDED `d1ea686`

Found incidentally during [[cap-d-posthoc-ensemble-landed]], fixed as its own package per
explicit owner sequencing ("T-081 first, before Phase A. It blocks the very capability
Phase D just verified, and Phase E's stacking work lands on top of it").

## Root cause

`v5_pipeline.py`'s `_evaluate_holdout`, `is_stacked` branch (line 1334-1336) computed the
holdout feature frame into `df_clean_holdout` and called `.predict()` on it, but never
bound a variable named `X_holdout`. Shared code ~20 lines later
(`probabilities = pipeline.predict_proba(X_holdout)`, line 1369) referenced `X_holdout`
unconditionally regardless of which branch ran — only the non-stacked `else` branch bound
it. Whenever post-hoc stacking won, holdout evaluation crashed with `UnboundLocalError`,
cascading to `ConfirmationFailedError: CONFIRMATION_UNCOMPUTABLE`.

## Fix and proof

RED test (`tests/backend/test_t081_stacked_holdout_fix.py`) built a real fitted
`StackedEnsemble` + realistic `evaluation_recipe` dict (shape derived by reading
`_evaluation_recipe_for`/`_commit_evaluation_recipe`, not guessed) and called
`_evaluate_holdout` directly against **unfixed** code first — reproduced the exact
`UnboundLocalError: cannot access local variable 'X_holdout'` message, confirming the
fixture discriminates the real bug before any fix existed.

Fix: renamed `df_clean_holdout` → `X_holdout` in the `is_stacked` branch (assignment +
`.predict()` argument). 2-line diff, non-stacked `else` branch untouched. Safety of
reusing one frame for both `.predict()` and `.predict_proba()` confirmed two ways: reading
`StackedEnsemble` (both methods call `_get_meta_features(X)` on the same `X` shape), and a
second RED test with `monkeypatch` spies proving both calls receive the identical
DataFrame post-fix.

## Verification

- Both T-081 tests GREEN post-fix.
- Regression: `test_v5_pipeline.py` + `test_v5_stages_modular.py`, 54/54 pass (0 new
  failures in the non-stacked path).
- Full gate: FAILED set byte-for-byte identical to the CAP_D baseline (9/9, same named
  tests), passed 1479→1481 (+2 exactly, the new T-081 tests). Exact match to prediction,
  no reconciliation needed.
- New baseline: `/tmp/gate_baseline_post_t081.txt`.

## What this unblocks

Phase D's stacking capability can now complete a run when it wins — the crash that made
"the capability works and cannot complete a run" (owner's framing) is gone. Phase E's
multi-layer stacking work was explicitly sequenced after this fix so its acceptance
doesn't run through a known crash.
