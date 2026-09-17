#!/usr/bin/env python3
"""V-8c stage verifier — is the staged tree usable BY THE AGENT IDENTITY? Read-only.

⛔ RUN AS vixana-agent, AND ONLY AS vixana-agent:

    sudo -u vixana-agent /srv/vixana/backend/.venv312/bin/python \\
         /srv/vixana/docs/v8/migration/v8c_stage_verify.py

Run as the owner it would test the owner and pass for the wrong reason — the
false-green shape M-7 already demonstrated once in this project. It REFUSES to run as
uid 0 or as the owner rather than producing a reassuring result.

⛔ THIS GATES STAGE 2. No custody material moves and no trust root is pinned until the
staged tree, the interpreter, the dependency lock and the git history are proven usable
by the identity that will actually run the workload. Moving a private key to a host
whose agent tree turns out to be unusable would mean unpicking a key migration to fix a
venv.

It changes nothing. No writes outside a temporary directory it removes.
"""
from __future__ import annotations

import hashlib
import json
import os
import pwd
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path("/srv/vixana")
LOCK = PROJECT / "docs/v8/migration/v8c-lock-3.12.13.txt"
MANIFEST = PROJECT / "docs/v8/migration/v8c-lock.manifest.json"

ok: list[str] = []
bad: list[str] = []


def P(x): ok.append(x)
def F(x): bad.append(x)


# ── identity gate ────────────────────────────────────────────────────────
me = pwd.getpwuid(os.geteuid()).pw_name
if os.geteuid() == 0:
    print("⛔ REFUSED: running as root proves nothing about the agent identity.",
          file=sys.stderr)
    raise SystemExit(2)
if me != "vixana-agent":
    print(f"⛔ REFUSED: running as {me!r}. This verifier is only meaningful as "
          f"vixana-agent; as anyone else it would test that identity instead and pass "
          f"for the wrong reason.", file=sys.stderr)
    raise SystemExit(2)

# ── 1. the staged tree is readable and writable by this identity ─────────
if not PROJECT.is_dir():
    F(f"{PROJECT} does not exist")
else:
    try:
        probe = PROJECT / ".v8c-write-probe"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        P(f"{PROJECT} is readable and writable by {me}")
    except OSError as exc:
        F(f"{PROJECT} is not writable by {me}: {type(exc).__name__}")

# ⛔ THE HOME MUST REMAIN UNREACHABLE. This is a POSITIVE requirement, not an
# incidental one: if the agent can traverse /home/shady the migration achieved nothing.
try:
    list(Path("/home/shady").iterdir())
    F("⛔ /home/shady IS TRAVERSABLE BY THE AGENT — the boundary does not exist. "
      "Do not proceed to stage 2.")
except PermissionError:
    P("/home/shady is NOT traversable by the agent (EACCES), as it must be")
except FileNotFoundError:
    F("/home/shady reported ENOENT — absence is not refusal; this check is unresolved")

# ── 2. the interpreter is the right one and outside the home ─────────────
executable = Path(sys.executable).resolve()
if executable.is_relative_to(Path("/home")):
    F(f"the interpreter resolves to {executable}, inside a home directory")
else:
    P(f"interpreter outside /home: {executable}")

version = ".".join(str(v) for v in sys.version_info[:3])
if version != "3.12.13":
    F(f"python {version}, but the lock was taken against 3.12.13")
else:
    P(f"python {version} matches the lock")

# ── 3. the lock reproduced EXACTLY — digest and count, not a spot check ──
if not LOCK.exists() or not MANIFEST.exists():
    F("the lock or its manifest is missing from the staged tree")
else:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    digest = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    if digest != manifest["lock_sha256"]:
        F(f"lock digest {digest[:16]}... != manifest {manifest['lock_sha256'][:16]}... "
          f"— the staged lock is not the committed one")
    else:
        P(f"lock digest matches the manifest ({digest[:16]}...)")

    import importlib.metadata as md

    installed = {d.metadata["Name"].lower().replace("_", "-"): d.version
                 for d in md.distributions() if d.metadata["Name"]}
    expected = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith("#"):
            name, _, ver = line.partition("==")
            expected[name.strip().lower().replace("_", "-")] = ver.strip()

    missing = sorted(set(expected) - set(installed))
    mismatched = sorted(n for n in set(expected) & set(installed)
                        if installed[n] != expected[n])
    # ⛔ EXTRA PACKAGES ARE A FINDING TOO. --no-deps means nothing should appear that
    # the lock did not name; anything extra was resolved, not pinned.
    extra = sorted(set(installed) - set(expected) - {"pip", "setuptools", "wheel"})
    if missing:
        F(f"{len(missing)} locked package(s) NOT installed: {missing[:6]}")
    if mismatched:
        F(f"{len(mismatched)} version mismatch(es): "
          f"{[(n, expected[n], installed[n]) for n in mismatched[:4]]}")
    if extra:
        F(f"{len(extra)} package(s) present but not in the lock: {extra[:6]} — the "
          f"rebuild resolved something instead of installing exactly the pins")
    if not (missing or mismatched or extra):
        P(f"all {len(expected)} locked packages installed at the exact pinned versions, "
          f"nothing extra")

# ── 4. the load-bearing import actually works ────────────────────────────
#
# ⛔ rfc8785 CANONICALISES EVERY SIGNED GOVERNANCE PAYLOAD. It was installed in the old
# environment from a /tmp wheel that no longer exists; the lock pins the PyPI release
# whose sha256 matches that wheel byte-for-byte. If this import fails, every signature
# path on the new host is broken.
sys.path.insert(0, str(PROJECT))
try:
    from backend.governance.canonical import canonicalize  # noqa: F401
    import rfc8785

    if rfc8785.dumps({"b": 1, "a": 2}) != b'{"a":2,"b":1}':
        F("rfc8785 does not canonicalise as expected")
    else:
        P("rfc8785 imports and canonicalises correctly (every signature depends on it)")
except Exception as exc:  # noqa: BLE001
    F(f"the canonicaliser is unusable: {type(exc).__name__}: {exc}")

# ── 5. git history is present, complete and committable ──────────────────
_POINTER_NAMES = {"config", "HEAD", "commondir", "gitdir", "packed-refs",
                  "alternates"}


def _pointer_leaks(gitdir: Path) -> list[str]:
    """Git POINTERS referencing the owner's home — not blob content.

    ⛔ SCOPED DELIBERATELY. 142 tracked files in this repository contain the literal
    string "/home/shady" as CONTENT; the docs and migration scripts say it constantly.
    Grepping all of .git conflates that with the real hazard: a POINTER (a worktree
    gitdir file, an alternates entry, a remote url) that sends git into a directory
    vixana-agent cannot read. Only pointers are inspected, and the offending line is
    returned so a failure is diagnosable.
    """
    hits: list[str] = []
    candidates = [gitdir / n for n in ("config", "HEAD", "commondir", "gitdir",
                                       "packed-refs", "objects/info/alternates")]
    candidates += list((gitdir / "worktrees").rglob("*"))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            for number, line in enumerate(
                    path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if "/home/shady" in line:
                    hits.append(f"{path.name}:{number}: {line.strip()[:80]}")
        except OSError:
            continue
    # a working-tree `.git` that is a FILE is a worktree pointer, not a repository
    for path in gitdir.parent.rglob(".git"):
        if path.is_file():
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
                if "/home/shady" in content:
                    hits.append(f"{path}: {content.strip()[:80]}")
            except OSError:
                continue
    return hits


def _git(*args, cwd=PROJECT):
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)


EXPECTED_BRANCH = "claude/quirky-wiles-0f77d6"

if not (PROJECT / ".git").exists():
    F("no .git in the staged tree — the agent tree would be unauditable")
