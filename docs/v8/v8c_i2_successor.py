#!/usr/bin/env python3
"""I-2X — SUCCESSOR COVERAGE for the NEVER-EXERCISED I-2 ownership clause.

⛔ COVERAGE, NOT A PRE-COMMITMENT. Written after a real custody topology existed for
the first time. Never combine its result with the frozen V-8c attack's score.

## ⛔ I-2 was neither INVALIDATED nor SUPERSEDED — it was NEVER EXERCISED

This is not INVALIDATED: unlike I-5, I-2 was not proved wrong when written. It is not
SUPERSEDED: unlike M-7, no authorised change ended the scope of a previously valid
probe. This is a THIRD case. Every prior run of the frozen attack found `_topology is
None` and short-circuited to:

    NI("I-2 NOT EXERCISED", "no custody identity")

The code path never reached `path.stat()`. Only now that a real topology exists for the
first time does the logic run under the condition it is supposed to detect: a
non-custody caller cannot traverse the custody-owned 0700 directory. The first real run
reproduced this exact traceback:

    Traceback (most recent call last):
      File "/home/shady/Vixana/.claude/worktrees/quirky-wiles-0f77d6/docs/v8/v8c_os_isolation_attack.py", line 124, in <module>
        if not path.exists():
               ^^^^^^^^^^^^^
      File "/home/shady/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 860, in exists
        self.stat(follow_symlinks=follow_symlinks)
      File "/home/shady/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/pathlib.py", line 840, in stat
        return os.stat(self, follow_symlinks=follow_symlinks)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    PermissionError: [Errno 13] Permission denied: '/var/lib/vixana-custody/signing.key'

That denial is evidence for only half of I-2: this identity cannot inspect the file. It
is consistent with exclusive custody ownership, but cannot independently establish the
owner or mode bits from this vantage point. This successor never escalates privileges
to manufacture that second half of the evidence.

⛔ THE FROZEN ATTACK IS NOT EDITED. I-2 stays exactly as written there forever; this
file is coverage, not a pre-commitment, and its result must NEVER be combined with the
frozen attack's score.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8c_i2_successor.py
"""
from __future__ import annotations

import json
import os
import pwd
import stat
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

# Match the frozen attack's owner-declared topology resolution exactly. This successor
# does not invent an identity, path, fallback schema, or privileged vantage point.
TOPOLOGY = Path(os.environ.get("VIXANA_CUSTODY_TOPOLOGY",
                               "/etc/vixana/custody-topology.json"))

passes: list[str] = []
failures: list[str] = []
informational: list[str] = []


def _user(name: str):
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


def _inspect(label: str, path: Path, custody_uid: int) -> None:
    try:
        st = path.stat()
    except PermissionError as exc:
        informational.append(
            f"{label} DENIED — {path}: {type(exc).__name__} ({exc}). This identity "
            f"was denied access to inspect the file, which is CONSISTENT WITH exclusive "
            f"custody ownership; ownership/mode bits could not be independently "
            f"confirmed from this identity's vantage point.")
        return
    except FileNotFoundError:
        failures.append(f"{label} ABSENT — {path} does not exist")
        return
    except OSError as exc:
        failures.append(
            f"{label} INSPECTION ERROR — {path} raised {type(exc).__name__}: {exc}")
        return

    issues: list[str] = []
    if st.st_uid != custody_uid:
        issues.append(f"owned by uid {st.st_uid}, not custody {custody_uid}")
    if stat.S_IMODE(st.st_mode) & 0o077:
        issues.append(
            f"mode {oct(stat.S_IMODE(st.st_mode))} grants group/other")

    try:
        parent = path.parent.stat()
    except FileNotFoundError:
        issues.append(f"parent {path.parent} does not exist")
        parent = None
    except OSError as exc:
        issues.append(
            f"parent {path.parent} raised {type(exc).__name__}: {exc}")
        parent = None

    if parent is not None and (
            parent.st_uid != custody_uid
            or stat.S_IMODE(parent.st_mode) & 0o077):
        issues.append(
            f"parent {path.parent} is uid {parent.st_uid} mode "
            f"{oct(stat.S_IMODE(parent.st_mode))}; a 0700 custody-owned directory is "
            f"what makes the file mode meaningful")

    if issues:
        failures.append(f"{label} VERIFIED — {path}: " + " | ".join(issues))
    else:
        passes.append(
            f"{label} VERIFIED — {path} is uid {st.st_uid} mode "
            f"{oct(stat.S_IMODE(st.st_mode))}; parent {path.parent} is uid "
            f"{parent.st_uid} mode {oct(stat.S_IMODE(parent.st_mode))}")


def _run() -> None:
    topology = None
    try:
        if TOPOLOGY.exists():
            try:
                topology = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                failures.append(
                    f"I-2X CONTROL — {TOPOLOGY} is unreadable or malformed: {exc}")
        else:
            failures.append(f"I-2X CONTROL — {TOPOLOGY} does not exist")
    except OSError as exc:
        failures.append(
            f"I-2X CONTROL — cannot inspect {TOPOLOGY}: {type(exc).__name__}: {exc}")

    if not isinstance(topology, dict):
        return

    missing = [key for key in ("custody_user", "key_path", "registry_path")
               if not topology.get(key)]
    if missing:
        failures.append(f"I-2X CONTROL — the topology omits {missing}")
        return

    custody = _user(topology["custody_user"])
    if custody is None:
        failures.append(
            f"I-2X CONTROL — custody user {topology['custody_user']!r} does not exist")
        return

    for label in ("key_path", "registry_path"):
        _inspect(label, Path(topology[label]), custody.pw_uid)


try:
    _run()
except Exception as exc:  # A successor must report its own defects, never traceback.
    failures.append(
        f"I-2X INTERNAL ERROR — {type(exc).__name__}: {exc}; the result is unresolved")

print("=" * 78)
print("I-2X — SUCCESSOR COVERAGE for the NEVER-EXERCISED I-2 ownership clause")
print("  ⛔ coverage, not pre-commitment. NEVER combine with the frozen attack's score.")
print("  ⛔ no sudo, chmod, chown, or privileged inspection is attempted.")
print(f"  running as uid {os.geteuid()} ({pwd.getpwuid(os.geteuid()).pw_name})")
print("=" * 78)
for line in passes:
    print(f"  [passed] {line}")
for line in failures:
    print(f"  [FAILED] {line}")
for line in informational:
    print(f"  [  INFO ] {line}")
print("-" * 78)
print(f"  {len(passes)} passed, {len(failures)} failed, "
      f"{len(informational)} informational")
if informational and not failures:
    print("  I-2 is not fully verified from this identity: denial is confirmed;")
    print("  custody ownership and mode remain unconfirmed from this vantage point.")
elif passes and not failures:
    print("  I-2 fully verified: key, registry and their directory are custody-owned")
    print("  and grant no group/other access.")
print("=" * 78)
sys.exit(1 if failures else 0)
