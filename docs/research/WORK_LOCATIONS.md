# Where Vixana's work lives (single map)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Updated 2026-11-05 21:50. **This file is the map.** If a location is not
listed here, it does not hold main work.

## Main work: the repo (internal NVMe)

| What | Where | In Git? |
|---|---|---|
| Repo, main branch | `~/Vixana-V6-automl` | yes |
| ML research: engine research cores, harness, docs, pre-registrations | worktree `~/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec`, branch `claude/vixana-v6-ml-handoff-8698ec` | **no**: 292 untracked files (backend/automl/v6/research_*, tools/research, docs/research, tests/vixana_engine) |
| Benchmark datasets | `dataset_benchmarks/` in the worktree, mirrored in `~/Vixana-V6-automl/dataset_benchmarks` (hard links, no extra space) | metadata only; `*/data/` ignored |
| Run receipts (final evaluation running) | worktree `artifacts/research_runs/` | no (ignored) |
| Python environments | worktree `artifacts/venvs/` | no (ignored) |
| Model weights | worktree `artifacts/models/` | no (ignored) |

## Temporary, to be folded into the repo after the final evaluation

| What | Where now | Plan |
|---|---|---|
| Engine consolidation P1/P2 (`backend/vixana_engine/`) | `~/vixana-engine-work/repo` (read-only copy plus the new package) | Move into the worktree once the evaluation ends and P3 passes, then delete the copy |
| OpenML download cache | `~/.cache/openml` (the frozen `dev_suite.CACHE` reads it) | Point `CACHE` at `dataset_benchmarks/` after the evaluation, then remove the cache |

## Not main work

- **External SSD** `/run/media/shady/RAPISCAN/vixana-dev`: scratch, the TMPDIR for engine development, and dated
  backups.
  - Last backup: `backups/worktree_untracked_20261105-2149.tar.gz` (292 files, sha256 1e6f7c5d…) and
    `engine_work_20261105-2149.tar.gz` (311717431404…).
  - Never the original copy of anything.
- **`~/.codex/Vixana V6`, `~/.codex/Vixana`:** old October Codex copies. 168 GB of their outputs is in the Trash,
  waiting for the owner to empty it.

## Risk to close

All research sources exist only as untracked files in one worktree, plus the external backup. Committing them to
the branch needs the owner's explicit go-ahead (repo rule: no commits unless asked). Until then, a dated backup goes
to the external SSD after every important change.
