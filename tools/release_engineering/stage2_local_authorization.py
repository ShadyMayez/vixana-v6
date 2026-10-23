"""Local native authorization for the revised Stage 2 candidate.

This module replaces the external Ed25519 dependency only for the explicit
``LOCAL_ROOT_POLICY_PEER`` broker mode.  The policy is installed and read by
the root-controlled broker, the caller is identified from ``SO_PEERCRED``,
and the authorization is consumed through a durable one-time ledger.  It does
not provide independent owner proof: a privileged host compromise can forge
the policy or impersonate the operator.  The historical Ed25519 path remains
available in :mod:`stage2_protocol`.
"""
from __future__ import annotations

from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Any

from backend.automl.v6.canonical import canonical_bytes

from .stage2_broker_plan import FrozenBrokerPolicy, fixed_unit_name
from .stage2_protocol import (
    PeerCredentials, REQUEST_KEYS, encode_ipc_message, hex_value, identity,
)


LOCAL_AUTH_SCHEMA = "vixana.stage2.local-root-authorization/2"
LOCAL_LEDGER_SCHEMA = "vixana.stage2.local-authorization-ledger/2"
LOCAL_AUTHORIZATION_MODE = "LOCAL_ROOT_POLICY_PEER"
LOCAL_OPERATION = "PARK_FROZEN_FOLD"
LOCAL_AUTHORIZATION_ROOT = Path("/etc/vixana-stage2")
LOCAL_AUTHORIZATION_FILENAME = "local-authorization.json"
LOCAL_LEDGER_ROOT = Path("/var/lib/vixana-stage2/authorization")
LOCAL_SOCKET_PATH = Path("/run/vixana-stage2/local-broker.sock")
LOCAL_REQUEST_KEYS = frozenset((set(REQUEST_KEYS) - {"signature"}) | {
    "authorization_id", "authorization_digest",
})
MAX_AUTH_TTL_MS = 60_000
_HEX32 = re.compile(r"[0-9a-f]{32}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class LocalBrokerConfig:
    """Candidate broker wiring with no public-key or signer field."""

    policy: FrozenBrokerPolicy
    authorization: "LocalAuthorizationRecord"
    socket_path: Path
    activation_enabled: bool = False

    def validate(self) -> None:
        if type(self.policy) is not FrozenBrokerPolicy or type(self.authorization) is not LocalAuthorizationRecord:
            raise PermissionError("local broker configuration requires exact policy records")
        self.policy.validate()
        self.authorization.validate()
        if self.policy.authorization_mode != LOCAL_AUTHORIZATION_MODE or self.policy.supervisor_public_key_hex is not None:
            raise PermissionError("local broker configuration cannot carry a public key")
        if (self.authorization.operator_uid != self.policy.supervisor_uid
                or self.authorization.operator_gid != self.policy.supervisor_gid
                or self.authorization.broker_policy_sha256 != local_policy_identity(self.policy)):
            raise PermissionError("local authorization does not bind the broker policy")
        if (not isinstance(self.socket_path, Path) or not self.socket_path.is_absolute()
                or ".." in self.socket_path.parts
                or self.socket_path != LOCAL_SOCKET_PATH):
            raise PermissionError("local broker socket path is outside the reviewed boundary")
        if (type(self.activation_enabled) is not bool
                or self.policy.enabled is not self.activation_enabled):
            raise PermissionError("local broker activation flag malformed")


def local_policy_identity(policy: FrozenBrokerPolicy) -> str:
    """Hash the local policy bindings without a public-key placeholder."""
    policy.validate()
    if policy.authorization_mode != LOCAL_AUTHORIZATION_MODE:
        raise PermissionError("local policy identity requires local authorization mode")
    value = {
        "authorization_mode": policy.authorization_mode,
        "supervisor_uid": policy.supervisor_uid,
        "supervisor_gid": policy.supervisor_gid,
        "worker_uid": policy.worker_uid,
        "worker_gid": policy.worker_gid,
        "owner_uid": policy.owner_uid,
        "source_manifest_sha256": policy.source_manifest_sha256,
        "dependency_lock_sha256": policy.dependency_lock_sha256,
        "deployed_python_sha256": policy.deployed_python_sha256,
        "activation_digest": policy.activation_digest,
        "fold_plan_digests": policy.fold_plan_digests,
        "deployed_source_root": str(policy.deployed_source_root),
        "deployed_python": str(policy.deployed_python),
        "protected_run_parent": str(policy.protected_run_parent),
        "supervisor_inbox": str(policy.supervisor_inbox),
        "broker_journal": str(policy.broker_journal),
        "enabled": policy.enabled,
    }
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


@dataclass(frozen=True)
class LocalAuthorizationRecord:
    """Root-owned, bounded approval record for one inert broker operation."""

    authorization_id: str
    operator_uid: int
    operator_gid: int
    broker_policy_sha256: str
    source_manifest_sha256: str
    dependency_lock_sha256: str
    activation_digest: str
    fold_plan_digests: tuple[str, str, str]
    issued_at_ms: int
    expires_at_ms: int
    operation: str = LOCAL_OPERATION
    attempt_limit: int = 1

    def unsigned_mapping(self) -> dict[str, Any]:
        return {
            "schema": LOCAL_AUTH_SCHEMA,
            "authorization_id": self.authorization_id,
            "operator_uid": self.operator_uid,
            "operator_gid": self.operator_gid,
            "broker_policy_sha256": self.broker_policy_sha256,
            "source_manifest_sha256": self.source_manifest_sha256,
            "dependency_lock_sha256": self.dependency_lock_sha256,
            "activation_digest": self.activation_digest,
            "fold_plan_digests": list(self.fold_plan_digests),
            "issued_at_ms": self.issued_at_ms,
            "expires_at_ms": self.expires_at_ms,
            "operation": self.operation,
            "attempt_limit": self.attempt_limit,
        }

    @property
    def authorization_digest(self) -> str:
        return hashlib.sha256(canonical_bytes(self.unsigned_mapping())).hexdigest()

    def to_mapping(self) -> dict[str, Any]:
        return {**self.unsigned_mapping(), "authorization_digest": self.authorization_digest}

    def to_bytes(self) -> bytes:
        self.validate()
        return canonical_bytes(self.to_mapping()) + b"\n"

    @classmethod
    def from_bytes(cls, raw: bytes) -> "LocalAuthorizationRecord":
        if type(raw) is not bytes or not raw.endswith(b"\n") or not 0 < len(raw) <= 8192:
            raise PermissionError("bounded local authorization record required")

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise PermissionError("duplicate local authorization field")
                result[key] = value
            return result

        try:
            value = json.loads(raw[:-1].decode("utf-8"), object_pairs_hook=unique)
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise PermissionError("invalid local authorization record") from exc
        fields = set(LocalAuthorizationRecord(
            authorization_id="1" * 32, operator_uid=1, operator_gid=1,
            broker_policy_sha256="1" * 64, source_manifest_sha256="1" * 64,
            dependency_lock_sha256="1" * 64, activation_digest="1" * 64,
            fold_plan_digests=("1" * 64,) * 3, issued_at_ms=1,
            expires_at_ms=2).to_mapping())
        if type(value) is not dict or set(value) != fields or value.get("schema") != LOCAL_AUTH_SCHEMA:
            raise PermissionError("local authorization record fields mismatch")
        try:
            record = cls(
                authorization_id=value["authorization_id"],
                operator_uid=value["operator_uid"], operator_gid=value["operator_gid"],
                broker_policy_sha256=value["broker_policy_sha256"],
                source_manifest_sha256=value["source_manifest_sha256"],
                dependency_lock_sha256=value["dependency_lock_sha256"],
                activation_digest=value["activation_digest"],
                fold_plan_digests=tuple(value["fold_plan_digests"]),
                issued_at_ms=value["issued_at_ms"],
                expires_at_ms=value["expires_at_ms"], operation=value["operation"],
                attempt_limit=value["attempt_limit"],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise PermissionError("invalid local authorization record values") from exc
        record.validate()
        if value["authorization_digest"] != record.authorization_digest or canonical_bytes(value) + b"\n" != raw:
            raise PermissionError("local authorization record digest or canonical bytes mismatch")
        return record

    def validate(self, *, now_ms: int | None = None) -> None:
        if (type(self.authorization_id) is not str
                or _HEX32.fullmatch(self.authorization_id) is None
                or self.authorization_id == "0" * 32):
            raise PermissionError("local authorization ID must be non-zero lowercase hex")
        if (any(type(value) is not int or value <= 0
                for value in (self.operator_uid, self.operator_gid))
                or self.operator_uid == 0):
            raise PermissionError("local authorization requires a non-root operator UID")
        for value in (self.broker_policy_sha256, self.source_manifest_sha256,
                      self.dependency_lock_sha256, self.activation_digest,
                      *self.fold_plan_digests):
            if type(value) is not str or _HEX64.fullmatch(value) is None:
                raise PermissionError("local authorization contains an invalid digest")
        if (type(self.fold_plan_digests) is not tuple
                or len(self.fold_plan_digests) != 3
                or type(self.issued_at_ms) is not int or self.issued_at_ms <= 0
                or type(self.expires_at_ms) is not int
                or self.expires_at_ms <= self.issued_at_ms
                or self.expires_at_ms - self.issued_at_ms > MAX_AUTH_TTL_MS
                or self.operation != LOCAL_OPERATION or self.attempt_limit != 1):
            raise PermissionError("local authorization bounds are invalid")
        if now_ms is not None:
            if type(now_ms) is not int or now_ms < 0:
                raise PermissionError("local authorization clock value is invalid")
            if not self.issued_at_ms <= now_ms < self.expires_at_ms:
                raise PermissionError("local authorization is not currently valid")


def _required_open_flags(*, directory: bool = False, write: bool = False) -> int:
    """Return the minimum descriptor flags; missing hardening flags fail closed."""
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    cloexec = getattr(os, "O_CLOEXEC", 0)
    if not nofollow or not cloexec:
        raise PermissionError("platform lacks required no-follow/close-on-exec flags")
    flags = (os.O_RDWR if write else os.O_RDONLY) | nofollow | cloexec
    if directory:
        directory_flag = getattr(os, "O_DIRECTORY", 0)
        if not directory_flag:
            raise PermissionError("platform lacks required directory-open flag")
        flags |= directory_flag
    return flags


def _validate_directory_fd(fd: int, *, uid: int, gid: int, mode: int,
                           label: str) -> None:
    info = os.fstat(fd)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != uid
            or info.st_gid != gid or stat.S_IMODE(info.st_mode) != mode):
        raise PermissionError(label + " ownership, mode or type mismatch")


def _open_rooted_directory(path: Path, *, uid: int, gid: int,
                           leaf_mode: int, label: str,
                           strict_intermediates: bool = True) -> int:
    """Open an absolute directory by descriptor, rejecting path substitution."""
    if (not isinstance(path, Path) or not path.is_absolute()
            or ".." in path.parts or path == Path("/")):
        raise PermissionError(label + " must be a fixed absolute directory")
    current = os.open("/", _required_open_flags(directory=True))
    try:
        root_info = os.fstat(current)
        if not stat.S_ISDIR(root_info.st_mode):
            raise PermissionError(label + " root traversal is not a directory")
        for index, part in enumerate(path.parts[1:]):
            next_fd = os.open(part, _required_open_flags(directory=True), dir_fd=current)
            try:
                info = os.fstat(next_fd)
                expected_mode = leaf_mode if index == len(path.parts[1:]) - 1 else None
                if (not stat.S_ISDIR(info.st_mode)
                        or (expected_mode is not None and
                            (info.st_uid != uid or info.st_gid != gid or
                             stat.S_IMODE(info.st_mode) != expected_mode))
                        or (expected_mode is None and strict_intermediates and
                            (info.st_uid != uid or info.st_gid != gid or
                             stat.S_IMODE(info.st_mode) & 0o022))):
                    raise PermissionError(label + " directory component metadata mismatch")
            except BaseException:
                os.close(next_fd)
                raise
            os.close(current)
            current = next_fd
        return current
    except BaseException:
        os.close(current)
        raise


def _validate_regular_fd(fd: int, *, uid: int, gid: int, mode: int,
                         label: str, max_size: int | None = None) -> None:
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid
            or info.st_gid != gid or stat.S_IMODE(info.st_mode) != mode
            or info.st_nlink != 1):
        raise PermissionError(label + " ownership, mode, type or link count mismatch")
    if max_size is not None and info.st_size > max_size:
        raise PermissionError(label + " exceeds the bounded size")


