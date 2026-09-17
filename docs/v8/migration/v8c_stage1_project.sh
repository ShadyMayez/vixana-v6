#!/usr/bin/env bash
# V-8c STAGE 1 — identities + project at /srv/vixana. ⛔ NO CUSTODY MATERIAL IS TOUCHED.
#
# ⛔ WRITTEN BY THE AGENT. READ IT BEFORE YOU RUN IT.
#
# ── two defects in the previous version, corrected here ──────────────────
#
# 1. `git bundle verify "$BUNDLE"` needs a repository as CWD. Run from ~/Downloads it
#    failed with "need a repository to verify a bundle", and `set -e` aborted the
#    script. My test passed only because I ran it INSIDE the worktree — I verified a
#    command in a context that did not match where it runs. Every git invocation below
#    is now `git -C <explicit repo>` and works from any caller cwd.
#
# 2. ⛔ IT STAGED THE WRONG TREE. It rsynced /home/shady/Vixana, which is `main`
#    (124 commits) with the V-8c work living in a NESTED WORKTREE. The staged tree had
#    no docs/v8/migration at all, and the nested .claude/worktrees/*/.git is a file
#    pointing back into /home/shady — unreadable by vixana-agent, so it was broken on
#    arrival. Had step 4 completed, `git reset --hard HEAD` would have reset the tree to
#    main and silently discarded the V-8c work.
#
#    /srv/vixana is now a CLEAN CLONE from a single-branch bundle with
#    claude/quirky-wiles-0f77d6 explicitly checked out. No rsync of a working tree, no
#    nested worktrees, no .git pointing anywhere outside /srv, and NO RESET.
#
# Proven from a non-repo cwd before shipping: 243 commits, branch checked out,
# docs/v8/migration present, 0 modified files, 0 references to /home/shady under .git.
set -euo pipefail

SRC_REPO="/home/shady/Vixana/.claude/worktrees/quirky-wiles-0f77d6"
BRANCH="claude/quirky-wiles-0f77d6"
PROJECT_DST="/srv/vixana"
BUNDLE="/var/tmp/v8c-history.bundle"      # ⛔ outside the agent tree: a transfer
                                          # artifact is not project content
LOCK_NAME="v8c-lock-3.12.13.txt"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $EUID -ne 0 ]]; then echo "run as root: sudo $0" >&2; exit 2; fi
OWNER="${SUDO_USER:?run via sudo so the owner is known}"

echo "== 1. identities =="
getent group  vixana-clients >/dev/null || groupadd --system vixana-clients
getent passwd vixana-custody >/dev/null || \
  useradd --system --no-create-home --shell /usr/sbin/nologin vixana-custody
getent passwd vixana-agent   >/dev/null || \
  useradd --system --no-create-home --shell /bin/bash --groups vixana-clients vixana-agent
gpasswd -d vixana-custody vixana-clients 2>/dev/null || true   # the signer is not a client of itself
id -nG "$OWNER" | tr ' ' '\n' | grep -qx vixana-clients || usermod -aG vixana-clients "$OWNER"

for u in vixana-agent vixana-custody; do
  if id -nG "$u" | tr ' ' '\n' | grep -qxE 'wheel|sudo|admin'; then
    echo "⛔ ABORT: $u is in a privileged group. The boundary would be decorative." >&2
    exit 3
  fi
done

echo "== 2. interpreter at the version the lock was taken against =="
[[ -x /usr/bin/python3.12 ]] || { echo "⛔ ABORT: run: sudo dnf install -y python3.12" >&2; exit 4; }
test "$(/usr/bin/python3.12 -c 'import platform;print(platform.python_version())')" = "3.12.13" \
  || { echo "⛔ ABORT: /usr/bin/python3.12 is not 3.12.13" >&2; exit 5; }

echo "== 3. preserve any previous staging — NEVER DELETE =="
# ⛔ The failed first attempt is not custody evidence, but it is also not rubbish: it is
# the record of what went wrong. Renamed, never removed.
if [[ -e "$PROJECT_DST" ]]; then
  FAILED="${PROJECT_DST}.failed-stage-$(date +%Y%m%dT%H%M%S)"
  mv "$PROJECT_DST" "$FAILED"
  echo "   previous staging preserved at $FAILED"
fi

echo "== 4. sanitized single-branch bundle =="
# ⛔ A BUNDLE CARRIES OBJECTS AND REFS ONLY — no config, no remotes, no hooks, no
# credential helper. `--all` was wrong: from a worktree its HEAD resolved oddly and a
# clone checked out `main`. Bundling the ONE branch makes the checkout unambiguous.
rm -f "$BUNDLE"
sudo -u "$OWNER" git -C "$SRC_REPO" bundle create "$BUNDLE" "$BRANCH"
git -C "$SRC_REPO" bundle verify "$BUNDLE" >/dev/null      # -C: works from any cwd
chmod 0644 "$BUNDLE"

