---
name: cap-d-posthoc-ensemble-landed
description: "Competitive Accuracy Plan Phase D LANDED `b3fa761` — verification-only, all 3 _attempt_stacking call sites confirmed unfiltered; real 800-row run shows stacking genuinely beats best-single (0.8340 vs 0.8300); T-081 found — holdout evaluation crashes (UnboundLocalError on X_holdout) whenever a stacked ensemble wins"
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Competitive Accuracy Plan Phase D — post-hoc ensembling, LANDED `b3fa761`

Verification-only per `docs/aip/CAP_D_POSTHOC_ENSEMBLE_VERIFICATION.md`. §0 recon
re-derived the earlier session's line citations for `_attempt_stacking` (995, not 997)
and its 3 call sites (711/839/861, not 695/841/863) — stale by a few lines, corrected
directly, not escalated. Confirmed all 3 call sites pass a bare `candidates` variable
(direct `.get("candidates", [])` result, no reassignment, no upstream avoid-set or top-K
cap) via AST parsing of the real source, not a claim.

## What was verified

3 GATED tests (`tests/backend/test_cap_d_posthoc_ensemble.py`): 2 AST-structural (call-site
argument shape; no reassignment between the `.get(...)` and the call), 1 boundary
injection (a 4-candidate Stage2-shaped pool through the real `_attempt_stacking`, confirms
all 3 complete candidates reach the selector). Test 2 perturbation-proven per Step 5b: a
manually injected `[:1]` top-K cap on one of the 3 `candidates = ...` assignments flipped
it red; reverted immediately, confirmed by a clean `git diff` on `v5_pipeline.py`
afterward.

## The UNGATED number, and why micro_dataset couldn't give it

The repo's standard 50-row `micro_dataset` fixture is structurally too small —
`VixanaEnsembleSelector.select_ensemble` has its own `min_n=250` floor
(`ensemble_selector.py:212-220`) and returns the single best candidate unconditionally
below it; confirmed directly, both loop exits of `test_full_v5_pipeline_fast_run` log
"Ensemble selection returned a single model. Skipping stacking." Not a bug — an
intentional guard the repo's only integration-scale fixture happens to trip. Re-ran
`V5Pipeline.run()` on `backend/data/v4_hard_test.csv` (800 real rows, DummyBrain,
`n_trials=1` Optuna for wall-clock only) instead: Stage2 produced 5 candidates, the
selector pre-filtered to 4, then accepted a 3-model stack (RandomForest + LightGBM +
CatBoost) at cross-fitted accuracy **0.8340 vs single-best RandomForest's 0.8300** — a
real, positive confirmation that greedy stacking beats the best single candidate. n=1,
UNGATED, not gate-reproducible.

## T-081 (found incidentally, not from the closed test list — filed, not fixed)

Immediately after accepting the stack in that same run, holdout evaluation crashed:
`UnboundLocalError: cannot access local variable 'X_holdout'`, cascading to
`ConfirmationFailedError: CONFIRMATION_UNCOMPUTABLE`. Root cause traced exactly: the
`is_stacked` branch (`v5_pipeline.py:1334-1336`) never assigns `X_holdout`; only the
non-stacked `else` branch does; both branches fall through ~20 lines later to
`probabilities = pipeline.predict_proba(X_holdout)` (line 1369), referenced
unconditionally regardless of which branch ran. **Consequence: whenever post-hoc stacking
succeeds and is accepted — the exact capability this phase exists to verify — the run's
holdout validation and confirmation are guaranteed to crash.** This is the single most
important finding of the package. Not fixed here: outside this contract's closed test
list (candidate-pool narrowing, not holdout evaluation), flagged as scope enlargement
([[vixana-loop]] §6 trigger 9) rather than silently patched. Full detail in `tickets.md`
under T-081 and in the CAP_D doc's Result section.

## Gate

Predicted: failing set unchanged, 3 new tests passing. Actual
(`/tmp/gate_baseline_post_cap_d.txt` vs. `/tmp/gate_baseline_post_cap_b.txt`): exact
match this time — FAILED set byte-for-byte identical (9/9), passed 1476→1479 (+3 exactly),
deselected unchanged at 3. No reconciliation needed (unlike Phase B's phantom-deselection
derivation).

## What's next

T-081 is a real, high-severity defect directly relevant to whether "post-hoc ensembling"
is usable in production at all — worth surfacing prominently, not just filed and
forgotten. Dispatch order per [[active-task]]: Phase A/C/E (real builds) next, then Phase
F last.
