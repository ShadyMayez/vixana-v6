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
