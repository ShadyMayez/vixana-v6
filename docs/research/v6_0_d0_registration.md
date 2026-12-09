# v6_0_d0: registration (draft for the reviewer's signature, 2026-12-08)

Parent: `docs/research/vixana_core_v6_0_spec.md` (draft 6, accepted by the owner 2026-12-06), §5.2. Plan:
`docs/research/v6_combined_plan.md` (owner, 2026-12-08: run the full D0; do the later steps beside it).

## 1. Purpose and what D0 decides

D0 is a **measurement** study on development tables. It decides nothing about V6 versus anything else and makes no
accuracy claim. Its outputs, all fixed before S1:
- the data for the policy's cost model (time per phase, peak anonymous memory) and gain model (relative change per option);
- the S1 memory cap per line (spec §2.2 cap rule) and the power estimate;
- the lane watchdog coefficients (a, b) from the lane children's self-reported peaks (`lane_rss_peak_mb` in each receipt);
- the 60 s and additivity checks of spec §5.2.

## 2. Cells (`tools/research/v6_grid.py`; 2,244 cells)

Tables: the 58 corpus_v1 design tables (25 binary, 17 multiclass, 16 regression; 9 with at least 20,000 rows, 5 with at
least 200 columns), corpus_v1's seeded 3-fold split. Every cell: 2 CPU threads, the GPU idle at start, kill record,
OOMPolicy=continue, anonymous memory sampled every 0.2 s from outside the cell's cgroup, the V6 receipt
(`v6_receipt.json`). Arms: `v6_0_cpu_off` and `v6_0_gpu_off` (policy off, `soft_budget_factor` 1.0, receipts on, lane
status on, watchdog off) with one forced plan each (`plan_override`); options file `docs/research/v6_0_d0_options.json`.

| Part | Cells | What |
|---|---|---|
| grid | 1,260 | fold 0, 300 s, 8 GiB; per table every plan of both lines: CPU classification ref, icl off, six families off (LightGBM, CatBoost, XGBoost, kNN, MLP with the priority network, linear), two splits; CPU regression ref, six families off, cv_fraction 0.8 and 0.6; GPU ref, lane off, lane alone, half context, six families off, two splits |
| pressure | 724 | caps 3, 4, 5, 6 GiB; ref and the cheapest plan per line (GPU: lane off; CPU classification: icl off; CPU regression: ref only); folds 0–2 on the 13 large or wide tables, fold 0 on 10 S/M tables chosen by sha256(did) |
| b60 | 200 | 60 s budget, fold 0, ref plus 4 options, 20 tables chosen by sha256, both lines |
| additivity | 60 | 10 tables chosen by sha256, 3 option pairs per line forced together |

Order: one seeded permutation (seed 20261208) of all cells; one cell at a time. Expected wall time: about 190–200 h.

## 3. Validity and failure (unchanged harness rules)

- A cell starts only with 9 GiB available, 15 GB disk, the GPU free and the registered power state.
- Valid: peak below the memory available at start, swap-out at most `SWAP_OUT_MAX_PAGES`, power unchanged. An invalid
  attempt is repeated once; a cell invalid twice is machine-limited and left out.
- A valid cell that ends in a cap kill of the main process is a **failure** and is kept as such (no retry, spec §2.2):
  pressure cells exist to observe these.
- A lane kill (exit 75, -9, MemoryLimit) does not fail the cell; the receipt records it.
- Code identity: `docs/research/v6_0_d0_code.json` (commit and options sha256) is written once before the first cell;
  the runner stops on any change. D0b (lever 8 and lever 9 cells) is a separate registration at its own commit.

## 4. Uses fixed now (before any cell)

- Cost model target: per cell, the peak anonymous memory (`anon_peak_bytes`) and the per-phase seconds of the receipt;
  killed cells are imputed as spec §3.3 states.
- Gain model target: per (table, option), the relative change of the fold-0 score against `ref` on the same table and
  line, with the v2_fair_v1 metrics.
- Cap rule and power: spec §2.2, from the pressure cells, as written there.
- The lane watchdog coefficients: least squares of `lane_rss_peak_mb` on rows × columns over the grid's GPU cells.

## 5. [proposed] values the reviewer fixes at signature

| Value | Proposed |
|---|---|
| Main cap | 8 GiB (v2 cap for L) |
| Pressure caps | 3, 4, 5, 6 GiB |
| Families switched off | LightGBM, CatBoost, XGBoost, kNN, MLP, linear |
| Splits | (0.10, 0.70, 0.97), (0.15, 0.50, 0.97); cv_fraction 0.8, 0.6 |
| S/M pressure tables | 10, by sha256(did) |

## 6. Not in D0

No comparator, no evaluation table, no policy-on arm, no claim. Lever 8 (FM aggregation) and lever 9 (TabPrep features)
cells are D0b, registered separately at the commit that adds them.