def _read_fd_bounded(fd: int, *, limit: int) -> bytes:
    result = bytearray()
    while True:
        block = os.read(fd, min(65536, limit + 1 - len(result)))
        if not block:
            return bytes(result)
        result.extend(block)
        if len(result) > limit:
            raise PermissionError("bounded authorization file exceeds limit")


def _load_local_authorization_at(root: Path, filename: str, *, uid: int, gid: int,
                                 strict_intermediates: bool = True) -> LocalAuthorizationRecord:
    """Descriptor-rooted loader used by the fixed production path and fixtures."""
    parent_fd = _open_rooted_directory(
        root, uid=uid, gid=gid, leaf_mode=0o700,
        label="local authorization root", strict_intermediates=strict_intermediates)
    try:
        if (type(filename) is not str or not filename
                or "/" in filename or filename in {".", ".."}):
            raise PermissionError("local authorization filename is not a single component")
        fd = os.open(filename, _required_open_flags(), dir_fd=parent_fd)
        try:
            _validate_regular_fd(fd, uid=uid, gid=gid, mode=0o600,
                                 label="local authorization record", max_size=8192)
            raw = _read_fd_bounded(fd, limit=8192)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    return LocalAuthorizationRecord.from_bytes(raw)


def load_root_local_authorization() -> LocalAuthorizationRecord:
    """Load the fixed root policy without a pathname time-of-check/use race."""
    return _load_local_authorization_at(
        LOCAL_AUTHORIZATION_ROOT, LOCAL_AUTHORIZATION_FILENAME,
        uid=0, gid=0, strict_intermediates=True)


