# fd1b: the fd1 ablation extended to the v2 main tables (registration DRAFT, 2026-11-22)

Status: descriptive. The 30 v2 main tables are already spent for decisions, so fd1b decides nothing: no beat rule,
no keep rule, no importance claim, no p value in a claim. This file, the options file and the code identity are
committed BEFORE the first cell; the reviewer checks the manifest (`fd_run plan v2control`, `fd_run plan v2ablation`)
before cell 1, as for fd1. Reviewer ruling 2026-11-22: GO with two single arms, conditions 1-7 (below).

## 1. Question
fd1's ablation (§11, §11a) had 2 L tables. fd1b asks whether the same switches move scores at size: the v2 main set
has 10 S, 10 M, 10 L tables (16 regression, 7 binary, 7 multiclass).

## 2. Arms (chosen on design grounds, at registration)
Two SINGLE arms, the option entries fd1 froze (no new option set):
- `vixana_core_v5_7_1@nostack`, no stacking (compound): no second level, and level 1 runs to 0.7 instead of 0.6 of
  the budget; not "the effect of stacking" alone.
- `vixana_core_v5_7_1@noens`, a single Caruana round: the best single candidate instead of ensemble selection; not
  "no ensemble".
Chosen because stacking and ensemble selection are the core of the architecture (the question of the AutoGluon-Tabular
paper), not on fd1's results. Disclosure: on fd1, nostack was 6/4/7, median 0.00%; noens 4/10/3, median -0.05%.
Screening and the portfolio are not run (time).

## 3. Comparator and identity checks
Each arm cell is compared with the v2 main-phase V5.7.1 cell of the same task, fold, seed, 300 s budget and memory cap
(`vs_autogluon_v2_run`). The comparison holds only if:
- backend tree equals v2's (2d1d719d...), enforced before every cell by `fd_run._check`;
- the V5.7.1 block of `fresh_descriptive_v1_options.json` equals v2's `vs_autogluon_v2_options.json`
  (`fd_run.check_options`);
- the harness differs from v2 (fb50604) only by added files and the 6-line fd1 data branch in `final_eval.py`, used
  only for `kind == "fd1"`. fd1b cells are `kind == "v2"`: v2's loader, split rule, seed rule (`derive_slot_seed` on
  base name `vixana_core_v5_7_1`) and v2 classification;
- the runner change is §8 only.
If the engine identity differs from v2's, the comparison is invalid and a full control arm is run instead.

Environment drift (reviewer addition 1). v2 ran on kernel 7.2.15-300.fc45 (`v2_env_record/machine.txt`); the machine now
runs 7.3.3-300.fc45. The system Python 3.14 package freeze equals the v2 record except for additions (none removed or
changed: numpy, scipy, scikit-learn, LightGBM, CatBoost and torch are the same). System libraries (glibc, BLAS) were not
recorded and are not compared. The spot check is the guard for exactly this, and it is the only evidence that the
comparison holds across the kernel and library change.

What the spot check licenses (addition 2): if 6/6 are identical, the report says "identical on six spot cells", never
"no noise on the 180 cells". If any differs, the pass stops as registered.

Comparator cells (addition 4), counted from v2's receipts and cell_env: 90 V5.7.1 cells, 90 valid, 90 status PASS,
0 voided or re-run, 0 failed, 0 machine-limited. Two are over 1.2B: 42125 (employee_salaries, M) folds 0 and 2, at
361.3 s each; under v2 they are time-rule losses. Rule: a task whose v2 comparator cell is not valid is reported
separately and compared on its remaining folds only in the sensitivity row (none expected). For 42125, the time rule is
applied to both sides as in v2 (a v2 cell over 360 s counts as a failure of the comparator; an arm cell over 360 s
counts as a failure of the arm), and 42125 is listed separately with and without the rule.
Reviewer ruling 2026-11-22 (symmetric rule): two rows side by side, in this registration and in the results:
(main) the symmetric time rule; (sensitivity) all cells at their raw scores, no time rule. Both rows list 42125
(folds 0 and 2, 361.3 s in v2) and every arm cell over 360 s by name, with the effect on the W/L/T line, and give the
number of tables decided by the time rule. A fold where both sides exceed 360 s is a tie and a failure for both (A2); an
arm cell over 360 s while the comparator is within it is a loss. The paper says once that two v2 cells of V5.7.1 were
over the limit by 1.3 s and how that table is handled.

Spot check, run FIRST: six `@control` cells (options identical to V5.7.1), per stratum one binary and one regression
or multiclass table, one fold each, drawn with SEED_B = 20261122 (`fd_run.spot_cells`):
S 965 fold 0, 1115 fold 1; M 48184 fold 2, 42367 fold 1; L 40922 fold 0, 46026 fold 1.
`fd_run spotcheck` compares each with its v2 cell and writes `spotcheck.json`; same = same seed, both valid, scores
within 1e-12 relative. Any difference: exit 1, the arm pass does not start, it is recorded, and the owner and reviewer
choose a full control arm or dropping fd1b. No arm score is read before `spotcheck.json` exists.
Note: the v2 cell 46026 fold 1 took 356 s; if its control exceeds 360 s that is recorded, and the score comparison
still applies.