## 7. Reviewer decision (review session local_dcf81214, 2026-12-08): NOT SIGNED YET; changes required

Checked against spec draft 6 §§2.2, 3.3, 5.1, 5.2, 8, 9; `v6_grid.py plan` (2,244 = 1,260 + 724 + 200 + 60, recounted by
hand from the plan lists and the table mix); the smoke receipts in `artifacts/research_runs/v6_0_d0_smoke`.

**§5 values.**
| Value | Decision |
|---|---|
| Main cap | 8 GiB: fixed (spec §5.2). |
| Pressure caps | 3, 4, 5, 6 GiB: fixed (spec §2.2). |
| Families switched off | LightGBM, CatBoost, XGBoost, kNN, MLP (with the priority network), linear: fixed. A family absent from a table's frozen plan gives a cell identical in plan to `ref`; keep it and report it as a determinism check, not as a gain observation. |
| Splits | (0.10, 0.70, 0.97), (0.15, 0.50, 0.97); `cv_fraction` 0.8, 0.6: fixed (the two non-frozen points of spec §3.2). |
| S/M pressure tables | **Change.** The current sha256 pick contains three tables the runner itself bands as L (44983, 13,932 rows; 4534, 11,055; 1053, 10,885), so only 7 are S/M against the spec's "at least 10". Draw the 10 by sha256(did) from the tables with n < 10,000 that are not large or wide. |

**Grid against spec §5.2.** Matches: per-line plan lists, fold 0, 300 s, 8 GiB, watchdog off, `plan_override`; 9 tables
with ≥ 20,000 rows (spec: ≥ 8); 60 s copies 20 tables × 5 plans × 2 lines; additivity 10 × 3 × 2. Pressure: the 13
tables with ≥ 20,000 rows or ≥ 200 columns (9 L, 5 wide, 46939 both) at folds 0–2 meet "≥ 8 L tables and the wide
development tables".

**Required before the first cell.**
1. S/M pressure draw as above; re-run `plan` and put the new counts in §2.
2. Receipt `shape` and plans (spec §5.1). Both smoke receipts have `shape: {}`, `plan_frozen: {}`, `plan_chosen: {}`
   (`receipts.py` writes the empty dicts and nothing fills them). The cost and gain models need the shape the engine
   sees after preparation (rows, columns, task, classes, cat_share, vram_gib), and the policy will predict from the same
   fields at run time; table n and p from the manifest are not the same features. Fill `shape` after prep, and
   `plan_frozen` / `plan_chosen` with the frozen plan and the forced `plan_override` as resolved.
3. Lane context in the receipt. The watchdog fit (§4) regresses `lane_rss_peak_mb` on rows × columns, but the lane caps
   context at 8,000 rows and 300 columns, halves it for `half` and again on GPU out-of-memory. Record the resolved
   context rows and columns, the model size and each halving in the receipt, and fit on those, not on table size.
4. Re-run the two uncounted smoke cells after 2–3 and show non-empty `shape`, plans and lane context; then commit and
   write the code record.
5. Spec §8 step 6 lists T2b before D0, and §5.2 says D0 starts after plan step A: record both as done (or step A's
   meaning) in this file before the first cell.

**Analysis rules fixed now (§4 additions; no code).**
- Cap rule, V line: for regression the cheapest plan equals `ref` (no `icl`), so the V line's cap rule is computed over
  the classification L/wide pressure runs only; V regression pressure cells are cost-model data. G line: all 13 tables.
- "L/wide pressure runs" are the 13 tables' folds 0–2 (part `pressure`), not the `stratum` field of a cell.
- Killed-run imputation (spec §3.3): for pressure folds 1–2, "the same table and plan's uncensored 8 GiB D0 peak" is that
  table and plan's fold-0 grid peak; with the sensitivity fit that leaves killed runs out, as the spec states.
- `peak_vram_mb` is device-wide (NVML; about 0.37 GB on an idle card in the smoke) and is used only net of the start
  reading; the memory target is `anon_peak_bytes` only (phase `peak_rss_mb` counts shared pages and is descriptive).

Signature follows when items 1–5 are shown; no other change to the design is required.

## 8. Item 5, first half: T2b done (2026-12-08; descriptive, decides nothing)

`tools/research/v6_t2b.py`, output `docs/research/v6_0_t2b.json` (complete, 10 rows): the library's `v6_0_cpu_off` arm
against the app's V5.7.1 (`VixanaCoreV57Model`), 10 design tables with n ≤ 3,000, fold 0, no budget, seed 42, 2 threads.

- 9 of 10 tables: identical predictions (largest absolute difference 0.0) and identical scores.
- cylinder-bands (6332, roc_auc): library 0.87538, app 0.89157, largest difference 0.194. Cause: the positive class of a
  binary task. The library and the research harness (`load_dev`) put the sorted-last class in probability column 1
  (`noband`); the app puts the minority class there (`band`, 152 of 360 training rows). On the other two binary tables
  (madelon, dresses-sales) the two rules pick the same class and the predictions are identical.
