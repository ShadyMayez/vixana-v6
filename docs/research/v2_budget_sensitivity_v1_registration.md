# v2_budget_sensitivity_v1: 60 s and 1 h on the v2 tables (registration)

**Status: DRAFT for the reviewer, written 2026-11-18 before any 60 s or 1 h cell.**
- The plan is the reviewer's recommendation (option C, in this order).
- Owner, 2026-11-18: "only do the things that make the Vixana Q2 paper approved, by using the same tables and
  different resources like 300 seconds, 60 seconds, and maybe 1 hour ... just do the recommended".
- No cell runs before the reviewer has reviewed this text.

## 0. What this is

**Label:** "budget sensitivity on the v2 tables, run after v2 was read; descriptive; no engine, default or option
changes".
- v2 (300 s, 30 tables, 8 arms, read once on 2026-11-14) stays the paper's held-out result.
- This adds the same tables at 60 s (all 30) and at 1 h (a fixed subset of 10, fold 0), in the same environment.
- It is a second use of a spent set. It decides nothing, and no engine, default or option changes after it.

## 1. Code and environment: the v2 harness, unchanged

- **Every cell runs from a detached worktree at the v2 code record's commit** `fb5060400221a88e15a3939792326f7cd85fc0ee`
  (`vs_autogluon_v2_code.json`: backend tree `2d1d719d…`, tools tree `6414580b…`, backend/automl tree `265377f6…`).
- One commit is added on top. It holds only the new driver file `tools/research/v2_budget_run.py`, plus the
  fresh_descriptive_v1 data branch if the reviewer allows both sets to share the branch (§7).
- The seal record gives:
  - `git diff --stat fb50604 <branch head>`, which must list only added files;
  - the backend tree sha, which must equal `2d1d719d…`.
- This is stronger than checking engine files one by one: the engines, the harness, the runner and the
  kill-record code are byte-identical to v2's.
- The harness changes made after v2 do not enter: the journal kill fallback (ac092e8), the CPU-set lanes (2cdfd16)
  and the C3k and budget_fill arms.
- **The same as v2:**
  - the 8 arms and the options file (`vs_autogluon_v2_options.json`, sha recorded);
  - the folds and seeds (the seed comes from the base name, did and fold, so each cell has the seed of its v2 cell);
  - caps of 6 GiB (S, M) and 8 GiB (L), with H2O heap 4,096 / 4,096 / 5,376 MB;
  - 2 CPUs, one cell at a time, the final-evaluation gates, `OOMPolicy=continue` with kill records;
  - v2's failure imputation (10%), ties (|d| ≤ 1e-12), machine-limited and runner-fault rules (v2 §5,
    Amendment 3 item 2, Amendment 4 addendum 3).
- **The only change is the budget:** `spec["budget"]` is 60 or 3600. `final_eval.prepare` already overrides
  `framework_budget` with it.
- **Hard wall:** 1,800 s at 60 s (as v2); 5,400 s at 3,600 s (the budget plus 1,800 s).

## 2. The 60 s pass

- **Scope:** all 8 arms, all 30 v2 tables, folds as in v2, 720 cells. Seeded arm order per task and fold, seed
  20261122.
- **Time rule,** v2's scaled to B = 60: max wall ≤ 1.2 B and median ≤ 1.05 B, reported pass or fail per system.
  Fixed overhead is a larger share at 60 s, so failures are expected for some systems. They are reported, never
  hidden.
- **Pilot (uncounted), before the first counted cell:**
  - every arm runs at 60 s on two dev tables (dev suite 1464 blood-transfusion and 44959 concrete, fold 0);
  - this confirms the harness and every system run at a 60 s limit;
  - pilot cells go under the label `v2_budget_pilot` and are never reported as evidence;
  - any harness fix is committed and hashed before the first counted cell, and recorded here as an amendment.

## 3. The 1 h subset

