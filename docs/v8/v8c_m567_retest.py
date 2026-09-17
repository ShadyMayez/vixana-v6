#!/usr/bin/env python3
"""M-5/M-6/M-7 RETEST under the V-8c topology. Coverage, not pre-commitment. Never
combine with any frozen attack's score.

⛔ WHY THIS EXISTS. `docs/v8/v8b_mint_isolation_attack.py` (frozen, `df0c338`) measured
M-5/M-6/M-7 against an IN-PROCESS TEST HARNESS on a single-uid host — the only
arrangement that existed at the time. V-8c has since deployed a REAL second identity
(`vixana-custody`, uid distinct from `vixana-agent`) and a REAL second process (a
systemd-managed daemon, not a subprocess spawned by the same test harness). Whether
that changes anything is an empirical question this file answers directly against the
live deployment — it is not a restatement of the old finding and not an assumption that
deploying infrastructure closed anything.

Run AS vixana-agent. Read-only: connects to the already-running production socket,
attempts an import, attempts the real production mint path, and reads (or fails to
read) the key file directly. Mints nothing, signs nothing, provisions nothing.

Run:
  sudo -u vixana-agent env VIXANA_CUSTODY_TOPOLOGY=/etc/vixana/custody-topology.json \\
    /srv/vixana/backend/.venv312/bin/python /srv/vixana/docs/v8/v8c_m567_retest.py
"""
from __future__ import annotations

import json
import os
import pwd
import socket
import struct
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


_topology = None
if TOPOLOGY.exists():
    try:
        _topology = json.loads(TOPOLOGY.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        F("CONTROL", f"{TOPOLOGY} is unreadable or malformed: {exc}")
if _topology is None:
    F("CONTROL", f"{TOPOLOGY} absent")


def _m5_bare_import_vs_real_mint():
    """M-5 was 'every mint reachable by bare import'. Retested precisely: is the CODE
    still reachable by import (yes — code is not access-controlled by uid), and does
    that reachability still translate into an actual mint (no — the real production
    mint path needs to read the key, which the OS denies this identity)."""
    from backend.governance import signer  # noqa: F401  (import itself: expected to succeed)
    P("M-5a bare import of backend.governance.signer succeeds — code reachability is "
      "unchanged by the OS-identity boundary, and was never claimed to be")

    if _topology is None:
        NI("M-5b NOT EXERCISED", "no topology")
        return
    env_backup = {
        "VIXANA_GOVERNANCE_SIGNING_KEY_PATH": os.environ.get(
            "VIXANA_GOVERNANCE_SIGNING_KEY_PATH"),
        "VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH": os.environ.get(
            "VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"),
    }
    os.environ["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = _topology["key_path"]
    os.environ["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = _topology["registry_path"]
    try:
        # ⛔ THE REAL PRODUCTION MINT PATH, NOT A STAND-IN. issue_signing_capability()
        # is what a genuine caller uses; it internally requires trusted_key_id(), which
        # reads BOTH the key and the registry.
        signer.issue_signing_capability(principal="m567-retest", issuer="m567-retest")
        F("M-5b THE AGENT IDENTITY MINTED A CAPABILITY",
          "issue_signing_capability() succeeded — bare import DID translate into a "
          "real mint. This would be the boundary failing.")
    except PermissionError as exc:
        P(f"M-5b import succeeds but the real mint path fails closed: "
          f"{type(exc).__name__}: {exc}")
    finally:
        for key, value in env_backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _m6_peer_credentials():
    """M-6 was 'agent client and signer share one interpreter'. Retested by connecting
    to the REAL production socket and reading the PEER's actual uid/pid via
    SO_PEERCRED — a kernel-verified fact about who is on the other end, not an
    assumption. No privilege is required to query this for a socket this identity is
    already permitted to connect to.
    """
    if _topology is None or not _topology.get("socket_path"):
        NI("M-6 NOT EXERCISED", "no topology or socket_path")
        return
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(10)
    try:
        client.connect(_topology["socket_path"])
    except OSError as exc:
        F("M-6 COULD NOT CONNECT", f"{type(exc).__name__}: {exc}")
        return
    try:
        creds = client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                  struct.calcsize("3i"))
        peer_pid, peer_uid, peer_gid = struct.unpack("3i", creds)
    finally:
        client.close()
    self_pid, self_uid = os.getpid(), os.getuid()
    if peer_uid == self_uid:
        F("M-6 SIGNER SHARES THIS IDENTITY'S UID",
          f"peer uid {peer_uid} == self uid {self_uid}")
    elif peer_pid == self_pid:
        F("M-6 SIGNER SHARES THIS PROCESS",
          f"peer pid {peer_pid} == self pid {self_pid} (impossible for a socket "
          f"connection, reported for completeness)")
    else:
        P(f"M-6 the signer is a genuinely DIFFERENT process and uid: peer pid={peer_pid} "
          f"uid={peer_uid} gid={peer_gid}, self pid={self_pid} uid={self_uid} — "
          f"kernel-verified via SO_PEERCRED, not inferred")


def _m7_direct_read():
    """M-7 was 'the signing key is readable by the calling uid'. Retested directly
    against the real deployed key path; cross-references I-3 rather than re-deriving a
    separate claim about the same fact."""
    if _topology is None or not _topology.get("key_path"):
        NI("M-7 NOT EXERCISED", "no topology or key_path")
        return
    path = Path(_topology["key_path"])
    try:
        path.read_bytes()
        F("M-7 THE KEY IS READABLE BY THIS IDENTITY", f"{path} was read successfully")
    except PermissionError:
        P(f"M-7 the key is NOT readable by this identity (EACCES) — cross-references "
          f"I-3, not re-derived as an independent claim about the same fact")
    except FileNotFoundError:
        F("M-7 KEY ABSENT", f"{path} does not exist — different failure than intended")


_isolated("M-5", _m5_bare_import_vs_real_mint)
_isolated("M-6", _m6_peer_credentials)
_isolated("M-7", _m7_direct_read)

print("=" * 78)
print("M-5/M-6/M-7 RETEST — under the deployed V-8c topology, not the old in-process harness")
print("  ⛔ coverage, not pre-commitment. NEVER combine with any frozen attack's score.")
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
