# vs_autogluon_v1 — pre-registration (2026-11-03, before any run)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Owner approval 2026-11-03 of `vs_autogluon_v1_plan.md`, with two conditions:

1. Run in stages from the smallest datasets to the biggest.
2. Stop and fix whenever AutoGluon wins a stage, rather than spending machine time for nothing. Do not run the
   same datasets again.

Document everything from now on (`VS_AUTOGLUON_LOG.md`).

## Tasks

`vs_autogluon_v1.json`: 70 OpenML tasks drawn by `python3 -m tools.research.vs_ag select` (seed 20261104) before
any run. Rules:

- **Pool:** all 7,095 active OpenML datasets.
- **Unseen:** a dataset is dropped if any earlier Vixana corpus or benchmark used its id or name (1,997 dropped,
  name containment included). All 29 `gpu_unseen_v1` tasks count as used.
- **One per family:** one dataset per name family and per rows × features shape, which drops copies under
  another name.
- **Dropped names:** benchmark subsamples and names with a `test` token.
- **Size and target rules:**
  - 2–500 features and at most 20M cells;
  - classification: 2–30 classes, at least 20 rows in the smallest class;
  - regression: a numeric target with more than 20 distinct values;
  - a single default target and a parquet file.
- **Draft 0:** the first draw (no run) let in copies and 0/1 targets as regression. It was replaced by these
  rules and kept in the scratchpad.

| Stage | Rows | Tasks (binary / multiclass / regression) | Split | Budget |
|---|---|---|---|---|
| S | 100–1,000 | 20 (8 / 6 / 6) | seeded 5-fold, folds 0–2 | 300 s |
| M | 1,000–10,000 | 20 (8 / 6 / 6) | seeded 10-fold, folds 0–2 | 300 s |
| L | 10,000–100,000 | 20 (8 / 6 / 6) | seeded 10-fold, folds 0–2 | 300 s |
| XL | 100,000–500,000 | 10 (4 / 3 / 3) | seeded 10-fold, fold 0 | 1,800 s |

Within a stage, tasks run smallest table first.

**Reserve:** the 17 untouched `gpu_unseen_v1` tasks are kept for checking any fix. They are never used for
choosing one.

## Systems (`vs_autogluon_options.json`)

| Key | System | Hardware |
|---|---|---|
| `vixana_g1_1` | **Vixana G1.1** = frozen G1 (Kumo; `core_g1_freeze.json`) + V5.7.1's small-data guard (same rule, same code path as `run_vixana_core_v5_7_1`) | GPU lane |
| `vixana_core_v5_7_1` | **Vixana V5.7.1** (`core_v5_7_1_freeze.json`) | CPU |
| `autogluon163` | **AutoGluon 1.6.3 best_quality**, `dynamic_stacking=False` | CPU |
| `autogluon163gpu` | **AutoGluon 1.6.3 extreme_quality**, `num_gpus=1`, `dynamic_stacking=False` | GPU lane |

**Resources:**

