# Locations

Base: /home/shady/Vixana-V6-automl/.claude/worktrees/epic-benz-9f550d (worktree of the app session; this folder lives here)

| What | Path | Branch |
|---|---|---|
| Run harness + registration + analysis | .local-worktrees/v2-fair | research/v2-fair (from v2-harness 3090ef6; backend = v2 code record fb50604) |
| Paper (rewritten) | .local-worktrees/paper-review/paper/main.tex (old: main_v1_before_review.tex) | research/paper-review-v1 (from handoff 22f8c3a) |
| Review standard | .local-worktrees/paper-review/paper/review/paper-review-standard.md | |
| Old v2 receipts | /home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec/artifacts/research_runs/vs_autogluon_v2_run | |
| Session notes (family) | /home/shady/.config/Claude/side-session-notes/local_e6d1e783-8cb3-4672-9044-379b64bac2b5/paper-review-ledger.md | |

Key files in v2-fair: tools/research/v2_fair_run.py (driver), tools/research/fm_only.py (Kumo alone),
docs/research/v2_fair_v1_registration.md, docs/research/v2_fair_v1_options.json,
docs/research/analysis/v2_fair/{fair_analysis.py, index_audit.py, *.json}, artifacts/research_runs/v2_fair_launch.sh.

Commit (pending the owner's OK in the paper session):
  cd .local-worktrees/v2-fair && git add tools/research docs/research && git commit -m "research: v2_fair_v1 harness"
Launch after commit:
  systemd-run --user --unit=vixana-v2-fair --working-directory=$PWD artifacts/research_runs/v2_fair_launch.sh
Build paper: cd .local-worktrees/paper-review/paper && podman run --rm -v "$PWD:/paper:Z" -w /paper vixana-tex latexmk -pdf main.tex
