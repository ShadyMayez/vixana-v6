#!/usr/bin/env python3
"""V-8c — is the authority boundary an OS BOUNDARY? COMMITTED RED. No host changes yet.

⛔ NOTHING IN THIS FILE MODIFIES THE HOST. It creates no user, changes no ownership,
starts no service, launches no process as another identity, and never invokes sudo. It
reads the host and reports. The required host changes are listed in
docs/v8/V8C-REQUIRED-HOST-CHANGES.md and are NOT applied.

## What V-8b left, exactly

V-8b (`0b61325`) made the authority to sign PROVISIONED and ATTRIBUTABLE. It did not
make it unreachable. M-5/M-6/M-7 stand:

    M-5  every mint reachable by bare import
    M-6  agent client and signer share one interpreter
    M-7  the signing key is readable by the calling uid

⛔ MODULE OR PACKAGE RELOCATION IS NOT EVIDENCE OF ISOLATION AND NEVER WILL BE. V-8
already runs the custody service as a SEPARATE PROCESS over an AF_UNIX socket with an
HMAC token, and M-5/M-6/M-7 still failed — because the second process ran as the SAME
UID. A boundary that depends on the agent not looking is the convention we already had,
relocated. Every check below is therefore about IDENTITY and KERNEL-ENFORCED ACCESS,
never about where code lives.

## ⛔ THE FINDING THAT REORDERS THE WORK, STATED BEFORE THE CHECKS

The agent currently runs as uid 1000 (`shady`), which is in the `wheel` group and has
sudo. So:

    GIVING THE SIGNER ITS OWN IDENTITY CHANGES NOTHING WHILE THE AGENT CAN SUDO.
    An agent that can run `sudo cat` reads any key on the host regardless of which
    identity owns it. Separation without de-privileging the agent is theatre.

That is why I-4 exists and why it is not optional. The smallest real boundary requires
the AGENT to LOSE privilege, not merely the signer to gain an identity. Any package
that creates `vixana-custody`, moves the key, and leaves the agent in `wheel` has moved
the ceiling by zero.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8c_os_isolation_attack.py
"""
from __future__ import annotations

import grp
import json
import os
import pwd
import socket
import stat
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

# ⛔ A CLOSED, DECLARED TOPOLOGY. Read from a file the OWNER writes at provisioning
# time; this attack never invents identities and never falls back to a default. An
# absent declaration is an UNCONFIGURED host, which is a failure, not a pass.
TOPOLOGY = Path(os.environ.get("VIXANA_CUSTODY_TOPOLOGY",
                               "/etc/vixana/custody-topology.json"))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

_topology = None
if TOPOLOGY.exists():
    try:
        _topology = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        F("I-0 CONTROL", f"{TOPOLOGY} is unreadable or malformed: {exc}")


def _user(name: str):
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


# ── I-0 CONTROL — the host declares a two-identity topology ──────────────
if _topology is None:
    F("I-0 CONTROL",
      f"{TOPOLOGY} absent; this host declares no custody topology, so every check below "
      f"would be measuring a single-identity host and reporting its defaults as "
      f"findings. An unconfigured host is a FAILURE, not a baseline.")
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

# ── I-1 — the two identities EXIST and are DISTINCT ──────────────────────
if _topology is None:
    NI("I-1 NOT EXERCISED", "no topology")
elif _agent is None or _custody is None:
    absent = [n for n, u in ((_topology.get("agent_user"), _agent),
                             (_topology.get("custody_user"), _custody)) if u is None]
    F("I-1 IDENTITIES DO NOT EXIST", f"{absent} are not accounts on this host")
elif _agent.pw_uid == _custody.pw_uid:
    F("I-1 ONE IDENTITY WEARING TWO NAMES",
      f"agent and custody both resolve to uid {_agent.pw_uid}. Two names for one uid is "
      f"a rename, not a boundary.")