- Every run: 2 CPUs, no network (model weights cached), 1,800 s hard wall (XL: 3,600 s).
- Memory: 6 GiB in S/M, 8 GiB in L, 12 GiB in XL.
- The GPU lane (cores 0–1, GTX 1650 4 GB) runs G1.1, then AutoGluon extreme, never both at once.
- The CPU systems run at the same time on cores 2–3 and 4–5.
- Seeds: as in every earlier study (the slot rule; Vixana systems share V5.7's slot seeds).

## Gate after each stage (`python3 -m tools.research.vs_ag gate --stage <S|M|L|XL>`)

**Per task:** the mean over its folds. A failed run takes the other system's score worsened by 10% and counts as
a failure.

**Three pairs:**

- G1.1 vs AutoGluon best_quality;
- G1.1 vs AutoGluon extreme_quality;
- V5.7.1 vs AutoGluon best_quality.

A pair **passes** when Vixana wins more tasks than AutoGluon and the median relative difference is positive.
Wilcoxon p is reported, but it is not part of the gate.

**If a pair fails, that line stops before the next stage:**

1. Diagnose on development data. The failing stage's tasks may be inspected, and they count as seen from then on.
2. Build a fixed version and freeze it.
3. Check the fix on reserve tasks, never on the failing ones.
4. Continue with the next stage using the fixed version. Stages already run are not re-run.

A line that passes keeps running.

## Final analysis (after the last stage)

All tasks together and by stage:

- won, lost and tied, with the median, mean and bootstrap 95% interval;
- Wilcoxon test, failures and wall times;
- average rank of the four systems with the Friedman test;
- the same split by task type, by number of features, and by missing values or categorical columns.

**Claims:**

- **"Vixana beats AutoGluon 1.6.3":** every stage gate passes, and the overall Wilcoxon p < 0.05.
- **"First"** additionally needs the best average rank.

## Limits

One machine with a 4 GB GPU; AutoGluon extreme is built for large GPUs. 2 CPUs and 5 minutes per run, except XL.
These are OpenML datasets of mixed quality: no curation beyond the rules above.

## Amendment 1 (2026-11-04, owner, after Stage S and before any Stage M result was looked at)

**Loss review after every stage, even when the gate passes.** After each stage's gate:

1. `python3 -m tools.research.vs_ag_losses --stage <X>` lists every task AutoGluon won in any pair, with per-fold
   scores, budget use and both systems' final ensembles. The diagnosis goes into
   `vs_autogluon_v1_losses_<X>.md`.
2. Each cause found gets a fix built and chosen on **development data only**, then frozen as a new version (V5.7.2,
   G1.2, …) and checked on the reserve. The stage's tasks count as seen from the review on and never choose or check
   a fix.
3. The next stage runs with the fixed version. A stage that has started keeps the version it started with. Stages
   already run are not re-run.

**Reporting.** The gates and the final analysis name the version that ran each stage. A "Vixana beats AutoGluon"
claim over several stages is a claim about the Vixana line (each stage's version, all pre-registered before that
stage), and is reported per version as well.

## Amendment 2 (2026-11-04, owner)

"when you develop test on the datasets that we lost on against autogluon not all of it … get the datasets that we
lost and try the new arch after you fix it on it and so on if it pass we continue … not all of the losses like
part … to save time."

**Loss re-check before going on.** A fixed version is re-run on part of the tasks the stage lost, with the same
folds and seeds (`vs_ag run --tasks … --label vs_autogluon_v1_recheck`). It is compared with AutoGluon's stored runs
on those tasks (`vs_ag recheck`). It must win more of them than it loses, with a positive median, before the line
goes on with it.

- **Post-hoc:** these tasks were seen and set the fix's target, so a re-check win is a repair check, not unseen
  evidence. It is reported separately and never enters a stage gate or the final analysis. The unseen evidence
  stays the next stage, which is run once with the fixed version.
- **No broad runs:** development-data runs are kept to what a diagnosis needs, to save time.

## Amendment 3 (2026-11-04, owner, before any Stage L run)

Owner: "Start Stage L". Stage L runs with **G1.2** (GPU lane, `core_g1_2_freeze.json`: G1.1 + network fix + Kumo
row guard + lane TabICLv2 below 1,000 rows) and **V5.7.3** (CPU, `core_v5_7_3_freeze.json`: V5.7.1 + CPU TabICL
out-of-fold below 1,000 rows), although the Amendment 2 re-checks left heart-c and disclosure (Stage S) lost. The
pairs are G1.2 vs AutoGluon best and extreme, V5.7.3 vs AutoGluon best (`vs_ag.VERSIONS`). Same lane layout as
Stage M (GPU lane cores 0-1: G1.2 then AutoGluon extreme; V5.7.3 cores 2-3; AutoGluon best cores 4-5 and 6-7 with
per-task claims), 8 GiB memory cap per run, 300 s budget.

## Amendment 4 (2026-11-04, owner, before any final-evaluation run)

Owner, answering "Should AutoGluon get raw text and date columns in the final evaluation?": "Yes, add that run".
Text agreed with the reviewer session.

1. **Scope**: the final evaluation only (the 17 untouched gpu_unseen_v1 reserve tasks, folds 0-2, plus the 10 XL
   tasks). Stages S/M/L are not re-run.
2. **Arms**: `autogluon163` and `autogluon163gpu` are each also run with `ag_raw_strings: true` (same presets, budget
   — 300 s, XL 1,800 s — hardware, lanes and seeds). Nominal columns then reach AutoGluon as the raw strings, so its
   own text and date feature generators see them (`systems.run_autogluon`). The original category arms are kept.
3. **Primary reference**: Vixana is compared with the raw-strings AutoGluon arms only (one arm fixed in advance;
   never the better AutoGluon arm per task). The per-pair rule and the "beats" rule are computed against them. The
   category arms are reported second, for continuity with S/M/L; if a category-arm result contradicts the raw-arm
   result for any pair (pass vs fail), the headline says so next to the claim.
   **AutoGluon extreme**: the protocol score (a failed run takes Vixana's score worsened by 10%) stays the gate. A
   claim "beats AutoGluon extreme" is made only if Vixana also passes the per-pair rule on the tasks extreme
   completed, with at least 8 such tasks. Failure counts are reported per arm (raw and category) with their causes
   ("Best model: None", out of memory, time).
4. **Report**: tasks where AutoGluon's own feature metadata (`config.special_features`) shows text or datetime types,
   with AutoGluon's raw-vs-category difference on each.
5. **Cost**: about 4.5 h (best, ≈ 2.3 h on two CPU lanes) + 4.3 h (extreme, GPU lane) on the reserve and about
   5.1 h + 5.1 h on XL: about +9-10 h of wall time, bounded by the GPU lane. The full runs are the default.
6. **Not approved** (owner's call only): a post-hoc, labelled raw-strings check of S/M/L tables with text or date
   columns.
7. **Copy audit of the final-evaluation tasks (blocking)**: before any final-evaluation run, the strengthened check
   (`gen_suite._copy_of`) plus a manual source/creator review over the 17 reserve and 10 XL tasks, against everything
   seen (dev suite, corpora, S/M/L, and gen_v1 / gen_v2 / gen_xl with their replacements, now development data). A
   hit is removed and recorded; reserve tasks are not replaced; XL follows vs_ag's own selection rule or is
   reported with fewer tasks. The output goes to the reviewer before any run.

## Amendment 5 (2026-11-04, reviewer ruling, before any XL or final-evaluation run)

**Rows with a missing target.** For any task, rows whose target is missing are dropped **after** the registered split
(`vs_ag.make_splits`), from the training part and from the test part separately, decided from the label only and the
same for every system. Dropping after the split keeps every other row in its registered fold (dropping first would
change n and reshuffle all folds). Per task and fold, the dropped counts are written to
`artifacts/research_runs/missing_targets/dev_<id>.json` (the shared harness writes receipts generically).

- S, M, L and the 17 reserve tasks have **0** missing targets: nothing already run changes.
- XL 43429 CERN-Electron-Collision-Data: 85 of 100,000 targets missing (none in the features). Fold 0: 75 dropped from
  training (89,925 left), 10 from test (scored on 9,990 rows). The task is kept (dropping it would be a post-hoc
  exclusion of one of 10 XL tables).
- Consistency with the finished dev-only checks: `sys_check` dropped after its split (same rule); the model-alone
  screens (`fix_study`, `gen_study`) dropped before their split. They are finished and not re-run; the final
  evaluation uses the after-split rule.
- Checks (reviewer): the exact harness predicate (None, float NaN or the string "nan") finds missing targets only in
  43429 across all 87 S/M/L/XL/reserve tasks, so no task has a real class named "nan". The gate script verifies, for
  every task with a sidecar and every system, that the scored test rows number the sidecar's test_rows and contain
  no dropped row (`vs_ag.missing_target_check`); a failing cell is a harness failure, not a system loss.
- Limitation: for classification, StratifiedKFold stratifies on the raw targets before the mask, so a missing
  classification target would be stratified on as a class (or a None target would crash the split). No registered
  task has one.

## Amendment 6 (2026-11-05 06:40, reviewer ruling, before the XL freeze and before any reserve data is scored)

**Metric and positive class of the final-evaluation reserve tasks.** `vs_autogluon_v1.json`'s
`reserve_for_fix_checks` lists ids only. The binding metric and positive class for the 14 reserve tasks are set here
by the same mechanical rule as S/M/L/XL:
- binary → roc_auc with positive "MINORITY";
- multiclass → log_loss;
- regression → mae.

They were assigned from the labels only (the target column read alone: class count and minority class, nothing else).
The rule matches what the source manifest `gpu_unseen_v1.json` already recorded for all 14 tasks (folds 0-2).

**Ties.** When the two binary classes have exactly equal counts, "MINORITY" names no class. The tie-break is the
sorted-last class label, which is probability column 1. This matches the registered harness convention and what
`vs_ag.specs`' `value_counts().index[-1]` gave on every tied task. AUC is symmetric under the choice, so no score
depends on it.
- Five reserve tasks are tied: 45035, 45038, 45039, 44125 and 1479.
- One already-run task is tied: Stage L 45037 BitcoinHeist_Ransomware (resolved "1", which is the sorted-last class). Nothing already run changes.

| did | name | group | metric | positive (resolved) | minority rows / n |
|---|---|---|---|---|---|
| 45035 | albert | binary | roc_auc | 1 (tie → sorted-last) | 29,126 / 58,252 |
| 45038 | road-safety | binary | roc_auc | 1 (tie → sorted-last) | 55,881 / 111,762 |
| 45039 | compas-two-years | binary | roc_auc | 1 (tie → sorted-last) | 2,483 / 4,966 |
| 44125 | MagicTelescope | binary | roc_auc | h (tie → sorted-last) | 6,688 / 13,376 |
| 470 | profb | binary | roc_auc | away | 224 / 672 |
| 23512 | higgs | binary | roc_auc | 0 | 46,223 / 98,050 |
| 24 | mushroom | binary | roc_auc | p | 3,916 / 8,124 |
| 312 | scene | binary | roc_auc | 1 | 431 / 2,407 |
| 1046 | mozilla4 | binary | roc_auc | 0 | 5,108 / 15,545 |
| 1479 | hill-valley | binary | roc_auc | 1 (tie → sorted-last) | 606 / 1,212 |
| 60 | waveform-5000 | multiclass (3) | log_loss | — | — |
| 23380 | cjs | multiclass (6) | log_loss | — | — |
| 45043 | seattlecrime6 | regression | mae | — | — |
| 44145 | sulfur | regression | mae | — | — |

**Earlier scoring.** None of the 14 has ever been run or scored on any metric: there is no run directory in
`artifacts/research_runs`, and fix checks used only S/M/L tasks and the gen sets. The removed reserve tasks 1036,
1114 and 335 (copy audit, Amendment 4 item 7) are not listed. This list is the only binding one for the final
evaluation.

## Amendment 7 (2026-11-05, reviewer ruling, before the XL freeze and before any XL or reserve cell is run)

**Memory protocol for the final evaluation (reserve + XL), for every system and arm, AutoGluon included.**
Registered XL runs have a 12 GiB cap, but this machine (15.4 GiB) leaves about 9.3-10.8 GiB available with the
desktop session. A system that swaps or is killed for lack of memory would lose for reasons that have nothing to do
with the method. Evidence: of AutoGluon extreme's 30 failed Stage L runs (all "No models were trained successfully"),
12 contain "Not enough memory to train" (TabICLv2_BAG_L1 skipped at about 7 GB available, needing 7.31 GB of
7.14 GB). All 30 also skip the remaining foundation models for time or row limits; those skips are AutoGluon
extreme's own design at that budget.

1. **Gate.** Every cell waits until MemAvailable ≥ 9 GiB before it starts. Two cells never run at once, so the reserve
   and XL both run **serially**, one cell at a time. This changes wall-clock time only: per-run CPUs, budget, wall
   and memory cap are as registered.
2. **Validity.** A cell is valid if it swapped out ≤ 65,536 pages (256 MiB) and the child's peak RSS stayed below
   MemAvailable at its start. Start and end memory and swap counters are recorded per cell (`sys_check.run_xl`'s
   record).
3. **AutoGluon log classification** (mechanical, from the cell's own AutoGluon log). A failed AutoGluon cell where
   any model was skipped with "Not enough memory" (or a GPU out-of-memory error) is **machine-memory-limited**. A
   failed cell whose skips are only for time or fit constraints (time limit, row limit) is a **real failure**.
4. **Re-run and exclusion.** An invalid or machine-memory-limited cell is re-run once under the gate. If it is still
   invalid or limited, it is reported as **machine-memory-limited** and removed from that pair's comparison, counted
   neither as a win nor as a loss. A real failure within the cap (crash, time-out, or a memory error with ≥ 9 GiB
   available at start) still takes the registered rule: the other system's score worsened by 10%, counted as a
   failure.
5. **Reporting.** The headline gives, per system and arm, the number of machine-memory-limited cells.
6. **Stop rule.** If more than 2 of the 10 XL tasks are machine-memory-limited for any primary pair, the XL claim
   for that pair is reported as **not decidable on this machine**.
7. **Stage L reporting sentence** (reporting only; the L gate stays as registered): "Of AutoGluon extreme's 30
   Stage L failures, 12 involved a memory skip at about 7 GB available; under Amendment 7's classification these
   would be machine-limited." The completed-task subset (6/2, +0.37%) remains the honest L reading for extreme.

### Amendment 7 addendum (2026-11-05, reviewer ruling B1-B4, before any final-evaluation cell)

8. **Scope.** Items 1-6 apply to every final-evaluation cell: the 14 reserve tasks (folds 0-2) and the 10 XL tasks
   (fold 0), all six arms.
9. **Serial running** (a deviation from the registered lane layout, accepted by the reviewer). Reserve and XL both
   run one cell at a time (`tools/research/final_eval.py`). Order: the reserve first, then XL; tasks smallest first;
   within each task and fold, the six arms in a seeded permutation (seed **20261105**), so that drift over the run
   does not line up with one system. Per-run CPUs, budget, wall and memory cap are as registered.
10. **Disk.**
    - A cell starts only with ≥ 15 GB free, and XL starts only with ≥ 25 GB free.
    - A failed cell whose logs show a full disk ("No space left", ENOSPC, Errno 28) is classified like a memory
      skip: re-run once after cleanup, then machine-limited and excluded from the pair. This holds for any system.
    - Space is made only by owner-approved moves or deletions. Nothing is deleted without the owner.
11. **Wilcoxon.** The overall Wilcoxon test (the "beats" rule, line 93) is computed on non-limited, non-tied pairs
    only. Its n is reported next to p.
12. **G-final engineering smoke** (pre_xl_fix_plan outcome).
    - Setup: gen_xl 41708 and 45081, 1,800 s, under the gate.
    - Pass: completes, route clean, wall ≤ 1.2 × budget, lane-guard note present, valid.
    - Scores are never used.
    - It must pass before the first XL cell.
13. **Harness identity since Stage L** (reviewer B3).
    - `docs/research/harness_changes_since_L.md` lists every edit to systems.py, vs_ag.py, run_fold.py and
      dev_suite.py since the L freeze, each with its call-path status.
    - A behavioural identity check re-runs Stage S 40705 and 47063 fold 0 for G-final, V5.7.1 and autogluon163 at
      300 s with the same seeds. These are dev cells, never counted. The result is compared with the Stage S
      receipts before any final-evaluation cell.
14. **The reserve is a stage of the final evaluation.**
    - "Vixana beats AutoGluon 1.6.3" requires every stage gate to pass: S, M, L (as registered), **the reserve** and
      XL, each by the per-pair rule.
    - It also requires the overall Wilcoxon p < 0.05 over all S/M/L/reserve/XL tasks (non-limited, non-tied
      pairs; n reported, item 11).
    - The headline states that S/M/L are compared with the category arms (the only arms there), and that the
      reserve and XL are compared with the raw-strings arms (Amendment 4).
    - The pooled reserve + XL result is reported only.
    - Per task and pair, the folds used are reported. Exclusion is per fold and paired; a task is limited only
      when no fold is left.
15. **AutoGluon memory skips, classified mechanically from AutoGluon's own log, for passed and failed cells
    alike.**
    - Each "Not enough memory to safely train … Estimated to require X GB out of Y GB available memory" line is
      read. AutoGluon's GB are GiB: it prints 15.39 GB total on this 15.4 GiB machine.
    - If any skip has Y below the registered cap (6 GiB reserve, 12 GiB XL), the machine caused it. The cell is
      machine-memory-limited, re-run once, then excluded from the pair.
    - If every skip has Y at or above the cap, the skip is AutoGluon's own decision within the registered
      resources. The cell is valid (or a real failure if it failed).
    - A GPU out-of-memory error stays machine-limited (item 3). This is conservative: it excludes the cell rather
      than scoring it.
    - Most XL memory skips are expected to be limited (about 9-10 GiB available against a 12 GiB cap). The item 6
      stop rule then reports XL as not decidable rather than inflating it.
    - **Vixana has no host-memory-dependent skip.** Its TabICL skip uses a fixed constant (`ICL_MAX_CELLS`) and a
      time projection. Its GPU lane sizes context from the card's total memory (fixed hardware) and halves context
      on a CUDA out-of-memory error on the registered 4 GB card. Neither reads available host memory, so the rule
      has no Vixana counterpart.
16. **GPU out-of-memory (revises item 3 and item 15, reviewer).** The GTX 1650 4 GB is the registered hardware for
    every GPU arm.
    - Each cell records the card's free and total memory at its start (nvidia-smi).
    - An AutoGluon GPU out-of-memory error is machine-limited only if the card had less than 95% of its memory free
      at cell start (something else held it).
    - Otherwise it is AutoGluon's own behaviour on the registered card: the cell is valid, or a real failure if it
      failed. This is symmetric with Vixana's GPU lane, which also lives with the 4 GB card.
17. **Cell driver (harness, reviewer ruling 3).** The process that spawns each system's child holds no table data:
    a short-lived per-cell subprocess builds and writes the bundle, then exits. The spawner's RSS at spawn is
    recorded per cell (requirement: < 300 MB). Bundle bytes are identical to the old path (sha256 proof on reserve
    470 fold 1 and XL 43429 fold 0).
    **Item 17 addendum (scopes).**
    - Each cell's child runs in a named systemd scope (`vixana-cell-<task>-<fold>-<system>-<time>`).
    - After every cell (pass, timeout or crash), the processes left in the scope are counted, the whole scope is
      stopped (every process in the cgroup), and the count is checked again. Both counts go in the receipt.
    - If anything survives the stop, the next cell waits and the event is logged.
    - The next cell also starts only when the GPU has at least 95% of its memory free; any wait is logged.
    - S/M/L orphan audit (reporting only): `orphan_audit_sml.md`. No cell timed out or was killed in S/M/L, so no
      orphan path fired there.
    **Items 16-17 clarification (definition of GPU free).**
    - "Free" means total − used, as nvidia-smi reports them. The GTX 1650 driver keeps 364 MiB reserved, which no
      process uses. nvidia-smi's own "free" column (3,731 of 4,096 MiB on an idle card) would never reach 95%.
    - The card counts as free when processes use < 5% of it. used, nvidia free, total and reserved are all recorded
      per cell.
    - `run_fold.environment()` is computed in the per-cell prepare subprocess, because it imports the GBM libraries,
      which would raise the spawner's RSS.
18. **Machine power state (reviewer, 2026-11-05).**
    - The machine rebooted at 10:26 on 11-05 and has run since then with tuned "powersave": platform_profile
      low-power, intel_pstate no_turbo = 1, governor powersave, energy preference "power", cores at 400-900 MHz.
    - S/M/L ran in the previous boot (10-29 to 11-05 10:26). Its power state was not recorded, but its timings
      show more compute. Evidence: in the identity check, AutoGluon ran 68 s vs 46 s per NeuralNetTorch fit and
      fitted 15 vs 16 models; V5.7.1 on 47063 took 103 s vs 76 s.
    - At a fixed budget, less compute hurts the system that fills its budget, so the final evaluation must run in
      the S/M/L state.
    - **Gate:** a cell starts only with tuned profile "balanced", no_turbo = 0 and AC online. Setting this is the
      owner's action.
    - **Recorded per cell:** tuned profile, platform_profile, no_turbo, governor and energy preference of the cell's
      CPUs, AC state, and a frequency sample on the cell's CPUs at start.
    - **Calibration before the first counted cell** (scores not used): AutoGluon 40705 and V5.7.1 47063 at fold 0,
      300 s. Pass: AutoGluon reaches NeuralNetFastAI_r191 (16 models), with per-model times close to the L-era run,
      and V5.7.1 47063's wall is close to 76 s.
    - **Disclosed:**
      - The G smoke v2 and the identity check ran in power-saver.
      - The gen_xl T12 check ran 4 tables (1509, 41708, 42333, 42876) before the reboot and 3 tables (45081,
        46337, 43439) after it. All 4 arms of each table ran in one state. The T12 rejection does not depend on
        it: even if arm b had won both post-reboot tables it lost (45081 −0.78%, 43439 −0.27%), it would have 4/7
        wins, below the rule's 5.
    - Ruling-1 hard check: the loop stops (exit 3) if its own RSS is over 300 MB before a cell.
    - Ruling-2 gate: the loop never starts a cell without a good nvidia-smi reading.
    **Item 18 addendum (reviewer; written before the calibration cells run).**
    - Calibration pass criteria, upper bounds only:
      - AutoGluon 40705 reaches NeuralNetFastAI_r191_BAG_L1 with n_models ≥ 16. The L-era run had 15 L1 models
        plus WeightedEnsemble_L2.
      - NeuralNetTorch_BAG_L1, NeuralNetFastAI_BAG_L1 and LightGBMLarge_BAG_L1 fit times are each ≤ 1.25 × their
        L-era times (46 / 13 / 24 s, from AutoGluon's log).
      - V5.7.1 47063 harness wall ≤ 95 s (1.25 × 75.8 s).
    - The L-era cells shared physical cores (SMT siblings), so serial running in balanced may be faster. That is
      allowed, since serial running is registered (Amendment 7).
    - If calibration fails in balanced, everything stops and the reviewer is told. The bounds are never loosened.
    - Each cell records power_at_end. If tuned, no_turbo or AC differ from the start, the cell is invalid and re-run
      by the same rule as swap.
    - Next cycle: the same gate goes into sys_check.run_xl and the dev/gen runners.
    **Item 18 second addendum (reviewer; calibration passed 16:46, before the first counted cell).**
    1. *Regime disclosure.*
       - S/M/L and the final evaluation ran in different compute regimes.
       - In calibration, final-evaluation cells (serial, balanced, turbo on) were about 3-4× faster per model fit
         than L-era cells: AutoGluon fit-time ratios 2.8-4.1×, and 29 vs 15 L1 models in 300 s; V5.7.1 47063 took
         25.2 s vs 75.8 s.
       - S/M/L ran 4 lanes on SMT siblings with an unrecorded power state.
       - Per-stage results are not comparable across that boundary. L-era emulation was rejected: that state was
         never recorded, and serial running (Amendment 7) keeps the memory checks valid.
       - The "beats" rule stays exactly as registered.
    2. *Pre-registered secondary analysis, one regime only, reported next to the headline and never replacing it.*
       - For each primary pair: the reserve rule, the XL rule, and a Wilcoxon on reserve + XL pairs only
         (`analyze()["one_regime"]`).
       - Per-stage win/loss for each regime.
       - Interpretation, fixed now:
         - If the headline and the one-regime result disagree, both are reported, and there is no claim that
           Vixana's advantage holds across both compute regimes.
         - If both pass, the claim may say it held in both regimes.
    3. *Direction: expected, not established.*
       - More compute is expected to favour the system that fills its budget. AutoGluon fills its 300 s; V5.7.1
         used 25 s of 300 s on 47063.
       - On the calibration task, AutoGluon's 14 extra models did not change its AUC (0.98454 at both 15 and 30
         models), so the size of the effect is unknown.
       - Vixana's under-use of its budget is a known limitation of the frozen system (next cycle, P1). It is not
         changed for this evaluation.
    - Thermal report (not a gate): `analyze()["mhz"]` gives the start and end frequency distribution (p10, median,
      p90) over all counted cells.
19. **Attempt counting at analysis time (reviewer; registered 2026-11-05 during the reserve, before any analysis
    output; it changes nothing unless the runner restarts).**
    1. Every attempt of a cell counts, in time order:
       - `interrupted_*` folders (moved aside by the prestart hook);
       - `invalid_*_attempt*` folders;
       - the attempts recorded in its cell_env record.
       An interrupted attempt is an invalid attempt, and its partial outputs are never scored.
    2. Only the first 2 attempts in that order count:
       - interrupted + valid → the valid one is used;
       - interrupted + invalid → machine-limited;
       - a third attempt by a restarted runner is ignored even if valid (no extra chances).
       Every cause is reported.
    3. The counter recurses into nested folders. Example: if attempt 1 was invalid and the runner died in attempt 2,
       the restarted runner's own invalid attempt 1 can be moved inside the existing `invalid_…_attempt1` folder.
    The rule is implemented in the analysis step, outside the running `final_eval.py`, after the run.