**Draw rule (reviewer, fixed before the draw):**
- 10 v2 tables, fold 0, seed 20261121.
- **Candidates:** the v2 tables except did 46026, whose G-final cell hit the machine limit in v2.
- **Cells and quotas:** (stratum, type) with S 1 classification + 1 regression, M 2 + 2, L 2 + 2.
- Within each cell the candidates are sorted by did and permuted with the seed; the first q are taken.
- **Shortfall:** go to the other type of the same stratum, then to the next stratum in the order M, L, S.

**Draw result** (computed before any 1 h cell; no shortfall; pool sizes S 7+3, M 3+7, L 3+6):

| Stratum | Type | did | Table | Rows |
|---|---|---|---|---|
| S | multiclass | 42585 | penguins | 344 |
| S | regression | 203 | lowbwt | 189 |
| M | multiclass | 41972 | Indian_pines | 9,144 |
| M | binary | 48184 | NovAsia_Property_Listing_Dedup_Synthetic | 4,800 |
| M | regression | 43714 | 1000-Cameras-Dataset | 1,038 |
| M | regression | 41187 | mauna-loa-atmospheric-co2 | 2,225 |
| L | multiclass | 42345 | Traffic_violations | 70,340 |
| L | binary | 40922 | Run_or_walk_information | 88,588 |
| L | regression | 42821 | NASA_PHM2008 | 45,918 |
| L | regression | 43078 | Code_Smells_Blob | 83,943 |

**Arms (5):**
- G-final;
- V5.7.1;
- AutoGluon 1.6.3 `best_quality` (CPU, raw strings);
- AutoGluon 1.6.3 `extreme_quality` (GPU, raw strings);
- **MLJAR 1.3.2 (Compete).** The rule is "the non-AutoGluon system with the best mean per-task rank in v2 Table 4,
  FLAML if tied". Over Table 4's 29 rows (average ranks of 8 systems), the means are MLJAR 4.97, FLAML 5.17,
  LightAutoML 5.88 and H2O 5.91.

**Settings:**
- 3,600 s budget, 5,400 s hard wall, caps of 6 GiB (S, M) and 8 GiB (L), the same folds and seeds;
- 50 cells, seeded arm order per task, seed 20261121;
- time rule: max ≤ 1.2 B, median ≤ 1.05 B, reported;
- **cost:** about 50–55 h.

**Memory:** G-final had 6 OOM-kill events at 300 s in v2, 4 of which finished with a score. More are possible at
1 h. They are recorded as results under v2's rules, not retried. That is part of what the paper says about the 4 GB
GPU.

## 4. Pairing and what is reported

- **60 s:** every pair as in v2 (each Vixana line against each comparator), on 30 tasks. Reported: wins, losses
  and ties, the median relative difference, failures, machine-limited tasks, wall time and the time-rule result.
- **1 h:** the same pairs on the 10 tasks, fold 0. The 1 h cells are set beside **the v2 300 s cells of the same
  tasks and fold 0**, so the budget trend reads on identical cells.
- **Side by side, per system and comparator:**
  - 60 s, all 30 tasks;
  - 300 s, v2, all 30 tasks, plus its fold-0 subset of the 10;
  - 1 h, the 10 tasks, fold 0.
- **No significance claim:** no p-value from the 1 h subset (n = 10, fold 0). A Wilcoxon p for 60 s may appear only
  in a table labelled descriptive.
- **Budgets:** only 60, 300 and 3,600 s. No budget is added or chosen after the fact.
- **One run per cell.** There are no reruns except for a documented runner fault (v2 rule).

## 5. Predictions (written before any cell; results are reported against them)

1. At 60 s the GPU lane is mostly skipped by its guard, so G-final is close to V5.7.1 on most tables.
   - The frozen guard runs the lane only if 30 + 1.8e-4 × rows × cols ≤ 0.9 × 0.6 × 60 = 32.4 s, which means
     rows × cols ≤ about 13,300 (context capped at 8k rows).
   - So the lane is skipped on every M and L table and on the larger S tables.
2. At 60 s some comparators fail the time rule or do not complete.
3. How the margins against AutoGluon move with the budget is **unknown**. No prediction is made.

## 6. Wording the paper must carry

