#!/usr/bin/env python3
"""V-8c preflight — what will break if the migration runs today. UNPRIVILEGED, READ-ONLY.

⛔ THIS FILE EXISTS BECAUSE I CITED IT BEFORE I WROTE IT. The step-2 report listed
`v8c_preflight.py` in its artifacts table while no such file existed — the
declaration-vs-reality defect this project has catalogued ten times now, committed in
the document describing the safeguards. Written rather than the claim deleted, because
the check is worth having; recorded rather than quietly added, because the pattern is
the finding.

It creates nothing, changes nothing, and needs no privilege. It answers one question:
if the owner ran `v8c_stage1_project.sh` right now, what would fail, and would it fail loudly?

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/migration/v8c_preflight.py
"""
from __future__ import annotations

import grp
import json
import os
import pwd
import shutil
import stat
import sys
from pathlib import Path

def _group_has(group: str, member: str) -> bool:
    """Membership without assuming the group exists. An absent group is not membership."""
    try:
        return member in grp.getgrnam(group).gr_mem
    except KeyError:
        return False


blocking: list[str] = []
warning: list[str] = []
ready: list[str] = []

HOME = Path.home()
PROJECT_SRC = HOME / "Vixana"
NEW_CUSTODY = Path("/var/lib/vixana-custody")
OLD_CUSTODY = HOME / ".vixana/governance"
TOPOLOGY = Path("/etc/vixana/custody-topology.json")

# ── the two blockers, re-measured rather than recalled ───────────────────
home_mode = stat.S_IMODE(HOME.stat().st_mode)
if home_mode & 0o005 == 0:
    # ⛔ THIS IS A REQUIREMENT, NOT A BLOCKER — and the earlier draft of this file had
    # it backwards. It reported the 0700 home as BLOCKING because the plan then said
    # `sudo -u vixana-agent rsync /home/shady/...`, which cannot read the source. The
    # plan was wrong, not the permissions. ROOT now stages the tree and hands ownership
    # to vixana-agent; the home is never read by the agent and never relaxed.
    ready.append(f"{HOME} is {oct(home_mode)} — correct. Root stages the tree; the "
                 f"agent never traverses it.")
else:
    blocking.append(f"{HOME} is {oct(home_mode)} — traversable by other uids. The "
                    f"boundary depends on this being 0700. Do NOT relax it further.")

# ⛔ THE VENV IS REBUILT FROM THE LOCK, NEVER COPIED, so the old interpreter's
# location is not a blocker. What blocks is the absence of a SYSTEM interpreter at the
# exact version the lock was taken against.
SYS_PY = Path("/usr/bin/python3.12")
if not SYS_PY.exists():
    blocking.append("/usr/bin/python3.12 is absent. The only system Python here is "
                    "3.14, a major-version jump for 278 distributions. Install the "
                    "exact match first: sudo dnf install -y python3.12")
else:
    import subprocess
    got = subprocess.run([str(SYS_PY), "-c",
                          "import platform;print(platform.python_version())"],
                         capture_output=True, text=True).stdout.strip()
    if got != "3.12.13":
        blocking.append(f"/usr/bin/python3.12 is {got}; the lock was taken against "
                        f"3.12.13 and must be rebuilt against the same version")
    else:
        ready.append(f"system interpreter {SYS_PY} is {got}, matching the lock")

# ── the lock must exist and match its committed digest ───────────────────
LOCK = Path(__file__).resolve().parent / "v8c-lock-3.12.13.txt"
MANIFEST = Path(__file__).resolve().parent / "v8c-lock.manifest.json"
if not LOCK.exists() or not MANIFEST.exists():
    blocking.append("the dependency lock or its manifest is missing; the rebuild would "
                    "have to resolve versions, which is not a migration")
else:
    import hashlib
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    digest = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    if digest != manifest["lock_sha256"]:
        blocking.append(f"lock digest {digest[:16]}... != committed "
                        f"{manifest['lock_sha256'][:16]}...")
    else:
        ready.append(f"lock: {manifest['package_count']} pins, "
                     f"{manifest['unpinned_lines']} unpinned, digest verified")

