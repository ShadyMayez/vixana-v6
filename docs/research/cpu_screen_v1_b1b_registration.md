# cpu_screen_v1 B1b — registration (post-hoc, outside the ranking; before the first cell)

**Status.** Post-hoc, outside the ranking, no keep decision. B1 (C* = C0) stands whatever B1b shows. B1b asks one
question: does the Kumo CPU lane pay on the tables where it ran out of memory at the 3.5 GiB screen cap?

**Approvals.** Owner, asked "Run the B1b re-check (about 1.5 h) once the reviewer clears it?": **"Yes, after review"**.
Owner on compute: **"we can make give it more compute if it's better than v5.7.1"**, read as more memory per cell
only, with the same 300 s budget and 2 threads (matched budget). AutoGluon in v2 had 6 or 8 GiB. Reviewer: cleared on
the four conditions below.

## Design

- Units: the 9 design tables where only C3k was cap-killed in B1: 6, 12, 300, 1468, 1485, 4534, 40499, 46960, 46962;
  fold 0.
- Arms: C0 `vixana_core_v5_7_1` and C3k `vixana_core_v5_7_1k`, options `cpu_screen_v1_options.json` (unchanged, sha
  recorded in the code record).
- Both arms serial, one cell at a time, CPUs (1,5), **6 GiB cap**, swap 0, wall 1,800 s, **OOMPolicy=continue with the
  kill record**. This differs from B1, which ran under systemd's default OOMPolicy=stop with no recorder; B1b is not
  compared with B1 numbers without saying so.
- Order: per unit, C0 and C3k in a seeded order (seed 20261116), units in the listed order. The order is in the code
  record.
- Gate before each cell: ≥ 7 GiB available (cap + 1), ≥ 15 GB disk, AC power and no powersave profile, and no
  cpu_screen lane active (machine quiet). One validity retry on swap-out > 256 pages (as v2).
- Code identity per cell: `docs/research/cpu_screen_v1_b1b_code.json` (backend/ and tools/ trees, clean); the runner
  is `tools/research/b1b_run.py`. It includes the runner kill-detection fix (ac092e8).

## Analysis (stated now; descriptive only)

`docs/research/analysis/cpu_screen_b1b_analysis.py`. Per unit:

- the C3k vs C0 gain (sign convention of the registered B1 analysis);
- whether the Kumo lane fired (a gpu~ member in the ensemble) and its weight;
- memory.peak and serial wall time of each arm;
- oom_kill and the victim roles (main or worker).

Summary: won/lost/tied over the units where both arms scored, and the non-tied median. The wall times are recorded as
input to the serial time check that precedes any claim run.

Any cell with oom_kill ≥ 1 is reported with the victim's role. If C3k still dies at 6 GiB on a unit, that is a
result, not a rerun.

Cost: 18 cells, about 1.5 h; needs 7 GiB available before each cell.
