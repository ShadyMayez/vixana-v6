# Core V6.0 / G6.0 build log

Spec: `docs/research/vixana_core_v6_0_spec.md` (draft 6, main checkout, untracked there), accepted by the owner on
2026-12-06 ("Accept draft 6"). Branch `research/v6`, this worktree. Nothing committed; nothing pushed.

## Step 1: environment (2026-12-08)

- `artifacts/models`, `research_data`, `research_llm_cache`, `research_logs` link to the handoff worktree's folders (as
  the v2-fair worktree does). `artifacts/venvs/` holds links to the existing comparator venvs plus two fresh ones.
- Locks, from the environments the frozen arms run in:
  - `requirements-v6-cpu.lock`: `python3.14 -m pip freeze` (system Python 3.14 plus `~/.local`, where the CPU core
    runs). 252 pins; torch 2.13.0+cpu, tabicl 2.2.0, lightgbm 4.6.0, catboost 1.2.10, xgboost 3.3.0, sklearn 1.8.0.
  - `requirements-v6-gpu.lock`: `artifacts/venvs/gpu/bin/python -m pip freeze` (that venv uses system site packages,
    so pip freeze lists everything it sees). 281 pins; torch 2.13.0+cu126.
  - `uv pip freeze` was not used: it lists only a venv's own packages, which would have missed everything the GPU venv
    reads from the system site.
- Fresh venvs `artifacts/venvs/v6cpu` and `v6gpu` (no system site packages), built with `uv pip sync` from the locks
  (PyTorch CPU / cu126 indexes as extra indexes), then `nvidia-ml-py` 13.615.71 added. Checked: every pin equals the
  lock (0 differences in 252 / 281); the only addition is `nvidia-ml-py`.
- `torch.AcceleratorError` exists in the GPU venv's torch (spec §4 step-1 check).

## Step 2: plan layer, "alone", member plan (2026-12-08)

- `config.py`, `presets.py`, `policy/plan.py`: from the earlier session (2026-12-06), unchanged except that
  `choose_p1b` also maps `plan_override["members"]` / `["drop_priority"]` to `member_plan` / `drop_priority` (the D0
  grid forces member sets through the override).
- Both cores: `choose_p1b` before any deadline; members outside `member_plan` and a dropped priority network are
  recorded as `PLAN_SKIPPED`; `choose_p2` after the screen; `lane_final="alone"` gives the best completed lane member
  weight 1.0 and skips level 2 / the stackers and ensemble selection (classification keeps the calibrate path); no
  completed lane member: the ensemble plus an `alone_fallback` note and receipt event.
- `compat.py`: `_gpu_routes` shared by `run_best_gpu` and the G6 arms; `run_v6_cpu`, `run_v6_gpu` (P1a after the lane
  rules); `ARMS` gains the five V6 keys; the config record leaves out every V6 field still at its default, so the
  frozen arms' records are unchanged; bundle `memory_cap_mb` becomes the route blocks' `cap_mb`.
- **Departure from the spec text:** spec §6 lists `_gpu_routes` as "`_lane_guard`, then `small_tabicl_rows`"; the
  frozen arm does `small_tabicl_rows` first, then the guard. The frozen order is kept, so `run_best_gpu` gives the same
  predictions (T1). For the record only; it changes nothing in V6.
- `replay` / `persist` needed no change: replay reads the run's weights, so a weight-1.0 lane member replays as is
  (T5a checks it).

## Step 4: receipts

- `receipts.py`: `Receipt` (schema of spec §5.1, atomic write after each phase, a 0.2 s RSS sampler over this process
  tree and a 0.5 s NVML sampler) and `NullReceipt`. Phase marks in both cores at the spec's 12 phases; `compat` opens the
  receipt (phase `prep`) when the route option `receipts` is on, passes it to the core, and closes it with the members
  and the final OOF score. The result carries it as `v6_receipt`.
- Not yet filled (filled by later steps): `shape`, `plan_frozen`, `plan_chosen`, `predicted` (step 7); member
  `family` is the learner name for now.

## Step 5: lane backstops

- `lanes/gpu.py`, all off unless `lane_status` is on (the frozen arms never set it):
  - `predict_stepdown(..., accel_oom)`: an `AcceleratorError` "out of memory" halves the context like
    `OutOfMemoryError`; any other `AcceleratorError` re-raises.
  - The lane child sets `oom_score_adj` 1000, runs the RSS watchdog (limit = clamp(baseline + 1.5 GiB, baseline +
    0.5 GiB, 0.6 × cap), baseline = a + b · rows · cols; exit 75 on a breach), and posts `("rss", peak)` at its end.
  - `collect` with `status`: 1 s polls with liveness checks; kills are exit 75, exit −9 or a `MemoryLimit` /
    `MemoryError` message; a deadline terminate is normal. `GpuLane.kill` and `rss_peak` reach the receipt.
  - `lane_off_rule`: applied in `run_v6_gpu` before P1a, in every G arm; it needs the D0 watchdog coefficients and
    never fires while they are `None`.

## Tests

| Test | Result (2026-12-08) |
|---|---|
| T1 light (`test_parity.py`, v6cpu, before the receipt and backstop edits) | 22 passed, 3 skipped (GPU) |
| T2a, T3, T5a, T7 (v6cpu) | 14 passed, 4 skipped (GPU / full profile), 1 xfailed (A1: the frozen CPU arm is not repeatable at 2 threads on binary-600, the same control as T1) |
| T1 full, GPU venv (final code) | 24 passed, 1 xfailed (A1 control) |
| T1 full, CPU venv (final code), first run | 1 failed: best_cpu multiclass-600 at 2 threads, max diff 7.5e-15 (engine vs frozen, frozen repeatable 3×) |
| the same case alone, twice; then the whole CPU suite again | passed; 12 passed — the 7.5e-15 is run-order dependent float noise at 2 threads, recorded here, not hidden |
| V6 tests, GPU venv, full profile | 28 passed; T2a GPU failed 4× because the **frozen** G arm cannot run with no budget (its `collect` waits on an infinite timeout: `OverflowError`, frozen code, not changed) |
| T2a GPU after the test fix (300 s budget, 1 thread, frozen oracle at soft_budget_factor 1.0 = "@tb") | 9 passed: `v6_0_gpu_off` equals frozen G-final@tb within 1e-6 with the real lane |

## Not done (next)

- Step 6: harness kinds `v6`, `v6s1`, `v6d0`, `systems.py` / `final_eval.py` / `run_fold.py` entries, T2b, then D0
  (about 2,100 cells, 190–200 h serial). **Needs the reviewer to sign the D0 registration first.**
- Step 7: cost and gain models, `choose.py` (prior and learned modes); T4, T5b.
- Levers 8 and 9 (technique scan, `v6_technique_scan_2026-12.md`): need the owner's go for the re-ranking.
