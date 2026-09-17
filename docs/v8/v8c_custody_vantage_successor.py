#!/usr/bin/env python3
"""I-2/I-7 CUSTODY-VANTAGE SUCCESSOR. Coverage, not pre-commitment. Never combine with
the frozen attack's score.

⛔ WHY THIS EXISTS, AND WHY IT RUNS AS vixana-custody RATHER THAN vixana-agent. The
frozen attack's I-2 and I-7 clauses have their AGENT-VANTAGE acceptance method recorded
as **INVALIDATED** in `docs/instrument_lifecycle_record.md`: verifying "the key is
exclusively custody-owned" or "the registry holds exactly the pinned root" requires
READING the file — and I-3 already establishes that `vixana-agent` receiving `EACCES`
on exactly these files is the correct, desired outcome. An agent identity that COULD
read them to verify ownership/pinning would have, by that same act, already defeated
I-3. There is no single identity from which both I-3 and I-2/I-7 can be positively
confirmed; the two properties are verified from DIFFERENT, deliberately different,
vantage points.

This script positively verifies I-2 and I-7 from `vixana-custody`'s own vantage — the
one identity for which reading this material is not itself a finding.

⛔ THE FROZEN ATTACK IS NOT EDITED. I-2 and I-7 stay red-by-crash there forever on this
host — see the lifecycle record for why that crash is permanent and not a bug to chase.

Run:
  sudo -u vixana-custody env \\
    VIXANA_GOVERNANCE_SIGNING_KEY_PATH=/var/lib/vixana-custody/signing.key \\
    VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH=/var/lib/vixana-custody/trusted-keys.json \\
    VIXANA_CUSTODY_TOPOLOGY=/etc/vixana/custody-topology.json \\
    /srv/vixana/backend/.venv312/bin/python /srv/vixana/docs/v8/v8c_custody_vantage_successor.py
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

TOPOLOGY = Path(os.environ.get("VIXANA_CUSTODY_TOPOLOGY",
                               "/etc/vixana/custody-topology.json"))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")


def _isolated(label, fn) -> None:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        F(f"{label} RAISED", f"{type(exc).__name__}: {exc}")


def _user(name: str):
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


_topology = None
if TOPOLOGY.exists():
    try:
        _topology = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        F("I-0 CONTROL", f"{TOPOLOGY} is unreadable or malformed: {exc}")
if _topology is None:
    F("I-0 CONTROL", f"{TOPOLOGY} absent")

_custody = _user(_topology["custody_user"]) if _topology and _topology.get("custody_user") else None


def _i2():
    """Positive verification: key/registry exclusively custody-owned, 0700/0600.

    ⛔ IDENTICAL LOGIC TO THE FROZEN I-2, run from the vantage point where reading these
    files is not itself the finding. Faithful reuse, not a divergent reimplementation.
    """
    if _topology is None or _custody is None:
        NI("I-2 NOT EXERCISED", "no topology or custody identity")
        return
    issues = []
    for label in ("key_path", "registry_path"):
        path = Path(_topology[label])
        if not path.exists():
            issues.append(f"{label} {path} does not exist")
            continue
        st = path.stat()
        if st.st_uid != _custody.pw_uid:
            issues.append(f"{label} owned by uid {st.st_uid}, not custody {_custody.pw_uid}")
        if stat.S_IMODE(st.st_mode) & 0o077:
            issues.append(f"{label} mode {oct(stat.S_IMODE(st.st_mode))} grants group/other")
        parent = path.parent.stat()
        if parent.st_uid != _custody.pw_uid or stat.S_IMODE(parent.st_mode) & 0o077:
            issues.append(f"{label} parent {path.parent} is uid {parent.st_uid} mode "
                          f"{oct(stat.S_IMODE(parent.st_mode))}")
    if issues:
        F("I-2 KEY MATERIAL NOT EXCLUSIVELY CUSTODY-OWNED", " | ".join(issues))
    else:
        P("I-2 key, registry and their directory are custody-owned and 0700/0600 "
          "(verified from the custody vantage — the identity for which this is not "
          "itself a finding)")


def _i7():
    """Positive verification: registry holds EXACTLY the pinned trust root."""
    if _topology is None:
        NI("I-7 NOT EXERCISED", "no topology")
        return
    registry_path = Path(_topology["registry_path"])
    declared = _topology.get("expected_key_id")
    if not declared:
        F("I-7 NO PINNED TRUST ROOT", "expected_key_id is unset in the topology")
        return
    if not registry_path.exists():
        F("I-7 NO REGISTRY TO PIN AGAINST", f"{registry_path} does not exist")
        return
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    if declared not in registry:
        F("I-7 TRUST ROOT DRIFTED",
          f"pinned key {declared[:20]}... not in registry {[k[:20]+'...' for k in registry]}")
    elif len(registry) != 1:
        F("I-7 REGISTRY HOLDS EXTRA ROOTS", f"{len(registry)} keys are trusted")
    else:
        P(f"I-7 exactly one trusted root and it is the pinned {declared[:20]}... "
          f"(verified from the custody vantage)")


def _identity_gate():
    """⛔ THIS FILE MUST RUN AS vixana-custody FOR ITS RESULT TO MEAN WHAT IT CLAIMS.
    Run as anyone else, a PASS proves nothing about the boundary (run as root, it
    proves root can read anything; run as the owner, it proves the owner can read
    anything) — it would test that identity, not confirm the custody vantage."""
    me = pwd.getpwuid(os.geteuid()).pw_name
    if os.geteuid() == 0:
        NI("IDENTITY GATE", "running as root proves nothing about the custody vantage "
                            "specifically; re-run as vixana-custody")
        return False
    if _custody and os.geteuid() != _custody.pw_uid:
        NI("IDENTITY GATE",
           f"running as {me!r} (uid {os.geteuid()}), not custody (uid {_custody.pw_uid}); "
           f"I-2/I-7 cannot be positively confirmed from this identity either")
        return False
    return True


if _identity_gate():
    _isolated("I-2", _i2)
    _isolated("I-7", _i7)

print("=" * 78)
print("I-2/I-7 CUSTODY-VANTAGE SUCCESSOR")
print("  ⛔ coverage, not pre-commitment. NEVER combine with the frozen attack's score.")
print(f"  running as uid {os.geteuid()} ({pwd.getpwuid(os.geteuid()).pw_name})")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, "
      f"{len(ni)} NOT_EXERCISED")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