echo "== 5. clean clone with the branch EXPLICITLY checked out =="
git clone -q -b "$BRANCH" "$BUNDLE" "$PROJECT_DST"
git -C "$PROJECT_DST" remote remove origin 2>/dev/null || true
# ⛔ NO `git reset --hard`. The clone IS the tree; there is nothing to reset to, and the
# previous version's reset would have thrown the branch away.
test "$(git -C "$PROJECT_DST" rev-parse --abbrev-ref HEAD)" = "$BRANCH" \
  || { echo "⛔ ABORT: clone is not on $BRANCH" >&2; exit 6; }
test -d "$PROJECT_DST/docs/v8/migration" \
  || { echo "⛔ ABORT: docs/v8/migration absent — wrong branch staged" >&2; exit 7; }
# ⛔ A NESTED WORKTREE WOULD CARRY A .git FILE POINTING INTO /home/shady.
rm -rf "$PROJECT_DST/.claude/worktrees"
# ⛔ POINTERS ONLY, AND IT REPORTS WHAT IT FINDS.
# The previous check grepped the WHOLE of .git for the string. 142 tracked files
# legitimately contain "/home/shady" as CONTENT — this project's own docs and scripts
# say it constantly — so the check conflated "a git pointer into the home" (the real
# hazard) with "a blob mentions a path" (expected and harmless). It fired on transient
# object state, printed no evidence, and was therefore undiagnosable after the fact.
# A check that cannot tell you WHY it failed is not a check.
POINTERS=()
for f in config HEAD commondir gitdir packed-refs objects/info/alternates; do
  [[ -f "$PROJECT_DST/.git/$f" ]] && POINTERS+=("$PROJECT_DST/.git/$f")
done
while IFS= read -r -d '' f; do POINTERS+=("$f"); done \
  < <(find "$PROJECT_DST/.git/worktrees" -type f -print0 2>/dev/null)
# a working-tree `.git` that is a FILE is a worktree pointer, not a repository
while IFS= read -r -d '' f; do POINTERS+=("$f"); done \
  < <(find "$PROJECT_DST" -name .git -type f -print0 2>/dev/null)

LEAKS=""
for f in "${POINTERS[@]:-}"; do
  [[ -n "$f" && -f "$f" ]] || continue
  if grep -Hn '/home/shady' "$f" 2>/dev/null; then LEAKS="yes"; fi
done
if [[ -n "$LEAKS" ]]; then
  echo "⛔ ABORT: the lines above are git POINTERS into /home/shady; vixana-agent" >&2
  echo "   cannot follow them and the repository would be broken on arrival." >&2
  exit 8
fi
echo "   no git pointer references /home/shady"

echo "== 6. untracked runtime data: NOTHING is synced yet =="
# ⛔ AN EXPLICIT ALLOWLIST, DERIVED, AND IT IS CURRENTLY EMPTY. The tracked clone
# already carries docs/v6/fixtures/v6_regression_study.csv, the only repo-relative data
# source the governed pipeline reads. The classification source is
# _CLASSIFICATION_SOURCE = "/home/shady/Vixana/test/nada test/train.csv" — an ABSOLUTE
# path into the 0700 home, one of 14 hardcoded /home/shady references under backend/.
# Copying that file would not help: the CONSTANT must change. That is a code fix, not a
# sync, and it is deliberately not bundled into a host migration.
#
# Nothing large, nothing artifact-shaped (B[V5Pipeline.run], catboost_*, wp0_v13_*),
# and no PDFs are copied. Add entries here only with evidence that something needs them.
ALLOWLIST=()
for rel in "${ALLOWLIST[@]:-}"; do
  [[ -n "$rel" ]] || continue
  install -d "$(dirname "$PROJECT_DST/$rel")"
  cp -a "/home/shady/Vixana/$rel" "$PROJECT_DST/$rel"
  echo "   synced $rel"
done
echo "   allowlist is empty by design; the clone is tracked files only"

echo "== 7. venv rebuilt FROM THE LOCK ONLY =="
# ⛔ NO `pip install --upgrade pip`, NO UNPINNED RESOLUTION. --no-deps means the lock is
# the complete answer and pip resolves nothing.
test -f "$HERE/$LOCK_NAME" || { echo "⛔ ABORT: $LOCK_NAME missing" >&2; exit 9; }
/usr/bin/python3.12 -m venv "$PROJECT_DST/backend/.venv312"
"$PROJECT_DST/backend/.venv312/bin/python" -m pip install --no-deps --no-input \
  -q -r "$HERE/$LOCK_NAME"

echo "== 8. ownership =="
chown -R vixana-agent:vixana-clients "$PROJECT_DST"
find "$PROJECT_DST" -type d -exec chmod 2775 {} +

cat <<'NEXT'

== STAGE 1 COMPLETE. ⛔ NO CUSTODY MATERIAL HAS BEEN TOUCHED. ==
Prove the staged tree is usable BY THE AGENT IDENTITY before stage 2:

  sudo -u vixana-agent /srv/vixana/backend/.venv312/bin/python \
       /srv/vixana/docs/v8/migration/v8c_stage_verify.py

Only if that passes, run stage 2.
NEXT
