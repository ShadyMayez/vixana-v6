#!/bin/sh
# Daily progress commit to main (owner request 2026-11-13).
# Appends one line to docs/progress/DAILY_LOG.md on origin/main without
# touching any checkout: temp index + commit-tree + push.
set -eu
REPO=/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec
cd "$REPO"
export GIT_AUTHOR_NAME=ShadyMayez GIT_COMMITTER_NAME=ShadyMayez
export GIT_AUTHOR_EMAIL=203554638+ShadyMayez@users.noreply.github.com
export GIT_COMMITTER_EMAIL=$GIT_AUTHOR_EMAIL
F=docs/progress/DAILY_LOG.md
LOG=artifacts/research_runs/vs_autogluon_v2_run.log
day=$(date +%F)
git fetch -q origin main
base=$(git rev-parse origin/main)
old=$(git show "$base:$F" 2>/dev/null || printf '# Daily progress log\n\n| Date | Research branch head | v2 cells done (of 720) | Pass | Failed |\n|---|---|---|---|---|\n')
printf '%s' "$old" | grep -q "^| $day " && { echo "already logged $day"; exit 0; }
done_n=0; pass=0; fail=0
if [ -f "$LOG" ]; then
  done_n=$(grep -cE '^[0-9:]+ v2 [0-9]+ fold[0-9] [^ ]+: ' "$LOG" || true)
  pass=$(grep -cE '^[0-9:]+ v2 [0-9]+ fold[0-9] [^ ]+: PASS' "$LOG" || true)
  fail=$((done_n - pass))
fi
head=$(git log -1 --format='%h %s' HEAD | cut -c1-70 | tr '|' '/')
new=$(printf '%s\n| %s | %s | %s | %s | %s |\n' "$old" "$day" "$head" "$done_n" "$pass" "$fail")
blob=$(printf '%s\n' "$new" | git hash-object -w --stdin)
IDX=$(mktemp); trap 'rm -f "$IDX"' EXIT
GIT_INDEX_FILE=$IDX git read-tree "$base"
GIT_INDEX_FILE=$IDX git update-index --add --cacheinfo 100644,"$blob","$F"
tree=$(GIT_INDEX_FILE=$IDX git write-tree)
c=$(git commit-tree "$tree" -p "$base" -m "progress: daily log $day (v2 $done_n/720 cells)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
git push -q origin "$c:refs/heads/main"
echo "pushed $c to main"
