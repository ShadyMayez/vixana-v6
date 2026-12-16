# v6_0_d0x: D0 extension for the V6.0 / G6.0 enhancements: registration DRAFT (2026-12-16, not signed)

For the reviewer's signature. No counted cell has run. Code: branch `claude/v6-enhance-737740` (build log
`docs/research/v6_enhancement_build_log.md`); the D0 harness (`tools/research/v6_grid.py`) is not yet extended. This
draft replaces the separate D0b for the options below (plan `vixana_v6_enhancement_plan.md` §5).

## 1. Purpose

Forced-option cells for each new option, so the V6.0 / G6.0 policy's cost and gain models learn them, exactly as D0's
grid cells teach the existing plan options. Each cell is the line's D0 reference cell (`v6_0_<line>_off@ref`: policy
off, frozen plan) with one enhancement option on. Decides nothing by itself: the gain model target per (table, option)
is the relative change of the fold-0 score against the same table's `ref` cell already in D0 (D0 registration §4),
and the cost model reads the cell's receipt (phase seconds, peak RSS).

## 2. Cells

Tables: the 58 corpus_v1 design tables (25 binary, 17 multiclass, 16 regression), corpus_v1's seeded 3-fold split,
fold 0 unless marked; 300 s budget, 8 GiB cap, 2 CPU threads, GPU idle at start, kill record — D0's grid settings
unchanged. Training rows per fold ≈ 2n/3.

| Option (config field) | Tables (trait) | Folds | Cells per line |
|---|---|---|---|
| `oafe_member` | all 58 | 0 | 58 |
| `catprep_member` | all 58 [proposed: tables without a categorical column stay in as controls; their member equals a group-by-only view] | 0 | 58 |
| `auto_typing` | all 58 | 0 | 58 |
| `freq_encoding` | all 58 [same control note as CatPrep] | 0 | 58 |
| `probe_select` (p ≥ 200) | 5 wide tables: 12, 300, 1468, 1485, 46939 — **trait-thin** (< 15 tables) | 0–2 | 15 |
| `tabm_member` | 51 tables with ≤ 20,000 training rows | 0 | 51 |
| `realmlp_member` | the same 51 | 0 | 51 |
| `l2_tabm` | 39 classification tables with ≤ 20,000 training rows (level 2 runs on classification only in the V6 presets) | 0 | 39 |
| `l2_catboost` | the same 39 (CV tables, ≤ 30,000 training rows) | 0 | 39 |
| `best_of_family` | 37 tables with ≤ 5,000 training rows | 0 | 37 |
| `sample_first` (> 30,000 training rows) | 7 tables: 1590, 44963, 44975, 44976, 46928, 46939, 46955 — **trait-thin** | 0–2 | 21 |
| **total** | | | **485** |

Lines: [proposed] both, V (`v6_0_cpu_off`) and G (`v6_0_gpu_off`): **970 cells**. Alternative for the reviewer: V line
only for the data-layer options and level 2, both lines for `tabm_member` / `realmlp_member` (the G line's CPU
learners carry little ensemble weight, technique scan §"Why this matters now"): 485 + 102 = 587 cells.

Not in this extension: lever 8 and lever 3 (GPU, not built: `docs/research/v6_enhancement_gpu_spec.md`); option pairs
(additivity) — [proposed] 20 pair cells (`oafe+catprep`, `tabm+realmlp`, `l2_tabm+tabm`, `best_of_family+tabm`, 5
tables each by sha256(did), V line) if the reviewer wants an additivity check like D0's.

## 3. Time

D0's mean wall time per cell is about 5.3 min (2,244 cells in 190–200 h). The budget is fixed at 300 s, so a new
option changes the mix inside a cell, not its length, except preparation that runs before the budget clock
(`DataLayer` and the views run inside the core, so within it). Estimate: **970 cells ≈ 86 h** (587 cells ≈ 52 h),
serial, one cell at a time, after D0's remaining cells. The OAFE / CatPrep members on the 9 large tables may hit
`TIME_BUDGET_PROJECTION` (skipped with a record): that is cost-model data, not a failure.

## 4. Validity (D0 rules unchanged)

- Equivalence before any cell: `tests/vixana_engine/test_v6_enhance_equivalence.py` (every option off = the base
  engine at `5b00251`, bitwise, on the D0 CPU option blocks) and the T1 / T2a light tests, run in the venv the cells use;
  the GPU T2a case on the GPU venv when the GPU is free.
- The harness gains one plan per option (`plan_override` cannot carry config fields today: [proposed] the options file
  gets one block per option, `v6_0_<line>_off@opt_<field>`, built like D0's blocks with the field set in both routes).
- A new record label `v6_0_d0x`, so no record collides with D0's (D0 record-name fix precedent).
- Same kill record, OOM policy and imputation as D0. A cell whose option is inapplicable at run time (e.g. a member
  skipped by its row limit) is a valid record with the skip note.

## 5. Preconditions (owner / reviewer)

1. **`regex` in both locks.** `import pytabkit` fails in `v6cpu`, `v6gpu` and the system Python (transformers needs
   `regex`, which neither lock pins). TabM / RealMLP / `l2_tabm` cells cannot run until it is added (licence
   Apache-2.0 AND CNRI-Python: needs acceptance), in copies of the venvs, followed by the equivalence tests there.
2. The code is committed on `claude/v6-enhance-737740`; D0 must finish (or the owner decides how the branch reaches
   `research/v6`) before the harness runs from a worktree whose code includes it (the runner stops on code changes).
3. Replay: saved predictors refuse enhancement options; the cells use the library path, so this does not block them.

## 6. Reviewer decision

NOT SIGNED. Open: lines (970 or 587 cells), the CatPrep / frequency control rows, the additivity pairs, the lock change.
