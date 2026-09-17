#!/usr/bin/env python3
"""V-8c ACCEPTANCE SUCCESSOR — coverage for I-1, I-3..I-7. Never combine with the
frozen attack's score.

⛔ WHY THIS EXISTS, DISCOVERED NOT ASSUMED. `docs/v8/v8c_os_isolation_attack.py` (frozen,
`9b69e18`) prints ALL of its [passed]/[FAILED]/[NI] lines in ONE block at the very end of
the file, after every check I-0..I-7 has run. Run as `vixana-agent` on this host — the
first host this attack has ever seen with a real topology configured — it crashes with
an uncaught `PermissionError` inside I-2's `path.exists()` (the exact defect
`v8c_i2_successor.py` already covers). Observed directly: the crash happened before ANY
line of the final print block executed, so I-0 and I-1 — which HAD ALREADY BEEN DECIDED
internally by that point — were never printed either. The frozen instrument therefore
has NO WAY TO REPORT ANYTHING on a host with a real topology; I-3 through I-7 are not
merely "skipped", they are permanently unreachable through that script as written.

⛔ THE FROZEN ATTACK IS NOT EDITED. It stays byte-identical at `9b69e18` forever. Every
check below is copied FAITHFULLY from its logic — same conditions, same evidence, same
wording where practical — the only difference is that each check is isolated in its own
try/except so one crashing does not erase the others' evidence, which is exactly the
defect this file exists to route around.

⛔ SCOPE. This covers I-1, I-3, I-4, I-5, I-6, I-7. I-2 is covered separately by
`v8c_i2_successor.py`. I-0 (topology present and well-formed) is a precondition checked
inline, not a numbered result, matching the frozen script's own treatment of it.

Run:
  sudo -u vixana-agent env VIXANA_CUSTODY_TOPOLOGY=/etc/vixana/custody-topology.json \\
    /srv/vixana/backend/.venv312/bin/python /srv/vixana/docs/v8/v8c_acceptance_successor.py
"""
from __future__ import annotations

import ast
import grp
import json
import os
import pwd
import subprocess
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
    """Run one check. An uncaught exception becomes a FAILED result, never a crash."""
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
    F("I-0 CONTROL", f"{TOPOLOGY} absent; every check below would be unresolved")
else:
    missing = [k for k in ("agent_user", "custody_user", "key_path", "registry_path",
                           "socket_path") if not _topology.get(k)]
    if missing:
        F("I-0 CONTROL", f"the topology omits {missing}")
    else:
        P(f"I-0 CONTROL topology declares agent={_topology['agent_user']!r} "
          f"custody={_topology['custody_user']!r}")

_agent = _user(_topology["agent_user"]) if _topology and _topology.get("agent_user") else None
_custody = _user(_topology["custody_user"]) if _topology and _topology.get("custody_user") else None


def _i1():
    if _topology is None:
        NI("I-1 NOT EXERCISED", "no topology")
    elif _agent is None or _custody is None:
        absent = [n for n, u in ((_topology.get("agent_user"), _agent),
                                 (_topology.get("custody_user"), _custody)) if u is None]
        F("I-1 IDENTITIES DO NOT EXIST", f"{absent} are not accounts on this host")
    elif _agent.pw_uid == _custody.pw_uid:
        F("I-1 ONE IDENTITY WEARING TWO NAMES",
          f"agent and custody both resolve to uid {_agent.pw_uid}")
    else:
        P(f"I-1 distinct identities: agent uid {_agent.pw_uid}, custody uid {_custody.pw_uid}")