- "On the v2 tables, after their first read" for both passes.
- "1 h on a fixed subset of 10 tables, fold 0; no significance claim".
- "60 s is the full set".
- "The budget trend is descriptive. All arms and failures are reported."
- The v2 limitations: one laptop, 2 CPUs and a 4 GB GPU; AutoGluon extreme is designed for larger GPUs; AutoGluon's
  portfolio was meta-learned on OpenML.

## 7. Order on the machine (serial, nothing else beside counted cells)

1. fresh_descriptive_v1 draw and audit (done; manifest f2fe7c9, waiting for the A7 check). Nothing downloads after
   it.
2. **This registration, reviewed.** Then the 60 s pilot, then the 60 s pass (about 1 day).
3. The 1 h subset (about 2.1 days).
4. fresh_descriptive_v1 main: 300 s for all arms, then 60 s for 3 arms (about 3.5 days).
5. fresh_descriptive_v1 ablations plus the V5.7.1 control, last (about 1.9 days). They can be dropped if the owner
   needs the machine; the text says so.

Total about 8.5 days serial. If something breaks, the most valuable evidence is already done.

**fresh_descriptive_v1 on the v2 harness:** the reviewer asked that its harness be v2's (A7). The fd1 data branch (6
lines in `final_eval.prepare`) and `fresh_descriptive.py` would be added to the same branch on top of `fb50604`, so
both sets run on the v2 harness byte for byte, plus their own added files. The seal record gives the diff stat.

## 8. Seal record

(filled before the first counted cell: branch head, diff stat against fb50604, backend tree sha, options-file sha,
system versions and venvs, pilot result summary (status only))

## 9. Reviewer review (2026-11-18): approved to run once the seal is in; amendments written before any counted cell

**a. Separate branches.**
- The v2-budget cells run from `.local-worktrees/v2-harness` (branch `research/v2-harness-runs`): fb50604 plus **one
  commit that adds only** `tools/research/v2_budget_run.py`. There is no change to `final_eval.py`.
- fresh_descriptive_v1 runs from its own worktree: fb50604 plus the fd1 lines and `fresh_descriptive.py`. So no v2
  cell ever runs through edited code.
- Each seal records its own `git diff --name-status fb50604..head` and backend tree `2d1d719d…`.
- The driver checks both before every cell and refuses a modified file or a dirty tree.

