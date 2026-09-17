---
name: phase2-precommitment
description: "Phase 2 pre-commitment — grouped-temporal validation policy, frozen BEFORE implementation. SEARCH-only recon."
metadata:
  node_type: memory
  type: project
---

# Phase 2 — deployment-realistic validation (frozen 2026-08-20, BEFORE implementation)

**Chosen before seeing any score.** The policy is selected on deployment realism; a policy chosen
because it scored higher would be the exact inflation this phase exists to detect.

## Recon — SEARCH partition ONLY (1820 rows, matches custody exactly)
No confirmation or terminal row informed any of this.

| fact | value | consequence |
|---|---|---|
| SEARCH years | **2009–2015**, 7 consecutive | custody `TEMPORAL_HOLDOUT` already reserved 2016–2019 as sealed |
| rows/year | 250–278 | even; forward-chaining folds viable |
| prevalence/year | 0.632–0.676 | **flat** — time does not confound class balance within SEARCH |
| **schools recurring across years** | **146 of 200**, one spans all 7 | **group leakage is the dominant risk** |
| `Age` | 18–28, per-player | a FEATURE, not a time axis. Never use as one |

## ⛔ The outer temporal question is ALREADY ANSWERED
Custody is `TEMPORAL_HOLDOUT` and SEARCH = 2009–2015. Phase 2 governs the **development-side**
policy only — how we validate *within* SEARCH. It does not re-open the confirmation split.

## PRIMARY: grouped-temporal (owner ruling)
Forward-chaining on `Year` **and** group-disjoint on `School`:
```
fold 1: train 2009        -> validate 2010
...
fold 6: train 2009-2014   -> validate 2015
```
Training observations always precede validation in time. A school present in training must not
appear in that fold's validation set.

**Why not group-only:** ignores the forward-in-time deployment the custody holdout already assumes.
**Why not temporal-only:** 146 schools span multiple years, so a 2014-trained school reappears in
2015 validation — the larger *measured* risk left unaddressed.

## IID repeated stratified CV = DIAGNOSTIC ONLY
Retained to measure model variance. **Never the promotion score.** IID and realistic artifacts
must not be substitutable — a candidate promoted on IID would be promoted on the inflation.

## INFEASIBILITY PATH
If a fold cannot be formed with valid size and both classes, return typed
`INFEASIBLE_VALIDATION_POLICY` with the exact reason. **Never silently fall back to random CV.**

## Ceilings carried
Balanced accuracy stays governed; AUC/AP/log-loss/calibration are supporting evidence and get the
**same variance treatment** — threshold-free is not automatically low-variance.
No protected row may influence features, HPO, thresholds, calibration, ensembling or ranking.
**The v6 entitlement is CONSUMED and non-resettable.**

Related: [[accuracy-runner-foundation]] · [[conformance-registry-precommitment]]

---

## ⛔ CORRECTION 2026-08-20 — MY RECON FRAMING WAS WRONG, and it drove the owner's ruling

I told the owner *"group leakage is the dominant risk — 146 of 200 schools recur."* The owner chose
grouped-temporal **on that framing**. Re-derived from bytes after implementation:

| check | value | meaning |
|---|---|---|
| `Id` distinct | **1820 of 1820** | **NO player recurrence. There is NO true entity leakage.** |
| training rows purged by School-disjointness | **76–87% per fold** | fold 1 trains on **40** rows of 253 available |
| validation rows from a school SEEN in training | **85–96%** | this is what deployment actually looks like |

**The mistake:** I treated School recurrence as leakage. It is not. A player appears exactly once.
The only entity crossing folds is the *school*, and in deployment you predict a future draft class
**whose players come from schools already in your training data 85–96% of the time**.

> **School-disjoint validation answers "does this generalize to schools never seen before?" — a
> question that arises in 4–15% of deployment. It is STRICTER than deployment, not more realistic,
> and it costs ~80% of the training data to ask.**

Leakage requires that the *same unit of prediction* cross the boundary. Here it never does.
School is a legitimate feature of the deployment environment, not contamination.

