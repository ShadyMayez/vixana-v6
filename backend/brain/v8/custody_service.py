"""The custody/authority service, running OUTSIDE the agent process.

⛔ WHAT THIS DOES AND DOES NOT ACHIEVE, STATED BEFORE THE CODE.

It moves authorization minting, grant redemption and key material into a separate
OS process that the agent talks to only over a socket. That makes the boundary
OBSERVABLE and AUDITABLE: every request crosses a wire, every denial is recorded,
and no agent-side code path holds the signing key.

It does NOT, on a single-UID host, make the boundary ENFORCED. A process running
as the same user can read the same files and attach to the same processes. The
separation here is real engineering with a real limit, and
``privilege_separation_report`` reports that limit honestly rather than letting
the architecture imply a guarantee the OS is not providing.

    THE HONEST CLAIM: authority is now MEDIATED and AUDITED, not merely conventional.
    THE HONEST LIMIT:  it is not ISOLATED against a same-UID adversary.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent


class AuthorityDenied(RuntimeError):
    """The custody service refused. The refusal is recorded before it is raised."""


@dataclass
class CustodyService:
    """Agent-side handle to the out-of-process authority service.

    ⛔ EXECS backend.governance.custody_daemon — THE SAME MODULE THE PRODUCTION
    systemd UNIT RUNS. There used to be a second, embedded copy of the server loop
    here as an embedded string constant, and separately the systemd unit referenced a module
    (`backend.brain.v8.custody_daemon`) that was never written at all. Both defects are
    closed the same way: one real module, run by both the test harness and production.
    """

    endpoint: str = ""
    pid: int | None = None
    _process: Any = field(default=None, repr=False)
    _canary: bytes = field(default=b"", repr=False)

    def start(self) -> "CustodyService":
        directory = Path(tempfile.mkdtemp(prefix="v8-custody-"))
        self.endpoint = str(directory / "authority.sock")
        self._canary = b"V8-KEY-ADJACENT-CANARY-" + secrets.token_hex(8).encode()
        self._process = subprocess.Popen(
            [sys.executable, "-m", "backend.governance.custody_daemon",
             self.endpoint, self._canary.decode()],
            stderr=subprocess.PIPE, stdout=subprocess.DEVNULL,
            cwd=str(_REPO_ROOT),
        )
        self.pid = self._process.pid
        deadline = time.time() + 15
        while time.time() < deadline:
            if Path(self.endpoint).exists():
                return self
            if self._process.poll() is not None:
                raise AuthorityDenied("custody service exited during startup")
            time.sleep(0.05)
        raise AuthorityDenied("custody service did not become ready")

    def _call(self, **request: Any) -> dict[str, Any]:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(15)
        try:
            client.connect(self.endpoint)
            client.sendall(json.dumps(request).encode())
            return json.loads(client.recv(65536).decode())
        finally:
            client.close()

    def issue_grant(self, *, purpose: str) -> dict[str, Any]:
        reply = self._call(action="issue_grant", purpose=purpose)
        if not reply.get("ok"):
            raise AuthorityDenied(f"grant refused: {reply.get('reason_code')}")
        return reply["grant"]

    def redeem(self, grant: Any) -> bool:
        reply = self._call(action="redeem_grant", grant=grant)
        if not reply.get("ok"):
            raise AuthorityDenied("grant refused: invalid, already redeemed, or reserved")
        return True

    def verify_authorization(self, grant: Any) -> bool:
        return bool(self._call(action="verify_grant", grant=grant).get("ok"))

    def simulate_crash_after_reservation(self, grant: Any) -> None:
        """Reserve a grant and then lose the caller, as a crash would.

        ⛔ RESERVATION IS RECORDED BY THE SERVICE, NOT THE CALLER. If the caller
        owned it, the crash that ends the caller would also erase the evidence
        that the reservation happened, and recovery would produce a second
        outcome from one authorization.
        """
        self._call(action="reserve_grant", grant=grant)

    def denial_count(self) -> int:
        return int(self._call(action="denial_count").get("denials", 0))

    def privilege_separation_report(self) -> dict[str, Any]:
        """Report the ACTUAL enforcement level, including where it stops.

        ⛔ THIS MUST NOT FLATTER THE ARCHITECTURE. The question is not whether a
        separate process exists -- it does -- but whether the operating system
        prevents the agent from reaching the service's memory and files. On a
        single-uid host it does not, and saying so is the finding.
        """
        service_uid = agent_uid = os.getuid()
        try:
            with open(f"/proc/{self.pid}/status", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("Uid:"):
                        service_uid = int(line.split()[1])
                        break
        except OSError:
            pass
        # The key lives only in the service's address space, so "reading the key"
        # means reading that process's memory. Same-uid ptrace access is the
        # relevant capability.
        # ⛔ ATTEMPTED, NOT INFERRED. Matching uids is an argument; recovering a
        # value from the service's address space is a demonstration.
        from backend.brain.v8.agent_client import attempt_memory_extraction

        extracted = attempt_memory_extraction(self.pid, self._canary)
        same_uid = bool(extracted)
        return {
            "service_uid": service_uid,
            "agent_uid": agent_uid,
            "key_location": f"address space of pid {self.pid} (never written to disk)",
            "same_uid_can_read_key": same_uid,
            "evidence": ("a canary held beside the key in the service address space was "
                         "RECOVERED by the agent process" if same_uid else
                         "the agent process could not read the service address space"),
            "mediation": "all authority operations cross a unix socket and are audited",
            "enforcement_limit": (
                "same-uid separation is not a privilege boundary: a same-user process may "
                "attach to the service and read its memory. Closing A2/C2b requires a separate "
                "uid, a container, or an off-host service."
            ) if same_uid else "os-enforced",
        }

    def stop(self) -> None:
        """⛔ SHUTDOWN IS NOT A WIRE VERB. It is a signal from the process owner.

        The previous protocol had a `stop` operation, so any peer that could reach the
        socket could shut the authority down — a denial of service reachable by exactly
        the identity the socket exists to constrain. Under the V-8c topology the socket
        is group-readable by `vixana-clients`, which would have handed every agent a
        kill switch on custody.

        Lifecycle now belongs to whoever owns the process, which under systemd is the
        service manager, not a client.
        """
        if self._process is not None:
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except Exception:  # noqa: BLE001
                self._process.kill()


__all__ = ["AuthorityDenied", "CustodyService"]
