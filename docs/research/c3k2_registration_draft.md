# DRAFT — C3k2 registration (not registered; no cell before reviewer review and owner approval)

C3k2 = C3k (V5.7.1 + Kumo-Tabular small as a CPU lane) plus a guard on lane time and cell memory, and a dead-worker
early return. Arms: C0 `vixana_core_v5_7_1` vs C3k2. Matched budget: 300 s, 2 threads.

## 0. Evidence status (stated before any cell)

The 58 design tables are **selection evidence**: B1 (fold 0) and B1b (9 of them) have been seen, and the C3k2 idea
comes from them. Only the **16 fresh tables, folds 0–1 (32 units)**, decide. The 58 design tables on fold 1 are run
and reported as selection evidence, not as decision evidence.

## 1. Guard (fitted on probe data only)

- **Probe** (`tools/research/probe_cpu_kumo_memory.py`, to write). Synthetic data only, no design or fresh table.
  - Grid: rows {1k, 2k, 5k, 10k, 20k} × columns {10, 50, 150, 300} × context rows {500, 1k, 2k, 4k}; binary, multiclass
    (10 classes) and regression targets.
  - For each point, the Kumo CPU lane runs alone in a scope with an 8 GiB cap and OOMPolicy=continue, recording lane
    wall seconds and the scope's `memory.peak`.
  - C0's main process runs on the same synthetic grid, recording its `memory.peak` (main growth model).
  - Cost about 1.5–2 h, serial.
- **Models.** Lane seconds = a + b·ctx²·(cols/10)^e and worker peak = c + d·ctx·cols, both fitted by least squares on
  the probe. Main peak = fitted on C0's probe peaks against rows × cols. Coefficients are frozen in the registration.
- **Rule at lane start.**
  - Budget B = min(cell cap, 60% of MemAvailable at the core's start ÷ concurrent lanes).
  - Projected cell peak = max(main RSS now, projected main peak) + projected worker peak.
  - Choose the largest context in {4000, 3000, 2000, 1500, 1000, 500} (capped by the training rows) with projected
    cell peak ≤ 0.9·B **and** projected lane seconds × 2.5 (contention, as C3k) ≤ 0.9·0.6·budget. If none fits, skip
    the lane.
  - The guard records the chosen context or "skipped" per cell.
- **Dead worker.** `collect` returns as soon as the worker has exited and its queue is empty. This is general and
  applies to the GPU lane too; the product lane `backend/vixana_engine/lanes/gpu.py` gets the same fix in the app work.
- **Viability check before registration.** If the probe shows the worker's base peak (smallest context) plus the
  median main peak exceeds 0.9 × the per-lane budget, C3k2 cannot fire on most tables. Stop and report: CPU stays V5.7.1.

## 2. Machine setting

- 2 lanes, CPUs (1,5) (2,6), **5 GiB cap per cell** (per-lane budget = 5 GiB), OOMPolicy=continue with the kill record.
- Start gate: 2 × 5 + 1 = 11 GiB available. The alternative, 6 GiB cells, needs 13 GiB: the owner would have to free
  about 3 GiB more than the usual 10 GiB.
- Per cell: gate cap + 1 GiB, disk ≥ 15 GB, AC power, no powersave profile, code identity, global-OOM stop.
- Owner on compute, in his words: "we can make give it more compute if it's better than v5.7.1". Read as more memory
  only. AutoGluon had 6 or 8 GiB in v2.

## 3. Cells and cost

- Fresh: 16 tables × folds 0–1 × 2 arms = 64 cells.
- Design fold 1: 58 × 2 = 116 cells.
- Total 180 cells in 2 lanes, about 7–8 h.

## 4. Keep rule (on the 32 fresh units; the design units are reported the same way, separately)

- Non-tied median > 0.
- Wins ≥ 2 × losses.
- Worst-task limit: a unit fails if relative < −1% (−3% below 1,000 rows) **and** the absolute difference is beyond
  the floor (AUC 0.002, log loss 0.005, MAE 0.5% of the target s.d.; by convention, not from pendigits or white_wine).
  A unit also fails at relative < −10% whatever the floor. Reported both ways.
- 0 failures.
- Non-tied medians ≥ 0 within classification, regression and M+L.
- **Main-process kill = loss:** any C3k2 cell with oom_kill ≥ 1 whose victim is the main process counts as a loss for
  that unit at −10%, with no rerun. A worker-only kill with a score is reported and kept.
- **Firing:** the lane runs (not skipped, member delivered) on ≥ 15 of the 74 units (58 + 16 tables). Otherwise C3k2 is
  "untested for lack of firing", not kept.
- Reported:
  - the units where the guard shrank or skipped, with the context chosen;
  - the 9 B1b-type units as their own row;
  - lane weight per unit.

## 5. Time rule

The time rule is not judged in lanes. If C3k2 is kept, a serial wall-time check runs on the ten tables whose C0 wall is
nearest 360 s. It uses the v2 rule: max cell ≤ 360 s, median ≤ 315 s. B1b showed +47–77 s when the lane fires, and
V5.7.1 already failed v2 by 1.3 s (361 s). The guard's 0.9·0.6·budget lane share must hold the wall time. A fail
stops the CPU claim.

## 6. Honest expectation and the minimum gain for a sealed CPU run

- On wide tables the guard skips the lane, so C3k2 = C0 there. The gain is bounded by the narrow regression and
  multiclass tables, where B1 C3k gained (regression +3.5%, multiclass +4.2%, non-tied).
- Where the CPU line lost in v2 (M stratum, sealed, used here only to size the target, not to tune):
  - vs AutoGluon best_quality: 5–5. The smallest V5.7.1 loss is mauna-loa −2.6% (MAE), then 1000-Cameras −5%.
    One flip passes M.
  - vs AutoGluon extreme: 3–7. The two smallest losses are Skin_Cancer −0.01% AUC and 1000-Cameras −8%. Two flips are
    needed, one of them ≥ 8%.
- **Minimum to justify a sealed CPU run:**
  - C3k2 kept on the fresh units;
  - a non-tied median gain ≥ +3% on regression units in the M band (enough to flip the smallest v2 M loss against
    best_quality);
  - the serial time rule passes.
- Expected reach: at best "beats AutoGluon best_quality on CPU". Against extreme, a ≥ 8% flip on a regression table
  is unlikely at Kumo-small CPU context sizes (G-final reaches it on the GPU with larger contexts).
- If the minimum is not met: stop and report to the owner that the CPU engine stays V5.7.1.

## 7. Order

1. Probe, then fit and freeze the guard, then the viability check (stop here if it fails).
2. C3k2 code (backend lane + dead-worker return), then a smoke test on 3 design tables.
3. Registration: code identity and analysis script with sha. Reviewer review, then owner approval.
4. Run, then the analysis, then the time check if kept.
