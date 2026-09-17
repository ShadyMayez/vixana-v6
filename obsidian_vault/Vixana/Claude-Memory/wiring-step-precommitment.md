---
name: wiring-step-precommitment
description: "Written BEFORE the three-way-split wiring — which tests legitimately change meaning, and the ceiling that step may and may not claim"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Wiring step — pre-commitment (written 2026-08-10, BEFORE implementation)

## ⛔ OUTCOME 2026-08-10: W-A/W-B/W-C GREEN, but **3 REAL REGRESSIONS**. Ceiling does NOT move.
The wiring attack passes 4/4 — the default path genuinely produces 1,780/445/556 with
content-bound commitments and a sealed terminal partition. **But the gate moved 14 → 17 failures,
and none of the three new failures is a renamed test.** Per this document's own rule, they are
regressions, not contract changes. **The pre-commitment held and did its job.**

Gate: `17 failed / 798 passed / 1 skipped / 2 deselected`, 11m49s. Both renamed tests pass.

### R1 + R2 (same cause, and NOT a test-fixture problem) — P0 architectural
`test_v5_pipeline.py::test_stage2_stage3_oof_alignment` and
`test_v5_pipeline.py::test_v5_pipeline_mocked_end_to_end` both die at
`split_policy.py:343` with `PartitionOverlapViolation`.

**Proven by direct probe, not inferred:** a 100-row frame with only 5 distinct content patterns
raises. So **`generate_three_way_split` hard-fails on ANY dataset containing duplicate rows** —
because identical content necessarily lands in more than one partition.

This is a genuine architectural conflict, not a broken fixture:
- Duplicate rows **are** a leakage risk (the brief lists "duplicate/near-duplicate rows"), so
  detecting them is right.
- But **fail-closed at split time means the pipeline cannot run at all** on such data, and
  duplicates are common in real tabular data.
- The brief's own design puts de-duplication at **Stage 0 intake/canonicalisation**, not at the
  split. Enforcing it at the split with no dedup step upstream leaves no path forward.

**Open question requiring an architectural decision:** does the real 2,781-row dataset contain
duplicate rows? If it does, the default path cannot currently run on it at all.

### R3 (separate defect) — P1
`test_custodian.py::test_production_v5_path_can_obtain_a_protected_reservation` →
`AttributeError: 'V5Pipeline' object has no attribute 'stage2'` at `v5_pipeline.py:404`.
Unrelated to partitioning; the wiring changed initialisation order so `stage2` is used before it
is set. Straightforward to fix.

**None of the three is excusable under this document. The ceiling stays where it was.**

**Why this exists.** When the default branch produces 1,780/445/556, some tests will fail *because
they were asserting the old contract*. Updating a test to match new behaviour is
**indistinguishable from updating a test to hide a regression** — unless the list was written
first. Same discipline as writing attacks before implementation.

## A. Tests whose MEANING legitimately changes — EXACTLY TWO
Enumerated by inspection over `tests/backend/`. Anything **not** on this list that changes
behaviour is a **real regression**, not a contract change.

### 1. `test_bounded_loop_orchestrator.py::test_all_dev_rows_used_in_nested_cv`
Asserts `pipeline.rows == 2225` and `len(pipeline.fold_mapping) == 2225` under
`disable_internal_holdout: True` (`:89,95,96`).
**After wiring it should assert:** search partition **1,780**, confirmation **445**, sealed
terminal **556**, and that `fold_mapping` covers the **search partition only**.
**The test name becomes false** — "all dev rows used in nested CV" is exactly what stops being
true. Rename it; do not leave a correct assertion under a misleading name (rule 0g).
Currently `@pytest.mark.integration` and already failing (T-010).

### 2. `test_custody_seam.py::test_v5_default_branch_invokes_custody_and_preserves_no_partitioning`
Asserts `CustodyBoundary.retain_all_rows` is called twice and the training frame equals the full
input (`:79-95`). The name states the contract explicitly: *preserves no partitioning*.
**After wiring it should assert:** the default branch routes through the custodian's **three-way
split** rather than `retain_all_rows`; that the seam is still invoked on the default branch
(W1's real purpose); and that partition sizes come from the manifest.
**Rename required.**

## B. Tests that must KEEP PASSING UNCHANGED — do not touch them
Each builds its own holdout frame and calls a method directly, so none depends on the pipeline's
default partitioning. **If any of these changes, it is a regression:**
- `test_holdout_evaluation_with_sample_weight.py` — builds `df.iloc[:20]`, calls `_evaluate_holdout`
- `test_stage5_mismatch_audit.py::test_mismatch_auditor_detects_distribution_drift` — builds its
  own frames, calls `audit_mismatch`
  ⚠️ **CORRECTION 2026-08-10, and it is a defect in THIS document.** The entry originally named the
  *file*. That file holds two tests, and `test_mismatch_auditor_detects_target_leakage` is **one of
  the baseline 14 failures** — failing before step 5 and before the wiring order. So §B contradicted
  itself: it demanded this file pass unchanged *and* that all 14 currently-failing tests stay
  failing. The document resolves its own contradiction — the 14-failing-set clause is the specific
  one, so only the drift test is on the must-pass list.
  **This is a precision correction, NOT an extension of the closed list.** It makes the list
  narrower, it was determinable before any failure was observed, and no test moved from failing to
  excused. Codex halted on it correctly under the stop condition; the halt was caused by my
  imprecision, not by a regression.
  **Lesson: a must-pass list must name TESTS, not FILES, whenever the file contains a
  known-failing test.**
- `test_stage_combination_framework.py::test_stage5_tier_b_holdout_gate` — builds `iloc[160:]`
- `test_v5_pipeline.py:1418` — builds its own `df_holdout`, calls `_terminal_audit_and_export`
- `test_v5_stages_modular.py::test_touchless_holdout_evaluation` — builds `iloc[40:]`
- `test_custody_seam.py` non-default cases — explicitly set `disable_internal_holdout: False`
- All 14 currently-failing tests — the failing set must stay identical apart from item A.1

## C. ⛔ CLAIM CEILING for the wiring step — drafted now, when over-claiming is cheapest
> **Producing 1,780 / 445 / 556 on the default path makes FUTURE scores attributable. It does not
> retroactively rescue the ~71%, 82.87–85.20%, or 80.80% figures. Those remain permanently
> unattributable — nothing can reconstruct which protocol produced them.**

Also NOT claimable, each needing saying because the temptation peaks here:
- Not that the split is **correct** — only that it is **produced**. Ratio, stratification and
  leakage correctness are separate evidence questions.
- Not that the study is **governed** — C2-residual and A2 remain open (WP7), so any in-process
  code can still obtain an entitlement.
- Not that the one-shot guarantee holds — T-006 remains open (WP9): a denial still consumes the
  entitlement.

**The ceiling moves from "no production path has ever produced it" to "the default path produces
it, and scores from this point forward are attributable." Nothing more.**

## D. Prediction to check afterwards
Expect **regression movement**, not a clean run: A.1 changes, and anything transitively depending
on `pipeline.rows` may move. **A completely unchanged failing set would itself be suspicious** —
it would suggest the default branch did not actually change.

See [[wp2-divergence-diff]], [[wp0-audit]], [[decisions]], [[tickets]].
