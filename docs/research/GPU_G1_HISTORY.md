# Vixana GPU tier (G1) — development history (2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. The GPU tier only; the CPU core is in `CPU_CORE_HISTORY_V5_5_TO_V5_7_1.md`.
Every number has its own tables in `G1_V5_7_1_RESULTS.md`, which `tools/research/g1_report.py` generates from the
receipts. Nothing here is committed to Git.

## Goal and constraints (owner)

**Goal:** a GPU tier that beats AutoGluon 1.6.3 on unseen data, using only fully open models that are free for
commercial use. No TabPFN.

**How:**
- Development runs on this machine's GTX 1650 (4 GB, Turing), in a separate venv `artifacts/venvs/gpu`
  (torch 2.13.0 cu126). The CPU benchmark environment is never touched.
- No rented GPU. The owner had no budget, so every comparison runs locally, one GPU system at a time.

## Timeline

| Step | What | Result |
|---|---|---|
| Smoke test (`GPU_SMOKE_V1.md`) | Kumo-Tabular S/M/L (OpenMDW-1.1), TabICLv2 (BSD-3), TabDPT 1.3 (Apache-2.0), Nori-30M (Apache-2.0) on toy data | All load from local checkpoints; best FM beats LightGBM on every table; Nori OOM on 10k rows |
| Plan (`gpu_tier_g1_plan.md`) | G1 = V5.7 core unchanged + a GPU lane | Owner approved; autonomous loop |
| M1 adapters (`backend/automl/v6/research_gpu_lane.py`) | OOF on the core's folds + full-context test predictions | See M1 table below |
| M2 G1 core (`research_core_g1_*.py`) | Lane started after the folds, collected before stacking (at 60% of the budget) | GPU off = V5.7 exactly (difference 0.0, 3 task types) |
| M2 ablation `g1_dev_v1` | 13 dev datasets × 2 folds, 600 s | Kumo-only 20/6 vs GPU-off (p < 0.001); all three FMs 19/7 (p = 0.003); tie between them (11/15) |
| Freeze G1 (`core_g1_freeze.json`) | Owner chose **Kumo-only** | Frozen 11-03 15:40 |
| `gpu_local_v1` | 12 unseen tasks, fold 0, 300 s, 2 CPUs | Pre-registered: **G1 9/0/3 vs AutoGluon extreme** (p = 0.004). Post-hoc: **8/1/3 vs AutoGluon best_quality** (p = 0.02) |
| Fast versions `g1_dev_fast` | 150 s budget; GPU-lite (Kumo + one LightGBM) | Stopped after 23 cells for vs_autogluon_v1; small datasets finish early, so 150 s ≈ 600 s there |
| **G1.1** (`core_g1_1_freeze.json`) | G1 + V5.7.1's small-data guard (same rule) | Frozen 11-03 before vs_autogluon_v1 |
| **vs_autogluon_v1** | 70 unseen tasks, stages S→M→L→XL, gates | **Stage S (20 tasks, 100–1k rows) PASS:** G1.1 vs AutoGluon best_quality 15/3/2 (+2.26%, p = 0.0005); vs extreme_quality 11/7/2 (+0.18%, p = 0.060). M running (`VS_AUTOGLUON_LOG.md`) |

## How G1 works

1. V5.7's preparation and routing, unchanged.
2. After the CV folds are made, a **spawned worker process** runs the GPU foundation models on the same folds:
   - out-of-fold predictions, with the other folds as context;
   - test predictions, with all training rows as context.

   CUDA is never touched in the core process.
3. **Kumo-Tabular** size is chosen by GPU memory:

   | GPU memory | Kumo size | Context rows |
   |---|---|---|
   | < 6 GB | small | 8,000 |
   | < 16 GB | medium | 20,000 |
   | otherwise | large | 50,000 |

   Further limits:
   - features above 300 are cut by LightGBM gain;
   - predictions are made 500 rows at a time (Turing has no memory-efficient attention);
   - on out-of-memory, the context is halved, down to 500 rows.
4. At 60% of the budget, the lane's finished members join the core as completed candidates:
   - stacking inputs, the Caruana ensemble and the temperature;
   - never refit and never repeat-CV'd.

   A member that hasn't finished is dropped.
5. **Regression output follows the metric:** median for MAE, mean otherwise.

## M1 — single models on development tables (GTX 1650)

Score: out-of-fold / test where both were measured.

| Dataset (metric) | LightGBM | Kumo small | TabICL | TabDPT | Nori |
|---|---|---|---|---|---|
| cmc (log loss) | 1.09 / 1.07 | 0.89 / 0.87 | 0.89 / 0.88 | 0.89 / 0.87 | – |
| vowel, 11 classes (log loss) | 0.29 / 0.25 | 0.008 / 0.0002 | 0.013 | 0.0096 | – |
| satimage (log loss) | 0.31 / 0.29 | 0.159 / 0.153 (51 s) | 0.161 / 0.149 (99 s) | 0.176 (109 s) | – |
| superconductivity (MAE) | 6.51 | 5.01 (160 s) | 5.44 (346 s) | 5.65 (717 s) | OOM |
| kc1 (AUC) | 0.795 / 0.752 | 0.863 | 0.860 | 0.868 | – |

Letter (26 classes, 16k rows) did not finish in 1,800 s on the 4 GB card.

## Bugs found and fixed

| Problem | Fix |
|---|---|
| CUDA context created in the core process | GPU memory is read inside the worker |
| Mean predictions used for MAE | Metric-aware median (TabDPT MAE 8.34 → 7.13, Nori 8.28 → 7.15) |
| LightGBM rejected ':' in stacked column names (`gpu~kumo:small`) | Names use '_'; the affected cell was set aside and re-run |
| One GPU-off dev cell starved by my own unpinned GPU test | Set aside and re-run |
| 15 stale mljar processes from an old run held 1.3 GB RAM | Killed by PID |
| AutoGluon GPU venv install timed out twice | Two-step install (torch, then AutoGluon); weights pre-cached for offline runs |
| vs_autogluon_v1 Stage S started before the task data was built | Built, restarted; no cell lost |

## Honest limits so far

- **Hardware:** one 4 GB GPU. AutoGluon extreme is built for 24 GB+ GPUs: on this machine its foundation models
  often run out of time, and its own best_quality preset beat it 8–1.
- **Sample size:** `gpu_local_v1` is 12 tasks and one fold. The claim needs vs_autogluon_v1.
- **What makes the difference:** Kumo is what puts Vixana ahead. On CPU alone (V5.7.1), Vixana and AutoGluon
  best_quality were about even on those 12 tasks.