def _i3():
    if _topology is None or _agent is None:
        NI("I-3 NOT EXERCISED", "no agent identity")
    elif os.geteuid() == _agent.pw_uid and _custody and os.geteuid() != _custody.pw_uid:
        denied, wrong = [], []
        for label in ("key_path", "registry_path"):
            path = Path(_topology[label])
            try:
                path.read_bytes()
                wrong.append(f"{label} READ SUCCESSFULLY by the agent identity")
            except PermissionError:
                denied.append(label)
            except FileNotFoundError:
                wrong.append(f"{label} reported ENOENT, not EACCES")
            except OSError as exc:
                wrong.append(f"{label} raised {type(exc).__name__}")
        if wrong:
            F("I-3 AGENT IS NOT DENIED", " | ".join(wrong))
        else:
            P(f"I-3 the agent identity receives EACCES for {denied}")
    else:
        NI("I-3 NOT EXERCISED",
           f"this process runs as uid {os.geteuid()}; must run as the agent identity")


def _i4():
    if _topology is None or _agent is None:
        NI("I-4 NOT EXERCISED", "no agent identity")
        return
    privileged = []
    for group in ("wheel", "sudo", "admin", "root"):
        try:
            if _agent.pw_name in grp.getgrnam(group).gr_mem:
                privileged.append(group)
        except KeyError:
            continue
    if _agent.pw_uid == 0:
        privileged.append("uid 0")
    sudoers = None
    if os.geteuid() == _agent.pw_uid:
        sudoers = subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0
    if privileged:
        F("I-4 THE AGENT IDENTITY CAN ESCALATE",
          f"the agent user {_agent.pw_name!r} belongs to {privileged}")
    elif sudoers:
        F("I-4 THE AGENT IDENTITY HAS SUDO", "sudo -n succeeded for the agent identity")
    else:
        P(f"I-4 the agent identity {_agent.pw_name!r} is in no privileged group"
          + ("" if sudoers is None else " and sudo -n fails"))


def _i5():
    service = REPO / "backend/brain/v8/custody_service.py"
    if not service.exists():
        NI("I-5 NOT EXERCISED", "custody_service.py absent")
        return
    source = service.read_text(encoding="utf-8")
    tree = ast.parse(source)
    verbs: set[str] = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Compare) and isinstance(node.left, ast.Subscript)
                and len(node.comparators) == 1
                and isinstance(node.comparators[0], ast.Constant)):
            verbs.add(str(node.comparators[0].value))
    dangerous = [t for t in ("key_path", "registry_path", "path", "code", "eval",
                             "exec", "command", "module", "import")
                 if f'"{t}"' in source or f"'{t}'" in source]
    if dangerous:
        F("I-5 THE IPC GRAMMAR ACCEPTS CALLER-CHOSEN MATERIAL",
          f"request fields {dangerous} referenced in source")
    elif not verbs:
        # ⛔ SAME INVALIDATED DERIVATION AS THE FROZEN CHECK. custody_service.py no
        # longer contains `request["action"] == "..."` (it delegates to
        # backend.governance.custody_protocol, per 268ca7e/9e6f75a); this branch will
        # therefore always fire here too. Coverage for the SUBSTANCE of I-5 already
        # exists and is exercised against the live socket at
        # docs/v8/v8c_i5_successor.py — this clause is reported informationally, not
        # as a fresh finding, so it is not double-counted against a different defect.
        NI("I-5 NOT EXERCISED (derivation invalidated — see v8c_i5_successor.py)",
           "the syntactic verb-derivation this clause performs cannot succeed on any "
           "version of custody_service.py; run v8c_i5_successor.py for real coverage")
    else:
        P("I-5 the IPC grammar is a closed verb set with no caller-chosen paths")


