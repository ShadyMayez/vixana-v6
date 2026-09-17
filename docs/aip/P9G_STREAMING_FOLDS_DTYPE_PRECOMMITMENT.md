# Resource-efficiency Item 5 — streaming folds + dtype reduction

Dispatch contract, written during a Codex outage (blocked until Sep 27 2026 11:17 AM,
confirmed genuine via MCP and CLI) so it fires the moment Codex returns. Sequenced after
Item 4 (fidelity ladder, landed `477258a`). Implemented without Codex, under the explicit
owner override dated 2026-09-02 ([[codex-outage-self-implement-override]]).

## §0 recon, derived from bytes — CORRECTED 2026-09-02

**The original §0 recon premise below is wrong. Re-derived this session, before writing
any code**, per the loop's own filter (§6 preamble: derivable errors get corrected and
reported at close, not escalated). Kept verbatim underneath, struck through in spirit, for
the record — this is a self-caught correction, not a user-flagged one.

Original claim: "Fold iteration across `stage2_model_council.py`'s `_train_with_hpo` /
`_train_adapter_with_cv` paths materializes each fold eagerly via `.iloc` indexing." This
is **false**. Read `_train_adapter_with_cv` (`stage2_model_council.py:1615-1682`) in full:
its loop is `for train_idx, val_idx in cv.split(X, y): X_tr, X_va = clean_X.iloc[train_idx],
clean_X.iloc[val_idx]` — one fold's slice per iteration, nothing held across iterations.
`PrecomputedFoldSplitter.split()` (`stage2_model_council.py:143-167`) is also already a
generator (`yield`), confirmed during Item 4's recon. There is no eager all-folds
materialization anywhere in `stage2_model_council.py`.

The real eager site is `Stage3Preparation.prepare_all_folds` (`stage3_preparation.py:109-
118`) — a genuine `for f_idx in range(n_folds): artifacts.append(self.recipe.prepare_fold(
...))` loop that builds a `list[PreparedFoldArtifact]`, one full `X_train`/`X_val`/
`y_train`/`y_val` copy per fold, all held simultaneously in the returned list. (Its own
module docstring self-contradicts, calling itself a "Lazy Neural Preparation Factory.")

**But its one production call site is dead code.** `v5_pipeline.py:788-805` builds a
`CanonicalDataContract`, constructs `Stage3Preparation(canonical_contract)`, and calls
`prepare_all_folds(...)`, assigning the result to `prepared_folds`. Confirmed via
`grep -n "prepared_folds" backend/brain/v5/v5_pipeline.py`: the name appears exactly once
in the whole file — the assignment itself, never read again. The real Stage 3 execution
path, `self.stage3.run(...)` → `Stage3AdvancedLab.run()` (`stage3_advanced_lab.py:337`),
consumes raw `fold_assignments`/`n_folds` directly via its own `_train_neural(...)` calls
and never touches `Stage3Preparation` or any `PreparedFoldArtifact`. Repo-wide grep
(`grep -rn "Stage3Preparation\|s3_prep\b" backend/ tests/`) confirms the class's only other
consumer is one isolated unit test (`tests/backend/test_lazy_stage3_and_model_aware_stage2.py`)
that exercises it directly, outside the pipeline.

**This changes the correct fix.** Converting dead code's eager loop into a dead code's lazy
generator still spends the deletion of nothing — the memory cost of an *unconsumed*
`list[PreparedFoldArtifact]` (real per-fold `X_train`/`X_val` copies with fold-local scaling
and tokenization already applied) is eliminated completely, and more simply, by deleting the
dead call site, not by streaming it. `Stage3Preparation` itself is left untouched (it has its
own isolated test and may be a legitimate future consumer target); only the dead call in
`v5_pipeline.py` is removed. Dtype reduction's original recon stands unchanged — confirmed
via `grep -rln "reduce_dtypes\|downcast" backend/ tests/` (excluding `.venv`) that no such
utility exists in project code.

## Scope — CORRECTED