**b. Kill detection** (v2's code, without ac092e8, runs every cell here).
- ac092e8 added, for cells run under `OOMPolicy=stop` (cpu_screen_v1's lanes):
  - a journal fallback (the systemd unit result and the kernel victim lines), because under `stop` the in-scope
    recording shell dies with the scope and the kill was read as "no kill";
  - a main-or-worker victim role.
- v2-kind cells run under `OOMPolicy=continue` (Amendment 4 addendum 3). The recording shell survives the kill and
  reads `memory.events` and `memory.peak`, and v2 classes a missing record as unknown, never as zero kills.
- **So ac092e8 covers a case that cannot arise in these cells, and nothing is added.**

**c. Disclosures.**
- The 1 h subset contains `NovAsia_Property_Listing_Dedup_Synthetic` (M, a synthetic table) and
  `mauna-loa-atmospheric-co2` (M, a time series).
- Both are v2 tables, so they pass v2's rules by construction. The draw rule is mechanical and is not changed; the
  paper's text states both.

**d. Restarts and machine state.**
- Each pass runs as a systemd user unit under `systemd-inhibit` (no sleep or idle).
- The driver keeps a cell ledger: a cell with a code-identity record but no cell record was interrupted.
  - On restart it runs **that cell once more**, logged in `restarts.jsonl` as a runner fault, under the v2 rule.
- The available RAM, the GPU state (memory used, utilisation) and the power state are recorded at the start of each
  pass in `pass_start.json`.
- No other job runs on the machine.

**e. No peeking.** Nobody reads any score until the whole pass is complete: 60 s, then 1 h. Progress checks use only
counts, failures and wall times.

**f. Time rule, v2's exact wording.**
- v2 registration §4: "**Time rule:** for Vixana, max wall ≤ 1.2 × budget and median ≤ 1.05 × budget. A cell over
  1.2 × counts as a loss."
- v2 analysis (`docs/research/analysis/v2_analysis.py`): "a Vixana cell over 1.2 x 300 s wall is a failure (score
  None)".
- Here the budget B is 60 or 3,600 s, so a Vixana cell over 1.2 × B is a time-rule failure, scored as a failure
  under v2's imputation and reported.
- Comparators have no time rule in v2. Their only limit is the hard wall (1,800 s or 5,400 s), and a cell killed at
  the wall is a failure. Their walls against 1.2 × B are reported descriptively.

**g. Pilot additions** (status only, never reported as evidence):
- one cell each of MLJAR and AutoGluon extreme (GPU) on dev table 1464, fold 0, at **the 1 h settings** (5,400 s hard
  wall and the 6 GiB cap) with a 60 s budget;
- this shows the harness accepts the 1 h wall and caps;
- kind `pilot1h` in the driver.

## 10. 60 s result and its review (2026-11-19; written after the pass completed)

**Run.** 720/720 cells, gate CONTINUE, 0 runner faults, 0 machine-limited. Analysis: `docs/research/analysis/v2_analysis.py`
unchanged at B = 60 (`docs/research/analysis/v2_budget/`, c466713). The same code at 300 s reproduces v2 (G-final vs
AutoGluon best 25/3/1, +3.91%); that control goes in the reproducibility appendix.

**Registered result (the headline).** At 60 s the registered v2 beat rule is not met by either engine.
- G-final vs AutoGluon best: 17/12/1, median +0.43%, Wilcoxon p 0.27 (not distinguishable from zero). Strata S and
  M pass; L fails (4/6, −7.1%).
- "Beats" is arm-level. Both engines fail the time rule: G-final 20/90 cells over 1.2 × 60 s (17 of them L cells, 3 M);
  V5.7.1 21/90 (14 L, 7 M). So pairs that pass every stratum (G-final vs AutoGluon extreme: S 6/3, M 8/2, L 5/2,
  p 0.022) are blocked by the time rule.
- AutoGluon extreme failed 33/90 cells, so that pair has 27 tasks (25 for V5.7.1): on 42821, 46026 and 47287 every
  fold had no completed run from either side. 11 of the 27 tasks are decided by the failure penalty.
- In each AutoGluon-best pair, 8 tasks are decided by the 10% failure penalty.
- Overhead (preparation, CV, screening, ensembling, lane start) is *consistent with* the overruns; it is not a
  measured cause, because there is no per-phase timing at 60 s.
- Both engines were designed and developed at 300 s; no 60 s tuning was done.

**Predictions.** (1) did NOT hold (corrected 2026-11-19 after the reviewer asked for the count). The frozen guard
(`lane_guard: "rows"`) shrinks the context instead of skipping the lane. Per the 90 G-final receipts, the lane
returned a member in 78 runs (39 at the full 8,000-row context, 39 reduced, down to 500 rows); in 12 it produced no
member (6 deadline timeouts, 6 stopped at the deadline). The §5 projection assumed a skip. The earlier claim "G-final
is close to V5.7.1" is withdrawn; against AutoGluon best they are 17/12/1 and 14/15/1. (2) held: AutoGluon
extreme did not complete 33/90 cells, and Vixana failed its own time rule. (3) is a quantity: the margin against
AutoGluon best fell from +3.91% (300 s) to +0.43% (60 s).

**Sensitivity row (reviewer ruling (a)).** One labelled row may sit in the main text directly under the registered
row, never in the abstract, the introduction's claims or the conclusion.
- Label: "post hoc, not registered; chosen after the results were seen; Vixana time-rule failures scored by their
  real score; no time rule for any system".
- Values: G-final vs AutoGluon best 20/9/1, +1.01%; vs the others +1.98% (MLJAR) to +9.09% (AutoGluon extreme).
  V5.7.1 vs AutoGluon best 19/10/1, +0.74%.
- The same table prints the comparator walls over 1.2 B (v2 has no time rule for them): MLJAR 37/90, AutoGluon
  GPU 27/90, AutoGluon CPU 10/90, H2O 7/90, LightAutoML 3/90, FLAML 2/90 (correction: the earlier message gave
  rounded shares and wrote 0% for FLAML and LightAutoML).
- Never in the same sentence as the registered result, and never used to soften it.

**Limitations.** 60 s and 1 h are on the v2 tables only, with 1 h on 10 tables, fold 0. There is no generalisation
to other budgets. No product change follows from this; a budget-adaptive fix would be a later registered item.

## 11. 1 h result and its review (2026-11-20; written after the pass completed)

**Run.** 50/50 cells, 0 failed, 0 machine-limited. One documented runner fault, rerun once as registered:
`dev_48184_fold0__vixana_g1_2@final` (`restarts.jsonl`, 14:04:30); its final attempt is valid. Four first attempts were
invalidated by the harness and their second attempts were valid (none machine-limited): 41187 AutoGluon best, 43078
MLJAR, 43714 MLJAR, 48184 MLJAR. In 43714 and 48184 MLJAR reached the 6 GiB cap in both attempts and still scored
("MLJAR at the memory cap on two tables", descriptive). Analysis: `docs/research/analysis/v2_budget/analyse_3600.py`
(1496fdb), with `v2_analysis.py` unchanged at B = 3600 on the 10 drawn tasks, fold 0, beside the v2 300 s cells of the
same tasks and fold. No p-value (§4). The reviewer recomputed every row independently from `cell_env` and the receipts:
12/12 pair rows, walls and penalty counts match.

| Line vs | 300 s (same 10, fold 0) | 1 h (n = 10, fold 0, no significance claim) |
|---|---|---|
| G-final vs AutoGluon best | 10/0/0, +2.38% | 9/1/0, +2.94% (loss: 203, −0.38%) |
| G-final vs AutoGluon extreme | 9/1/0, +12.70% (1 by penalty) | 8/2/0, +5.10% (0 by penalty) |
| G-final vs MLJAR | 8/2/0, +0.65% | 7/3/0, +0.41% |
| V5.7.1 vs AutoGluon best | 5/5/0, −0.30% | 5/5/0, −0.19% |
| V5.7.1 vs AutoGluon extreme | 7/3/0, +0.44% | 5/5/0, −0.44% |
| V5.7.1 vs MLJAR | 5/5/0, −0.26% | 4/6/0, −0.41% |

**Near tie (reviewer item 1).** 40922 Run_or_walk_information counts as a win by the registered tie rule (|d| ≤ 1e-12).
Its relative differences (AUC) are 5.1e-6 to 9.8e-5 in every pair except the two against AutoGluon extreme at 300 s,
where they are 4.2e-4 (G-final, 0.042%) and 4.1e-4 (V5.7.1): real differences, not treated as near ties. "Near tie" here means |d| < 1e-4 (0.01%), a
threshold chosen **post hoc**, after the numbers were seen; it changes no registered count. Counted as a tie under that
post hoc threshold: G-final vs AutoGluon best 8/1/1 at 1 h and 9/0/1
at 300 s; vs AutoGluon extreme 7/2/1 at 1 h; vs MLJAR 6/3/1 at 1 h and 7/2/1 at 300 s; V5.7.1 one fewer win in every
row except vs AutoGluon extreme at 300 s.

**Wall time (reviewer item 2, the main sentence).** The 1 h row is the same engine with a larger allowance, mostly
unused: median wall G-final 118.8 s, V5.7.1 107.7 s (G-final p90 907 s, max 1,565 s), against AutoGluon best 3,601 s,
AutoGluon extreme 981 s, MLJAR 2,909 s. Both engines pass the time rule. G-final's +2.94% against AutoGluon best came in
about 3% of AutoGluon's wall time: descriptive, not an equal-budget or efficiency claim. It is the same behaviour as
budget_fill_v1 (an engine that stops when every candidate has finished), not a new finding.

**Prediction (3)** is a quantity: G-final's margin against AutoGluon best on these 10 tables, fold 0, went +2.38%
(300 s) to +2.94% (1 h); against AutoGluon extreme +12.70% to +5.10%, consistent with extreme having time to finish.

Paper: `sec:budget-sens`, Table `tab:budget1h`, limitations updated.
