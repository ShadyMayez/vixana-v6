# Post-Contract-A 5-seed result: no measurable effect, and my sign test did not hold

Measured 2026-09-08, identical production partitions, Vixana re-run end-to-end on seeds 42-46 with
Contract A landed.

## Per-seed touchless holdout ROC-AUC

| seed | Vixana pre-A | Vixana post-A | RandomForest (untuned) |
|---|---|---|---|
| 42 | 0.7014 | 0.7094 | 0.8017 |
| 43 | 0.8179 | 0.8181 | 0.8319 |
| 44 | 0.7919 | 0.8061 | 0.7988 |
| 45 | 0.7821 | 0.7767 | 0.7908 |
| 46 | 0.7310 | 0.7301 | 0.8224 |
| **mean** | 0.7649 | **0.7681** | **0.8091** |
| **sd** | 0.0475 | **0.0472** | **0.0173** |

## Finding 1 — Contract A had NO measurable effect

Paired post-A vs pre-A: **diff +0.0032, MDE 0.0098 -> below MDE.** Variance essentially unmoved
(0.0475 -> 0.0472, -0.6%).

The fix is correct on its own terms and verified clean (1583 passed, failing set 28 = 28
byte-identical). It removed a genuine bug — unconditionally blacklisting every tried family. It did
not change outcomes. **My premise that the blacklist caused the collapse is refuted by measurement.**

## Finding 2 — my "5/5, p=0.031" claim did not survive a re-run

Pre-A, Vixana lost to the untuned RandomForest on **5/5** seeds (sign test one-sided p=0.031), and
I reported that as the strongest evidence available.

Post-A it is **1/5** (seed 44: 0.8061 vs 0.7988), **one-sided p=0.1875 — no longer significant.**

Nothing material changed: the paired difference between the two Vixana configurations is +0.0032,
far below its own MDE. **A single seed flipping moved the sign test from "significant" to "not
significant".** The owner's standing calibration note — do not treat the n=5 sign test as closed —
was correct, and the fragility is now demonstrated rather than asserted.

**Standing correction:** the earlier 5/5 / p=0.031 result should be read as one seed away from
non-significance. It was never strong evidence. Directionally Vixana still trails
(post-A -0.0410 vs RandomForest) but **nothing here is resolvable at n=5**: every paired comparison
sits below its MDE.

## Finding 3 — the variance source is not the blacklist

Vixana sd stayed at ~0.047, 2.7x the untuned RandomForest's 0.0173, across both configurations.
Whatever drives the instability survives Contract A untouched. That is consistent with the Layer-2
stacking leakage identified in `FINDING_layer2_stacking_leakage.md`, which Contract C targets.

## Status of the three contracts

- **A** — landed, verified, no measurable effect. Keep (it fixed a real bug); do not credit it with
  an improvement.
- **B** — NOT dispatched. Refuted before implementation: Layer-2's lead over the best base model was
  ~1.9 SE and would survive a one-standard-error filter.
- **C** — written (`CONTRACT_C_nested_layer2_evaluation.md`), NOT dispatched. Targets the Layer-2
  nested-CV defect, the only hypothesis still standing.

## What to do with these numbers

Do not promote or revert anything on them. At n=5 with Vixana sd ~0.047, the paired MDE is ~0.06 —
wider than every effect in the table. More seeds are required before any credit-g comparison can
decide anything, and per `AMLB_creditg_real_target.md` credit-g is a poor arbiter regardless
(a plain RandomForest beats all nine AutoML frameworks in the benchmark's own paper).