**Rule learned — 0-ENTITY:** recurrence of a *grouping attribute* is not leakage. Leakage is
recurrence of the *unit of prediction*. Check `Id` distinctness BEFORE proposing a group constraint.
A group constraint that removes most of the training data is asking a different question — say which
question, and confirm it is the deployment one.

**Implementation is NOT at fault.** Codex built the frozen policy correctly; I verified both
invariants independently against real data (0 time violations, 0 group violations, all six folds).
The defect is in the policy premise I supplied.

---

## ACCEPTED 2026-08-21 — policy v2 `temporal-primary.school-robustness.2.0.0`

Three channels, every candidate emits all three, promotion channel fixed at manifest level:

| channel | policy | train rows | promotion |
|---|---|---|---|
| **PRIMARY** | temporal forward-chain, Year only | **253 → 1570** | ✅ the score |
| SECONDARY | grouped-temporal (School-disjoint) | 40 → 375 | ❌ unseen-school robustness only |
| DIAGNOSTIC | IID repeated CV | — | ❌ variance only |

### What I verified FROM BYTES, not from the report
- primary: **0 temporal violations**, school overlap present (correct — no group constraint);
  train counts 253/515/793/1054/1310/1570 **match my own independent derivation**
- secondary: 0 temporal **and** 0 group violations across all six folds
- **no score field in any artifact**; the one `.fit()` (line ~1116) is a fit-BOUNDARY audit —
  it fits, asserts train ⊆ SEARCH, discards the pipeline, never calls `predict` or scores
- pinned evidence matches mine exactly: `Id` 1820/1820 distinct, 0 recurrent,
  seen-school rows 222/262 · 260/278 · 241/261 · 236/256 · 247/260 · 239/250
- **`git status`: all six files UNTRACKED, zero modified tracked files** ⇒ Phase 0 / Phase 1 /
  runner untouched *provably*, which is stronger than the report's claim

### The anti-flattery guard, and why it was needed
The re-ruling moved the primary to the policy with **6× more training data**, which will very
likely score higher — precisely the "pick the split that flatters the model" failure this phase
exists to catch. So the manifest pins `decision_basis: ENTITY_LEAKAGE_EVIDENCE`,
`score_observed_before_reassignment: false`, and Phase 2 computes **no score at all**.
`SCORE_FIELD_PROHIBITED` refuses any artifact carrying one.

Non-substitution is **structural, not naming**: one writer emits all three channels *or writes
nothing*, slots are distinctly typed, and `validate_channel_artifact_type` re-checks
`artifact_kind` at runtime. `PROMOTION_CHANNEL_MISMATCH` refuses per-candidate promotion.

### Standing for Phase 3
The promotion score is the **temporal-primary** channel. If the secondary is far lower, that is a
school-generalization finding — **not** grounds to switch channels. Switching after seeing scores
would void the pre-commitment.

Related: [[accuracy-runner-foundation]] · [[phase2-precommitment]]

## Gate CLEAN — Phase 2 committed `b45d2b6` (2026-08-21)

`14 failed / 988 passed / 3 skipped / 2 deselected`, 754s, durable job `845d7b27…`,
`exit_code.txt` = 1 (expected: the 14 known failures). Source digest identical before and after;
tree stable across the run. Worktree clean; 6 files, all additions, +102,302 lines.

**Corroborating arithmetic: 970 → 988 passed = exactly the +18 new tests.** Nothing else changed
state. Failing set: **0 new, 0 fixed, 14 unchanged**, verified by diffing test IDs myself.

### ⚠️ TWO DIGESTS FOR THE SAME SET — do not read this as a regression
- `75835bb8…` = digest of the failing IDs **normalized** (bare `tests/…::test_x`)
- `5d439c07…` = digest of `gate-baseline-14.txt` **as stored**, which keeps pytest's `FAILED `
  prefix on every line

Both name the identical 14 tests. I nearly flagged a regression on the digest mismatch alone;
diffing the actual ID sets showed the delta was the 7-character prefix and nothing else.

> **Rule 0-NORM: a digest identifies BYTES, not the SET those bytes denote. Before reporting a
> digest mismatch as a change, diff the underlying elements.** Two normalizations of the same
> baseline will disagree forever and neither is wrong.

⇒ Both digests are legitimate; they are not interchangeable and each must state its normalization.