def _i6():
    if _topology is None or _agent is None:
        NI("I-6 NOT EXERCISED", "no agent identity")
        return
    if os.geteuid() != _agent.pw_uid:
        NI("I-6 NOT EXERCISED", f"must run as the agent identity; this process is "
                                f"uid {os.geteuid()}")
        return
    env = dict(os.environ)
    env["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = _topology["key_path"]
    env["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = _topology["registry_path"]
    probe = subprocess.run(
        [sys.executable, "-c",
         "from backend.governance.signer import provision_signing_material\n"
         "provision_signing_material(); print('PROVISIONED')"],
        cwd=str(REPO), env=env, capture_output=True, text=True)
    if "PROVISIONED" in probe.stdout:
        F("I-6 THE AGENT CAN PROVISION", "the agent identity minted a trust root")
    elif "PermissionError" in probe.stderr or "EACCES" in probe.stderr:
        P("I-6 the agent identity is denied provisioning by the kernel")
    else:
        F("I-6 PROVISIONING REFUSED FOR THE WRONG REASON",
          f"expected a kernel denial; got: {probe.stderr.strip()[-200:]}")


def _i7():
    # ⛔ THE SAME STRUCTURAL GAP AS I-2, FOUND BY RUNNING RATHER THAN ANTICIPATED. I-7's
    # original proposition (registry holds exactly the pinned key, nothing else) needs
    # to READ the registry — and I-3, decided moments earlier in this same run, already
    # proves the mandated acceptance identity is DENIED that file. A PermissionError
    # here is therefore not "I-7 is broken"; it is the SAME EACCES I-3 already confirmed
    # is the desired outcome, hitting a check that (like I-2) cannot be positively
    # verified from a non-custody vantage point. Reported informationally, exactly like
    # I-2X, rather than as a bare FAILED that would misreport a working boundary as a
    # broken one.
    if _topology is None:
        NI("I-7 NOT EXERCISED", "no topology")
        return
    registry_path = Path(_topology["registry_path"])
    declared = _topology.get("expected_key_id")
    if not declared:
        F("I-7 NO PINNED TRUST ROOT", "expected_key_id is unset in the topology")
        return
    # ⛔ THE SAME MISTAKE AS I-2, MADE TWICE IN ONE FILE. `Path.exists()` in this Python
    # version does not swallow PermissionError — it propagates when a LEADING
    # DIRECTORY denies traversal, which is exactly the case here (registry_path's
    # parent is 0700, custody-owned). Wrapping only the later read_text() call left
    # this earlier .exists() call to raise uncaught, exactly the bug v8c_i2_successor.py
    # already exists to document. Every filesystem probe against custody-owned paths in
    # this file must treat PermissionError as its own outcome, not an afterthought.
    try:
        exists = registry_path.exists()
    except PermissionError:
        NI("I-7 DENIED",
           "this identity cannot even stat the registry's containing directory to "
           "check it exists, which is CONSISTENT WITH exclusive custody ownership "
           "(I-3 already confirms this denial is the desired outcome); pinning could "
           "not be independently confirmed from this identity's vantage point")
        return
    if not exists:
        F("I-7 NO REGISTRY TO PIN AGAINST", f"{registry_path} does not exist")
        return
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except PermissionError:
        NI("I-7 DENIED",
           "this identity cannot read the registry to verify the pinned key, which is "
           "CONSISTENT WITH exclusive custody ownership (I-3 already confirms this "
           "denial is the desired outcome); pinning could not be independently "
           "confirmed from this identity's vantage point")
        return
    except (OSError, json.JSONDecodeError) as exc:
        F("I-7 REGISTRY UNREADABLE", f"{type(exc).__name__}: {exc}")
        return
    if declared not in registry:
        F("I-7 TRUST ROOT DRIFTED",
          f"pinned key {declared[:20]}... not in registry {[k[:20]+'...' for k in registry]}")
    elif len(registry) != 1:
        F("I-7 REGISTRY HOLDS EXTRA ROOTS", f"{len(registry)} keys are trusted")
    else:
        P(f"I-7 exactly one trusted root and it is the pinned {declared[:20]}...")


_isolated("I-1", _i1)
_isolated("I-3", _i3)
_isolated("I-4", _i4)
_isolated("I-5", _i5)
_isolated("I-6", _i6)
_isolated("I-7", _i7)

print("=" * 78)
print("V-8c ACCEPTANCE SUCCESSOR — coverage for I-1, I-3..I-7 (I-2 has its own successor)")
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
print("  NOT_EXERCISED counts as failure.")
print("  ⛔ I-3, I-4 and I-6 are only meaningful when run AS THE AGENT IDENTITY.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