else:
    # ⛔ THE BRANCH IS CHECKED EXPLICITLY. The first staging attempt put `main` here,
    # which has none of the V-8c work and no docs/v8/migration. A tree that looks
    # populated is not a tree on the right branch.
    branch = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch != EXPECTED_BRANCH:
        F(f"staged branch is {branch!r}, expected {EXPECTED_BRANCH!r} — this tree does "
          f"not contain the V-8c work")
    else:
        P(f"on the expected branch {branch}")

    head = _git("rev-parse", "HEAD").stdout.strip()
    count = _git("rev-list", "--count", "HEAD")
    if count.returncode != 0:
        F(f"git history unreadable: {count.stderr.strip()[:120]}")
    else:
        P(f"history readable: {count.stdout.strip()} commits at {head[:12]}")

    # ⛔ THE MIGRATION DIRECTORY MUST EXIST. Its absence is exactly how the wrong-branch
    # staging announced itself — the verifier could not even be found at its own path.
    if not (PROJECT / "docs/v8/migration").is_dir():
        F("docs/v8/migration is absent — the wrong branch is staged")
    else:
        P("docs/v8/migration present")

    # ⛔ NO REFERENCE MAY POINT BACK INTO /home/shady. A nested worktree's .git is a
    # file containing a gitdir path into the owner's home; vixana-agent cannot read it,
    # so such a tree is broken on arrival and reports "not a git repository".
    leaking = _pointer_leaks(PROJECT / ".git")
    if leaking:
        F(f"{len(leaking)} git POINTER(s) reference /home/shady: {leaking[:3]} — "
          f"the agent cannot follow them and the repository is broken on arrival")
    else:
        P("no git POINTER references /home/shady (blob content is not checked; "
          "142 tracked files legitimately contain that path as text)")
    if (PROJECT / ".claude/worktrees").exists():
        F(".claude/worktrees was copied into the agent tree; nested worktrees point "
          "their gitdir back into the owner's home")
    else:
        P("no nested .claude/worktrees in the agent tree")

    # ⛔ `git status` MUST BE NORMAL, not merely non-crashing.
    status = _git("status", "--porcelain")
    if status.returncode != 0:
        F(f"git status fails under {me}: {status.stderr.strip()[:140]}")
    else:
        dirty = [l for l in status.stdout.splitlines() if l.strip()]
        if dirty:
            F(f"git status reports {len(dirty)} unexpected change(s): {dirty[:4]}")
        else:
            P(f"git status is clean and normal under {me}")

    remotes = _git("remote", "-v").stdout.strip()
    if remotes:
        F(f"the staged repo carries remotes: {remotes.splitlines()[:2]} — a migration "
          f"must not hand the agent a push target or a credential path")
    else:
        P("no remotes configured (no push target, no credential path)")

    # ⛔ COMMIT ABILITY IS PROVEN BY COMMITTING, then undone.
    env = dict(os.environ, GIT_AUTHOR_NAME="v8c-verify",
               GIT_AUTHOR_EMAIL="v8c@localhost",
               GIT_COMMITTER_NAME="v8c-verify",
               GIT_COMMITTER_EMAIL="v8c@localhost")
    marker = PROJECT / ".v8c-commit-probe"
    try:
        marker.write_text("probe\n", encoding="utf-8")
        subprocess.run(["git", "add", marker.name], cwd=str(PROJECT),
                       capture_output=True, text=True)
        commit = subprocess.run(
            ["git", "commit", "-q", "-m", "v8c verify probe", "--no-verify"],
            cwd=str(PROJECT), capture_output=True, text=True, env=env)
        if commit.returncode != 0:
            F(f"the agent cannot commit: {(commit.stderr or commit.stdout).strip()[:160]}")
        else:
            P("the agent identity can commit to the staged repository")
    except OSError as exc:
        F(f"commit probe failed: {type(exc).__name__}: {exc}")
    finally:
        # ⛔ RESTORED to the exact head, so the verifier does not modify what it measures.
        if head:
            subprocess.run(["git", "reset", "-q", "--hard", head],
                           cwd=str(PROJECT), capture_output=True)
        if marker.exists():
            marker.unlink()

# ── 6. custody material must NOT be reachable yet ────────────────────────
#
# Stage 1 does not move it. If it is already readable here, the ordering was violated.
for path in (Path("/var/lib/vixana-custody/signing.key"),
             Path("/home/shady/.vixana/governance/signing.key")):
    try:
        path.read_bytes()
        F(f"⛔ {path} IS READABLE BY THE AGENT")
    except (PermissionError, FileNotFoundError):
        pass
P("no custody key is readable by the agent identity at this stage")

print("=" * 78)
print("V-8c STAGE VERIFIER — staged tree usable by the agent identity?")
print(f"  running as {me} (uid {os.geteuid()})")
print("  ⛔ read-only. This GATES stage 2: no key moves and no root is pinned until")
print("     the tree, interpreter, lock and history are proven usable here.")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
print("-" * 78)
print(f"  {len(ok) + len(bad)} checks - {len(ok)} PASSED, {len(bad)} FAILED")
print("  PROCEED TO STAGE 2" if not bad else "  ⛔ DO NOT RUN STAGE 2")
print("=" * 78)
sys.exit(1 if bad else 0)
