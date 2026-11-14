# Local GPU comparison gpu_local_v1 — pre-registration (2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written before any system ran on these tasks.

## Why local

Owner, 2026-11-03: no money or setup for a rented GPU; run G1 and AutoGluon on the development machine, one after
the other so each gets the whole GPU, with fewer tasks and a shorter budget because this is the development phase.
This replaces the rented-GPU run of `gpu_tier_g1_plan.md` (M4) for now; `gpu_unseen_v1` stays the full list.

## Data

`gpu_local_v1.json`: a seeded draw (seed 20261103) from `gpu_unseen_v1.json` of 6 binary, 3 multiclass and 3
regression tasks among those with at most 20,000 rows and 150 features (22 eligible), fold 0 of the seeded 10-fold
split. The rule was fixed before the draw; the draw was made before any run. The other 17 `gpu_unseen_v1` tasks
are not touched and stay unseen.

Tasks: monks-problems-1, monks-problems-2, irish, eeg-eye-state, SpeedDating, eye_movements (binary, ROC AUC with
the minority class positive); synthetic_control, gas-drift, LED-display-domain-7digit (multiclass, log loss);
analcatdata_supreme, visualizing_soil, Ailerons (regression, MAE).

## Systems and resources

- **Vixana G1**: frozen from the `g1_dev_v1` ablation on development data only (`core_g1_freeze.json`).
- **AutoGluon 1.6.3**, `presets="extreme_quality"` (its GPU foundation-model portfolio: TabICL, TabDPT, Nori,
  RealMLP, GBMs), `num_gpus=1`, `dynamic_stacking=False`, venv `artifacts/venvs/autogluon163gpu` (torch 2.13.0
  cu126).

Both: GTX 1650 4 GB, the same 6 CPUs, the same memory cap, 300 s budget, no network (weights cached beforehand),
1,800 s hard wall. **One system at a time**: all G1 cells, then all AutoGluon cells, never both on the GPU together.

## Analysis (fixed now)

Per task: G1 vs AutoGluon on fold 0. A failed cell takes the other system's score worsened by 10% and is counted
as a failure. Reported: tasks won/lost, median relative difference (positive = G1 better), Wilcoxon signed-rank
p-value, by task type, failures, wall times. "G1 beats AutoGluon here" needs more tasks won and a positive median.
With 12 tasks and one fold this is a development signal, not a paper claim; the paper claim needs `gpu_unseen_v1`.

## If G1 loses

The losing pattern is studied on development data only (dev_v1), never on these tasks; a changed G1 is then
checked on tasks from the 17 untouched ones, drawn by the same rule.

## Known limitations

12 tasks, 1 fold, 5 minutes, 4 GB GPU (AutoGluon and G1 may both drop foundation models that do not fit or finish),
6 CPUs; research only.

## Amendment 1 (2026-11-03 15:40, before any run on these tasks)

- **G1 frozen** (`core_g1_freeze.json`): Kumo-Tabular is the only GPU member (owner decision after `g1_dev_v1`:
  Kumo-only beat GPU-off on 20 of 26 dev cells, p<0.001, and tied with all three FMs). Options key `vixana_g1` in
  `gpu_local_options.json`.
- **Resources:** 2 CPUs (cores 0-1) and 8 GiB for both systems instead of 6 CPUs, because cores 2-7 run the
  small-data development check (V5.7.1) at the same time. Same for G1 and AutoGluon; still one system at a time on
  the GPU.
- All 12 tasks have at least 450 training rows, so V5.7.1's small-data guard (below 400 rows) would not change G1
  here.

## Amendment 2 (2026-11-03 17:10, AFTER the G1 vs AutoGluon extreme scores were seen) — post-hoc, labelled

The pre-registered result stands as run. The AutoGluon logs show its `extreme_quality` preset spent most of the
300 s on GPU foundation models that did not fit or finish on the 4 GB card with 2 CPUs, then cut its gradient
boosting short (and trained no model at all on eeg-eye-state). To check that G1's lead is not only that, two
**post-hoc** systems run on the same 12 cells, CPU only, 2 CPUs, 8 GiB, 300 s: **AutoGluon 1.6.3 `best_quality`**
(its CPU portfolio, as in every earlier CPU study) and **Vixana Core V5.7.1**. They are reported separately and
marked post-hoc; nothing about G1 is changed by them.
