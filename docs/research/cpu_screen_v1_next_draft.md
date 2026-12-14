# DRAFT — after cpu_screen_v1: B1b and C3k2 (not registered; no cell before reviewer review and owner approval)

## Owner decisions so far (his words)

- B1b: asked "Run the B1b re-check (about 1.5 h) once the reviewer clears it?", the owner chose **"Yes, after review"**.
- Compute: **"we can make give it more compute if it's better than v5.7.1"**. Read as: more memory per cell (the
  3.5 GiB cap is a screen artefact; the product and AutoGluon both get the machine). Not more time or cores: the
  claim is at a matched budget.

## Forced kill test (runner fix, docs/research/kill_test_result.json)

dev_12 (mfeat-factors, 2,000 rows), fold 0, CPUs (1,5):

| case | setting | result | victims (role, anon-rss) |
|---|---|---|---|
| A | C3k, 3.5 GiB, OOMPolicy=stop (B1) | FAILED at 14 s, exit −15; kill found from the journal | worker 2.0 GB |
| B | C3k, 3.5 GiB, OOMPolicy=continue | FAILED at 30 s, exit 137 | main 2.0 GB, then worker 1.65 GB |
| C | C0, 700 MiB, continue | FAILED at 2.5 s; memory.events oom_kill 1 | main 0.7 GB |
| D | C0, 3.5 GiB, continue | PASS 0.0553, 248 s; oom_kill 0; peak 2.37 GB | none |

Reading: the B1 victims were the lane worker (A), but with OOMPolicy=continue the main process is killed next (B), so
at 3.5 GiB the cell cannot finish under either policy. "C3k equals C0 on those cells in the product" holds only if the
machine has room for main + worker (about 2.4 + 2.0 GB on this table). C0 alone peaks at 2.37 GB here, so a guard
budget of 60% of 3.5 GiB (2.1 GB) for the whole cell would skip the lane almost everywhere: at 3.5 GiB, C3k2 would
"pass" memory by not running Kumo. Hence the larger cap below.

Core finding (product): `GpuLane.collect` does not check whether the worker is alive; a dead worker makes the core wait
until the lane deadline, then continue without the lane. C3k2 adds a general fix: return at once when the worker has
exited and the queue is empty.

## B1b — post-hoc, outside the ranking

C0 and C3k on the 9 units where only C3k was cap-killed (6, 12, 300, 1468, 1485, 4534, 40499, 46960, 46962), fold 0,
6 GiB cap, both serial (one cell at a time, one lane, CPUs (1,5)), same options, OOMPolicy=continue with the kill record
(differs from B1's default stop; stated in the report). Per unit: lane fired, its weight, memory.peak. 18 cells, about 1.5 h.
Reported as post-hoc, outside the ranking: the cap was a screen setting, and the cells were not faulty. It answers one
question: does the Kumo lane pay on the tables where it ran out of memory? Prerequisite: the runner's kill detection is
fixed and tested on a forced cap kill before any cell.

## C3k2 — C3k plus a general memory guard

- Measure, not fit to scores: the lane worker's peak RSS against context rows × used columns, from a memory probe on
  synthetic data (tools/research/probe_cpu_fm_latency.py with RSS recording). The probe uses no design or fresh table.
- Guard (reviewer item 2): fit the model on the cell's `memory.peak` (cgroup, main + worker, no double count) from the
  probe, as a function of rows, columns and context rows. Budget = min(cell cap, 60% of MemAvailable at the core's
  start); the 3.5 GiB cap is a screen artefact, the product's limit is free memory. Shrink the context rows until the
  projected peak fits 90% of the budget; below the registered minimum (500 rows), skip the lane.
- Dead worker: `collect` returns when the worker has exited and its queue is empty (general, not table-specific).
- No table-specific change: nothing for pendigits or white_wine. The time guard is unchanged.
- Evidence beyond the lost tables: the guard is judged by the test below, not by the 9 killed units.

## Test of C3k2 (to register in full, analysis included, before the first cell)

- Tables: the same 58 design tables on **fold 1** (new folds of the same tables), plus the 16 fresh tables
  (`cpu_screen_v1.json` + fill), folds 0–1. Arms C0 and C3k2 only: 180 cells.
- Machine setting (owner: more compute allowed if it is better): **2 lanes, CPUs (1,5) (2,6), 6 GiB cap per cell**,
  OOMPolicy=continue with the kill record; about 7–8 h instead of 5. Same 300 s budget and 2 threads (matched budget).
- Reported apart: the 9 B1b-type (high-memory) units as their own row, and the list of units where the guard shrank
  the context or skipped the lane, with the context chosen.
- Time rule: not judged in lanes. A serial wall-time check on the ten tables closest to 360 s precedes any claim run.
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

1. Done: runner kill detection fixed (journal + in-scope memory.events, explicit OOMPolicy, victim role by child pid)
   and the forced kill test above.
2. B1b (owner approval).
3. Memory probe, then C3k2 code, smoke test, then registration (reviewer review, then owner approval), then run.
