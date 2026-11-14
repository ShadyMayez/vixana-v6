# vs_autogluon_v1 — the evidence plan (draft for owner approval, 2026-11-03)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Goal (owner): enough evidence, from every angle, to claim Vixana beats
AutoGluon 1.6.3 — unseen data, small and heavy tasks, CPU and GPU, short and long budgets — or to find exactly where
it does not. Nothing here is run until the owner approves; every task list and analysis rule is fixed before the
first run.

## Systems (all frozen before any run)

| Name | Hardware | What |
|---|---|---|
| Vixana G1 | GPU + CPU | V5.7.1 core + Kumo (frozen after the fast-Kumo dev test) |
| Vixana V5.7.1 | CPU only | `core_v5_7_1_freeze.json` |
| AutoGluon 1.6.3 best_quality | CPU only | its strongest CPU preset |
| AutoGluon 1.6.3 extreme_quality | GPU + CPU | its GPU foundation-model preset |
| AutoGluon 1.6.3 best_quality + GPU | GPU + CPU | best_quality with `num_gpus=1` (its GBM/NN on GPU) |

Optional, for "best in the market": FLAML 2.7.0, H2O 3.46, LightAutoML 0.4.2, mljar 1.3.2 on the CPU tier (already
installed).

## The angles (tiers)

| Tier | Question | Tasks | Folds | Budget, resources | Systems |
|---|---|---|---|---|---|
| **A. Unseen main** | Who wins on new data? | ~70 unseen: the 17 untouched `gpu_unseen_v1` tasks + ~53 newly selected | 3 | 5 min, 2 CPUs, GPU | all five |
| **B. Small data** | Who wins under 1,000 rows? | the Tier A tasks under 1,000 rows (target ≥ 20) + 50/200-row cuts of Tier A tasks | 3 | 1 min and 5 min | all five |
| **C. Heavy data** | Who wins on big tables? | ~10 unseen tasks, 50k–500k rows (fits 15 GB RAM) | 1 | 30 min, 6 CPUs, GPU | G1, V5.7.1, AG best, AG extreme |
| **D. Long budget** | Does AutoGluon catch up with more time? | 20 Tier A tasks (seeded draw) | 1 | 1 h, 6 CPUs, GPU | G1, AG best, AG extreme |
| **E. Earlier benchmarks, GPU** | Does G1 also win where V5.7 was tested? | amlb_unseen_v1 (31) + BeyondArena (23) | 3 | as run before (5 min, 2 CPUs) + GPU | G1, AG extreme (AG best and V5.7 results already exist) |

"Unseen": not in any earlier corpus or benchmark (corpus_v1, dev_v1, B0, corpus_fe_v1, BeyondArena, amlb_unseen_v1,
gpu_unseen_v1's used 12, small_dev), by OpenML id and name. New sources for Tier A/C: OpenML suites and PMLB,
filtered by the same rule; the list is written by a script before any run, with every exclusion and its reason.

## Analysis (fixed before running)

- Per task: mean over folds. A failed run gets the other system's score worsened by 10% and counts as a failure.
- **Primary:** G1 vs AutoGluon best_quality and G1 vs AutoGluon extreme on Tier A, using:
  - tasks won/lost/tied;
  - median relative difference with a bootstrap 95% interval;
  - Wilcoxon signed-rank test.
- **All systems:** average rank, Friedman test, Nemenyi critical difference.
- **Strata, reported separately:**
  - task type: binary, multiclass, regression;
  - rows: <1k, 1k–20k, >20k;
  - features: ≤20, >20;
  - categorical share, missing values;
  - metric type.
- **Secondary metrics:** accuracy and RMSE. **Cost:** time, and failures per system.

**Claim rules:**
- **"Vixana beats AutoGluon":** Tier A primary passes (more tasks won, positive median, p < 0.05), and no tier or stratum where AutoGluon is significantly better.
- **"Best in the market":** additionally, first in average rank among all systems on Tier A.
- Anything weaker is reported as what it is.

## Cost on this machine (GTX 1650 4 GB, 8 CPUs, 15 GB)

GPU systems run one at a time; CPU systems run in parallel on the other cores.

| Tier | Machine time |
|---|---|
| A (all five systems) | ~45 h |
| B | ~8 h |
| C | ~20 h |
| D | ~20 h |
| E | ~14 h |
| **Total** | **~4–5 days** |

Tiers can be run in order A → E → B → C → D, with a report and email after each tier.

## What this cannot show

- One machine with a 4 GB GPU: AutoGluon extreme is built for 24 GB+ GPUs, so the GPU tier is "on this hardware".
- No third-party run. The strongest outside evidence later would be a TabArena leaderboard submission and the
  official AMLB 1 h / 8 CPU protocol (both use datasets we developed on, so they test protocol, not unseen data).