## 4. Order, harness, gates
- Order: arm-major. Arm order is a SEED_B permutation (noens, then nostack); within an arm, v2 manifest order, folds
  0, 1, 2. Deviation from "seeded per task and fold", because §7 needs an arm boundary.
- Timing disclosure (addition 3): arm-major means noens and nostack run hours apart, and both are compared with v2
  cells run weeks earlier (11-13 to 11-14). Walls (arm now against v2 then) are descriptive only.
- Same harness, serial, one cell at a time, under systemd: `run v2control && spotcheck && run v2ablation`. Same gates
  as fd1 (9 GiB MemAvailable, swap-out rule, power state, CPU cells pinned to CPUs 2-3), caps 6 GiB S/M and 8 GiB L,
  wall limit 1800 s. Nothing else heavy on the machine, including the next-design smoke.

## 5. Failure and time rules (A2, as fd1 and v2)
A failed arm cell takes the other score worsened by 10% and counts as a failure; both failed is a tie and a failure
for both; a machine-limited or runner-fault fold limits the task for the arm; an arm cell over 1.2B = 360 s is a loss
and is imputed; the sensitivity row drops failed cells; a swap-out void is re-run once and disclosed. An arm cell over 360 s is a loss even when the v2 comparator scored. The v2 cell 46026 fold 1 took 356 s, so the
arm cells on that table (and on 42125, see §3) are the most likely time-rule losses; they are counted in "decided by
the penalty".

## 6. Report (as fd1 §11)
Arm vs v2 V5.7.1: W/L/T, median relative difference (positive favours the arm), tables beyond ±1%, largest difference,
walls (median, max), failures and tables decided by the penalty; pooled and by stratum S/M/L (an L reading is allowed,
10 tables). The paper says "30 tables already used for decisions, so descriptive only" and keeps the fd1 labels.
Nothing goes into main.tex until the reviewer has recomputed from receipts.

## 7. Time check
Estimate about 4.5 h per arm: v2's V5.7.1 walls sum to 3.3 h over 90 cells, plus about 50 s of harness time per cell
(fd1 ablation). After the first arm's first 10 L cells the arm total is projected from receipts and recorded in
`timecheck.json`. If it is over 5.5 h, the run stops at the arm boundary (the first arm completes, the second does not
start), and that is reported. No L cell is dropped to save time.

## 8. Registered code change
`tools/research/fd_run.py` on the run branch `research/fd1-runs` (worktree `.local-worktrees/fd1`; an added file
relative to v2) gains: two pass kinds (`v2control`, `v2ablation`), `SEED_B`, `V2_RUN`, `spot_cells`, `v2_specs`,
`spotcheck`, one branch in `specs`, and the `spotcheck` command. Nothing else. sha256 after the change:
8e9bc05b524facac1ab1ea028f9623a5336e4095c4ccf1aac47e414c29bdef84. No change to `final_eval.py`, `backend/` or the
options file. Plans: v2control 6 cells; v2ablation 180 cells (90 noens, then 90 nostack).

## 10. Records before the first cell (addition 6) and at completion (addition 7)
Before cell 1, written here: the commit hash of this registration and the options file, the fd_run.py sha256, and the
owner approval time. The sha256 of `fd_run plan v2control` and `fd_run plan v2ablation` output goes to the reviewer at
commit time; cells wait for the reviewer's manifest check. At completion: counts only (cells recorded, valid, failed,
voided) and the spotcheck.json result go to the reviewer, who recomputes from receipts before any score is read.
- Run branch commit (fd_run.py change): 2b80160a37731a1970c2052c6fe6d1896bfb1e1b on `research/fd1-runs`; backend tree equals v2's; not dirty; options sha256 a21757bf4020689e919cc925335f6bcbc267d743a3a6a8052ff8817bcddcfcbb (unchanged from fd1)
- Plan hashes (sha256 of json.dumps(specs, sort_keys=True)): v2control 6 cells 390b1fb7c1ba86e411cf77d5ec8824217c636dfd76b73f70b765aee94d20fc6b; v2ablation 180 cells 8fb91a7f5d69a521242ea34020aba1d71b196d347078b61e523d4d7fccd4a721
- Registration commit: the commit that adds this file (hash sent to the reviewer)
- fd_run.py sha256: 8e9bc05b524facac1ab1ea028f9623a5336e4095c4ccf1aac47e414c29bdef84
- Owner approval: 2026-11-22 01:10 EET ("I approve. You can do yes.")

## 9. Owner
The owner decides the start and the commits.
