"""Dormant Stage 2 pre-fit supervisor gate; no authority is activated here.

The child receives a public verification key only.  The supervisor checks the
connecting PID's kernel cgroup before signing a one-use launch attestation.
This is a pre-fit gate, not a claim that later child-authored results are true.
"""

from __future__ import annotations

import json
import os
import ctypes
import hashlib
from pathlib import Path
import secrets
import socket
import stat
import struct
import threading
import time
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .canonical import canonical_bytes, canonical_digest


STAGE2_GATE_SCHEMA = "vixana.v6.stage2-supervisor-gate/1"
# Deliberately unconfigured. A separately accepted activation source must pin
# its public key and provision a private key readable only by the supervisor.
STAGE2_PUBLIC_KEY_HEX: str | None = None
STAGE2_SIGNING_KEY_PATH: str | None = None


def _protect_supervisor_memory_before_key_read() -> None:
    """Fail closed before opening the one-run private seed.

    This prevents ordinary same-UID ptrace of this supervisor process while it
    holds the seed. It does not isolate same-UID files or hostile child code.
    """
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE = 4
        raise PermissionError("Supervisor could not disable process memory inspection")
    if libc.prctl(3, 0, 0, 0, 0) != 0:  # PR_GET_DUMPABLE = 3
        raise PermissionError("Supervisor process remained dumpable")


def load_supervisor_signing_key() -> Ed25519PrivateKey:
    """Consume a one-run seed before any child exists; retain only parent memory.

    The dedicated supervisor becomes non-dumpable before the seed is read.
    If any step fails, no native worker may be launched. Root/privileged host
    compromise remains outside this boundary's threat model.
    """
    if not STAGE2_PUBLIC_KEY_HEX or not STAGE2_SIGNING_KEY_PATH:
        raise PermissionError("Stage 2 signing identity is inactive")
    path = Path(STAGE2_SIGNING_KEY_PATH)
    if not path.is_absolute() or path.is_symlink():
        raise PermissionError("Stage 2 signing key path is not an absolute regular path")
    if any(parent.is_symlink() for parent in path.parents):
        raise PermissionError("Stage 2 signing key parent path is substituted")
    _protect_supervisor_memory_before_key_read()
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.getuid():
            raise PermissionError("Stage 2 signing key ownership or mode invalid")
        seed = os.read(fd, 33)
    finally:
        os.close(fd)
    if len(seed) != 32:
        raise PermissionError("Stage 2 signing key length invalid")
    key = Ed25519PrivateKey.from_private_bytes(seed)
    if key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex() != STAGE2_PUBLIC_KEY_HEX:
        raise PermissionError("Stage 2 signing key does not match reviewed public key")
    os.unlink(path)
    parent_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)
    return key


