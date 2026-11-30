# budget_fill_v1: registration

Drafted 2026-11-17, before any cell. RESEARCH_ONLY. No claim against AutoGluon or any other system.

## 0. Why

The owner (2026-11-17): with a 5-minute budget the app's engine finished in 20 s (run `run_20ab63cc6757`:
`customer_churn.csv`, 1,100 rows, 13 candidates completed, 12 `FOCUS_SKIPPED`). That reads as unprofessional; the
engine should use the time it is given.

**Owner decisions (2026-11-17):**

- **test first, then ship**;
- ship rule: **"ship only if it is better"**, which is the cpu_screen_v1 keep rule (§4).

**Known before this test:**

- The frozen V5.7.1 settings stop early by design. `focus: true` skips portfolio extras outside the three best
  families. `repeat_cv: false` turns off the extra CV rounds.
- Budget filling (P1) already exists in `backend/vixana_engine` and was measured once inside a bundle. In the
  compressed cycle, "CPU-next vs V5.7.1" ran P1 plus six other levers on 14 tasks at 300 s: 7 won, 4 lost, 3 tied,
  median gain +0.0014%, mean +0.11% (`docs/research/compressed_cycle_result.json`).
- P1 has never been measured alone, and never on the design set.

## 1. Candidates (frozen in `docs/research/budget_fill_v1_options.json`)

- **C0**: frozen V5.7.1. The `vixana_core_v5_7_1` block of `final_eval_options.json`, run as the system
  `vixana_core_v5_7_1`.
- **CF**: the engine preset `best_cpu`, equal to C0's block, run as the system `vixana_fill_cpu` (the engine's
  `best_cpu` arm), with these four changes on both routes:
  - `fill_budget: true` (P1): repeated-CV bagging rounds with new fold seeds for every completed level-1 member, best
    first, while a full pass is projected to end before 0.85 × the budget;
  - `fill_end: 0.85`;
  - `fill_max_repeats: 20`;
  - `focus: false`: portfolio extras outside the three best families run while the budget allows.

Option diff (derived from the file):

- these four keys only;
- the portfolio path, which points at byte-identical files (sha256 `d6f7ee45…`, both copies).

CF uses C0's slot seeds.

## 2. Tasks and regime

- **Tables:** the 58 corpus_v1 design tables, fold 0. This is cpu_screen_v1 stage B1's set
  (`stacking_cycle.design_tasks()`). 58 units × 2 candidates = 116 cells.
- **Runner:** `tools/research/budget_fill_run.py`, with cpu_screen_v1's regime unchanged:
  - 300 s budget, 2 threads per cell, wall limit 1,800 s;
  - 3 lanes on CPU pairs (1,5) (2,6) (3,7);
  - memory cap 3.5 GiB per cell (cgroup, OOMPolicy=continue, kill record);
  - start gate ≥ 10.5 GiB available; per cell ≥ cap + 1 GiB, disk ≥ 15 GB, AC power, no powersave;
  - one validity retry on swap-out;
  - a global OOM stops all lanes.
- **Order:** units are permuted with seed 20261117 and dealt round-robin to the lanes. Within a unit, C0 and CF run
  back to back in a seeded order.
- **Code identity:** every cell runs on the registered clean `backend/` and `tools/` trees
  (`docs/research/budget_fill_v1_code.json`).

## 3. Prediction (written before any cell)

From the compressed cycle, CF is predicted to **fail the keep rule**:

- median gain near 0 (|median| < 0.1%);
- wins < 2 × losses.

CF's wall time is predicted near 0.85–1.0 × the budget (median about 270 s), against C0's much shorter median.

Detection floor:
- One fold per table. The frozen engine is deterministic at a fixed seed (compressed cycle noise floor: median
  |run 2 − run 1| = 0.0), so per-task differences are real effects of the levers on that fold, not run noise.
- One fold cannot separate a lever's effect from that fold's split, so the rule's 58-task aggregate is the unit of
  evidence.

## 4. Rule (owner: "ship only if it is better")

Per task (fold 0), relative gain of CF over C0, positive = CF better.

**Failures:**
- a failed CF cell, or a CF cell over 1.2 × the budget, takes C0's score worsened by 10% (and the reverse);
- a cap-limited unit is removed for both candidates and reported.

**Keep** (cpu_screen_v1 §4):
- median > 0;
- wins ≥ 2 × losses;
- no task below −1% (−3% under 1,000 rows);
- 0 CF failures;
- median ≥ 0 within classification, within regression and within the M+L tables (a group under 5 tasks is
  reported as untested).

**Ship** = keep **and** the budget is respected: CF wall time median ≤ 1.05 × the budget and max ≤ 1.2 × the budget
(the point of the change). An unfinished unit blocks the decision.

## 5. What each outcome licenses

- **Keep and time OK:**
  - port `fill_budget` and focus-off into the app core's route (`app_core_v5_7`), behind the same options;
  - make them the app's defaults in the next release. The CLI and desktop then use the budget.
  - The published benchmark keeps describing frozen V5.7.1, and the release notes say the shipped CPU engine changed
    and point to this result.
- **Keep fails:** the engine stays frozen. The app says why a run ends early ("every candidate finished; more time
  would not change the result"). No engine change ships.
- **Keep passes, time fails:** no ship. Reported as a time-model defect of P1.
- **C0 fails or is unfinished on a unit:** that unit is excluded and reported.
- **A global OOM:** all lanes stop. The run is reported as incomplete; no decision.

## 6. Stop conditions

- A code identity change during the run stops the lane.
- A global OOM stops all lanes.
- The decision is made only by `budget_fill_run decide` on the complete run. No option, rule or task changes after
  the first cell.
