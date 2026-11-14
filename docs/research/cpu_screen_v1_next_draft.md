# DRAFT — after cpu_screen_v1: B1b and C3k2 (not registered; no cell before reviewer review and owner approval)

## B1b — post-hoc, outside the ranking

C0 and C3k on the 9 units where only C3k was cap-killed (6, 12, 300, 1468, 1485, 4534, 40499, 46960, 46962), fold 0,
6 GiB cap, serial (one cell at a time, one lane, CPUs (1,5)), same options, same code identity. 18 cells, about 1.5 h.
Reported as post-hoc, outside the ranking: the cap was a screen setting, and the cells were not faulty. It answers one
question: does the Kumo lane pay on the tables where it ran out of memory? Prerequisite: the runner's kill detection is
fixed and tested on a forced cap kill before any cell.

## C3k2 — C3k plus a general memory guard

- Measure, not fit to scores: the lane worker's peak RSS against context rows × used columns, from a memory probe on
  synthetic data (tools/research/probe_cpu_fm_latency.py with RSS recording). The probe uses no design or fresh table.
- Guard: project the lane worker's RSS plus the main process's RSS (the current main-process peak for the table size,
  from the same probe). Shrink the context rows until the sum fits 60% of the cell cap. If the context would fall below
  the registered minimum (500 rows), skip the lane.
- No table-specific change: nothing for pendigits or white_wine. The time guard is unchanged.
- Evidence beyond the lost tables: the guard is judged by the test below, not by the 9 killed units.

## Test of C3k2 (to register in full, analysis included, before the first cell)

- Tables: the same 58 design tables on **fold 1** (new folds of the same tables), 3 lanes, 3.5 GiB cap, plus the 16
  fresh tables (`cpu_screen_v1.json` + fill), folds 0–1. Arms C0 and C3k2 only.
- Keep rule:
  - tie-aware median: the non-tied median > 0;
  - wins ≥ 2 × losses;
  - worst-task limit on both differences: a task fails only if relative < −1% (−3% below 1,000 rows) **and** the
    absolute difference is beyond a metric floor (to register: e.g. 0.002 AUC, 0.005 log loss, 0.5% of the target
    s.d. for MAE);
  - 0 failures; non-tied medians ≥ 0 within classification, regression and M+L;
  - C3k2 cap kills ≤ C0's + 1.
- Fresh tables reported separately as well as pooled; 16 tables is a weak test on its own.

## C1 (V5.7.5)

Only if the owner wants it: as a hypothesis on the 16 fresh tables. That set has only 2 multiclass tables, and C1's
mechanism acts on multiclass, so it would be a weak test. Otherwise skip.

## Order

1. Fix the runner's kill detection and test it on a forced cap kill (tools change; no lanes running).
2. B1b (owner approval).
3. Memory probe, then C3k2 code, smoke test, then registration (reviewer review, then owner approval), then run.
