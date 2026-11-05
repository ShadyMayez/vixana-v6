# Engine work beside the final evaluation: overlap log and sensitivity analysis (registration)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Registered 2026-11-05 ~21:15 EET, at the reviewer's request (items 1-6). At
that point 69 of 312 cells were complete; no score of the final evaluation had been read or analysed.

## 1. Why

The engine clean-up (`engine_consolidation_plan.md`) runs on the same laptop as the final evaluation (vixana-final).
- The i5-11300H pairs its hyperthreads as (0,4), (1,5), (2,6), (3,7), confirmed by `lscpu -e=CPU,CORE`. Any CPU
  work therefore shares physical cores and turbo headroom with the running cell, whatever its affinity or nice.
- Memory use can hold the next cell at the 9 GiB gate, or push a running cell into swap.

The cell records do not capture any of this. So it is logged separately, and the result is re-computed without the
affected cells.

## 2. Activity before this registration (complete list, from the user journal)

| Window (EET, 11-05) | What | CPU | Memory peak | Overlapping cell |
|---|---|---|---|---|
| ~20:30-20:48 | Short read-only scripts (AST/diff of sources, hashing, `grep`), unconfined | each < ~2 s, not logged individually | < 200 MB | 23380 fold2 vixana_core_v5_7_1 (20:39:43-20:43:57), 23380 fold2 autogluon163gpu@raw (20:44:04-20:49:18) |
| 20:49:07-20:49:53 | pytest red run (frozen arm ×2, light profile), scope on CPUs 6-7 | 75.4 s | 611 MB | 23380 fold2 autogluon163gpu@raw, last 11 s |
| 20:49:56-20:49:59 | pytest (import error only) | 2.9 s | 228 MB | none |
| 20:51:18-20:51:26 | Codex P1 attempt 1 (model refused) | 4.7 s | 709 MB | none |
| 20:51:49-20:54:01 | Codex P1 attempt 2, stopped on the reviewer's message; wrote nothing | 9.8 s | 900 MB | none |

**Gate stall.**
- From 20:49:18 to 21:12:06 no cell started, because MemAvailable was below 9 GiB. The next cell was
  23380 fold2 autogluon163, scope suffix 1793905926.
- Main cause: a second 653 MB copy of the Claude desktop AppImage, unpacked into tmpfs /tmp at 20:49:10, while
  the app restarted and no process used it. With the owner's approval it was deleted at ~21:11, and the runner
  resumed.
- My pytest (611 MB, until 20:49:53) and Codex (up to 900 MB, until 20:54:01) added to the shortfall inside that
  window.
- A gate wait delays the evaluation but does not change any cell. It is reported here, not excluded.

## 3. Activity from now on

- **Engine code** is written by an in-process helper agent in a separate copy, `/home/shady/vixana-engine-work/repo`
  (owner decision, 21:1x). The copy is read-only except `backend/vixana_engine/`.
  - It starts no extra large process.
  - **No tests, Codex runs or Python executions** of engine code happen until the final evaluation ends.
  - The only exception is static checks: `python3 -m py_compile` and `ast` parsing, each under 1 s CPU.
- **Sampler.** Every 15 s, unit `vixana-activity-sampler` (CPUQuota 5%, nice 19) writes cpu.stat `usage_usec` of
  every `vixana-engine-*` and `vixana-cell-*` cgroup to `/home/shady/vixana-engine-work/activity/cpu_samples.tsv`.
- **Naming.** Any further engine-work process that is not in-process runs as a systemd unit named
  `vixana-engine-*`, with:
  - CPUQuota=50%, MemoryMax=1500M, MemorySwapMax=0;
  - Nice=19, CPUAffinity=7;
  - environment CUDA_VISIBLE_DEVICES="".
- **Hash manifest.** `python3 /home/shady/vixana-engine-work/manifest.py snap <name>` hashes every *.py under
  `backend/` and `tools/`, plus `docs/research/*freeze*.json` and `final_eval_options.json`, in the evaluation
  worktree. `p1_before` was taken at 21:0x: 797 files, digest b7e59ec97c6e1dc9. Before and after every package:
  `manifest.py diff p1_before <name>`. Any change stops the work and is reported to the owner and the reviewer.

## 4. Sensitivity analysis (fixed now, computed with the final analysis)

1. **Cell windows.**
   - Start: the epoch suffix of the cell's scope unit name.
   - End: the journal line "Consumed … over <wall>" at scope stop, or, if that line is missing, the last sampler
     row for the scope plus 15 s.
2. **Engine CPU in a window.**
   - Sampler deltas of `vixana-engine-*` units, spread uniformly over each 15 s interval.
   - For units with no samples (the table in §2), the journal "Consumed" total, spread uniformly over the unit's
     wall window.
   - The unconfined scripts of §2 count as 2 s each, spread uniformly over 20:30-20:49. This deliberately
     overstates them.
3. **Flag.** A cell is flagged when engine CPU inside its window is above **5% of one core averaged over the
   cell's wall time**: engine CPU-seconds > 0.05 × wall seconds. The registered estimate is that 23380 fold2
   autogluon163gpu@raw is flagged, at about 18 s / 314 s ≈ 5.8%.
4. **Re-computation.**
   - Remove every pair row that contains a flagged cell, using the same fold-level pairing as `final_eval.pair`.
   - Then re-compute, with the registered rules unchanged and n reported:
     - (a) the headline "beats" verdict;
     - (b) the reserve + XL (one-regime) result.
5. **Fixed interpretation.**
   - Same verdict on both: the result is reported as robust to concurrent engineering activity, with the flagged
     count.
   - Any verdict changes: the headline stays the registered one. In the same sentence it says that the verdict
     does not hold without the k flagged cells, and gives the re-computed verdict and n.
6. **Library identity (reviewer item 3).** The analysis also checks that `environment()` package versions are
   identical in every cell, per arm. Any difference is reported per cell. A changed version in a flagged cell is
   reported, never excluded silently. This runs in a separate analysis script, not by editing `final_eval.py`.

## 5. P3 equivalence (reviewer item 6, registered now, run after the evaluation)

- **Comparison.** A fresh run of the frozen arms against the new engine:
  - on the same dev tables, at the same seeds, with the balanced power profile, one at a time;
  - never against old receipts;
  - never on reserve, XL or held-out tables.
- **"Exact" means all three:**
  - the same ensemble members and weights;
  - the same route string;
  - bitwise-equal predictions.
- **Tolerances.** Any 1e-12 tolerance is named per table in a file written before the run. The default is none.