def _regular_text(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise PermissionError(f"Missing or substituted cgroup control: {path}")
    return path.read_text(encoding="ascii").strip()


def _scope_path_for_pid(pid: int, *, proc_root: Path, cgroup_root: Path,
                        unit_name: str) -> Path:
    if type(pid) is not int or pid <= 0 or not unit_name.endswith(".scope") or "/" in unit_name:
        raise PermissionError("Invalid worker PID or scope identity")
    lines = _regular_text(proc_root / str(pid) / "cgroup").splitlines()
    paths = [line[3:] for line in lines if line.startswith("0::/")]
    if len(paths) != 1:
        raise PermissionError("Worker has no unique cgroup-v2 membership")
    rel = Path(paths[0].lstrip("/"))
    if rel.name != unit_name or ".." in rel.parts:
        raise PermissionError("Worker is outside the requested transient scope")
    root = cgroup_root.resolve(strict=True)
    scope = root / rel
    if not scope.resolve(strict=True).is_relative_to(root):
        raise PermissionError("Worker scope escaped cgroup root")
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        if stat.S_ISLNK(cursor.lstat().st_mode):
            raise PermissionError("Symlink in cgroup scope path")
    return scope


def verify_prefit_scope(*, pid: int, unit_name: str, memory_max_bytes: int,
                        tasks_max: int, cpu_quota: str,
                        proc_root: Path = Path("/proc"),
                        cgroup_root: Path = Path("/sys/fs/cgroup")) -> dict[str, Any]:
    """Read effective kernel limits and exact connecting-PID membership.

    A stricter effective limit is acceptable. A missing/unbounded controller,
    substituted path, or unobserved PID is not. This must run before the child
    is allowed to import or call learned preprocessing or an estimator.
    """
    scope = _scope_path_for_pid(pid, proc_root=proc_root,
                                cgroup_root=cgroup_root, unit_name=unit_name)
    memory = _regular_text(scope / "memory.max")
    swap = _regular_text(scope / "memory.swap.max")
    pids = _regular_text(scope / "pids.max")
    cpu = _regular_text(scope / "cpu.max").split()
    members = _regular_text(scope / "cgroup.procs").splitlines()
    if (not memory.isdecimal() or not pids.isdecimal() or swap != "0"
            or len(cpu) != 2 or not all(part.isdecimal() for part in cpu)
            or str(pid) not in members):
        raise PermissionError("Pre-fit cgroup limits or membership are missing")
    mem_value, pids_value = int(memory), int(pids)
    quota_value, period_value = map(int, cpu)
    try:
        requested_percent = float(cpu_quota.removesuffix("%"))
    except ValueError as exc:
        raise PermissionError("Invalid requested CPU quota") from exc
    if (type(memory_max_bytes) is not int or memory_max_bytes <= 0
            or type(tasks_max) is not int or tasks_max <= 0
            or not 0 < requested_percent <= 100
            or mem_value <= 0 or mem_value > memory_max_bytes
            or pids_value <= 0 or pids_value > tasks_max
            or period_value <= 0 or quota_value <= 0
            or quota_value * 100 > requested_percent * period_value):
        raise PermissionError("Effective pre-fit cgroup limits exceed the committed ceiling")
    if _scope_path_for_pid(pid, proc_root=proc_root, cgroup_root=cgroup_root,
                           unit_name=unit_name) != scope:
        raise PermissionError("Worker cgroup membership moved during pre-fit readback")
    return {
        "scope_path": str(scope), "pid": pid, "memory_max_bytes": mem_value,
        "memory_swap_max_bytes": 0, "pids_max": pids_value,
        "cpu_max": [quota_value, period_value],
    }


def sign_prefit_attestation(payload: dict[str, Any], key: Ed25519PrivateKey) -> dict[str, Any]:
    if payload.get("schema_version") != STAGE2_GATE_SCHEMA:
        raise PermissionError("Invalid Stage 2 gate payload")
    return {"payload": payload, "signature": key.sign(canonical_bytes(payload)).hex()}


def verify_prefit_attestation(value: dict[str, Any], *, public_key_hex: str,
                              request_digest: str, token_id: str,
                              grant_digest: str, pid: int, unit_name: str) -> dict[str, Any]:
    try:
        payload = value["payload"]
        if (type(payload) is not dict or payload.get("schema_version") != STAGE2_GATE_SCHEMA
                or payload.get("request_digest") != request_digest
                or payload.get("token_id") != token_id
                or payload.get("grant_digest") != grant_digest
                or payload.get("pid") != pid or payload.get("unit_name") != unit_name
                or not isinstance(payload.get("scope_observation"), dict)
                or payload["scope_observation"].get("pid") != pid
                or payload["scope_observation"].get("scope_path", "").split("/")[-1] != unit_name
                or not isinstance(payload.get("nonce"), str)
                or len(payload["nonce"]) != 32
                or type(payload.get("expires_at_ms")) is not int
                or time.time_ns() // 1_000_000 >= payload["expires_at_ms"]):
            raise PermissionError("Stage 2 gate identity or expiry mismatch")
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
        key.verify(bytes.fromhex(value["signature"]), canonical_bytes(payload))
        return payload
    except Exception as exc:
        raise PermissionError("Stage 2 supervisor attestation invalid") from exc


def request_prefit_attestation(*, socket_path: str, request_digest: str,
                               token_id: str, grant_digest: str,
                               public_key_hex: str, unit_name: str,
                               timeout_seconds: float = 5.0) -> dict[str, Any]:
    """Worker blocks here; no learned operation may precede this response."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout_seconds)
        client.connect(socket_path)
        message = {"request_digest": request_digest, "token_id": token_id,
                   "grant_digest": grant_digest}
        client.sendall(canonical_bytes(message) + b"\n")
        chunks = bytearray()
        while b"\n" not in chunks and len(chunks) < 16384:
            part = client.recv(4096)
            if not part:
                break
            chunks.extend(part)
    if not chunks.endswith(b"\n") or len(chunks) >= 16384:
        raise PermissionError("Stage 2 supervisor gate gave no complete response")
    value = json.loads(chunks)
    return verify_prefit_attestation(value, public_key_hex=public_key_hex,
                                     request_digest=request_digest, token_id=token_id,
                                     grant_digest=grant_digest, pid=os.getpid(),
                                     unit_name=unit_name)


class OneUsePrefitGate:
    """Supervisor-owned one-connection socket; no child signing secret exists."""

    def __init__(self, *, socket_path: Path, key: Ed25519PrivateKey,
                 request_digest: str, token_id: str, grant_digest: str,
                 unit_name: str, memory_max_bytes: int, tasks_max: int,
                 cpu_quota: str, timeout_seconds: float,
                 proc_root: Path = Path("/proc"),
                 cgroup_root: Path = Path("/sys/fs/cgroup")) -> None:
        self.path = Path(socket_path)
        self.evidence_path = self.path.with_suffix(".json")
        self.key = key
        self.request_digest = request_digest
        self.token_id = token_id
        self.grant_digest = grant_digest
        self.unit_name = unit_name
        self.memory_max_bytes = memory_max_bytes
        self.tasks_max = tasks_max
        self.cpu_quota = cpu_quota
        self.proc_root = proc_root
        self.cgroup_root = cgroup_root
        self.timeout_seconds = timeout_seconds
        self.error: Exception | None = None
        self.observation: dict[str, Any] | None = None
        self.attestation_sha256: str | None = None
        self._listener: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._armed = threading.Event()

    def start(self) -> None:
        if (self.path.exists() or self.path.is_symlink()
                or self.evidence_path.exists() or self.evidence_path.is_symlink()
                or self.path.parent.is_symlink()):
            raise PermissionError("Stage 2 gate path already exists or is substituted")
        if stat.S_IMODE(self.path.parent.stat().st_mode) != 0o700:
            raise PermissionError("Stage 2 gate directory must be private")
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.settimeout(self.timeout_seconds)
            listener.bind(str(self.path))
            os.chmod(self.path, 0o600)
            listener.listen(1)
        except BaseException:
            listener.close()
            raise
        self._listener = listener
        self._thread = threading.Thread(target=self._serve, name="stage2-prefit-gate", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        try:
            assert self._listener is not None
            with self._listener.accept()[0] as peer:
                peer.settimeout(self.timeout_seconds)
                credentials = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                pid, uid, _gid = struct.unpack("3i", credentials)
                if uid != os.getuid():
                    raise PermissionError("Stage 2 gate peer UID mismatch")
                raw = bytearray()
                while b"\n" not in raw and len(raw) < 4096:
                    chunk = peer.recv(4096)
                    if not chunk:
                        break
                    raw.extend(chunk)
                if not raw.endswith(b"\n") or len(raw) >= 4096:
                    raise PermissionError("Malformed Stage 2 gate request")
                message = json.loads(raw)
                if message != {"request_digest": self.request_digest,
                               "token_id": self.token_id,
                               "grant_digest": self.grant_digest}:
                    raise PermissionError("Stage 2 gate request identity mismatch")
                prearm_observation = verify_prefit_scope(
                    pid=pid, unit_name=self.unit_name,
                    memory_max_bytes=self.memory_max_bytes,
                    tasks_max=self.tasks_max, cpu_quota=self.cpu_quota,
                    proc_root=self.proc_root, cgroup_root=self.cgroup_root,
                )
                if not self._armed.wait(timeout=self.timeout_seconds):
                    raise PermissionError("Stage 2 launch record was not durably completed")
                observed = verify_prefit_scope(
                    pid=pid, unit_name=self.unit_name,
                    memory_max_bytes=self.memory_max_bytes,
                    tasks_max=self.tasks_max, cpu_quota=self.cpu_quota,
                    proc_root=self.proc_root, cgroup_root=self.cgroup_root,
                )
                if observed != prearm_observation:
                    raise PermissionError("Stage 2 scope changed between first readback and launch arm")
                self.observation = observed
                payload = {
                    "schema_version": STAGE2_GATE_SCHEMA,
                    "request_digest": self.request_digest, "token_id": self.token_id,
                    "grant_digest": self.grant_digest, "pid": pid,
                    "unit_name": self.unit_name, "scope_observation": observed,
                    "nonce": secrets.token_hex(16),
                    "expires_at_ms": time.time_ns() // 1_000_000 + 5_000,
                }
                attestation_bytes = canonical_bytes(sign_prefit_attestation(payload, self.key)) + b"\n"
                fd = os.open(self.evidence_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                             getattr(os, "O_NOFOLLOW", 0), 0o600)
                try:
                    remaining = attestation_bytes
                    while remaining:
                        remaining = remaining[os.write(fd, remaining):]
                    os.fsync(fd)
                finally:
                    os.close(fd)
                parent_fd = os.open(self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                try:
                    os.fsync(parent_fd)
                finally:
                    os.close(parent_fd)
                self.attestation_sha256 = hashlib.sha256(attestation_bytes).hexdigest()
                peer.sendall(attestation_bytes)
        except Exception as exc:
            self.error = exc
        finally:
            if self._listener is not None:
                self._listener.close()

    def finish(self) -> dict[str, Any]:
        if self._thread is None:
            raise PermissionError("Stage 2 gate was not started")
        self._thread.join(timeout=self.timeout_seconds + 1.0)
        if (self._thread.is_alive() or self.error or self.observation is None
                or self.attestation_sha256 is None or self.evidence_path.is_symlink()
                or not self.evidence_path.is_file()
                or hashlib.sha256(self.evidence_path.read_bytes()).hexdigest()
                != self.attestation_sha256):
            raise PermissionError("Stage 2 pre-fit gate did not verify kernel custody") from self.error
        return self.observation

    def arm(self) -> None:
        """Only after durable launch records are complete may a child proceed."""
        self._armed.set()

    def close(self) -> None:
        if self._listener is not None:
            self._listener.close()
        if self.path.exists() and self.path.is_socket():
            self.path.unlink()