- Consequence: D0 cells run through the library, so they follow the harness rule that every registered evaluation used.
  The app differs from the evaluated V5.7.1 on binary tables whose minority class is not the sorted-last class; this is
  an app finding for after D0, not a D0 change.
- First run crashed on a harness bug (the library predictor has no `class_order`; fixed to read the `predict_proba`
  columns, and the file is now written after every table). No engine code changed.

Step A (spec §5.2): the fair re-evaluation v2_fair_v1 is done and reviewer-recomputed (published on main, 75a4fa7).
The Kumo-only rerun amendment (kumo_v1) was run before D0 at the owner's request ("Run it before D0", 2026-12-08):
10/10 controls exact, 46026 scored, 30 cells still killed at 8 GiB (a harness limit); reviewer-recomputed and signed off
2026-12-09 (amendment §10, ed65d03 on research/v2-fair-kumo), paper updated and published on main (c097beb). Step A is done.

## 9. Items 1-4 shown (2026-12-09)

1. S/M pressure draw: the 10 tables are drawn by sha256(did) from n < 10,000, not large or wide (`v6_grid.py`). `plan`
   after the change: 2,244 cells (grid 1,260, pressure 724, b60 200, additivity 60; CPU line 1,026, GPU line 1,218), the
   counts in §2.
2. Receipt shape and plans: `receipts.py`, `compat.py` and the two cores fill `shape` after preparation (rows, cols, task,
   classes, cat_share, vram_gib), `plan_frozen` and `plan_chosen` (the frozen plan and the resolved `plan_override`).
3. Lane context: `lanes/gpu.py` records `lane_context` (models, context_rows_cap, train_rows, cols_in, cols_used,
   max_features, vram_gb, and each halving).
4. Smoke `v6_0_d0_smoke2` (uncounted; 23381, fold 0, 4 GiB; run 2026-12-08 19:08 after the last code edit at 19:04):
   - `v6_0_cpu_off@off_mlp`: shape 333 x 12, BINARY, cat_share 0.92; plan_frozen icl on, split (0.15, 0.6, 0.97);
     plan_chosen members without `mlp` (its level-1 member is `plan_skipped`) and drop_priority true (the priority
     network does not run). The level-2 MLP stacker (`l2~mlp`) still runs: `off_mlp` removes the level-1 family and the
     priority network, not the stacker; the reviewer confirms or changes this at signature.
   - `v6_0_gpu_off@half`: shape vram 4.0 GiB; plan_frozen lane context 8,000, plan_chosen 4,000; lane_context
     kumo:small, cap 4,000, 333 train rows, 12 of 12 columns, no halving; lane_rss_peak 1,743 MB.
   Then committed and the code record written (`docs/research/v6_0_d0_code.json`).


## 10. Reviewer signature (review session local_dcf81214, 2026-12-09): SIGNED

Checked against commit 21ebfbd and the smoke2 receipts:
- Item 1. `specs()` gives 2,244 cells (grid 1,260, pressure 724, b60 200, additivity 60), recounted independently. The
  10 S/M pressure tables are 50, 54, 1049, 1063, 1462, 23381, 44958, 44970, 44994 and 46950. All have n < 10,000, and
  none is large or wide.
- Item 2. Both receipts have `shape` filled (333 × 12, BINARY, 2 classes, cat_share 0.92, vram 0 / 4.0 GiB) and the
  frozen and chosen plans resolved as forced. The new code only records values; no prediction path changed.
- Item 3. `lane_context` is recorded. Halvings come from the member notes, which reach the parent with each member's
  result.
- Item 4. smoke2 ran after the last code edit. `backend/` and `tools/` at HEAD are identical to 21ebfbd, and the code
  record is not dirty.
- Item 5. T2b is done (§8; 9 of 10 tables identical, the 6332 class-order difference is an app finding). Step A is done
  (§8).

**`off_mlp` scope (the question in §9): confirmed as built.** `off_mlp` switches off the level-1 MLP family and the priority
network. The level-2 MLP stacker (`l2~mlp`) is a combiner, not a candidate family, and is not one of D0's options, so it
keeps running. Report this option as "level-1 MLP and priority network off" everywhere, not as "MLP off". The stacker's
time stays separable as the `l2~mlp` member in the receipt.

**Analysis rules added (no code):**
- Watchdog fit (§4): regress `lane_rss_peak_mb` on effective context rows × `cols_used`, not on table size.
  - Effective rows are the last entry of `halvings` if there is one, otherwise min(`context_rows_cap`, `train_rows`).
  - Use only cells whose lane has one model and finished without a kill: a killed child's member notes, and so its
    halvings, are lost.
- `off_*` cells whose family is absent from the frozen plan stay determinism checks (§7).

Before launch: if this section is committed, rewrite the code record at the new HEAD so that `head` matches. Then D0 may
start.