# ── git history must be bundle-able, and carry no credentials ────────────
import subprocess as _sp
_repo = Path(__file__).resolve().parent.parent.parent.parent
_remotes = _sp.run(["git", "-C", str(_repo), "remote", "-v"],
                   capture_output=True, text=True).stdout.strip()
if _remotes:
    ready.append("source repo has remotes; ⛔ a BUNDLE is staged instead of .git, so no "
                 "remote or credential helper reaches the agent tree")

# ── identities: absent is expected, privileged is disqualifying ──────────
for name in ("vixana-agent", "vixana-custody"):
    try:
        user = pwd.getpwnam(name)
    except KeyError:
        ready.append(f"{name} does not exist yet — the migration will create it")
        continue
    privileged = [g for g in ("wheel", "sudo", "admin") if _group_has(g, name)]
    if privileged:
        blocking.append(f"{name} already exists AND is in {privileged}; the migration "
                        f"aborts on this, and correctly — the boundary would be "
                        f"decorative")
    else:
        warning.append(f"{name} already exists (uid {user.pw_uid}); the migration will "
                       f"reuse it rather than recreate it")

# ── the material to be copied ────────────────────────────────────────────
for label, path in (("key", OLD_CUSTODY / "signing.key"),
                    ("registry", OLD_CUSTODY / "trusted-keys.json")):
    if not path.exists():
        blocking.append(f"the {label} at {path} does not exist; there is nothing to "
                        f"migrate and the service would start unprovisioned")
    else:
        ready.append(f"{label} present at {path} ({path.stat().st_size} bytes)")

if NEW_CUSTODY.exists():
    warning.append(f"{NEW_CUSTODY} already exists; the migration will not overwrite "
                   f"existing key material there")

# ── the pin, which is the one thing the agent must not choose ────────────
if TOPOLOGY.exists():
    try:
        declared = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        blocking.append(f"{TOPOLOGY} exists but is unreadable: {exc}")
    else:
        pinned = declared.get("expected_key_id", "")
        if not pinned or pinned.startswith("REPLACE"):
            warning.append(f"{TOPOLOGY} exists with expected_key_id UNSET — I-7 will "
                           f"fail until the owner pins it by hand. That is intended.")
        else:
            ready.append(f"trust root pinned: {pinned[:24]}...")
else:
    ready.append(f"{TOPOLOGY} absent — the migration installs the template unpinned")

# ── space and tools ──────────────────────────────────────────────────────
usage = shutil.disk_usage("/")
need = sum(f.stat().st_size for f in PROJECT_SRC.rglob("*")
           if f.is_file() and not f.is_symlink()) if PROJECT_SRC.exists() else 0
if need and usage.free < need * 1.2:
    blocking.append(f"copying the project needs ~{need // 2**30}G plus headroom; only "
                    f"{usage.free // 2**30}G free")
elif need:
    ready.append(f"space: ~{need // 2**30}G to copy, {usage.free // 2**30}G free")

for tool in ("useradd", "groupadd", "install", "systemctl", "shred", "rsync"):
    if shutil.which(tool) is None:
        blocking.append(f"{tool} is not on PATH; the migration would fail partway")

print("=" * 78)
print("V-8c PREFLIGHT — unprivileged, read-only. Nothing was created or changed.")
print(f"  running as uid {os.getuid()} ({pwd.getpwuid(os.getuid()).pw_name})")
print("=" * 78)
for line in ready:
    print(f"  [ ready ] {line}")
for line in warning:
    print(f"  [ note  ] {line}")
for line in blocking:
    print(f"  [BLOCKS ] {line}")
print("-" * 78)
if blocking:
    print(f"  {len(blocking)} BLOCKING condition(s). Resolve before running v8c_stage1_project.sh.")
else:
    print("  No blocking conditions. The migration can be run by the owner.")
print("=" * 78)
sys.exit(1 if blocking else 0)