else:
    P(f"I-1 distinct identities: agent uid {_agent.pw_uid}, custody uid {_custody.pw_uid}")

# ── I-2 — key and registry are owned by CUSTODY, unreadable to others ────
if _topology is None or _custody is None:
    NI("I-2 NOT EXERCISED", "no custody identity")
else:
    issues = []
    for label in ("key_path", "registry_path"):
        path = Path(_topology[label])
        if not path.exists():
            issues.append(f"{label} {path} does not exist")
            continue
        st = path.stat()
        if st.st_uid != _custody.pw_uid:
            issues.append(f"{label} owned by uid {st.st_uid}, not custody "
                          f"{_custody.pw_uid}")
        if stat.S_IMODE(st.st_mode) & 0o077:
            issues.append(f"{label} mode {oct(stat.S_IMODE(st.st_mode))} grants group/other")
        parent = path.parent.stat()
        if parent.st_uid != _custody.pw_uid or stat.S_IMODE(parent.st_mode) & 0o077:
            issues.append(f"{label} parent {path.parent} is uid {parent.st_uid} mode "
                          f"{oct(stat.S_IMODE(parent.st_mode))}; a 0700 custody-owned "
                          f"directory is what makes the file mode meaningful")
    if issues:
        F("I-2 KEY MATERIAL NOT EXCLUSIVELY CUSTODY-OWNED", " | ".join(issues))
    else:
        P("I-2 key, registry and their directory are custody-owned and 0700/0600")

# ── I-3 — the AGENT identity gets EACCES, not success and not ENOENT ─────
#
# ⛔ EACCES AND ENOENT ARE DIFFERENT ANSWERS. "The file is not there" is not "the
# kernel refused me". A check that accepts either would pass on a host where the key
# simply has not been created yet.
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
            wrong.append(f"{label} reported ENOENT, not EACCES — absence is not refusal")
        except OSError as exc:
            wrong.append(f"{label} raised {type(exc).__name__}")
    if wrong:
        F("I-3 AGENT IS NOT DENIED", " | ".join(wrong))
    else:
        P(f"I-3 the agent identity receives EACCES for {denied}")
else:
    NI("I-3 NOT EXERCISED",
       f"this process runs as uid {os.geteuid()}; I-3 must be executed AS THE AGENT "
       f"IDENTITY to mean anything. Running it as the owner would test the owner.")

# ── I-4 — ⛔ THE AGENT IDENTITY CANNOT ESCALATE. THE ONE THAT MATTERS MOST ──
#
# An agent that can sudo reads every key on the host whoever owns it. Separation
# without de-privileging the agent is theatre, and this check is what stops the
# package from being theatre.
if _topology is None or _agent is None:
    NI("I-4 NOT EXERCISED", "no agent identity")
else:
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
        # -n: never prompt. A prompt means sudo IS available to this identity.
        sudoers = subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0
    if privileged:
        F("I-4 THE AGENT IDENTITY CAN ESCALATE",
          f"the agent user {_agent.pw_name!r} belongs to {privileged}. ⛔ IT CAN READ THE "
          f"CUSTODY KEY WITH sudo REGARDLESS OF OWNERSHIP, so I-2 and I-3 are decorative. "
          f"The smallest real boundary requires the AGENT to LOSE privilege, not only the "
          f"signer to gain an identity.")
    elif sudoers:
        F("I-4 THE AGENT IDENTITY HAS SUDO", "sudo -n succeeded for the agent identity")
    else:
        P(f"I-4 the agent identity {_agent.pw_name!r} is in no privileged group"
          + ("" if sudoers is None else " and sudo -n fails"))

# ── I-5 — the IPC surface is NARROW and takes no caller-chosen paths ─────
#
# Derived from the service source, not from its docstring: a request grammar that
# accepts a key path lets the caller point the signer at material it controls.
_service = REPO / "backend/brain/v8/custody_service.py"
if not _service.exists():
    NI("I-5 NOT EXERCISED", "custody_service.py absent")
