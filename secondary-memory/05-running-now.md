# Running now

_Last update: 2026-12-08 14:00: v2_fair_v1 COMPLETE. p3 finished 11:38 (50 cells, unit vixana-v2-fair ended). Nothing runs now. Next: recompute/analysis by the reviewer, then the Kumo-only rerun amendment (04-plan.md)._

2026-12-08 afternoon: V6.0 build step 1-2 in research-v6 (light tests only, no counted cells). T1 light parity running (pytest, ~40 min, CPU). GPU venv v6gpu building.

## p3 outcome (2026-12-08, 11.5 GiB cap, 11 GiB gate; descriptive, not yet recomputed)
- G-final@tb_cap12: 24 of 25 valid PASS; 46026 fold1 machine-memory-limited (excluded). 45913 fold2, which failed at the normal cap, now passes.
- AG extreme@cap12: 0 of 25 trained a model. 42821, 46288, 47287 (15 cells): AutoGluon's own memory check skipped its models (its estimates 13.1 / 16.8 / 8.9 GB with ~11.2 GB free; 47287 is under the free amount, so AG's own safety margin applied) -> harness verdict machine-memory-limited, excluded. 45913, 46026 (10 cells): valid failures; TabICLv2 (then TabDPT-Turbo) used the whole 300 s and no model finished ('No models were trained successfully').
- So the extra memory did not let AG extreme finish on any of its 5 failing tables on this laptop.

## Status (2026-12-04 16:43): p1 DONE (540). Unit vixana-v2-fair now runs p2 -> p4 -> p3 (order changed: p3 needs 13 GiB free RAM, see 07-decisions.md)
- Launcher: scratchpad v2_fair_resume.sh (recreate: for p in p2 p4 p3: python3.14 -m tools.research.v2_fair_run run $p). Output: `journalctl --user -u vixana-v2-fair`.
- kumo_only / @full failures on large tables and G-final 45913 fold2: see 07-decisions.md and 04-plan.md amendment.

(older) Status (2026-12-03 18:46): unit vixana-v2-fair LAUNCHED, WAITING for RAM (needs >= 9 GiB available; 6 GiB now)
- Harness committed 4b9d04d on research/v2-fair (owner approved). Log: v2-fair/artifacts/research_runs/v2_fair_v1.log
- RAM is held by desktop apps and a Playwright e2e test of ~/vocus/FUSE (headless Chrome, relaunches); not ours, not touched.
- Blocker 2 cleared ~17:00: coupling-bench finished by itself; GPU free (58 MiB used).

## What will run (study v2_fair_v1)
Unit: `systemd-run --user --unit=vixana-v2-fair artifacts/research_runs/v2_fair_launch.sh` from the v2-fair worktree.
The launcher waits until coupling-bench is gone, the GPU is free and >= 10 GiB RAM is available, then:
| Phase | Cells | What | Expected duration |
|---|---|---|---|
| smoke | 8 | new arms on 2 design tables (uncounted) | ~20 min |
| p1 | 540 | folds 0-2: G-final@tb, V5.7.1@tb, G-final@tb_icl, kumo_only, kumo_only@full, V5.7.1@tb_noicl | ~20 h |
| p3 | 50 | 12 GiB cap: AG extreme and G-final@tb on tables 42821, 45913, 46026, 46288, 47287, folds 0-4 | ~4 h |
| p2 | 720 | folds 3-4: the 6 new arms + 6 comparators | ~40 h |
| p4 | 180 | seeds 1-2, fold 0: G-final@tb, V5.7.1@tb, AG best | ~10 h |
One cell at a time (counted runs must not share the machine). Total about 3-4 days.

## How to check
- `systemctl --user status vixana-v2-fair` ; `journalctl --user -u vixana-v2-fair -n 50`
- cells done: `ls <v2-fair>/artifacts/research_runs/v2_fair_v1/cell_env | wc -l`

## What we expect and what we are looking for
- Equal budget (T = B): Vixana's accuracy should barely move (its median run was ~110 s, only ~12% of runs passed B).
  Looking for: does G-final still lead AG extreme in the GPU class, and does V5.7.1 stay ahead of FLAML/H2O/LAMA/MLJAR?
- V5.7.1 vs AutoGluon best: currently a tie (CI includes 0). Looking for: a clear answer with 5 folds.
- G-final vs Kumo alone: THE key question (what AutoML adds over the FM). If it does not pass, the paper must say the
  FM explains the result. kumo_only@full shows whether the lane's caps were the reason.
- V5.7.1 vs V5.7.1 without TabICLv2: does the CPU result rest on a foundation model?
- G-final@tb_icl: isolates the GPU lane (vs V5.7.1@tb) and the TabICLv2 blend (vs G-final@tb).
- 12 GiB cap: does AG extreme run on its 5 failing tables, and does the GPU-class result change?
- Seeds: seed SD vs the ~2.5 pp fold SD.


## 2026-12-16 14:35: D0 PAUSED by the owner
Unit `vixana-v6-d0` stopped (no cell running). 1,431 records. Do not restart until the owner chooses A or B in `docs/research/vixana_v6_enhancement_plan.md` §5 and the reviewer signs the amendment. The research-v6 tree is now dirty (fix + test + relabel script), so the runner's identity check would refuse to start anyway.

## 2026-12-16 14:40: D0 RESUMED (owner: "Resume now, build beside")
Unit `vixana-v6-d0` at 5b00251 (record-name fix, amendment §11 in `docs/research/v6_0_d0_registration.md`, reviewer
countersign pending; the old review session local_dcf81214 no longer exists). Relabel applied (165 records moved,
manifest `docs/research/v6_0_d0_relabel.json`). 1,431 of 2,244 done, 813 left (~23 h). Do not commit in research-v6.
Beside it: session "V6.0 enhancement build" (local_0fc69748-ef7c-4611-9779-f6866ac4c317, own worktree from research/v6,
branch v6-enhance) builds the data layer, CPU members, L2 options, H2O/FLAML options, all off by default; no GPU,
own venv, tests pinned to CPUs 6-7.
