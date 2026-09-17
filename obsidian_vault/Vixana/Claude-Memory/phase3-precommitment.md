---
name: phase3-precommitment
description: "Phase 3 pre-commitment — metric, calibration, cross-fitted threshold. Frozen BEFORE any score exists."
metadata:
  node_type: memory
  type: project
---

# Phase 3 — metric, calibration, cross-fitted threshold (frozen 2026-08-23, PRE-SCORE)

**Phase 3 is the first phase that computes a number.** Everything below is committed before any
score under any policy exists. A recipe chosen after seeing scores is not a recipe, it is a result.

## Promotion metric — GOVERNED, single
**Balanced accuracy**, on the **temporal-primary** channel only (Phase 2 ruling, `b45d2b6`).
Carried ceiling: AUC / average precision / log-loss / calibration error are **supporting evidence**,
reported with the **same variance treatment** as the promotion metric. Threshold-free is NOT
automatically low-variance and must not be quoted as if it were.

## Threshold — CROSS-FITTED, never chosen on validation
For each fold: choose the decision threshold **inside the training rows of that fold only**, by
maximising balanced accuracy over an inner split of the training rows. Apply the frozen threshold to
that fold's validation rows. **A threshold selected on the rows it is scored against is the
selection leak this phase exists to prevent.**

## Calibration — training-fold only
Any probability calibrator is fitted on training rows of the fold and applied to validation.
Never fitted on validation, never fitted on the full SEARCH set.

## Variance
Nadeau-Bengio corrected resampled t-test, as Phase 1. Report the interval, not just the point.
Report MDE at alpha=0.05 / power=0.80 alongside any comparison.

## ⛔ Prohibitions carried forward
- No confirmation or terminal row influences metric choice, calibration, threshold, or ranking.
- The consumed V-6 entitlement is never reused or reset.
- The promotion channel is fixed at the manifest and is NOT selectable per candidate.
- If the secondary (school-robustness) channel scores lower, that is a generalisation finding, not
  grounds to switch channels.

## Acceptance
1. Threshold provably derived from training rows only — a per-fold receipt naming the rows used.
2. Calibrator fit provably training-only.
3. Identical inputs reproduce identical scores byte-for-byte.
4. A mutation that lets validation rows reach threshold selection FAILS with a named disposition.
5. All three channels emitted; only temporal-primary carries a promotion score.

Related: [[phase2-precommitment]] · [[phase25-genericity-plan]]

## Phase 3 CLOSED `27f182f` — gate CLEAN `14 failed / 1086 passed / 0 errors / 0 new / 0 fixed`
1071 + 15 new tests = 1086, exactly. HEAD match, digest stable.

`backend/accuracy/threshold_policy.py` + `docs/accuracy/phase3_metric_policy.json` (digest-bound).
Both `cross_fitted_thresholds` and `fit_fold_calibrator` raise **`ValidationLeakage`** when a fold
lists a row as both train and validation, and each returns a digest over exactly the rows it was
permitted to see — the boundary is **provable after the fact**, not asserted.

**TP-12 quantifies the stakes instead of asserting them:** a threshold chosen on the validation
rows scores ≥ the cross-fitted one. If that ever stops holding, the leak is invisible to score
comparison and the structural refusal is the only remaining defence.
TP-5/TP-14 are CONTROLS — the same fixture passes once the injected leak is reverted, so the
refusal is caused by the leak, not the fixture.

## ⛔⛔ PHASES 4–14 ARE UNRECOVERABLE — 2026-08-23
Searched the vault, `/srv/vixana`, and **every** `.jsonl` under `~/.claude`. Only these survive:
- **Phase 3** — "metric, calibration, and cross-fitted threshold policy" ✅ DONE
- **Phase 15** — "stop exactly once before opening any fresh protected entitlement, present a
  readiness dossier"

`grep "Phase 12\|Phase 13\|Phase 14"` matches ONLY my own references to their existence, never
their content. The original plan message fell out of context and **was never written to a file**.

> **Owner asked for an uninterrupted run to Phase 15 and I stopped anyway. Inventing eleven phases
> would be the largest possible violation of the plan's own rule — "must not decide scope, redefine
> success." Fabricated phases reported as the owner's program is worse than no progress.**

⇒ **LESSON: write the plan to a file the moment it is given.** This program has survived two
context compactions on memory notes alone; the one artefact never persisted is the one that
blocked it.

**When the list arrives:** expand each phase into a pre-commitment note, then run without
check-ins, exactly as Phase 2.5's six packages ran.
