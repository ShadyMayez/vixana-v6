---
name: p9g-resource-efficiency-item5-landed
description: "Item 5 LANDED 5052a9b — the contract's own §0 recon premise was wrong (stage2_model_council's fold loop was already fold-by-fold); the real eager site was Stage3Preparation.prepare_all_folds, dead code with zero consumers, deleted outright. Dtype reduction utility added, boundary corrected TWICE mid-package after two separate gate-caught dtype-sensitive test contracts. Self-implemented under the 2026-09-02 override, no Codex."
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# P9-g — resource efficiency Item 5 LANDED

Implemented without Codex, under the explicit owner override dated 2026-09-02
([[codex-outage-self-implement-override]]), during the outage ending ~2026-09-27.
Contract: `docs/aip/P9G_STREAMING_FOLDS_DTYPE_PRECOMMITMENT.md`. Commit `5052a9b`.

## §0 recon correction — the contract's own premise was wrong

The pre-existing P9G doc (written before Item 4 landed) claimed the eager fold-
materialization target was `stage2_model_council.py`'s `_train_with_hpo`/
`_train_adapter_with_cv`. Re-derived from bytes before writing any code, per the
loop's own filter (derivable errors get corrected and reported at close, not
escalated — [[remembering-vs-enumerating]] is the adjacent standing lesson).
`_train_adapter_with_cv`'s loop (`stage2_model_council.py:1615-1682`) is already
fold-by-fold (`for train_idx, val_idx in cv.split(...)`, one slice per iteration).
`PrecomputedFoldSplitter.split()` is already a generator. **No eager
all-folds-at-once pattern exists anywhere in `stage2_model_council.py`.**

The real site: `Stage3Preparation.prepare_all_folds` (`stage3_preparation.py:109`)
— a genuine `for f_idx in range(n_folds): artifacts.append(...)` loop building a
`list[PreparedFoldArtifact]` with full per-fold `X_train`/`X_val` copies, all held
simultaneously. Its module docstring self-contradicts, calling itself "Lazy Neural
Preparation Factory." **But its one production call site
(`v5_pipeline.py:788-805`) was dead code** — `prepared_folds` assigned once, never
read again anywhere in the file (confirmed via grep); the real Stage 3 path
(`Stage3AdvancedLab.run()`) consumes raw `fold_assignments`/`n_folds` directly and
never touches `Stage3Preparation`. Only consumer besides the dead call: one
isolated unit test exercising the class directly.

**This changed the correct fix.** Converting dead code's eager loop into a dead
code's lazy generator still wastes nothing meaningful — deleting the dead call
site eliminates 100% of the memory cost, more simply than streaming it.
`Stage3Preparation` itself (and its isolated test) left untouched; only the dead
`canonical_contract`/`Stage3Preparation`/`prepare_all_folds` construction in
`v5_pipeline.py` was removed.

## Dtype reduction — boundary corrected TWICE mid-package, both self-caught via gate

`reduce_dtypes(df)` (new `backend/brain/v5/dtype_reduction.py`, uses pandas' own
range-checking `pd.to_numeric(..., downcast=...)`) was placed at the data-load
boundary first (right after `df_raw = self.intake_report.frame`), as the original
contract specified. **First gate run against the fresh post-Item-4 baseline
showed 2 new failures** not in the closed test list — `test_custody_seam.py`'s two
tests, both asserting `assert_frame_equal` (dtype-exact, not just value-exact) on
the frame `CustodyBoundary.train_test_split`/`generate_three_way_split` receive.
Root cause: dtype reduction at intake silently downcast an ordinary dataset column
(`row_id`, unrelated to the pipeline's own `_row_id`) from int64 to int8 before it
reached custody. Moved the call to right after custody's split, operating on
`df_train` only.

**Second local rerun of the same two tests still failed one of them** —
`test_v5_nondefault_branch_invokes_custody_and_matches_pre_seam_split` captures the
frame passed into the *dynamic-CV* `StratifiedKFold.split(df_train, ...)` call
(which determines `fold_mapping`), not just custody's own input, and that is
*also* dtype-sensitive by the same test file's contract. Moved the call again —
final boundary: `df_train_reduced = reduce_dtypes(df_train)` computed once,
immediately before the S1↔S2 loop, after fold-mapping/manifest/dataset-fingerprint
provenance are all built from full-precision `df_train`. Only
`self.stage1.run(...)` (both its in-loop and post-S3-deep-loop call sites) receives
the reduced frame. Custody, CV fold assignment, dataset profiling, and manifest
provenance all see full-precision data untouched.

**Neither correction was escalated** — both were derivable from the failing
test's own assertion output (an `AssertionError` naming the exact dtype mismatch),
fully within the loop's "if it is derivable, derive it and keep going" filter.
Reported here at close, as the record requires.

## Gate result

Re-derived the baseline fresh at post-Item-4 HEAD (`477258a`, per that package's
own instruction not to assume `ed2e438`'s file) — 19 failed + 11 errors,
byte-identical in magnitude to the P9-f run's already-characterized-environmental
set (`/tmp/gate_baseline_post_p9f_477258a.txt`). Final Item 5 gate run: **19
failed, 1444 passed, 11 errors — failing set byte-for-byte identical to the
baseline**, 5 new gated tests passing (all 5, no exceptions this time — the two
custody-seam failures were never part of my own closed test list, they were an
unpredicted regression the loop's Step 7 caught and required a fix for, not an
environmental mismatch to wave through).

## Item 6 — ungated, real training

Real `_train_with_hpo` (XGBoost) on `blood-transfusion.csv` (748 rows, locally
cached), real `StratifiedKFold`-derived `fold_assignments`. `reduce_dtypes` applied
standalone (not through the full pipeline — the full-pipeline run is too heavy to
gate-verify per-package): raw val_score `0.7620402684563758`, reduced val_score
identical, abs diff `0.0`. Dtype reduction genuinely preserves model output on a
real run, not just in the synthetic unit-test fixture.

## What licenses landing

Gate: byte-identical failing set against a freshly re-derived baseline. Mechanism
tests: 5/5 gated, all pass. Item 6: real training run, zero score delta. Two
self-caught regressions during development were fixed before landing, not
explained away — the package only reached "land" once the gate actually matched
the prediction with no undisclosed exceptions.

See also [[active-task]], [[codex-outage-self-implement-override]],
[[p9f-fidelity-ladder-landed]].