class LocalAuthorizationLedger:
    """Root-owned durable one-time state with conservative crash handling."""

    STATE = "authorization.state"
    LOCK = ".authorization.lock"

    def __init__(self, root: Path | None, authorization: LocalAuthorizationRecord,
                 *, _disposable: bool = False):
        authorization.validate()
        if not _disposable and root is not None and Path(root) != LOCAL_LEDGER_ROOT:
            raise PermissionError("production ledger path is fixed")
        self.root = LOCAL_LEDGER_ROOT if root is None else Path(root)
        self._expected_uid = os.geteuid() if _disposable else 0
        self._expected_gid = os.getegid() if _disposable else 0
        self.authorization = authorization
        if _disposable:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._dir_fd = _open_rooted_directory(
            self.root, uid=self._expected_uid, gid=self._expected_gid,
            leaf_mode=0o700, label="authorization ledger",
            strict_intermediates=not _disposable)
        self._lock_fd = -1
        self._lock_identity: tuple[int, int] | None = None
        self._open_or_create_lock(create=_disposable)
        try:
            os.stat(self.STATE, dir_fd=self._dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            if not _disposable:
                raise PermissionError("production authorization ledger state is absent")
            self._write_state(self._initial_state())
        self._validate_state(self._read_state())

    @classmethod
    def for_disposable_test(cls, root: Path, authorization: LocalAuthorizationRecord):
        return cls(root, authorization, _disposable=True)

    @classmethod
    def open_production(cls, authorization: LocalAuthorizationRecord):
        return cls(None, authorization, _disposable=False)

    def close(self) -> None:
        if getattr(self, "_lock_fd", -1) >= 0:
            os.close(self._lock_fd)
            self._lock_fd = -1
        if getattr(self, "_dir_fd", -1) >= 0:
            os.close(self._dir_fd)
            self._dir_fd = -1

    def _open_or_create_lock(self, *, create: bool) -> None:
        flags = _required_open_flags(write=True)
        if create:
            flags |= os.O_CREAT
        fd = os.open(self.LOCK, flags, 0o600, dir_fd=self._dir_fd)
        try:
            _validate_regular_fd(fd, uid=self._expected_uid, gid=self._expected_gid,
                                 mode=0o600, label="authorization ledger lock")
            info = os.fstat(fd)
            self._lock_identity = (info.st_dev, info.st_ino)
        except BaseException:
            os.close(fd)
            raise
        os.close(fd)

    def _open_regular(self, name: str, *, create: bool = False) -> int:
        flags = _required_open_flags()
        if create:
            flags |= os.O_CREAT | os.O_EXCL
        fd = os.open(name, flags, 0o600, dir_fd=self._dir_fd) if create else os.open(name, flags, dir_fd=self._dir_fd)
        try:
            _validate_regular_fd(fd, uid=self._expected_uid, gid=self._expected_gid,
                                 mode=0o600, label="authorization ledger file", max_size=8192)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _initial_state(self) -> dict[str, Any]:
        return {
            "schema": LOCAL_LEDGER_SCHEMA,
            "authorization_id": self.authorization.authorization_id,
            "authorization_digest": self.authorization.authorization_digest,
            "attempt_limit": 1,
            "status": "AVAILABLE",
            "request_sha256": None,
            "peer_uid": None,
            "consumed_at_ms": None,
        }

    def _read_state(self) -> dict[str, Any]:
        fd = self._open_regular(self.STATE)
        try:
            raw = _read_fd_bounded(fd, limit=8192)
        finally:
            os.close(fd)
        def unique(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise PermissionError("duplicate local authorization ledger field")
                value[key] = item
            return value

        try:
            value = json.loads(
                raw.decode("utf-8"), object_pairs_hook=unique,
                parse_constant=lambda item: (_ for _ in ()).throw(
                    ValueError("nonfinite ledger value " + item)))
        except (ValueError, UnicodeError) as exc:
            raise PermissionError("invalid local authorization ledger state") from exc
        self._validate_state(value)
        if canonical_bytes(value) + b"\n" != raw:
            raise PermissionError("local authorization ledger state is not canonical")
        return value

    def _validate_state(self, value: dict[str, Any]) -> None:
        fields = {"schema", "authorization_id", "authorization_digest", "attempt_limit",
                  "status", "request_sha256", "peer_uid", "consumed_at_ms"}
        if (type(value) is not dict or set(value) != fields
                or value["schema"] != LOCAL_LEDGER_SCHEMA
                or value["authorization_id"] != self.authorization.authorization_id
                or value["authorization_digest"] != self.authorization.authorization_digest
                or value["attempt_limit"] != 1
                or value["status"] not in {"AVAILABLE", "PENDING", "CONSUMED"}):
            raise PermissionError("local authorization ledger identity mismatch")
        if value["request_sha256"] is not None and not _HEX64.fullmatch(value["request_sha256"]):
            raise PermissionError("local authorization ledger request identity invalid")
        if value["peer_uid"] is not None and (type(value["peer_uid"]) is not int or value["peer_uid"] <= 0):
            raise PermissionError("local authorization ledger peer identity invalid")
        if value["consumed_at_ms"] is not None and (type(value["consumed_at_ms"]) is not int
                                                      or value["consumed_at_ms"] <= 0):
            raise PermissionError("local authorization ledger time invalid")
        if value["status"] == "AVAILABLE" and any(value[key] is not None
                                                    for key in ("request_sha256", "peer_uid", "consumed_at_ms")):
            raise PermissionError("available authorization ledger contains consumption state")
        if value["status"] in {"PENDING", "CONSUMED"} and any(value[key] is None
                                                                  for key in ("request_sha256", "peer_uid", "consumed_at_ms")):
            raise PermissionError("consumed authorization ledger is incomplete")

    def _write_state(self, value: dict[str, Any]) -> None:
        self._validate_state(value)
        raw = canonical_bytes(value) + b"\n"
        temp = "." + self.STATE + "." + secrets.token_hex(8)
        fd = os.open(temp, _required_open_flags(write=True) | os.O_CREAT | os.O_EXCL,
                     0o600, dir_fd=self._dir_fd)
        try:
            _validate_regular_fd(fd, uid=self._expected_uid, gid=self._expected_gid,
                                 mode=0o600, label="authorization ledger temporary file")
            view = memoryview(raw)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise OSError("zero-progress authorization ledger write")
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            current_fd = self._open_regular(self.STATE)
        except FileNotFoundError:
            current_fd = None
        try:
            os.replace(temp, self.STATE, src_dir_fd=self._dir_fd, dst_dir_fd=self._dir_fd)
            os.fsync(self._dir_fd)
        finally:
            if current_fd is not None:
                os.close(current_fd)

    def state(self) -> dict[str, Any]:
        return dict(self._read_state())

    def consume(self, *, request_sha256: str, peer_uid: int, now_ms: int,
                _fault_after_pending: bool = False,
                _fault_after_consumed: bool = False) -> dict[str, Any]:
        if (not _HEX64.fullmatch(request_sha256) or type(peer_uid) is not int
                or peer_uid <= 0 or type(now_ms) is not int or now_ms <= 0):
            raise PermissionError("invalid local authorization consumption identity")
        self.authorization.validate(now_ms=now_ms)
        fd = os.open(self.LOCK, _required_open_flags(), dir_fd=self._dir_fd)
        try:
            _validate_regular_fd(fd, uid=self._expected_uid, gid=self._expected_gid,
                                 mode=0o600, label="authorization ledger lock")
            info = os.fstat(fd)
            if self._lock_identity != (info.st_dev, info.st_ino):
                raise PermissionError("authorization ledger lock was replaced")
            fcntl.flock(fd, fcntl.LOCK_EX)
            current = self._read_state()
            if current["status"] == "PENDING":
                raise PermissionError("local authorization ledger is pending after interruption")
            if current["status"] == "CONSUMED":
                raise PermissionError("local authorization has already been consumed")
            pending = {**current, "status": "PENDING", "request_sha256": request_sha256,
                       "peer_uid": peer_uid, "consumed_at_ms": now_ms}
            self._write_state(pending)
            if _fault_after_pending:
                raise RuntimeError("synthetic interruption after local authorization pending state")
            consumed = {**pending, "status": "CONSUMED"}
            self._write_state(consumed)
            if _fault_after_consumed:
                raise RuntimeError("synthetic interruption after local authorization consumed state")
            return consumed
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def __del__(self):
        try:
            self.close()
        except OSError:
            pass


@dataclass(frozen=True)
class LocalAuthorizationVerifier:
    """Verify a local root policy and consume it exactly once."""

    authorization: LocalAuthorizationRecord
    ledger: LocalAuthorizationLedger
    verifier_id: str = "LOCAL_ROOT_POLICY_PEER"

    def __post_init__(self):
        if type(self.authorization) is not LocalAuthorizationRecord or type(self.ledger) is not LocalAuthorizationLedger:
            raise TypeError("local authorization verifier requires exact policy and ledger")
        self.authorization.validate()
        if self.ledger.authorization != self.authorization:
            raise PermissionError("local authorization ledger policy mismatch")

    def verify(self, envelope: dict[str, Any], *, peer_credentials: PeerCredentials,
               policy: FrozenBrokerPolicy, now_ms: int) -> dict[str, Any]:
        if type(peer_credentials) is not PeerCredentials:
            raise PermissionError("kernel peer credentials required")
        policy.validate()
        if policy.authorization_mode != LOCAL_AUTHORIZATION_MODE:
            raise PermissionError("local verifier requires local broker policy")
        if (peer_credentials.uid != self.authorization.operator_uid
                or peer_credentials.gid != self.authorization.operator_gid):
            raise PermissionError("local operator peer mismatch")
        if local_policy_identity(policy) != self.authorization.broker_policy_sha256:
            raise PermissionError("local broker policy identity mismatch")
        self.authorization.validate(now_ms=now_ms)
        if type(envelope) is not dict or set(envelope) != LOCAL_REQUEST_KEYS:
            raise PermissionError("local request fields mismatch")
        if (envelope["schema_version"] != "vixana.v6.stage2.root-broker/1"
                or envelope["operation"] != self.authorization.operation
                or envelope["authorization_id"] != self.authorization.authorization_id
                or envelope["authorization_digest"] != self.authorization.authorization_digest):
            raise PermissionError("local authorization binding mismatch")
        if (type(envelope["expires_at_ms"]) is not int
                or not now_ms < envelope["expires_at_ms"] <= self.authorization.expires_at_ms
                or not hex_value(envelope["run_id"], 32)
                or not hex_value(envelope["nonce"], 32)
                or envelope["nonce"] == "0" * 32
                or not hex_value(envelope["grant_digest"], 64)
                or not hex_value(envelope["worker_request_sha256"], 64)
                or not hex_value(envelope["plan_digest"], 64)
                or not hex_value(envelope["source_manifest_sha256"], 64)
                or not hex_value(envelope["dependency_lock_sha256"], 64)
                or not hex_value(envelope["activation_digest"], 64)):
            raise PermissionError("local request identity or expiry invalid")
        fixed_unit_name(envelope["run_id"], envelope["fold_idx"])
        if (type(envelope["expires_at_ms"]) is not int
                or envelope["plan_digest"] != policy.fold_plan_digests[envelope["fold_idx"]]
                or envelope["source_manifest_sha256"] != policy.source_manifest_sha256
                or envelope["dependency_lock_sha256"] != policy.dependency_lock_sha256
                or envelope["activation_digest"] != policy.activation_digest
                or type(envelope["token_id"]) is not str
                or not re.fullmatch(r"tok_[0-9a-f]{32}\Z", envelope["token_id"])):
            raise PermissionError("local request frozen policy binding mismatch")
        request_sha256 = hashlib.sha256(canonical_bytes(envelope)).hexdigest()
        self.ledger.consume(request_sha256=request_sha256,
                            peer_uid=peer_credentials.uid, now_ms=now_ms)
        return {
            "authenticated": True,
            "execution_authorized": False,
            "worker_launch_authorized": False,
            "operator_approval_verified": True,
            "verifier_id": self.verifier_id,
            "peer_pid": peer_credentials.pid,
            "peer_uid": peer_credentials.uid,
            "peer_gid": peer_credentials.gid,
            "unsigned_request_sha256": request_sha256,
            "envelope_sha256": identity(envelope),
            "payload": dict(envelope),
        }

