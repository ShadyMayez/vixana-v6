"""The custody/authority daemon. Runnable as `python -m backend.governance.custody_daemon`.

⛔ THIS IS THE ONLY IMPLEMENTATION. Before this file existed, `custody_service.py`
carried a SECOND copy of the server loop as an embedded string (`_SERVICE_SOURCE`)
written to a temp file and exec'd — and the production systemd unit referenced a THIRD,
NEVER-WRITTEN module of the same name. Two implementations of one grammar is the defect
this project has recorded repeatedly; a systemd unit citing a module that does not exist
is the declaration-vs-reality defect, again. `CustodyService.start()` now execs this
exact module for its test-harness subprocess too, so there is one server loop, used by
both the real service and the tests that exercise it.

⛔ THIS MODULE IMPORTS NOTHING FROM backend.brain. That is the incident this file
fixes: importing anything under backend.brain.* forces backend/brain/__init__.py to
eagerly load the entire agent toolset, including `opik` — which, under a --no-create-home
system identity with no writable HOME, raised an uncaught PermissionError trying to read
`~/.opik.config` and crashed the process before it bound a socket or touched key
material. backend.governance's own __init__.py imports only canonical/identity/signer;
this module goes one step further and imports only backend.governance.custody_protocol
plus the standard library. A process whose only job is to broker grants must not share
an import graph with the agent's entire toolset.

⛔ THE GRANT-SIGNING KEY IS EPHEMERAL AND PER-PROCESS. It is generated fresh in memory
at startup, never written to disk, never passed as an argument, and never sent over the
socket. It is UNRELATED to the persistent Ed25519 key `backend.governance.signer`
manages — this daemon brokers short-lived, single-use grants; the signer mints durable
signatures. Conflating the two would make a grant-broker restart invalidate governance
signatures it has nothing to do with.

Run:
  python -m backend.governance.custody_daemon <socket_path> [canary]

<socket_path> is required. [canary] is an optional string placed beside the key in this
process's memory, used only by the test harness's same-uid memory-extraction probe
(`backend.brain.v8.agent_client.attempt_memory_extraction`); production invocations
omit it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import stat
import sys

from backend.governance.custody_protocol import (
    ACTION_DENIAL_COUNT,
    ACTION_ISSUE_GRANT,
    ACTION_REDEEM_GRANT,
    ACTION_RESERVE_GRANT,
    ACTION_VERIFY_GRANT,
    MAX_REQUEST_BYTES,
    ProtocolError,
    REASON_MALFORMED,
    refusal,
    validate_request,
)


def _sd_notify(state: bytes) -> None:
    """Tell systemd the service reached a lifecycle point. No-op outside systemd.

    ⛔ WHY THIS EXISTS: RuntimeDirectory= makes systemd create /run/vixana-custody
    owned by this UNIT's own User=/Group= (vixana-custody:vixana-custody) — never by
    SupplementaryGroups=, which only affects the daemon PROCESS's groups, not any
    directory systemd creates for it. Granting `vixana-clients` access therefore needs
    a privileged ExecStartPost= that chgrps the directory and socket AFTER they exist.

    Under Type=simple, ExecStartPost= runs the instant the process is forked — before
    this function's caller has even reached socket.bind(). A chgrp that races bind()
    would intermittently miss the socket and need a polling sleep-loop to paper over
    it, which is precisely the "probably works" shape this project's own instruments
    keep finding and rejecting. Type=notify plus this call makes ExecStartPost= wait
    for an explicit signal instead of a guess about timing.

    Implements the sd_notify wire protocol directly (a single AF_UNIX datagram to
    $NOTIFY_SOCKET) rather than depending on python-systemd, keeping this module's
    only dependency stdlib + custody_protocol.
    """
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return  # not running under systemd (e.g. the CustodyService test harness)
    if address.startswith("@"):
        address = "\0" + address[1:]  # abstract namespace socket
    notify_socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        notify_socket.connect(address)
        notify_socket.sendall(state)
    finally:
        notify_socket.close()


def _clear_stale_socket(endpoint: str) -> None:
    """Remove a stale socket file left by a previous instance. ⛔ NOT A BLIND UNLINK.

    ⛔ WHY THIS EXISTS: bind(2) on AF_UNIX fails with EADDRINUSE if a file already
    exists at the target path, regardless of whether anything is listening on it. Under
    the previous unit, `RuntimeDirectory=` deleted the ENTIRE runtime directory on every
    stop and recreated it fresh on start (RuntimeDirectoryPreserve=no, the default), so
    a leftover socket file was silently impossible — this bug was masked, not absent.
    Removing RuntimeDirectory= (see vixana-custody.service, b452274 — it was reverting
    this directory's group ownership on its own schedule, independent of
    ExecStartPost) also removed that incidental cleanup. Deployed and reproduced
    directly: restart after a clean stop failed with `OSError: [Errno 98] Address
    already in use` on this exact bind() call.

    ⛔ CHECKS THE FILE TYPE BEFORE REMOVING IT, WITHOUT FOLLOWING SYMLINKS. A daemon
    that unlinks whatever is at its expected path without checking would remove a
    symlink's target rather than the symlink, if something else had planted one there.
    The runtime directory here is 0750 with the daemon's own user as sole writer, so
    nothing else CAN plant a file at this path in production — but the check costs
    nothing and this is exactly the class of assumption ("nothing else can be here")
    this project does not take on faith.
    """
    try:
        info = os.lstat(endpoint)
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(info.st_mode):
        raise SystemExit(
            f"refusing to start: {endpoint} exists and is not a socket "
            f"(mode {stat.filemode(info.st_mode)}); a daemon must never remove "
            f"something it did not create")
    os.unlink(endpoint)


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: python -m backend.governance.custody_daemon <socket_path> [canary]",
              file=sys.stderr)
        return 2
    endpoint = argv[0]
    canary = argv[1].encode() if len(argv) > 1 else b""  # noqa: F841 (kept alive below)

    # ⛔ GENERATED HERE, NEVER PERSISTED. See the module docstring.
    key = secrets.token_bytes(32)
    state = {"grants": {}, "denials": 0, "redeemed": set(), "reserved": set()}

    def sign(payload: str) -> str:
        return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()

    _clear_stale_socket(endpoint)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(endpoint)
    server.listen(8)
    sys.stderr.write("READY\n")
    sys.stderr.flush()
    _sd_notify(b"READY=1")

    while True:
        conn, _ = server.accept()
        try:
            raw = conn.recv(MAX_REQUEST_BYTES + 1)
            if not raw:
                continue
            try:
                request = validate_request(raw)
            except ProtocolError as refused:
                # ⛔ EVERY REFUSAL IS COUNTED AND CARRIES ONLY A REASON CODE.
                state["denials"] += 1
                conn.sendall(json.dumps(refusal(refused.reason_code)).encode())
                continue

            action = request["action"]
            if action == ACTION_ISSUE_GRANT:
                grant_id = secrets.token_hex(16)
                payload = json.dumps({"id": grant_id, "purpose": request["purpose"]},
                                     sort_keys=True)
                grant = {"payload": payload, "signature": sign(payload)}
                state["grants"][grant_id] = grant
                reply = {"ok": True, "grant": grant}
            elif action == ACTION_REDEEM_GRANT:
                grant = request["grant"]
                ok = False
                if hmac.compare_digest(sign(grant["payload"]), grant["signature"]):
                    gid = json.loads(grant["payload"]).get("id")
                    if gid in state["redeemed"] or gid in state["reserved"]:
                        ok = False          # replay, or reserved before a crash
                    elif gid:
                        state["redeemed"].add(gid)
                        ok = True
                if not ok:
                    state["denials"] += 1
                reply = {"ok": ok}
            elif action == ACTION_RESERVE_GRANT:
                gid = json.loads(request["grant"]["payload"] or "{}").get("id")
                if gid:
                    state["reserved"].add(gid)
                reply = {"ok": True}
            elif action == ACTION_VERIFY_GRANT:
                grant = request["grant"]
                ok = hmac.compare_digest(sign(grant["payload"]), grant["signature"])
                if not ok:
                    state["denials"] += 1
                reply = {"ok": ok}
            elif action == ACTION_DENIAL_COUNT:
                reply = {"ok": True, "denials": state["denials"]}
            conn.sendall(json.dumps(reply).encode())
        except Exception:  # noqa: BLE001
            # ⛔ NO EXCEPTION TEXT CROSSES THE SOCKET.
            state["denials"] += 1
            try:
                conn.sendall(json.dumps(refusal(REASON_MALFORMED)).encode())
            except Exception:  # noqa: BLE001
                pass
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
