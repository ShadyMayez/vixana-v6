# cpu_screen_v1: registration (CPU plan phase 1; drafted 2026-11-14, before any draw or cell)

RESEARCH_ONLY. Owner request 2026-11-14 (relayed by the reviewer; the owner confirmed to the ML session "Start Phase 0
now"). Plan: notes `reports/CPU plan - beating AutoGluon on CPU.md` (sha 6381bffc), phase 0 answer and reviewer
ruling of 2026-11-14. **Purpose: rank Vixana CPU versions against each other. No claim against AutoGluon, no time
rule, no use of vs_autogluon_v2 (spent).**

## 1. Candidates (frozen before this draw)

`docs/research/cpu_screen_v1_candidates.json` (commit 67fc71f, sha256 c492c58a…): C0 V5.7.1 (options 3eea101f),
C1 V5.7.5 (c6559ab4), C2 V5.8 units + et_defaults + icl_oof with icl_logloss_only (5ba167e2), C3k V5.7.1 + Kumo
small on CPU (9918d0b3; guard frozen; serial re-measure before any claim run). C3 retracted (options diff on file).

## 2. Draw

Code `tools/research/cpu_screen.py` = `vs_ag_v2.select` (v1/v2 size, class and target rules; one table per name
family and per shape; no subsamples or `test` names; copy audit, any flag drops; pools sorted by id, one seeded
permutation per pool, taken in order S, M, L × binary, multiclass, regression).

- **Seed 20261114** (new; differs from every earlier seed).
- **Strata** S 100–999, M 1,000–9,999, L 10,000–30,000 rows (≤ 30,000 inclusive).
- **Quota (40)**: S 5/5/4, M 5/4/5, L 4/4/4 (binary/multiclass/regression).
- **Folds** seeded split with seed 20261114: S 5-fold, M and L 10-fold; folds 0 and 1. 80 units.
- **Exclusion** = v2's (a) `used()`, (b) every did in `docs/research/*.json`, (c) every run folder, (d) the local
  OpenML cache, plus the reviewer's explicit list: corpus_v1 (158 ids, design and confirmation), vs_autogluon_v2 (181,
  tasks and rejected draws), vs_autogluon_v2_fill (158), the reserve (14), probe/smoke tables (44311, 1049, 40984,
  44958). The explicit list adds 0 ids beyond (a)–(d), as expected.

**Pool dry run (2026-11-14, before the draw; `artifacts/research_runs/cpu_screen_v1_pools.json`):** 7,124 listed,
924 ids / 854 names excluded, 288 eligible families.

| Stratum | binary | multiclass | regression | quota b/m/r |
|---|---|---|---|---|
| S | 53 | 6 | 179 | 5/5/4 |
| M | **4** | 5 | 16 | 5/4/5 |
| L | **0** | **3** | 22 | 4/4/4 |

The unseen OpenML pool is nearly exhausted for classification above 1,000 rows. M binary (4 < 5), L binary (0 < 4)
and L multiclass (3 < 4) are short before any target-check or audit rejection.

**Fill rule (proposed; one separate draw after the main draw, no redraw of anything kept):** each unfilled slot of
type *t* in stratum *s* is filled, in this order, (1) by type *t* from the nearest smaller stratum with remaining pool
(S for binary and multiclass), keeping the slot's stratum label as drawn (the table's own stratum is recorded); else
(2) by regression in stratum *s*. Seed 20261115, same rules and audit, tables taken after the main draw's last used
position in each pool. The manifest records every slot's origin. Expected result: classification ≈ 1/3 of tasks
but with most classification in S; L classification ≈ 3 tables. This imbalance is reported, not corrected.

## 3. Regime

- 4 candidates × 40 tasks × 2 folds = 320 cells, 300 s budget, 2 threads per cell, wall limit 1,800 s.
- **3 lanes**, CPU pairs (1,5) (2,6) (3,7); (0,4) left to the system. Memory cap 3.5 GiB per cell (cgroup, as v2,
  OOMPolicy=continue, kill record); start gate ≥ 11 GiB available, disk ≥ 15 GB.
- **Pairing:** unit = (task, fold). The 4 candidate cells of a unit run back to back on one lane in a seeded order
  (seed 20261114); units are assigned to lanes in seeded round-robin. Every paired difference is within a lane.
- A cell killed at the cap, timed out or failed counts as a failure of that candidate; counts are reported per
  candidate. No reruns except the v2 validity retry (swap, power change), recorded.
- Code identity per cell (backend/ and tools/ trees), registered before the first cell.

## 4. Scoring and keep rule (from the plan, unchanged)

Per task: mean over its 2 folds; a failed cell takes C0's score worsened by 10%. Relative difference vs C0 per task
(positive = better). **Keep rule per candidate C1, C2, C3k vs C0:** median > 0, wins ≥ 2 × losses, no task worse than
−1% (−3% below 1,000 rows), 0 failures. C* = the passing candidate with the highest median; if none passes, C* = C0.
Reported beside it (descriptive): by stratum and by type, Wilcoxon p, wall time, Kumo lane firing and weight (C3k).

## 5. Caveats stated now

A lane is one physical core with 2 SMT threads; cells are slower than in the serial v2 regime and contention differs
from both v2 and any later claim run. The screen ranks versions under identical conditions only. The thin
classification pool (above) means the screen leans to S classification and regression.