1. **Eager materialization removal (was: "streaming folds").** Delete the dead
   `Stage3Preparation`/`prepare_all_folds` call site and its now-unused
   `canonical_contract`/`num_cols`/`cat_cols`/`CanonicalDataContract` construction in
   `v5_pipeline.py:788-805`. `s3_df = df_processed.copy()` (line 806) and everything after
   it is untouched and live. This is a strictly larger memory win than a generator
   conversion would have been, on the actually-executed path, and removes the code that
   the original scope misidentified as needing a generator.
2. **Dtype reduction.** Unchanged from the original scope: one reusable utility
   (`backend/brain/v5/dtype_reduction.py`, `reduce_dtypes(df) -> df`) that downcasts numeric
   columns to the smallest safe dtype (via pandas' own `pd.to_numeric(..., downcast=...)`,
   which range-checks before downcasting — the built-in safe-downcast primitive) without
   precision loss that would change a model's fitted result. **Boundary corrected twice
   mid-package (both self-caught via gate mismatches, see below):** NOT at raw intake, and
   NOT immediately after custody's train/holdout split either — both `CustodyBoundary
   .train_test_split`/`generate_three_way_split` (consume `df_raw`) AND the dynamic CV
   `StratifiedKFold.split(df_train, ...)` call that determines `fold_mapping` (consumes
   `df_train`) are dtype-sensitive by test contract (`tests/backend/test_custody_seam.py`
   asserts `assert_frame_equal` including dtype on both frames). Final boundary: computed
   once as `df_train_reduced = reduce_dtypes(df_train)` immediately before the S1↔S2 loop
   (`v5_pipeline.py`, right after fold-mapping/manifest/dataset-fingerprint provenance are
   all built from full-precision `df_train`), and only `df_train_reduced` is passed into
   `self.stage1.run(...)` (both its in-loop and post-S3-deep-loop call sites). Custody, CV
   fold assignment, dataset profiling, and manifest provenance all see full-precision data;
   only the frame actually entering Stage 1 feature engineering / Stage 2 training is
   downcast.

## Closed test list — CORRECTED

1. `test_stage3_preparation_call_removed_from_pipeline` — `v5_pipeline.py` source no
   longer references `Stage3Preparation`, `prepare_all_folds`, or `CanonicalDataContract`
   (AST or grep-based assertion against the file).
2. `test_stage3_run_still_receives_same_args_after_removal` — `Stage3AdvancedLab.run()` is
   still invoked with the same `fold_assignments`/`n_folds`/`s3_df` shape as before the
   removal (mocked `stage3.run`, asserts call args) — proves the dead-code deletion changed
   nothing on the live path.
3. `test_reduce_dtypes_preserves_values` — downcast then read back: values equal (within
   safe range) to the original for a fixture mixing int64/float64 columns of varying range.
4. `test_reduce_dtypes_changes_memory_footprint` — asserts smaller `df.memory_usage()`
   post-reduction; discrimination fixture: a column with values exceeding `int16` range
   must NOT be corrupted (this is what an "downcast without checking safe range" wrong
   implementation would do) and must still shrink relative to `int64`.
5. `test_reduce_dtypes_applied_once_at_load_boundary` — `reduce_dtypes` is called exactly
   once in `V5Pipeline.run()`, at the intake boundary, not per-fold or per-stage (grep/AST
   site check).
6. `test_full_pipeline_scores_unchanged_by_dtype_reduction` — UNGATED. A real small-dataset
   run scores identically (within float32 tolerance) with dtype reduction on vs off — the
   discrimination fixture for "this changed memory, not results."

## Predicted gate outcome

Failing set unchanged from the fresh post-Item-4 baseline (`/tmp/gate_baseline_post_p9f_
477258a_run.txt`, commit `477258a` — re-derived fresh this session per the original
contract's own instruction, not assumed from `ed2e438`), 5 new gated tests passing (items
1-5; item 6 is ungated, reported separately).

## Stop conditions

Any test showing the dead-code removal changes `Stage3AdvancedLab.run()`'s actual call
arguments. Any dtype downcast that changes a model's fitted output beyond float32 rounding
tolerance.
