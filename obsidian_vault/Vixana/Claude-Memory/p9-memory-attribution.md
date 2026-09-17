---
name: p9-memory-attribution
description: "Item 3 CLOSED -- phishing-websites' 11GB RSS jump traced to Stage2ModelCouncil/SafeSMOTENC-OneHotEncoder (correlational); bank-marketing's cartesian_product call site LOCATED and reproduced: Stage6CeilingAuditor's groupby(all 38 feature_cols). Confirmed NOT the same mechanism."
metadata: 
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Resource-efficiency Item 3 — memory attribution (CLOSED)

Traced from `/tmp/p9_isolated_batch_memory_trace.csv` (RSS samples every 30s) and the
per-fold V5 artifact directory `docs/aip/results/cohort_batch/phishing-websites.p9_v5_fold_0/`
(execution_receipts.jsonl, state_transitions.jsonl — this is timestamps and artifacts from
bytes, not inference from memory).

## What's named

**The 9.3GB jump for phishing-websites (11055-row dataset) happens in a single 30-second
sampling window** (2026-09-01T18:24:56Z → 18:25:26Z: 1.27GB → 10.6GB RSS), immediately
preceding the `Stage2ModelCouncil` completion timestamp recorded in `execution_receipts.jsonl`
(`stage_2_loop_1`, unix `1788287107.8` ≈ 21:25:07 local, inside that same window). Only one
candidate was trained (`"Candidates trained: 1"`, CatBoost). 34 features, 2995 dev rows —
too small on its own to explain a 9GB single-window jump from a plain CatBoost fit.

**Leading candidate mechanism:** `data_transforms.py`'s class-balancing step
(`SafeSMOTENC`, `backend/brain/v5/data_transforms.py:1330-1341`) constructs a
`OneHotEncoder(handle_unknown="ignore")` (dense by default parameters as called — no
`sparse_output=False` override, so default applies) purely for SMOTENC's internal
nearest-neighbour distance calculation over categorical columns. This runs inside
Stage2's per-candidate pipeline fit, which is exactly the stage whose completion
timestamp brackets the RSS jump. Timing-correlated, not yet directly profiled
(no per-step memory instrumentation exists in this pipeline today — that absence is
itself worth naming, see below).

## Bank-marketing — call site LOCATED and reproduced

Found by reading the fold-3 artifact directory rather than grepping for the pandas
message: `bank-marketing.p9_v5_fold_2/` has a successful `Stage2ModelCouncil` receipt
("Candidates trained: 1") and a written `stage5_mismatch_audit_report.json`, but is
missing `stage6_ceiling_audit_report.json` — present in folds 0 and 1, absent only here.
That isolates the crash to `Stage6CeilingAuditor.run()`
(`backend/brain/v5/stage6_ceiling_audit.py:111`), which calls
`compute_empirical_local_consistency_ceiling(df, target_col)`.

That method (`stage6_ceiling_audit.py:65-69`) does:
```python
exact_dupes = df.duplicated(subset=feature_cols, keep=False)
if exact_dupes.any():
    dupe_df = df[exact_dupes]
    grouped = dupe_df.groupby(feature_cols)[target_col].nunique()
```
`feature_cols` is **every** column except `_row_id`, `_exclude_from_oof`, and the target
— on this fold, 38 columns, unfiltered by dtype or cardinality. Pandas' `groupby` on
multiple categorical-like keys with the (currently still default) `observed=False`
builds the full cross-product index of all key levels internally via
`pandas.core.reshape.util.cartesian_product`, before it ever looks at which combinations
actually occur in the data. With 38 columns this explodes combinatorially regardless of
row count. **Reproduced directly** (not inferred) with a 38-categorical-column,
5000-row synthetic frame — `groupby(all_cols)['y'].nunique()` raises the identical
`ValueError: Product space too large to allocate arrays!` on the first try, pandas
also warning that `observed=False` is deprecated precisely because of this cost.

The guard (`if exact_dupes.any()`) means this only fires on datasets with exact
full-feature-row duplicates — bank-marketing's categorical-heavy 23k-row fold has them;
apparently the other cohort datasets don't, or don't have enough columns for the
product to overflow.

## Whether it's the same mechanism as phishing-websites — RESOLVED: no

**Confirmed different, not merely presumed different.** Phishing-websites dies inside
Stage 2 (`SafeSMOTENC`'s dense `OneHotEncoder`, RSS climbs 1.27GB→10.6GB across the
crash window — an actual allocation growing over time). Bank-marketing dies inside
Stage 6 (`Stage6CeilingAuditor`'s `groupby`, RSS trace for this run sits flat at
1.24-1.28GB right up to the crash — no growth at all, because pandas raises the
"too large" error as a size *check* before attempting the allocation, not after
starting one). Different stage, different library code path, different failure
signature (gradual OOM-style growth vs. instant pre-allocation refusal). Fixing one
would not touch the other.

## What would close this further (not required to call Item 3 named)

The `groupby(feature_cols)` call should scope to a subset (e.g. low-cardinality
categoricals only, or pass `observed=True`) or bound the product size before calling —
that is a fix, not an attribution task, and belongs to whichever package touches
`stage6_ceiling_audit.py` next (not opened here; Item 3 was scoped to naming, not
patching).

This memory note is now the closed state of Item 3: both mechanisms named with call
sites, one by timing correlation (phishing-websites — no per-step RSS instrumentation
exists to do better without adding it), one by located source plus independent
reproduction (bank-marketing), and the "shared mechanism" question answered no on
evidence rather than left open.
