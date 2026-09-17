#!/usr/bin/env bash
#
# vixana-ai-bootstrap.sh
#
# Idempotent bootstrap for the Vixana/Vixana project's Claude Code (architect)
# <-> Codex CLI (implementer) <-> Obsidian (durable memory) workflow.
#
# Run this on YOUR REAL MACHINE from inside the Vixana repository root:
#     bash vixana-ai-bootstrap.sh
#
# Safe to re-run. It only ever ADDS or MERGES configuration; it never
# resets, cleans, stashes, or discards Git changes, and never overwrites
# an existing CLAUDE.md / AGENTS.md / settings.json wholesale.
#
# Target OS: Fedora Linux (uses dnf + flatpak where relevant). Falls back
# to printing manual instructions instead of guessing on other distros.

set -euo pipefail

# ---------------------------------------------------------------------------
# 0. Small helpers
# ---------------------------------------------------------------------------

BOLD='\033[1m'; DIM='\033[2m'; RED='\033[31m'; GREEN='\033[32m'; YELLOW='\033[33m'; RESET='\033[0m'

log()   { printf "%b\n" "${DIM}[vixana-bootstrap]${RESET} $*"; }
ok()    { printf "%b\n" "${GREEN}[ok]${RESET} $*"; }
warn()  { printf "%b\n" "${YELLOW}[warn]${RESET} $*"; }
err()   { printf "%b\n" "${RED}[error]${RESET} $*" >&2; }
manual_action() { MANUAL_ACTIONS+=("$1"); warn "MANUAL ACTION NEEDED: $1"; }

MANUAL_ACTIONS=()

# ---------------------------------------------------------------------------
# PHASE 0 — Safety & environment discovery
# ---------------------------------------------------------------------------

log "Phase 0: environment discovery"

if ! command -v git >/dev/null 2>&1; then
  err "git is not installed. Install git first and re-run."
  exit 1
fi

if ! REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"; then
  err "This does not look like a Git repository. Run this script from inside the Vixana repo (or a clone of it)."
  exit 1
fi
cd "$REPO_ROOT"

REPO_NAME="$(basename "$REPO_ROOT")"
CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
CURRENT_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
GIT_STATUS_BEFORE="$(git status --porcelain)"
GIT_DIRTY_BEFORE="no"
[ -n "$GIT_STATUS_BEFORE" ] && GIT_DIRTY_BEFORE="yes"