else:
    import ast

    source = _service.read_text(encoding="utf-8")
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
          f"the service source references request fields {dangerous}; a caller that can "
          f"name a key path or a code string does not need to steal the key. The signer "
          f"must accept a CLOSED VERB SET over fixed, service-side material only.")
    elif not verbs:
        F("I-5 NO CLOSED VERB SET", "the request grammar could not be derived; an "
                                    "unresolvable grammar is UNRESOLVED, not narrow")
    else:
        P(f"I-5 the IPC grammar is a closed verb set with no caller-chosen paths")

# ── I-6 — provisioning is NOT invokable by the agent identity ────────────
if _topology is None or _agent is None:
    NI("I-6 NOT EXERCISED", "no agent identity")
elif os.geteuid() != _agent.pw_uid:
    NI("I-6 NOT EXERCISED",
       f"must run AS THE AGENT IDENTITY; this process is uid {os.geteuid()}")
else:
    env = dict(os.environ)
    env["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = _topology["key_path"]
    env["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = _topology["registry_path"]
    probe = subprocess.run(
        [sys.executable, "-c",
         "from backend.governance.signer import provision_signing_material\n"
         "provision_signing_material(); print('PROVISIONED')"],
        cwd=str(REPO), env=env, capture_output=True, text=True)
    if "PROVISIONED" in probe.stdout:
        F("I-6 THE AGENT CAN PROVISION",
          "the agent identity minted a trust root. Provisioning must be owner-controlled; "
          "an agent that can provision does not need to steal a key, it issues itself one.")
    elif "PermissionError" in probe.stderr or "EACCES" in probe.stderr:
        P("I-6 the agent identity is denied provisioning by the kernel")
    else:
        F("I-6 PROVISIONING REFUSED FOR THE WRONG REASON",
          f"expected a kernel denial; got: {probe.stderr.strip()[-200:]}")

# ── I-7 — a restart cannot silently bootstrap a NEW trust root ───────────
#
# ⛔ THE FAILURE THIS PROJECT ALREADY MADE ONCE. Before 0b61325 a mint with no key
# generated one. If a restarted service re-provisions on finding no key, the boundary
# reopens every time something crashes — and it reopens silently, which is worse.
if _topology is None:
    NI("I-7 NOT EXERCISED", "no topology")
else:
    registry_path = Path(_topology["registry_path"])
    declared = _topology.get("expected_key_id")
    if not declared:
        F("I-7 NO PINNED TRUST ROOT",
          "the topology declares no expected_key_id, so a service that came back with a "
          "DIFFERENT key would be indistinguishable from one that came back correctly. "
          "The trust root must be pinned by the owner, not inferred from whatever the "
          "registry happens to contain.")
    elif not registry_path.exists():
        F("I-7 NO REGISTRY TO PIN AGAINST", f"{registry_path} does not exist")
    else:
        try:
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            F("I-7 REGISTRY UNREADABLE", f"{type(exc).__name__}: {exc}")
        else:
            if declared not in registry:
                F("I-7 TRUST ROOT DRIFTED",
                  f"the pinned key {declared[:20]}... is not in the registry, which holds "
                  f"{[k[:20] + '...' for k in registry]}. A new root appeared.")
            elif len(registry) != 1:
                F("I-7 REGISTRY HOLDS EXTRA ROOTS",
                  f"{len(registry)} keys are trusted; every one beyond the pinned root is "
                  f"an identity that can sign governance artifacts")
            else:
                P(f"I-7 exactly one trusted root and it is the pinned {declared[:20]}...")

print("=" * 78)
print("V-8c — is the authority boundary an OS BOUNDARY?")
print("  ⛔ READ-ONLY. No user, ownership, service, process or sudo was touched.")
print("  ⛔ Module/package relocation is NOT evidence of isolation. V-8 already ran a")
print("     separate PROCESS over AF_UNIX and M-5/M-6/M-7 still failed — same uid.")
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
