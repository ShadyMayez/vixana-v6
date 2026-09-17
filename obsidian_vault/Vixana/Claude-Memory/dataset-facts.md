---
name: dataset-facts
description: "Verified facts about the working dataset — duplicate/leakage status, and the corrupted-target rows that explain 2,781 and the 696-row holdout"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Dataset facts — VERIFIED from bytes 2026-08-10

Source: `test/nada test/train.csv` (also copied into many `backend/outputs/run_*/train.csv`).
3,477 rows × 16 columns. Target `Drafted`. Read-only analysis, no modification.

## ⭐ THE 2,781 / 696 SPLIT IS A DATA-CORRUPTION ARTEFACT, not a design choice
| | |
|---|---|
| Total rows | **3,477** |
| Target ∈ {0,1} | **2,781** ← "the repaired rows" |
| Target NOT 0/1 | **696** ← "the 696-row holdout" |

The 696 bad rows carry `Drafted` values **2781, 2782, … 3476** — proven to be *exactly* the
sequential range, and **each equals its own row index**. That is a row index written into the
target column, almost certainly an index-reset/concat bug upstream.

**This resolves two long-standing mysteries at once:**
1. Why the working total is 2,781 — it is simply the count of rows with a usable label.
2. What the "696-row holdout" in the 82.87–85.20% claims was — **not a holdout at all**, but the
   rows whose target is corrupt. Any score computed over those 696 rows was scored against row
   indices, not labels. **That range is not merely unattributable, it is meaningless.**

Class balance on the 2,781 valid rows: `{1: 1803, 0: 978}` = **1.84:1**, matching the brief's
~1.84:1 exactly and confirming the 68:1 claim stays RETIRED.

## ⛔ RESOLUTION of the 556-vs-696 conflict, open since the original handoff — and the RULING
The handoff carried two unexplained numbers: a **556-row sealed terminal set** and a **696-row
holdout** behind the 82.87–85.20% claims. **They were the same artefact viewed from two
directions.** 556 is a real partition of the 2,781 valid rows; 696 is simply the corrupted
remainder of the 3,477-row file. Neither was ever a deliberate second manifest.

**OWNER RULING 2026-08-10:**
1. **Exclude the 696 at Stage 0 as a typed intake finding — never a silent drop.** The brief
   requires suspected bad labels to be findings, never silently removed or relabeled. Emit an
   `IntakeFinding` carrying the row count, the pattern detected (target equals row index), and the
   exclusion. Loud, recorded, and in the evidence package — not a filter someone must remember.
2. **Do NOT attempt recovery.** The original labels were **overwritten, not corrupted-but-
   inferable**. Anything reconstructed would be a guess entering the training set.
3. **82.87–85.20% is retired as INVALID**, a stronger status than unattributable → [[wp0-audit]].
4. **No WP0 amendment.** The 696 are already absent from the 2,781 the pipeline uses, so
   1,780/445/556 and the frozen row commitments stand.

The Stage 0 corrupted-target detector is its own small work order and **does not block the wiring
step**, precisely because the corrupted rows never enter the 2,781.

## ⛔ THE CORRUPTED ROWS SILENTLY RECONFIGURE THE WHOLE PIPELINE — measured, not inferred
If the raw 3,477-row file is fed to `V5Pipeline.run`, the corrupted target does far more than
pollute scoring. Both of these are computed from `df_raw[target_col]` **before any partitioning**:

| Quantity | On the raw 3,477 rows | On the 2,781 valid rows |
|---|---|---|
| `nunique(Drafted)` | **698** | 2 |
| `task_type` (`v5_pipeline.py:163`, rule `nunique > 20 → regression`) | **`regression`** | `binary` |
| `class_ratio` (`v5_pipeline.py:169`) | **1803.00** | **1.84** |

**A binary classification problem is silently reclassified as regression, with a reported class
imbalance of 1803:1.** Every downstream decision — model family, metric, imbalance handling,
stratification — is then made for the wrong task, and nothing raises.

This is also the most plausible origin of the **retired 68:1 imbalance claim**: imbalance computed
over partially-corrupted data yields absurd ratios. It is not evidence for 68:1, but it explains
how such a number could be produced and believed.

**This is why the Stage 0 detector is a correctness control, not hygiene.** It must run before
task-type and class-ratio inference, not after.

## Duplicate / leakage status — CLEAN (this was the question asked)
Computed with the `Id` column excluded, matching how the split's content commitment works:
- **Exact duplicate rows (features + target): 0**
- **Feature-identical groups with conflicting labels: 0**
- **Duplicate feature rows regardless of label: 0**
- Rows >50% missing: 0. Total NaN cells: 5,411 (missingness exists, but no empty rows.)

**Therefore `PartitionOverlapViolation` will NOT fire on this dataset.** Dedup at Stage 0 is a
no-op safeguard here and does not change 1,780/445/556, so it needs **no WP0 amendment**.

## Consequence for the R1/R2 regressions
The two failing tests use small synthetic frames with repeated values, so they trip the
content-overlap check. The *real* dataset does not. The check is correct and should stay
fail-closed; the fixtures need content-unique rows. **Confirmed by measurement, not assumed** —
this is precisely the branch the owner asked to be established before ruling.

See [[wp0-audit]], [[wiring-step-precommitment]].
