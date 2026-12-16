# v2_fair_v1 — registration (written before any counted cell, 2026-12-03)

Why: an external review of the paper (major revision, 23 comments) found the v2 comparison unfair and its statistics weak.
This study gives every system the same budget and rule, adds the missing baselines and a clean ablation, and adds folds
and seeds. It runs on the v2 tables, which are already spent as a fresh test (they were read in November). So this study is
a **re-evaluation of frozen engines under fairer rules**, not a new held-out test, and the paper must say so.

## 1. What is fixed

- Engines: G-final and V5.7.1, backend tree `2d1d719d` (v2 code record `fb50604`), unchanged. No engine change is made or
  tested here.
- Harness, tables (30, sealed draw + fill), splits (seed 20261111; S: 5-fold, M and L: 10-fold), 2 CPU threads, GTX 1650
  4 GB, memory caps 6 GiB (S, M) / 8 GiB (L), memory and GPU gates, independent scorer: as v2.
- Budget B = 300 s for every arm. Every system is called with B.
- Cells run one at a time (no parallel cells). A cell starts only when the gates pass: GPU free, at least 9 GiB of memory
  available. Nothing else may use the GPU while the study runs.

## 2. Arms and review items

| Arm | What changes from v2 | Review items |
|---|---|---|
| `vixana_g1_2@tb` | G-final with internal limit T = B (`soft_budget_factor` 1.2 -> 1.0) | R7, R9 |
| `vixana_core_v5_7_1@tb` | V5.7.1 with T = B | R7, R9 |
| `vixana_g1_2@tb_icl` | `@tb` plus the CPU TabICLv2 blend on. It equals V5.7.1@tb plus the GPU lane | R14 |
| `kumo_only` | Kumo-Tabular alone: Vixana's preparation, the lane's model and context settings, whole budget, no CPU learners | R15, R20 |
| `kumo_only@full` | Kumo-Tabular alone without the lane's caps: every training row as context, every column kept; only the out-of-memory step-down and the budget deadline remain | R15 (round-1 review) |
| `vixana_core_v5_7_1@tb_noicl` | V5.7.1@tb without the CPU TabICLv2 blend: an FM-free CPU pipeline | R15 (round-1 review) |
| `autogluon163gpu@cap12` | AutoGluon extreme, unchanged options, 12 GiB cap, on the 5 tables where it failed in v2 (42821, 45913, 46026, 46288, 47287) | R13 |
| `vixana_g1_2@tb_cap12` | G-final@tb at the same 12 GiB cap on the same 5 tables | R13, R17 |
| six comparators | unchanged, on folds 3 and 4 | R12 |

## 3. Phases (in this order)

- p1: folds 0-2, the six new arms (540 cells).
- p3: `autogluon163gpu@cap12` and `vixana_g1_2@tb_cap12`, the 5 tables, folds 0-4 (50 cells).
- p2: folds 3-4, the six new arms and the six comparators (720 cells). With v2's folds 0-2, every main system then has
  5 outer folds per table. M and L tables have a 10-fold outer split; folds 0-4 are run, for compute.
- p4: seed replicates 1 and 2, fold 0, `vixana_g1_2@tb`, `vixana_core_v5_7_1@tb` and `autogluon163@raw` (180 cells).

Disclosure: the comparators' folds 0-2 are the v2 runs (November 2026, same harness and code); their folds 3-4 and all
new arms run in this study. These rules were written after the v2 results on folds 0-2 were known, and before any run of
this study.

Amendment 1 (2026-12-03, before any counted cell, after the first internal review round): added `kumo_only@full`,
`vixana_core_v5_7_1@tb_noicl`, `vixana_g1_2@tb_cap12`, and V5.7.1@tb in the seed replicates. Friedman/Nemenyi is run
within each hardware class (CPU: V5.7.1@tb, V5.7.1@tb_noicl, AutoGluon best, FLAML, H2O, LightAutoML, MLJAR; GPU:
G-final@tb, AutoGluon extreme, kumo_only, kumo_only@full), complete case and failure-ranked-last. Holm family: every pair
in the paper's main results table plus the ablation and FM pairs; the paper states its size m.

## 4. One rule for every system (R9, R10, R17)

- Time: no system gets a different limit. Primary analysis: no time rule (every finished run keeps its score). Secondary:
  the same rule for every system: a run over 1.2 B is a failure. Each system's runs over B and over 1.2 B are reported.
- Failures (error, memory kill, machine-limited, time rule): the same rule for every system, Vixana included.
  Primary: complete-case (a table enters a pair only if both systems scored every fold; both-failed folds are dropped).
  Sensitivity: imputation of the other system's score worsened by 0%, 5%, 10%, 20%, and failure-ranked-last for ranks.
  A table whose result changes sign between policies is listed.

## 5. Statistics (R11, R12, R16, R18)

- Per table: mean over the folds that pair; relative difference, positive when the first system is better.
- Practical equivalence: |d| <= 0.1% is a tie (0.5% reported too); the 1e-12 rule is dropped.
- Per pair: wins/losses/ties, median d with a 95% bootstrap CI over tables (10,000 resamples, seed 20261203), two-sided
  Wilcoxon signed-rank; Holm over **all** pairs of the study (both Vixana configurations against every other arm).
- Variance: per-table SD of d over folds; seed SD from p4.
- Ranks: Friedman test over all systems on complete-case tables, then the Nemenyi critical difference (alpha 0.05).
  A CD bar is drawn only from this test.

## 6. Claims the paper may make, decided by these rules

- "A is more accurate than B at equal budget" only if, on 5 folds and under the primary policy, Holm p < 0.05, the
  bootstrap CI of the median excludes 0, wins > losses at the 0.1% margin, and the sign holds under every failure policy
  in §4.
- Hardware classes are compared separately. CPU class: V5.7.1@tb against AutoGluon best, FLAML, H2O, LightAutoML, MLJAR.
  GPU class: G-final@tb against AutoGluon extreme (with the cap12 sensitivity) and against Kumo-Tabular alone. A
  GPU-against-CPU comparison may be reported, labelled as such, never as a headline without the hardware stated.
- What the AutoML system adds over the foundation model is the pair G-final@tb vs kumo_only. If it does not pass §6,
  the paper says the FM explains the result and the system's contribution is robustness/coverage only as far as shown.
- Ablation: V5.7.1@tb vs @tb_icl isolates the GPU lane; @tb_icl vs @tb isolates the TabICLv2 blend.
- Leakage sensitivity (R6, R19): every claim is also reported without the two formula-target tables (46723: target is
  the exact sum of three features; 46772: rent = rentsqm x area) and without the three tables with a row-identifier
  column correlated with the target (1115 `ID`, 40601 `row_id`, 46630 `lesion_id`). A claim that does not hold without
  them is reported as dependent on them.
- Contamination (R22): Kumo-Tabular is pretrained on synthetic tables only (NVIDIA blog, 2026-09-29); none of the 30
  tables is in TabArena-v0.1 or BeyondArena. Residual risk (model selection on real benchmarks, unstated) is a stated
  limitation.

## 7. What this study cannot do

- It cannot give a fresh held-out result: the v2 tables were seen. Any claim is "on these 30 tables under these rules".
- It does not test AutoGluon with Kumo-Tabular inside, nor GPU baselines on a larger card.
- One laptop, one GPU model, B = 300 s only (60 s and 1 h results stay the earlier T = 1.2 B runs, labelled as such).