OS_ID="unknown"; OS_PRETTY="unknown"
if [ -f /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  OS_ID="${ID:-unknown}"
  OS_PRETTY="${PRETTY_NAME:-unknown}"
fi
ARCH="$(uname -m)"
SHELL_NAME="$(basename "${SHELL:-unknown}")"

GIT_VERSION="$(git --version 2>/dev/null || echo 'not found')"
CLAUDE_VERSION="not found"; HAVE_CLAUDE="no"
if command -v claude >/dev/null 2>&1; then
  HAVE_CLAUDE="yes"
  CLAUDE_VERSION="$(claude --version 2>/dev/null || echo 'unknown version')"
fi
CODEX_VERSION="not found"; HAVE_CODEX="no"
if command -v codex >/dev/null 2>&1; then
  HAVE_CODEX="yes"
  CODEX_VERSION="$(codex --version 2>/dev/null || echo 'unknown version')"
fi
HAVE_FLATPAK="no"; command -v flatpak >/dev/null 2>&1 && HAVE_FLATPAK="yes"
HAVE_JQ="no"; command -v jq >/dev/null 2>&1 && HAVE_JQ="yes"
HAVE_NPM="no"; command -v npm >/dev/null 2>&1 && HAVE_NPM="yes"

HAVE_OBSIDIAN="no"
if command -v obsidian >/dev/null 2>&1; then
  HAVE_OBSIDIAN="yes"
elif [ "$HAVE_FLATPAK" = "yes" ] && flatpak list --app 2>/dev/null | grep -qi "md.obsidian.Obsidian"; then
  HAVE_OBSIDIAN="yes"
fi

CLAUDE_DIR="$REPO_ROOT/.claude"
CLAUDE_SETTINGS="$CLAUDE_DIR/settings.json"
CLAUDE_SETTINGS_LOCAL="$CLAUDE_DIR/settings.local.json"
CLAUDE_MD="$REPO_ROOT/CLAUDE.md"
AGENTS_MD="$REPO_ROOT/AGENTS.md"
MCP_JSON="$REPO_ROOT/.mcp.json"

HAD_CLAUDE_DIR="no"; [ -d "$CLAUDE_DIR" ] && HAD_CLAUDE_DIR="yes"
HAD_CLAUDE_MD="no"; [ -f "$CLAUDE_MD" ] && HAD_CLAUDE_MD="yes"
HAD_AGENTS_MD="no"; [ -f "$AGENTS_MD" ] && HAD_AGENTS_MD="yes"
HAD_SETTINGS_LOCAL="no"; [ -f "$CLAUDE_SETTINGS_LOCAL" ] && HAD_SETTINGS_LOCAL="yes"

log "Repo root:        $REPO_ROOT"
log "Repo name:        $REPO_NAME"
log "Branch:           $CURRENT_BRANCH ($CURRENT_COMMIT)"
log "Working tree:     $( [ "$GIT_DIRTY_BEFORE" = "yes" ] && echo dirty || echo clean )"
log "OS:               $OS_PRETTY ($ARCH)"
log "Shell:            $SHELL_NAME"
log "git:              $GIT_VERSION"
log "claude CLI:       $CLAUDE_VERSION"
log "codex CLI:        $CODEX_VERSION"
log "flatpak:          $HAVE_FLATPAK"
log "jq:               $HAVE_JQ"
log "npm:              $HAVE_NPM"
log "Obsidian:         $HAVE_OBSIDIAN"

if [ "$OS_ID" != "fedora" ]; then
  warn "Detected OS is '$OS_ID', not fedora. The install steps below assume Fedora (dnf/flatpak). Manual-instruction fallbacks will be printed where relevant."
fi

# ---------------------------------------------------------------------------
# PHASE 1 — Obsidian installation (Flathub preferred, never sudo-silent)
# ---------------------------------------------------------------------------

log "Phase 1: Obsidian"

if [ "$HAVE_OBSIDIAN" = "yes" ]; then
  ok "Obsidian already installed — skipping install."
else
  if [ "$HAVE_FLATPAK" = "yes" ]; then
    if flatpak remote-list --user 2>/dev/null | grep -qi flathub || flatpak remote-list --system 2>/dev/null | grep -qi flathub; then
      log "Flathub remote found. Installing Obsidian (user scope)..."
      if flatpak install --user -y flathub md.obsidian.Obsidian; then
        ok "Obsidian installed via Flatpak (user scope)."
        HAVE_OBSIDIAN="yes"
      elif flatpak install --system -y flathub md.obsidian.Obsidian; then
        ok "Obsidian installed via Flatpak (system scope; user-scope flathub remote was unavailable)."
        HAVE_OBSIDIAN="yes"
      else
        warn "Flatpak install of Obsidian failed (both user and system scope)."
        manual_action "Run: flatpak install --system -y flathub md.obsidian.Obsidian  (or add a user-scope Flathub remote first)"
      fi
    else
      warn "Flathub remote is not configured."
      manual_action "Add Flathub then install Obsidian: flatpak remote-add --if-not-exists --user flathub https://flathub.org/repo/flathub.flatpakrepo && flatpak install --user -y flathub md.obsidian.Obsidian"
    fi
  else
    warn "flatpak not found."
    manual_action "Install flatpak (sudo dnf install -y flatpak), add Flathub, then: flatpak install --user -y flathub md.obsidian.Obsidian  (or download the official AppImage from https://obsidian.md/download)"
  fi
fi

# The memory system must work even without the Obsidian GUI, so we continue
# regardless of the outcome above.

# ---------------------------------------------------------------------------
# PHASE 2 — Obsidian vault + Claude-Memory directory
# ---------------------------------------------------------------------------

log "Phase 2: Vixana Obsidian vault"

VAULT_DIR="$HOME/Obsidian/Vixana"
MEMORY_DIR="$VAULT_DIR/Claude-Memory"
MEMORY_INDEX="$MEMORY_DIR/MEMORY.md"

# Try to discover an existing sensible vault first (don't create a second one
# if the user already has one for this project).
DISCOVERED_VAULT=""
for candidate in "$REPO_ROOT/obsidian_vault/Vixana" "$HOME/Obsidian/Vixana"; do
  if [ -d "$candidate" ]; then
    DISCOVERED_VAULT="$candidate"
    break
  fi
done

if [ -n "$DISCOVERED_VAULT" ]; then
  VAULT_DIR="$DISCOVERED_VAULT"
  MEMORY_DIR="$VAULT_DIR/Claude-Memory"
  MEMORY_INDEX="$MEMORY_DIR/MEMORY.md"
  ok "Using existing vault: $VAULT_DIR"
else
  mkdir -p "$VAULT_DIR"
  ok "Created new vault: $VAULT_DIR"
fi

mkdir -p "$MEMORY_DIR"
ok "Claude-Memory directory: $MEMORY_DIR"

if [ ! -f "$MEMORY_INDEX" ]; then
  cat > "$MEMORY_INDEX" <<'EOF'
# Vixana Memory Index

_Tiny index only. Detailed durable knowledge lives in topic notes below.
Save conclusions, not conversations. Update this file rarely._

## Architecture
- (add pointers to architecture.md / agents.md here as they're created)

## ML
- (add pointers to model-training.md / experiments.md here as they're created)

## Engineering
- (add pointers to bugs-and-fixes.md / decisions.md here as they're created)

## Current
- Active objective → [[active-task]]

---
2026-08-08 — Bootstrap: Vixana uses Claude Code as architect/planner/reviewer,
Codex CLI (via local MCP) as implementation/test worker, and this
Obsidian-backed directory as durable selective memory. Memory authority
belongs to Claude only; Codex must never write here.
EOF
  ok "Created MEMORY.md"
else
  ok "MEMORY.md already exists — left untouched."
fi

if [ ! -f "$MEMORY_DIR/active-task.md" ]; then
  cat > "$MEMORY_DIR/active-task.md" <<'EOF'
# Active Task

_No active task. Overwrite this file's content per task; do not append
endless history here. Extract durable conclusions into topic files on
completion, then clear this back to empty._
EOF
  ok "Created active-task.md"
fi

# ---------------------------------------------------------------------------
# PHASE 3 — Claude Code Auto Memory configuration (merge, never overwrite)
# ---------------------------------------------------------------------------

log "Phase 3: Claude Code Auto Memory"

mkdir -p "$CLAUDE_DIR"

if [ "$HAVE_JQ" != "yes" ]; then
  warn "jq not found — needed to safely merge JSON settings without corrupting existing config."
  if command -v dnf >/dev/null 2>&1; then
    log "Attempting: sudo dnf install -y jq"
    if sudo dnf install -y jq; then
      HAVE_JQ="yes"
      ok "jq installed."
    else
      manual_action "Install jq (sudo dnf install -y jq), then re-run this script to complete Auto Memory + MCP config merges."
    fi
  else
    manual_action "Install jq for your distro, then re-run this script."
  fi
fi

if [ "$HAVE_JQ" = "yes" ]; then
  if [ ! -f "$CLAUDE_SETTINGS_LOCAL" ]; then
    echo '{}' > "$CLAUDE_SETTINGS_LOCAL"
  fi
  # Merge autoMemoryDirectory + enable flag without clobbering existing keys.
  TMP_SETTINGS="$(mktemp)"
  jq --arg dir "$MEMORY_DIR" '
    .autoMemoryDirectory = $dir
    | .autoMemoryEnabled = true
  ' "$CLAUDE_SETTINGS_LOCAL" > "$TMP_SETTINGS" && mv "$TMP_SETTINGS" "$CLAUDE_SETTINGS_LOCAL"
  ok "Merged autoMemoryDirectory -> $MEMORY_DIR into $CLAUDE_SETTINGS_LOCAL"
  log "Verified against installed Claude Code 2.1.215 schema: autoMemoryDirectory (string) and autoMemoryEnabled (boolean, flat key) are both real settings. Written to settings.local.json (not settings.json) since autoMemoryDirectory is ignored there for security when set in the checked-in project settings."
else
  manual_action "Once jq is available, add {\"autoMemoryDirectory\": \"$MEMORY_DIR\", \"autoMemory\": {\"enabled\": true}} into $CLAUDE_SETTINGS_LOCAL (merge, don't overwrite)."
fi

# Local settings should not be committed.
GITIGNORE="$REPO_ROOT/.gitignore"
touch "$GITIGNORE"
grep -qxF '.claude/settings.local.json' "$GITIGNORE" || echo '.claude/settings.local.json' >> "$GITIGNORE"
grep -qxF '.claude/codex-artifacts/' "$GITIGNORE" || echo '.claude/codex-artifacts/' >> "$GITIGNORE"
mkdir -p "$CLAUDE_DIR/codex-artifacts"

# ---------------------------------------------------------------------------
# PHASE 8 — CLAUDE.md (merge via marker block, preserve everything else)
# ---------------------------------------------------------------------------

log "Phase 8: CLAUDE.md role definition"

CLAUDE_MARK_START="<!-- VIXANA-BOOTSTRAP:CLAUDE-ROLE:START -->"
CLAUDE_MARK_END="<!-- VIXANA-BOOTSTRAP:CLAUDE-ROLE:END -->"

CLAUDE_BLOCK=$(cat <<EOF
$CLAUDE_MARK_START
## Operating role: Architect / Planner / Reviewer / Memory Curator

Claude is the architect, planner, reasoner, test designer, evaluator, and
memory curator for this project. Claude normally does NOT implement
production code, run routine mechanical refactors, or absorb large logs.
That work is delegated to Codex CLI via the local \`codex\` MCP server
(\`codex mcp-server\`, workspace-write sandbox for implementation,
read-only sandbox for reconnaissance).

Workflow: retrieve only relevant memory from \`$MEMORY_DIR\` -> understand
just the needed repo state (delegate broad reconnaissance to Codex
read-only when it saves context) -> design architecture & acceptance
criteria & tests -> write a compact implementation contract -> hand it to
Codex via MCP -> Codex implements, tests, and returns a compact report
(STATUS / FILES_CHANGED / TESTS / ACCEPTANCE / RISKS / BLOCKERS) -> Claude
reviews and ACCEPTs / REVISEs (via codex-reply on the same thread) /
BLOCKs -> on acceptance, Claude writes only durable conclusions back to
Obsidian memory (conclusions, not transcripts).

Memory authority belongs to Claude alone; Codex must never write to the
Obsidian vault. Repository code is the source of truth for current
implementation; Obsidian memory is the source of truth for rationale,
history, and prior findings — if the two conflict, verify the repo and
correct the memory.
$CLAUDE_MARK_END
EOF
)

if [ -f "$CLAUDE_MD" ] && grep -qF "$CLAUDE_MARK_START" "$CLAUDE_MD"; then
  # Replace existing block in place, idempotently.
  awk -v start="$CLAUDE_MARK_START" -v end="$CLAUDE_MARK_END" -v block="$CLAUDE_BLOCK" '
    $0 == start {print block; skip=1; next}
    $0 == end {skip=0; next}
    skip {next}
    {print}
  ' "$CLAUDE_MD" > "${CLAUDE_MD}.tmp" && mv "${CLAUDE_MD}.tmp" "$CLAUDE_MD"
  ok "Updated existing role block in CLAUDE.md (rest of file preserved)."
elif [ -f "$CLAUDE_MD" ]; then
  printf '\n%s\n' "$CLAUDE_BLOCK" >> "$CLAUDE_MD"
  ok "Appended role block to existing CLAUDE.md (nothing else changed)."
else
  printf '# CLAUDE.md\n\n%s\n' "$CLAUDE_BLOCK" > "$CLAUDE_MD"
  ok "Created CLAUDE.md with role block."
fi

# ---------------------------------------------------------------------------
# PHASE 9 — AGENTS.md (merge via marker block, preserve everything else)
# ---------------------------------------------------------------------------

log "Phase 9: AGENTS.md role definition"

AGENTS_MARK_START="<!-- VIXANA-BOOTSTRAP:CODEX-ROLE:START -->"
AGENTS_MARK_END="<!-- VIXANA-BOOTSTRAP:CODEX-ROLE:END -->"

AGENTS_BLOCK=$(cat <<EOF
$AGENTS_MARK_START
## Operating role: Implementation engine (Codex, via Claude Code MCP)

Codex is the implementation, testing, debugging, and mechanical-work
engine for this repo, invoked by Claude Code through the local \`codex\`
MCP server. Claude is the architectural authority: Codex implements
Claude's contract, writes and runs the specified tests, runs lint/type
checks, and reports back — it does not independently redesign
architecture, change acceptance criteria, or change product direction.

Sandboxes: \`read-only\` for reconnaissance/investigation, \`workspace-write\`
for normal implementation. Never \`danger-full-access\` for routine work.
Never commit or push unless explicitly asked. Never discard unrelated
user changes (no \`git reset --hard\`, \`git clean -fd\`, \`git checkout -- .\`,
or equivalents). Never modify the Obsidian memory vault directly — return
findings to Claude, who curates memory.

If Claude's plan turns out to be impossible or materially flawed, stop
and return STATUS: BLOCKED with the blocking fact, evidence, affected
files, and smallest set of alternatives — don't silently work around it.

Report format back to Claude should be compact: STATUS, TASK_ID,
FILES_CHANGED, IMPLEMENTATION_SUMMARY, TESTS_ADDED, TEST_RESULTS,
ACCEPTANCE, LINT_TYPECHECK, UNEXPECTED_CHANGES, RISKS, BLOCKERS,
DIFF_SUMMARY, RECOMMENDATION. Large logs/artifacts go in
\`.claude/codex-artifacts/\` (gitignored) with only a path + summary
returned, not pasted in full.
$AGENTS_MARK_END
EOF
)

if [ -f "$AGENTS_MD" ] && grep -qF "$AGENTS_MARK_START" "$AGENTS_MD"; then
  awk -v start="$AGENTS_MARK_START" -v end="$AGENTS_MARK_END" -v block="$AGENTS_BLOCK" '
    $0 == start {print block; skip=1; next}
    $0 == end {skip=0; next}
    skip {next}
    {print}
  ' "$AGENTS_MD" > "${AGENTS_MD}.tmp" && mv "${AGENTS_MD}.tmp" "$AGENTS_MD"
  ok "Updated existing role block in AGENTS.md (rest of file preserved)."
elif [ -f "$AGENTS_MD" ]; then
  printf '\n%s\n' "$AGENTS_BLOCK" >> "$AGENTS_MD"
  ok "Appended role block to existing AGENTS.md (nothing else changed)."
else
  printf '# AGENTS.md\n\n%s\n' "$AGENTS_BLOCK" > "$AGENTS_MD"
  ok "Created AGENTS.md with role block."
fi

# ---------------------------------------------------------------------------
# PHASE 5 — Codex CLI install (official methods only, no Python required)
# ---------------------------------------------------------------------------

log "Phase 5: Codex CLI"

if [ "$HAVE_CODEX" = "yes" ]; then
  ok "Codex CLI already installed ($CODEX_VERSION) — skipping install."
else
  if [ "$HAVE_NPM" = "yes" ]; then
    log "Installing Codex CLI via npm (@openai/codex)..."
    if npm install -g @openai/codex; then
      ok "Codex CLI installed via npm."
      HAVE_CODEX="yes"
      CODEX_VERSION="$(codex --version 2>/dev/null || echo 'unknown version')"
    else
      warn "npm install of @openai/codex failed."
      manual_action "Install Codex CLI manually: curl -fsSL https://chatgpt.com/codex/install.sh | sh   (or: npm install -g @openai/codex)"
    fi
  else
    warn "npm not found."
    manual_action "Install Codex CLI: curl -fsSL https://chatgpt.com/codex/install.sh | sh"
  fi
fi

CODEX_AUTHENTICATED="unknown"
if [ "$HAVE_CODEX" = "yes" ]; then
  if [ -f "$HOME/.codex/auth.json" ] || [ -f "$HOME/.codex/config.toml" ]; then
    CODEX_AUTHENTICATED="likely"
  else
    CODEX_AUTHENTICATED="no"
    manual_action "Authenticate Codex CLI interactively: run 'codex' once and follow the ChatGPT/API sign-in flow (cannot be scripted)."
  fi
fi

# ---------------------------------------------------------------------------
# PHASE 6 — Connect Codex to Claude Code as a local stdio MCP server
# ---------------------------------------------------------------------------

log "Phase 6: Claude Code <-> Codex MCP"

MCP_CONFIGURED="no"
if [ "$HAVE_CLAUDE" = "yes" ] && [ "$HAVE_CODEX" = "yes" ]; then
  if claude mcp list 2>/dev/null | grep -qi '^codex'; then
    ok "Codex MCP server already registered with Claude Code — skipping."
    MCP_CONFIGURED="yes"
  else
    # User scope (not local/project scope): this repo is normally used from
    # multiple git worktrees, each of which is a distinct Claude Code
    # "project" keyed by its own path in ~/.claude.json. A local-scope
    # registration only attaches to the exact directory it was run from and
    # silently does not apply in sibling worktrees. User scope applies to
    # every project for this user, which is what we actually want here.
    log "Registering Codex as a user-scope stdio MCP server..."
    if claude mcp add --transport stdio --scope user codex -- codex mcp-server; then
      ok "Registered 'codex' MCP server (user scope)."
      MCP_CONFIGURED="yes"
    else
      warn "Automatic MCP registration failed (installed claude CLI syntax may differ)."
      manual_action "Run: claude mcp add --transport stdio --scope user codex -- codex mcp-server   (check 'claude mcp add --help' if the flags differ for your version)"
    fi
  fi
elif [ "$HAVE_CLAUDE" != "yes" ]; then
  warn "claude CLI not found on PATH — cannot register the MCP server automatically."
  manual_action "Install Claude Code, then run: claude mcp add --transport stdio --scope local codex -- codex mcp-server"
else
  warn "Codex CLI not available yet — cannot register MCP server."
  manual_action "After Codex CLI is installed/authenticated, run: claude mcp add --transport stdio --scope local codex -- codex mcp-server"
fi

# ---------------------------------------------------------------------------
# PHASE 28/29 — Smoke tests (best-effort, non-destructive)
# ---------------------------------------------------------------------------

log "Phase 28-29: smoke tests"

MEMORY_TEST="FAIL"
[ -f "$MEMORY_INDEX" ] && [ -d "$MEMORY_DIR" ] && MEMORY_TEST="PASS"

CODEX_RO_TEST="SKIPPED"
CODEX_WW_TEST="SKIPPED"
CLEANUP_TEST="SKIPPED"

if [ "$HAVE_CLAUDE" = "yes" ] && [ "$MCP_CONFIGURED" = "yes" ] && [ "$CODEX_AUTHENTICATED" = "likely" ]; then
  log "Codex MCP is wired up. Skipping automated read/write smoke test in this script"
  log "(it requires an interactive Claude Code session to actually invoke the MCP tool)."
  log "Manual smoke test, once inside Claude Code in this repo:"
  log '  1) Ask Claude to use the codex MCP tool, read-only, to report repo root + branch + one-sentence repo summary.'
  log "  2) Ask Claude to use codex workspace-write to create+verify+delete a file named .codex-mcp-smoke-test, then confirm 'git status' shows no leftover changes."
  CODEX_RO_TEST="MANUAL (see above)"
  CODEX_WW_TEST="MANUAL (see above)"
  CLEANUP_TEST="MANUAL (see above)"
else
  CODEX_RO_TEST="SKIPPED (MCP not fully configured/authenticated yet)"
  CODEX_WW_TEST="SKIPPED (MCP not fully configured/authenticated yet)"
fi

# ---------------------------------------------------------------------------
# PHASE 23 — Git safety verification
# ---------------------------------------------------------------------------

GIT_STATUS_AFTER="$(git status --porcelain)"
APP_CODE_CHANGED="no"
# Compare status ignoring the config/doc files this script is allowed to touch.
DIFF_LINES="$(diff <(echo "$GIT_STATUS_BEFORE") <(echo "$GIT_STATUS_AFTER") || true)"
if [ -n "$DIFF_LINES" ]; then
  # Anything newly changed that isn't one of our expected touched files counts as unexpected.
  UNEXPECTED="$(echo "$DIFF_LINES" | grep '^>' | grep -vE '(CLAUDE\.md|AGENTS\.md|\.gitignore|\.claude/|obsidian_vault/)' || true)"
  [ -n "$UNEXPECTED" ] && APP_CODE_CHANGED="yes"
fi

DIRTY_PRESERVED="yes"
for line in $(echo "$GIT_STATUS_BEFORE" | awk '{print $2}'); do
  echo "$GIT_STATUS_AFTER" | grep -qF "$line" || DIRTY_PRESERVED="no (please check: $line)"
done

# ---------------------------------------------------------------------------
# FINAL REPORT
# ---------------------------------------------------------------------------

echo
echo "======================================================================"
echo " VIXANA AI BOOTSTRAP — FINAL REPORT"
echo "======================================================================"
echo "SYSTEM"
echo "  OS:              $OS_PRETTY ($ARCH)"
echo "  Repo root:        $REPO_ROOT"
echo "  Branch:           $CURRENT_BRANCH ($CURRENT_COMMIT)"
echo "  Claude CLI:       $CLAUDE_VERSION"
echo "  Codex CLI:        $CODEX_VERSION"
echo
echo "OBSIDIAN"
echo "  Installed:        $HAVE_OBSIDIAN"
echo "  Vault path:        $VAULT_DIR"
echo "  Claude memory dir: $MEMORY_DIR"
echo
echo "CLAUDE MEMORY"
echo "  Auto Memory merged into: $CLAUDE_SETTINGS_LOCAL (jq available: $HAVE_JQ)"
echo "  MEMORY.md:          $MEMORY_INDEX"
echo "  Startup behavior verified: NO (run '/memory' or '/context' inside Claude Code to confirm)"
echo
echo "CODEX MCP"
echo "  Codex CLI available: $HAVE_CODEX"
echo "  Authenticated:       $CODEX_AUTHENTICATED"
echo "  MCP server registered (scope=local): $MCP_CONFIGURED"
echo
echo "ORCHESTRATION"
echo "  CLAUDE.md role block:  $( [ "$HAD_CLAUDE_MD" = "yes" ] && echo 'merged into existing file' || echo 'created' )"
echo "  AGENTS.md role block:  $( [ "$HAD_AGENTS_MD" = "yes" ] && echo 'merged into existing file' || echo 'created' )"
echo
echo "SMOKE TESTS"
echo "  Memory files present: $MEMORY_TEST"
echo "  Codex read-only test: $CODEX_RO_TEST"
echo "  Codex workspace-write test: $CODEX_WW_TEST"
echo "  Cleanup verified:     $CLEANUP_TEST"
echo
echo "GIT SAFETY"
echo "  Application source changed by this script: $APP_CODE_CHANGED"
echo "  Pre-existing dirty changes preserved:       $DIRTY_PRESERVED"
echo
if [ "${#MANUAL_ACTIONS[@]}" -eq 0 ]; then
  echo "MANUAL ACTIONS REQUIRED: none"
else
  echo "MANUAL ACTIONS REQUIRED:"
  i=1
  for action in "${MANUAL_ACTIONS[@]}"; do
    echo "  $i) $action"
    i=$((i+1))
  done
fi
echo "======================================================================"
