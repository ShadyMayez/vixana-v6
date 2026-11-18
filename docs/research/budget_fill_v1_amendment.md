# budget_fill_v1: amendment 1 (where the cells run)

Written 2026-11-17 11:58, before any cell (the launcher was still waiting at its memory gate; no `launch.json`).

The lanes check that `backend/` and `tools/` are clean and equal to the registered trees
(`budget_fill_v1_code.json`). App work in the development worktree changes `backend/`, which would stop every lane.

So the run moves to its own checkout of the registered commit:

- `/home/shady/Vixana-V6-automl/.local-worktrees/budget-fill-v1`, detached at `46cedcd`;
- its `backend/` and `tools/` trees equal the registered ones (`ef42db94…`, `7b664331…`), clean;
- the ignored inputs (`artifacts/models`, `research_data`, `research_llm_cache`, `research_logs`, `venvs`) are
  symlinks to the development worktree's;
- results go to that checkout's `artifacts/research_runs/budget_fill_v1/`, and `decide` runs there.

Nothing else changes: options, rule, tasks, lanes and regime are as registered.

## Amendment 2 (2026-11-18 03:40): first run void for the CF arm (infrastructure)

**What happened.** The 3 lanes started at 02:19 from the frozen worktree (`.local-worktrees/budget-fill-v1` at 46cedcd)
and ended at 03:27.
- C0: 57 PASS, 1 cap-limited (dev 46939, 318 s).
- **CF: 58 of 58 FAILED in about 0.4 s each** with `FileNotFoundError: backend/vixana_engine/data/v5_2_portfolio.json`.

**Cause.**
- The CF arm runs through the `backend.vixana_engine` package, which reads its packaged copy of the portfolio from
  `backend/vixana_engine/data/`.
- That directory is matched by `.gitignore` (`data/`, line 92), so the copy was never in git and is absent from any
  clean checkout, including the frozen worktree.
- The packaged copy is byte-identical to the tracked `docs/research/v5_2_portfolio.json` (sha256
  `d6f7ee4520a93d0ff90fb17dd7e111ee1af59265a560232b0a5bee9703acb8f2`, checked in this worktree and in the frozen one).
- C0 (`vixana_core_v5_7_1`) reads the tracked path, which is why it ran.

**Consequence.** No CF cell ran, so there is no CF result. `decide` is not run on this attempt. The C0 scores were
seen; they are the frozen baseline and carry no information about CF.

**Proposed fix, for the reviewer's ruling:**
1. Copy the tracked file into the frozen worktree at `backend/vixana_engine/data/v5_2_portfolio.json` and verify its
   sha256 equals `d6f7ee45…acb8f2`. No code changes; the git-tree code-identity check is unaffected.
2. Archive the void run's directory and lane logs as `budget_fill_v1_void1`.
3. Rerun all 116 cells, both arms, in the registered order and conditions, so C0 and CF stay paired and
   interleaved.
4. Report both attempts.

**Product check (separate, done 03:50).** Any clean checkout lacks `backend/vixana_engine/data/v5_2_portfolio.json`,
and the desktop CI workflow builds from a clean checkout.
- No product path imports `backend.vixana_engine` today: the app and CLI use `backend.automl.vixana_engines`, which
  reads the tracked file.
- The local installs (`~/.local/opt/vixana-desktop`, `~/.local/share/vixana/cli`) do contain the copy.
- So the bug is **latent**. It must be fixed (track the file, or exempt the directory from `data/`) before any
  product path uses `backend.vixana_engine`, which includes shipping the fill arm.

### Amendment 2: reviewer ruling and execution (2026-11-18)

**Ruling.** Approved: a full rerun of all 116 cells, both arms, in the registered order and conditions. The void run
is archived as `budget_fill_v1_void1`, and both attempts are reported.
- The void run's C0 scores **were seen before the rerun**. C0 is the frozen baseline, its code is unchanged, and no CF
  output existed.
- The rerun's C0 values are the registered ones. The void-run C0 is reported separately and never substituted into
  `decide`.

**Condition 1: every ignored or untracked file the engine and the CF path can read.** I compared
`git status --ignored` in the working checkout (where the CF code works) with the frozen worktree, and grepped
`backend/vixana_engine` for file reads.
- Only in the working checkout, and read by the engine: **`backend/vixana_engine/data/v5_2_portfolio.json`** (the
  directory holds only that file).
- Read through the existing symlinks in the frozen worktree's `artifacts/` (not missing):
  - `artifacts/models` (ICL and GPU weights);
  - `artifacts/research_data` (tables);
  - `artifacts/venvs`.
- Ignored but not read by the engine or the cell path:
  - `backend/data/` (the app's sqlite stores);
  - `backend/outputs/`;
  - `outputs/`, `mlruns/`, `catboost_info/` (written, not read);
  - `dataset_benchmarks/*/data/`.

**Condition 2: the copy, recorded.** The run's code identity includes this untracked file:
- `backend/vixana_engine/data/v5_2_portfolio.json`, copied from the tracked `docs/research/v5_2_portfolio.json`;
- sha256 `d6f7ee4520a93d0ff90fb17dd7e111ee1af59265a560232b0a5bee9703acb8f2`, checked after the copy.

The git-tree identity check is unchanged; the file is git-ignored, so it does not make the tree dirty.

**Condition 3: uncounted smoke.** One CF cell on corpus_v1 confirmation table 1510 (569 rows, not among the 58),
budget 60 s, label `budget_fill_v1_smoke`, ran outside the counted directory. Result: PASS, 53 s wall. It shows only
that the CF arm starts and finishes; it is not evidence.

**Condition 4:** nothing else is changed: thresholds, order, caps, timeout and `decide` are as registered.

**Condition 5:** the fresh_source_v1 fetchers stay paused during the rerun.
