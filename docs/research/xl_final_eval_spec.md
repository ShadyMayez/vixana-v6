# XL freeze and final-evaluation launch spec (draft for the reviewer)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Written 2026-11-05 after the gen_xl T12 check (T12 rejected) and before
any XL or reserve cell is run. Nothing here runs until the reviewer signs off.

## 1. Frozen versions (no fix passed its system-level check)

| Line | Options key | Content |
|---|---|---|
| GPU | `vixana_g1_2@final` | G1.1 + Kumo row guard: `lane_guard: rows`, `nn_fix: false`, `small_tabicl_rows: 0`, `small_rows: 400`, `small_prior: 1.0`. Same code as Stage L's G1.2 with both removed switches off (11-05 00:20 ruling). |
| CPU | `vixana_core_v5_7_1` | V5.7.1 unchanged (`core_v5_7_1_freeze.json`, < 400-row guard). Nothing from V5.7.3. |

Rejected or removed, and not in the freeze: T9, T11, T12, TabICL OOF, nn_fix, lane TabICL < 1,000 rows. The combined
check is therefore empty. Known handicap recorded: above 30k training rows both lines select on one 80/20 holdout
(no CV, no stack level), which covers all 10 XL tasks.

Freeze files are `core_g1_final_freeze.json` and `core_v5_7_1_final_freeze.json`, each with source sha256s and a
snapshot in `prereg_snapshots/`.
- The engine sources are byte-identical to the G1.2 and V5.7.1 freezes.
- The harness files changed since then (T12 arms, raw strings, Amendment 5) are listed in each file.
- `vs_ag.g_route_check` must show no `nn` / `tabicl` route tag.

## 2. Harness (new files only; frozen-hash files untouched)

- `docs/research/final_eval_options.json` holds the six keys:
  - `vixana_g1_2@final` (as above);
  - `vixana_core_v5_7_1`;
  - `autogluon163` and `autogluon163gpu` (category arms, as registered);
  - `autogluon163@raw` and `autogluon163gpu@raw` (`ag_raw_strings: true`, otherwise identical);
  - `framework_budget` 300 and `framework_budget_xl` 1800.
- `tools/research/final_eval.py` holds the serial runner (Amendment 7) and the analysis (Amendments 4 + 7).
  `vs_ag.py` and `systems.py` are not edited, so their hashes in the freeze files stay valid.
- **Primary pairs, against the raw arms:** G-final vs `autogluon163@raw`, G-final vs `autogluon163gpu@raw`, and
  V5.7.1 vs `autogluon163@raw`.
- **Secondary pairs:** the same three against the category arms.
- **Rules:** the per-pair rule on XL, on the reserve, and pooled; the "beats" rule; extreme on its completed tasks
  (≥ 8 needed); the Amendment 7 memory-limited exclusion, counts and stop rule.
- **Reported:** failure counts per arm with causes; the special_features report; the absolute-difference column;
  and the < 0.02 reference-loss flag.
- Reserve specs follow Amendment 6.

## 3. Scheduling under Amendment 7 (memory protocol)

The machine has 15.4 GiB, and MemAvailable is about 9.3-10.8 GiB with the desktop session. Amendment 7 gates every
cell at MemAvailable ≥ 9 GiB, so only one cell runs at a time: **both the reserve and XL run serially**. Per-run
CPUs, budget, wall and memory cap are as registered.

- **Reserve (14 tasks, folds 0-2, 300 s, 6 GiB cap):** 252 cells. Order: tasks smallest first, then fold, then the
  6 systems in a seeded permutation per task and fold, so drift in machine state does not line up with one system.
  Estimate **about 25-28 h**.
- **XL (10 tasks, fold 0, 1,800 s budget, 3,600 s wall, 12 GiB cap):** 60 cells. Same ordering rule. Estimate
  **35-60 h**.
- The reserve runs first: its cells are short, so harness problems show up early.
- Hardware: the GPU systems on cores 0-1 and the CPU systems on cores 2-3, 2 CPUs per run as registered.
- Each cell gets the `sys_check.run_xl`-style record (memory and swap counters at start and end; validity; one
  re-run; verdict), plus the Amendment 7 AutoGluon log classification.
- The runner is started as a `systemd-run --user` unit, with a watchdog unit and an in-session alert.

## 4. Disk (Amendment 7 addendum, item 10)

- Now: 9.7 GB free, and research_runs is 14 GB. The runner refuses a cell below 15 GB, and XL starts only with
  ≥ 25 GB free.
- Disk errors (ENOSPC, "No space left") are classified like memory skips.
- The big non-research consumers are the owner's to clear: ~/.local/share/Trash 34 GB and ~/.cache/uv 29 GB
  (pip 3.9 GB, huggingface 6.5 GB is in use). Nothing is deleted without the owner.

## 5. Conditions (reviewer B1-B4)

- **B1:** Amendment 7 and its addendum are registered (preregistration a1850e5e…, snapshot).
- **B2:** the G-final smoke (gen_xl 41708, 45081) is running now, before the reserve, and must pass before XL.
- **B3:**
  - (a) `harness_changes_since_L.md`.
  - (b) The identity check is queued as a systemd unit; it starts when the smoke ends.
  - (c) The freeze files record the current sha256 of all sources, plus the changed-since-L reference.
- **B4:** the runner's 15/25 GB gates and the disk-error class are in; space waits on the owner.
