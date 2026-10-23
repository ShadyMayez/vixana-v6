"""Fedora-native Stage 2 deployment and resource contracts.

This module is safe-engineering infrastructure.  It performs read-only host
inspection and renders inert artifacts, but never installs policy, creates
accounts, reloads systemd, starts a unit, opens the protected journal, launches
a worker, issues a token, or performs a fit.

The historical Ubuntu VM deployment schemas remain authoritative for their old
evidence.  This module is a new, explicitly versioned native-host contract.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
from typing import Any

from backend.automl.v6.canonical import canonical_bytes, canonical_digest

from .stage2_broker_plan import (
    FrozenBrokerPolicy,
    PROTECTED_BROKER_JOURNAL,
    PROTECTED_PYTHON,
    PROTECTED_RELEASE_ROOT,
    PROTECTED_RUN_PARENT,
    PROTECTED_SUPERVISOR_INBOX,
)
from .stage2_deployment import (
    ADMINISTRATOR_ACCOUNT_NAME,
    BROKER_ACCOUNT_NAME,
    BROKER_CONFIG_PATH,
    BROKER_SERVICE_NAME,
    BROKER_SOCKET_PATH,
    NativeActiveDeploymentConfig,
    NATIVE_ACTIVE_SCHEMA,
    CONFIG_ROOT,
    DEPENDENCY_MANIFEST_PATH,
    SOCKET_GROUP_NAME,
    SOCKET_ROOT,
    SOURCE_MANIFEST_PATH,
    SUPERVISOR_ACCOUNT_NAME,
    SUPERVISOR_PUBLIC_KEY_PATH,
    SYSTEMD_ROOT,
    TMPFILES_ROOT,
    WORKER_ACCOUNT_NAME,
)
from .stage2_resource_profile import (
    STAGE2_AGGREGATE_MEMORY_BYTES,
    STAGE2_CPU_QUOTA,
    STAGE2_SWAP_MAX_BYTES,
    STAGE2_TASKS_MAX,
    STAGE2_THREAD_LIMIT,
    STAGE2_WORKER_MEMORY_BYTES,
)
from .stage2_native_installation import NATIVE_COMPLETE_PATHS


NATIVE_CONFIG_SCHEMA = "vixana.stage2.native-fedora-deployment/1"
NATIVE_RESOURCE_SCHEMA = "vixana.stage2.native-resource-policy/1"
NATIVE_OBSERVATION_SCHEMA = "vixana.stage2.native-host-observation/1"
NATIVE_MANIFEST_SCHEMA = "vixana.stage2.native-release-manifest/1"
NATIVE_INSTALL_PACKET_SCHEMA = "vixana.stage2.native-install-authorization/1"
NATIVE_ARCHITECTURE_DECISION = "APPROVE_STAGE2_NATIVE_FEDORA_ARCHITECTURE"
NATIVE_INSTALL_DECISION = "AUTHORIZE_STAGE2_NATIVE_FEDORA_INACTIVE_INSTALLATION_1"
NATIVE_ARCHITECTURE_ID = "VIXANA_V6_STAGE2_NATIVE_FEDORA_1"
NATIVE_TARGET_OS_ID = "fedora"
NATIVE_TARGET_OS_VERSION_ID = "44"
NATIVE_TARGET_DEPLOYMENT_KIND = "native-host"
NATIVE_JOURNAL_ROOT = Path("/var/lib/vixana-stage2")
NATIVE_BROKER_DOMAIN = "system_u:system_r:vixana_stage2_broker_t:s0"
NATIVE_WORKER_DOMAIN = "system_u:system_r:vixana_stage2_worker_t:s0"
NATIVE_SELINUX_TE = Path("deploy/selinux/vixana_stage2.te")
NATIVE_SELINUX_FC = Path("deploy/selinux/vixana_stage2.fc")
NATIVE_DEPENDENCY_LOCK = Path("deploy/stage2/requirements-r21-selected-lock.txt")
NATIVE_CONFIG_TEMPLATE = Path(
    "docs/engineering/recovery/STAGE2_NATIVE_FEDORA_CONFIG.json"
)

# Conservative proposal only.  It is not a launch grant.  The 2 GiB host reserve
# is charged in addition to the already bounded 1 GiB aggregate Stage 2 scope.
PROPOSED_HOST_RESERVE_BYTES = 2 * 1024 * 1024 * 1024
PROPOSED_HOST_AVAILABLE_FLOOR_BYTES = (
    STAGE2_AGGREGATE_MEMORY_BYTES + PROPOSED_HOST_RESERVE_BYTES
)
PROPOSED_HOST_DISK_FLOOR_BYTES = 8 * 1024 * 1024 * 1024

_HEX40 = re.compile(r"[0-9a-f]{40}\Z")
_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+)*\Z")
_CONFIG_FIELDS = {
    "schema", "architecture_id", "architecture_decision",
    "target_os_id", "target_os_version_id", "target_deployment_kind",
    "service_name", "config_path", "broker_uid", "broker_gid",
    "supervisor_uid", "supervisor_gid", "worker_uid", "worker_gid",
    "owner_uid", "socket_path", "socket_gid", "supervisor_public_key_hex",
    "source_manifest_path", "source_manifest_sha256",
    "dependency_manifest_path", "dependency_lock_sha256",
    "deployed_python_sha256", "activation_digest", "fold_plan_digests",
    "release_root", "python_path", "run_parent", "supervisor_inbox",
    "broker_journal", "broker_anchor", "journal_root",
    "journal_filesystem_policy", "expected_filesystem_type",
    "resource_policy_sha256", "selinux_policy_sha256",
    "selinux_broker_domain", "selinux_worker_domain", "activation_enabled",
    "broker_account_name", "supervisor_account_name", "worker_account_name",
    "administrator_account_name", "socket_group_name",
    "supervisor_public_key_path",
}
_UNRESOLVED_FIELDS = (
    "supervisor_uid", "supervisor_gid", "worker_uid", "worker_gid",
    "owner_uid", "socket_gid", "supervisor_public_key_hex",
    "source_manifest_sha256", "dependency_lock_sha256",
    "deployed_python_sha256", "activation_digest", "fold_plan_digests",
    "resource_policy_sha256", "selinux_policy_sha256",
)

NATIVE_SOURCE_PATHS = NATIVE_COMPLETE_PATHS


def _unique(pairs):
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise PermissionError("duplicate native deployment field")
        value[key] = item
    return value


def _regular_file_bytes(path: Path, limit: int = 2 * 1024 * 1024,
                        *, allow_empty: bool = False) -> bytes:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise PermissionError(f"regular non-symlink file required: {path}")
    info = path.stat()
    minimum = 0 if allow_empty else 1
    if not stat.S_ISREG(info.st_mode) or not minimum <= info.st_size <= limit:
        raise PermissionError(f"bounded regular file required: {path}")
    data = path.read_bytes()
    if len(data) != info.st_size:
        raise PermissionError(f"file changed during read: {path}")
    return data


@dataclass(frozen=True)
class NativeResourcePolicy:
    """Measured proposal; deliberately incapable of granting execution."""

    worker_memory_max_bytes: int = STAGE2_WORKER_MEMORY_BYTES
    aggregate_memory_max_bytes: int = STAGE2_AGGREGATE_MEMORY_BYTES
    host_memory_reserve_bytes: int = PROPOSED_HOST_RESERVE_BYTES
    host_available_floor_bytes: int = PROPOSED_HOST_AVAILABLE_FLOOR_BYTES
    host_disk_floor_bytes: int = PROPOSED_HOST_DISK_FLOOR_BYTES
    tasks_max: int = STAGE2_TASKS_MAX
    thread_limit: int = STAGE2_THREAD_LIMIT
    cpu_quota: str = STAGE2_CPU_QUOTA
    swap_max_bytes: int = STAGE2_SWAP_MAX_BYTES
    approval_status: str = "OWNER_APPROVAL_REQUIRED"
    protected_execution_authorized: bool = False
    schema: str = NATIVE_RESOURCE_SCHEMA

    def validate(self) -> None:
        if (self.schema != NATIVE_RESOURCE_SCHEMA
                or self.worker_memory_max_bytes != STAGE2_WORKER_MEMORY_BYTES
                or self.aggregate_memory_max_bytes != STAGE2_AGGREGATE_MEMORY_BYTES
                or self.aggregate_memory_max_bytes < self.worker_memory_max_bytes
                or self.host_memory_reserve_bytes != PROPOSED_HOST_RESERVE_BYTES
                or self.host_available_floor_bytes
                != self.aggregate_memory_max_bytes + self.host_memory_reserve_bytes
                or self.host_disk_floor_bytes != PROPOSED_HOST_DISK_FLOOR_BYTES
                or self.tasks_max != STAGE2_TASKS_MAX
                or self.thread_limit != STAGE2_THREAD_LIMIT
                or self.cpu_quota != STAGE2_CPU_QUOTA
                or self.swap_max_bytes != 0
                or self.approval_status != "OWNER_APPROVAL_REQUIRED"
                or self.protected_execution_authorized is not False):
            raise PermissionError("native resource proposal differs from reviewed bounds")

    @property
    def digest(self) -> str:
        self.validate()
        return canonical_digest(self)

    def to_mapping(self) -> dict[str, Any]:
        self.validate()
        return {
            name: getattr(self, name)
            for name in self.__dataclass_fields__
        }


def evaluate_native_resource_observation(
        policy: NativeResourcePolicy, observation: dict[str, Any]) -> dict[str, Any]:
    policy.validate()
    required = {
        "mem_available_bytes", "swap_total_bytes", "root_available_bytes",
        "cpu_online", "cgroup_controllers",
    }
    if type(observation) is not dict or set(observation) != required:
        raise PermissionError("complete native resource observation required")
    for name in ("mem_available_bytes", "swap_total_bytes",
                 "root_available_bytes", "cpu_online"):
        if type(observation[name]) is not int or observation[name] < 0:
            raise PermissionError("malformed native resource measurement")
    controllers = observation["cgroup_controllers"]
    if type(controllers) is not list or any(type(item) is not str for item in controllers):
        raise PermissionError("malformed cgroup controller inventory")
    controller_pass = {"cpu", "memory", "pids"}.issubset(controllers)
    memory_pass = observation["mem_available_bytes"] >= policy.host_available_floor_bytes
    disk_pass = observation["root_available_bytes"] >= policy.host_disk_floor_bytes
    return {
        "schema": "vixana.stage2.native-resource-evaluation/1",
        "policy_sha256": policy.digest,
        "status": ("MEASURED_PROPOSAL_GATES_PASS_OWNER_APPROVAL_REQUIRED"
                   if memory_pass and disk_pass and controller_pass
                   else "MEASURED_PROPOSAL_GATE_FAILED"),
        "memory_pass": memory_pass,
        "disk_pass": disk_pass,
        "controllers_pass": controller_pass,
        "swap_counted_as_available_memory": False,
        "protected_execution_authorized": False,
        "observation": observation,
    }


@dataclass(frozen=True)
class NativeDeploymentConfig:
    service_name: str = BROKER_SERVICE_NAME
    config_path: Path = BROKER_CONFIG_PATH
    broker_uid: int = 0
    broker_gid: int = 0
    supervisor_uid: int | None = None
    supervisor_gid: int | None = None
    worker_uid: int | None = None
    worker_gid: int | None = None
    owner_uid: int | None = None
    socket_path: Path = BROKER_SOCKET_PATH
    socket_gid: int | None = None
    supervisor_public_key_hex: str | None = None
    source_manifest_path: Path = SOURCE_MANIFEST_PATH
    source_manifest_sha256: str | None = None
    dependency_manifest_path: Path = DEPENDENCY_MANIFEST_PATH
    dependency_lock_sha256: str | None = None
    deployed_python_sha256: str | None = None
    activation_digest: str | None = None
    fold_plan_digests: tuple[str, str, str] | None = None
    release_root: Path = PROTECTED_RELEASE_ROOT
    python_path: Path = PROTECTED_PYTHON
    run_parent: Path = PROTECTED_RUN_PARENT
    supervisor_inbox: Path = PROTECTED_SUPERVISOR_INBOX
    broker_journal: Path = PROTECTED_BROKER_JOURNAL
    broker_anchor: Path = PROTECTED_RUN_PARENT / "broker.commit.json"
    journal_root: Path = NATIVE_JOURNAL_ROOT
    journal_filesystem_policy: str = "SAME_HOST_LOCAL_FILESYSTEM_ROOT_OWNED_0700"
    expected_filesystem_type: str = "btrfs"
    resource_policy_sha256: str | None = None
    selinux_policy_sha256: str | None = None
    selinux_broker_domain: str = NATIVE_BROKER_DOMAIN
    selinux_worker_domain: str = NATIVE_WORKER_DOMAIN
    activation_enabled: bool = False
    architecture_id: str = NATIVE_ARCHITECTURE_ID
    architecture_decision: str = NATIVE_ARCHITECTURE_DECISION
    target_os_id: str = NATIVE_TARGET_OS_ID
    target_os_version_id: str = NATIVE_TARGET_OS_VERSION_ID
    target_deployment_kind: str = NATIVE_TARGET_DEPLOYMENT_KIND
    broker_account_name: str = BROKER_ACCOUNT_NAME
    supervisor_account_name: str = SUPERVISOR_ACCOUNT_NAME
    worker_account_name: str = WORKER_ACCOUNT_NAME
    administrator_account_name: str = ADMINISTRATOR_ACCOUNT_NAME
    socket_group_name: str = SOCKET_GROUP_NAME
    supervisor_public_key_path: Path = SUPERVISOR_PUBLIC_KEY_PATH
    schema: str = NATIVE_CONFIG_SCHEMA

    def validate_structure(self) -> None:
        fixed = {
            "schema": NATIVE_CONFIG_SCHEMA,
            "architecture_id": NATIVE_ARCHITECTURE_ID,
            "architecture_decision": NATIVE_ARCHITECTURE_DECISION,
            "target_os_id": NATIVE_TARGET_OS_ID,
            "target_os_version_id": NATIVE_TARGET_OS_VERSION_ID,
            "target_deployment_kind": NATIVE_TARGET_DEPLOYMENT_KIND,
            "service_name": BROKER_SERVICE_NAME,
            "config_path": BROKER_CONFIG_PATH,
            "broker_uid": 0,
            "broker_gid": 0,
            "socket_path": BROKER_SOCKET_PATH,
            "source_manifest_path": SOURCE_MANIFEST_PATH,
            "dependency_manifest_path": DEPENDENCY_MANIFEST_PATH,
            "release_root": PROTECTED_RELEASE_ROOT,
            "python_path": PROTECTED_PYTHON,
            "run_parent": PROTECTED_RUN_PARENT,
            "supervisor_inbox": PROTECTED_SUPERVISOR_INBOX,
            "broker_journal": PROTECTED_BROKER_JOURNAL,
            "broker_anchor": PROTECTED_RUN_PARENT / "broker.commit.json",
            "journal_root": NATIVE_JOURNAL_ROOT,
            "journal_filesystem_policy": "SAME_HOST_LOCAL_FILESYSTEM_ROOT_OWNED_0700",
            "selinux_broker_domain": NATIVE_BROKER_DOMAIN,
            "selinux_worker_domain": NATIVE_WORKER_DOMAIN,
            "broker_account_name": BROKER_ACCOUNT_NAME,
            "supervisor_account_name": SUPERVISOR_ACCOUNT_NAME,
            "worker_account_name": WORKER_ACCOUNT_NAME,
            "administrator_account_name": ADMINISTRATOR_ACCOUNT_NAME,
            "socket_group_name": SOCKET_GROUP_NAME,
            "supervisor_public_key_path": SUPERVISOR_PUBLIC_KEY_PATH,
        }
        if any(getattr(self, name) != value for name, value in fixed.items()):
            raise PermissionError("native deployment fixed policy substitution")
        if self.activation_enabled is not False:
            raise PermissionError("native safe-engineering configuration must remain inactive")
        if (type(self.expected_filesystem_type) is not str
                or re.fullmatch(r"[A-Za-z0-9_.+-]{1,32}", self.expected_filesystem_type) is None):
            raise PermissionError("invalid native filesystem identity")
        for name in ("supervisor_uid", "supervisor_gid", "worker_uid", "worker_gid",
                     "owner_uid", "socket_gid"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value <= 0):
                raise PermissionError("native non-root identity must be positive")
        for name in ("supervisor_public_key_hex", "source_manifest_sha256",
                     "dependency_lock_sha256", "deployed_python_sha256",
                     "activation_digest", "resource_policy_sha256",
                     "selinux_policy_sha256"):
            value = getattr(self, name)
            if value is not None and (type(value) is not str or _HEX64.fullmatch(value) is None):
                raise PermissionError("invalid native digest or public key")
        if self.fold_plan_digests is not None and (
                type(self.fold_plan_digests) is not tuple
                or len(self.fold_plan_digests) != 3
                or any(type(value) is not str or _HEX64.fullmatch(value) is None
                       for value in self.fold_plan_digests)):
            raise PermissionError("three native fold identities required")

    def unresolved_fields(self) -> tuple[str, ...]:
        self.validate_structure()
        return tuple(name for name in _UNRESOLVED_FIELDS
                     if getattr(self, name) is None)

    def require_complete(self) -> None:
        missing = self.unresolved_fields()
        if missing:
            raise PermissionError("native deployment unresolved: " + ",".join(missing))
        if len({self.supervisor_uid, self.worker_uid, self.owner_uid}) != 3:
            raise PermissionError("native supervisor, worker and owner UIDs must differ")
        if self.socket_gid != self.supervisor_gid:
            raise PermissionError("native supervisor primary group must own socket access")

    def policy(self) -> FrozenBrokerPolicy:
        self.require_complete()
        value = FrozenBrokerPolicy(
            supervisor_uid=self.supervisor_uid,
            supervisor_gid=self.supervisor_gid,
            worker_uid=self.worker_uid,
            worker_gid=self.worker_gid,
            owner_uid=self.owner_uid,
            supervisor_public_key_hex=self.supervisor_public_key_hex,
            source_manifest_sha256=self.source_manifest_sha256,
            dependency_lock_sha256=self.dependency_lock_sha256,
            deployed_python_sha256=self.deployed_python_sha256,
            activation_digest=self.activation_digest,
            fold_plan_digests=self.fold_plan_digests,
            deployed_source_root=self.release_root,
            deployed_python=self.python_path,
            protected_run_parent=self.run_parent,
            supervisor_inbox=self.supervisor_inbox,
            broker_journal=self.broker_journal,
            enabled=False,
        )
        value.validate()
        return value

    def to_mapping(self) -> dict[str, Any]:
        self.validate_structure()
        values: dict[str, Any] = {}
        for name in self.__dataclass_fields__:
            item = getattr(self, name)
            if isinstance(item, Path):
                item = str(item)
            elif isinstance(item, tuple):
                item = list(item)
            values[name] = item
        return values

    def to_bytes(self) -> bytes:
        return canonical_bytes(self.to_mapping()) + b"\n"

    @classmethod
    def from_bytes(cls, raw: bytes) -> "NativeDeploymentConfig":
        if type(raw) is not bytes or not 0 < len(raw) <= 64 * 1024 or not raw.endswith(b"\n"):
            raise PermissionError("bounded canonical native configuration required")
        try:
            value = json.loads(raw[:-1], object_pairs_hook=_unique,
                               parse_constant=lambda item: (_ for _ in ()).throw(
                                   ValueError(item)))
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise PermissionError("invalid native configuration JSON") from exc
        if type(value) is not dict or set(value) != _CONFIG_FIELDS:
            raise PermissionError("native configuration fields missing or unexpected")
        path_fields = {
            "config_path", "socket_path", "source_manifest_path",
            "dependency_manifest_path", "release_root", "python_path",
            "run_parent", "supervisor_inbox", "broker_journal", "broker_anchor",
            "journal_root", "supervisor_public_key_path",
        }
        for name in path_fields:
            if type(value[name]) is not str:
                raise PermissionError("native configuration path must be a string")
            value[name] = Path(value[name])
        if value["fold_plan_digests"] is not None:
            if type(value["fold_plan_digests"]) is not list:
                raise PermissionError("native fold identities must be a list or null")
            value["fold_plan_digests"] = tuple(value["fold_plan_digests"])
        config = cls(**value)
        if config.to_bytes() != raw:
            raise PermissionError("native configuration is not canonical")
        return config


def derive_native_active_configuration(
        inactive_raw: bytes, *, fold_plan_digests: tuple[str, str, str]
        ) -> NativeActiveDeploymentConfig:
    """Derive candidate active bytes only from a valid, complete inactive record.

    This is an offline derivation, not an activation or an authority grant.  A
    separately approved packet must bind both byte hashes before installation.
    """
    inactive = NativeDeploymentConfig.from_bytes(inactive_raw)
    value = inactive.to_mapping()
    if (value['activation_enabled'] is not False
            or value['activation_digest'] is not None
            or value['fold_plan_digests'] is not None
            or value['supervisor_public_key_hex'] is not None):
        raise PermissionError('native active transition requires exact inactive source')
    required = (
        'supervisor_uid', 'supervisor_gid', 'worker_uid', 'worker_gid',
        'owner_uid', 'socket_gid', 'source_manifest_sha256',
        'dependency_lock_sha256', 'deployed_python_sha256',
        'resource_policy_sha256', 'selinux_policy_sha256',
    )
    if any(value[name] is None for name in required):
        raise PermissionError('native inactive installation is not fully measured')
    value.update({
        'schema': NATIVE_ACTIVE_SCHEMA,
        'inactive_config_sha256': hashlib.sha256(inactive_raw).hexdigest(),
        'authorization_operation': 'PARK_FROZEN_FOLD',
        'activation_enabled': True,
        'service_name': 'vixana-stage2-local-broker.service',
        'socket_path': '/run/vixana-stage2/local-broker.sock',
        'fold_plan_digests': list(fold_plan_digests),
    })
    value['activation_digest'] = canonical_digest({
        key: item for key, item in value.items() if key != 'activation_digest'})
    return NativeActiveDeploymentConfig.from_bytes(canonical_bytes(value) + b'\n')


def native_owner_input_config() -> NativeDeploymentConfig:
    """Return the unresolved, inactive owner-review template."""
    return NativeDeploymentConfig(
        resource_policy_sha256=NativeResourcePolicy().digest,
    )


def offline_validate_native(config: NativeDeploymentConfig) -> dict[str, Any]:
    if type(config) is not NativeDeploymentConfig:
        raise TypeError("NativeDeploymentConfig required")
    unresolved = config.unresolved_fields()
    return {
        "schema": "vixana.stage2.native-offline-validation/1",
        "configuration_sha256": canonical_digest(config.to_mapping()),
        "status": ("VALIDATED_COMPLETE_INACTIVE" if not unresolved
                   else "VALIDATED_INCOMPLETE_OWNER_INPUT_REQUIRED"),
        "unresolved_fields": list(unresolved),
        "ready_for_privileged_installation": False,
        "ready_for_activation": False,
        "protected_paths_observed": False,
        "service_started": False,
        "worker_launched": False,
        "physical_fit_authority": 0,
    }


def _systemd_escape(value: str) -> str:
    if type(value) is not str or not value or any(c in value for c in "\n\r\x00"):
        raise PermissionError("invalid systemd argument")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def render_native_service(config: NativeDeploymentConfig) -> bytes:
    """Render an inspectable service which systemd must refuse to start."""
    config.validate_structure()
    bootstrap = (
        "import sys; sys.path.insert(0," + repr(str(config.release_root))
        + "); from tools.release_engineering.stage2_broker_service import main; "
          "raise SystemExit(main())"
    )
    argv = (
        str(config.python_path), "-I", "-B", "-c", bootstrap,
        "--config", str(config.config_path), "--systemd-socket",
    )
    exec_start = " ".join(_systemd_escape(item) for item in argv)
    lines = (
        "[Unit]",
        "Description=Vixana Stage 2 inactive native Fedora broker",
        "RefuseManualStart=yes",
        "After=local-fs.target",
        f"ConditionPathIsReadWrite={config.journal_root}",
        "",
        "[Service]",
        "Type=simple",
        "Sockets=vixana-stage2-broker.socket",
        "User=root",
        "Group=root",
        "SupplementaryGroups=",
        f"ExecStart={exec_start}",
        f"SELinuxContext={config.selinux_broker_domain}",
        "NoNewPrivileges=yes",
        "PrivateNetwork=yes",
        "ProtectSystem=strict",
        "ProtectHome=yes",
        "ProtectControlGroups=yes",
        "ProtectKernelTunables=yes",
        "ProtectKernelModules=yes",
        "ProtectKernelLogs=yes",
        "ProtectClock=yes",
        "ProtectHostname=yes",
        "PrivateDevices=yes",
        "PrivateTmp=yes",
        "ProtectProc=invisible",
        "ProcSubset=pid",
        "RestrictNamespaces=yes",
        "RestrictRealtime=yes",
        "RestrictSUIDSGID=yes",
        "LockPersonality=yes",
        "MemoryDenyWriteExecute=yes",
        "RemoveIPC=yes",
        "DevicePolicy=closed",
        "RestrictAddressFamilies=AF_UNIX",
        "IPAddressDeny=any",
        "UMask=0077",
        "CapabilityBoundingSet=",
        "AmbientCapabilities=",
        "SecureBits=noroot-locked",
        "SystemCallArchitectures=native",
        "SystemCallFilter=@system-service",
        "SystemCallFilter=~@module @mount @raw-io @reboot @swap",
        f"ReadWritePaths={config.run_parent}",
        f"ReadOnlyPaths={config.release_root} {config.config_path} "
        f"{config.supervisor_public_key_path}",
        "Restart=no",
        "TimeoutStopSec=10s",
        "",
    )
    return "\n".join(lines).encode("utf-8")


def render_native_socket(config: NativeDeploymentConfig) -> bytes:
    config.validate_structure()
    return ("\n".join((
        "[Unit]",
        "Description=Vixana Stage 2 inactive native Fedora broker socket",
        "RefuseManualStart=yes",
        "",
        "[Socket]",
        f"ListenStream={config.socket_path}",
        "SocketUser=root",
        f"SocketGroup={config.socket_group_name}",
        "SocketMode=0660",
        "DirectoryMode=0750",
        "Accept=no",
        f"Service={config.service_name}",
        "FileDescriptorName=stage2-broker",
        "RemoveOnStop=yes",
        "",
    ))).encode("utf-8")


def render_native_tmpfiles(config: NativeDeploymentConfig) -> bytes:
    config.validate_structure()
    lines = (
        f"d {CONFIG_ROOT} 0700 root root -",
        f"d {SOCKET_ROOT} 0750 root {config.socket_group_name} -",
        f"d {config.journal_root} 0710 root root -",
        f"d {config.run_parent} 0710 root root -",
        f"d {config.supervisor_inbox.parent} 0750 root {config.socket_group_name} -",
        f"d {config.supervisor_inbox} 0700 {config.supervisor_account_name} "
        f"{config.socket_group_name} -",
        f"a+ {NATIVE_JOURNAL_ROOT} - - - - "
        "u:61001:--x,u:61002:--x,g::---,m::--x",
        f"a+ {config.run_parent} - - - - u:61002:--x,g::---,m::--x",
    )
    return ("\n".join(lines) + "\n").encode("utf-8")


def render_native_slice(policy: NativeResourcePolicy) -> bytes:
    """Render the aggregate cgroup-v2 envelope used by fixed worker units."""
    policy.validate()
    return ("\n".join((
        "[Unit]",
        "Description=Vixana Stage 2 aggregate native worker envelope",
        "RefuseManualStart=yes",
        "",
        "[Slice]",
        "MemoryAccounting=yes",
        f"MemoryMax={policy.aggregate_memory_max_bytes}",
        f"MemorySwapMax={policy.swap_max_bytes}",
        f"CPUQuota={policy.cpu_quota}",
        "TasksAccounting=yes",
        f"TasksMax={policy.tasks_max}",
        "",
    ))).encode("utf-8")


def verify_checked_in_native_artifacts(repo: Path,
                                       config: NativeDeploymentConfig) -> dict[str, Any]:
    """Require checked-in deployment bytes to equal the pure renderers exactly."""
    repo = Path(repo)
    expected = {
        "deploy/systemd/vixana-stage2-broker.service": render_native_service(config),
        "deploy/systemd/vixana-stage2-broker.socket": render_native_socket(config),
        "deploy/systemd/vixana-stage2.slice": render_native_slice(
            NativeResourcePolicy()),
        "deploy/tmpfiles/vixana-stage2-broker.conf": render_native_tmpfiles(config),
    }
    rows = {}
    for relative, rendered in expected.items():
        observed = _regular_file_bytes(repo / relative)
        if observed != rendered:
            raise PermissionError("checked-in native deployment artifact drift: " + relative)
        rows[relative] = hashlib.sha256(observed).hexdigest()
    return {
        "schema": "vixana.stage2.native-rendered-artifacts/1",
        "status": "PASS",
        "artifacts": rows,
        "installed": False,
        "service_started": False,
    }


def validate_selinux_policy_artifacts(te_bytes: bytes, fc_bytes: bytes) -> dict[str, Any]:
    if (type(te_bytes) is not bytes or type(fc_bytes) is not bytes
            or not te_bytes.endswith(b"\n") or not fc_bytes.endswith(b"\n")
            or len(te_bytes) > 128 * 1024 or len(fc_bytes) > 32 * 1024):
        raise PermissionError("bounded newline-terminated SELinux artifacts required")
    try:
        te = te_bytes.decode("ascii")
        fc = fc_bytes.decode("ascii")
    except UnicodeDecodeError as exc:
        raise PermissionError("SELinux artifacts must be ASCII") from exc
    required_types = (
        "vixana_stage2_broker_t", "vixana_stage2_worker_t",
        "vixana_stage2_release_t", "vixana_stage2_config_t",
        "vixana_stage2_journal_t", "vixana_stage2_runtime_t",
        "vixana_stage2_supervisor_inbox_t", "vixana_stage2_worker_parent_t",
        "vixana_stage2_worker_input_t", "vixana_stage2_worker_output_t",
    )
    if any(f"type {name};" not in te for name in required_types):
        raise PermissionError("SELinux artifact omits a required type")
    object_types = required_types[2:]
    standard_file_attributes = (
        "file_type", "non_auth_file_type", "non_security_file_type")
    for attribute in standard_file_attributes:
        if f"attribute {attribute};" not in te:
            raise PermissionError(
                "SELinux artifact omits Fedora file-type attribute: " + attribute)
    for name in object_types:
        declaration = (
            f"typeattribute {name} file_type, non_auth_file_type, "
            "non_security_file_type;")
        if declaration not in te:
            raise PermissionError(
                "SELinux object type lacks standard Fedora classification: "
                + name)
    for name in required_types[:2]:
        if re.search(rf"typeattribute\s+{re.escape(name)}\s+[^;]*\bfile_type\b", te):
            raise PermissionError("SELinux process domain classified as file type")
    if ("/var/lib/vixana-stage2/runs/[^/]+       -d "
            "system_u:object_r:vixana_stage2_worker_parent_t:s0" not in fc):
        raise PermissionError(
            "SELinux worker parent mapping must be directory-only")
    forbidden = (
        "permissive ", "execmem", "execstack", "tcp_socket", "udp_socket",
        "rawip_socket", "netif", "node_bind", "sys_admin", "mounton",
    )
    if any(token in te for token in forbidden):
        raise PermissionError("SELinux artifact broadens forbidden authority")
    for path, kind in (
            ("/opt/vixana-stage2/release", "vixana_stage2_release_t"),
            ("/etc/vixana-stage2", "vixana_stage2_config_t"),
            ("/var/lib/vixana-stage2", "vixana_stage2_journal_t"),
            ("/var/lib/vixana-stage2/supervisor", "vixana_stage2_supervisor_inbox_t"),
            ("/var/lib/vixana-stage2/runs/[^/]+", "vixana_stage2_worker_parent_t"),
            ("/var/lib/vixana-stage2/runs/[^/]+/input", "vixana_stage2_worker_input_t"),
            ("/run/vixana-stage2", "vixana_stage2_runtime_t")):
        if path not in fc or kind not in fc:
            raise PermissionError("SELinux file-context mapping incomplete")
    return {
        "schema": "vixana.stage2.native-selinux-validation/1",
        "status": "OFFLINE_SOURCE_VALIDATED_NOT_INSTALLED",
        "te_sha256": hashlib.sha256(te_bytes).hexdigest(),
        "fc_sha256": hashlib.sha256(fc_bytes).hexdigest(),
        "combined_sha256": hashlib.sha256(te_bytes + b"\0" + fc_bytes).hexdigest(),
        "installed": False,
        "enforced_against_vixana_process": False,
    }


def _run_text(arguments: list[str], *, timeout: int = 10) -> str:
    result = subprocess.run(arguments, check=False, capture_output=True,
                            text=True, timeout=timeout)
    if result.returncode != 0:
        raise PermissionError("read-only host inspection failed: " + arguments[0])
    return result.stdout.strip()


def _meminfo_bytes(name: str) -> int:
    rows = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
    values = [row.split() for row in rows if row.startswith(name + ":")]
    if len(values) != 1 or len(values[0]) < 2 or not values[0][1].isdigit():
        raise PermissionError("required meminfo field unavailable")
    return int(values[0][1]) * 1024


def collect_native_host_observation() -> dict[str, Any]:
    """Collect only read-only host facts; never authenticate or mutate."""
    os_release = {}
    for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            os_release[key] = value.strip().strip('"')
    systemd_line = _run_text(["systemctl", "--version"]).splitlines()[0]
    systemd_parts = systemd_line.split()
    if (len(systemd_parts) < 2 or systemd_parts[0] != "systemd"
            or not systemd_parts[1].isdigit()):
        raise PermissionError("systemd version identity malformed")
    cgroup_root = Path("/sys/fs/cgroup")
    controllers = sorted((cgroup_root / "cgroup.controllers").read_text(
        encoding="ascii").split())
    statvfs = os.statvfs("/")
    root_available = statvfs.f_bavail * statvfs.f_frsize
    root_fs = _run_text(["findmnt", "-n", "-o", "FSTYPE", "/"])
    selinux = _run_text(["getenforce"])
    python_path = str(Path(shutil.which("python3") or "").resolve())
    if not python_path or not Path(python_path).is_file():
        raise PermissionError("Python interpreter unavailable")
    observation = {
        "schema": NATIVE_OBSERVATION_SCHEMA,
        "os_id": os_release.get("ID"),
        "os_version_id": os_release.get("VERSION_ID"),
        "kernel_release": platform.release(),
        "architecture": platform.machine(),
        "systemd_version": int(systemd_parts[1]),
        "cgroup_filesystem": _run_text(["stat", "-fc", "%T", str(cgroup_root)]),
        "cgroup_controllers": controllers,
        "selinux_mode": selinux,
        "root_filesystem_type": root_fs,
        "mem_total_bytes": _meminfo_bytes("MemTotal"),
        "mem_available_bytes": _meminfo_bytes("MemAvailable"),
        "swap_total_bytes": _meminfo_bytes("SwapTotal"),
        "root_available_bytes": root_available,
        "cpu_online": os.cpu_count(),
        "python_path": python_path,
        "python_sha256": hashlib.sha256(Path(python_path).read_bytes()).hexdigest(),
        "privileged_installation_observed": False,
        "service_activation_observed": False,
        "protected_execution_observed": False,
    }
    validate_native_host_observation(observation)
    return observation


def validate_native_host_observation(value: dict[str, Any]) -> None:
    fields = {
        "schema", "os_id", "os_version_id", "kernel_release", "architecture",
        "systemd_version", "cgroup_filesystem", "cgroup_controllers",
        "selinux_mode", "root_filesystem_type", "mem_total_bytes",
        "mem_available_bytes", "swap_total_bytes", "root_available_bytes",
        "cpu_online", "python_path", "python_sha256",
        "privileged_installation_observed", "service_activation_observed",
        "protected_execution_observed",
    }
    if type(value) is not dict or set(value) != fields:
        raise PermissionError("complete native host observation required")
    if (value["schema"] != NATIVE_OBSERVATION_SCHEMA
            or value["os_id"] != NATIVE_TARGET_OS_ID
            or value["os_version_id"] != NATIVE_TARGET_OS_VERSION_ID
            or value["architecture"] != "x86_64"
            or type(value["systemd_version"]) is not int
            or value["systemd_version"] < 259
            or value["cgroup_filesystem"] != "cgroup2fs"
            or type(value["cgroup_controllers"]) is not list
            or not {"cpu", "memory", "pids"}.issubset(value["cgroup_controllers"])
            or value["selinux_mode"] != "Enforcing"
            or value["root_filesystem_type"] in {"9p", "cifs", "fuse", "nfs", "nfs4", "overlay", "tmpfs"}
            or type(value["cpu_online"]) is not int or value["cpu_online"] < 1
            or type(value["python_sha256"]) is not str
            or _HEX64.fullmatch(value["python_sha256"]) is None
            or any(value[name] is not False for name in (
                "privileged_installation_observed", "service_activation_observed",
                "protected_execution_observed"))):
        raise PermissionError("native host identity or security capability mismatch")
    for name in ("mem_total_bytes", "mem_available_bytes", "swap_total_bytes",
                 "root_available_bytes"):
        if type(value[name]) is not int or value[name] < 0:
            raise PermissionError("native host resource measurement malformed")


def native_install_authorization_packet(
        config: NativeDeploymentConfig, *, host_observation: dict[str, Any],
        service_unit: bytes, socket_unit: bytes, slice_unit: bytes, tmpfiles: bytes,
        dependency_lock: bytes, selinux_validation: dict[str, Any]) -> dict[str, Any]:
    """Prepare, but never grant, the next privileged installation decision."""
    config.validate_structure()
    validate_native_host_observation(host_observation)
    if config.activation_enabled:
        raise PermissionError("installation packet requires inactive configuration")
    if selinux_validation.get("status") != "OFFLINE_SOURCE_VALIDATED_NOT_INSTALLED":
        raise PermissionError("offline SELinux validation required")
    if (type(dependency_lock) is not bytes or not dependency_lock.endswith(b"\n")
            or b"--hash=sha256:" not in dependency_lock
            or len(dependency_lock) > 128 * 1024):
        raise PermissionError("bounded hashed native dependency lock required")
    return {
        "schema": NATIVE_INSTALL_PACKET_SCHEMA,
        "status": "OWNER_AUTHORIZATION_REQUIRED",
        "decision_requested": NATIVE_INSTALL_DECISION,
        "architecture_id": NATIVE_ARCHITECTURE_ID,
        "current_authorization": {
            "account_or_group_creation": False,
            "filesystem_or_release_installation": False,
            "selinux_policy_installation": False,
            "systemd_daemon_reload": False,
            "service_or_socket_activation": False,
            "protected_journal_operation": False,
            "worker_or_coordinator_execution": False,
            "token_or_physical_fit": False,
        },
        "host_observation_sha256": canonical_digest(host_observation),
        "configuration_sha256": canonical_digest(config.to_mapping()),
        "resource_policy_sha256": NativeResourcePolicy().digest,
        "artifact_sha256": {
            "service": hashlib.sha256(service_unit).hexdigest(),
            "socket": hashlib.sha256(socket_unit).hexdigest(),
            "slice": hashlib.sha256(slice_unit).hexdigest(),
            "tmpfiles": hashlib.sha256(tmpfiles).hexdigest(),
            "selinux_te": selinux_validation["te_sha256"],
            "selinux_fc": selinux_validation["fc_sha256"],
            "dependency_lock": hashlib.sha256(dependency_lock).hexdigest(),
        },
        "exact_accounts": {
            "broker": "root",
            "supervisor": SUPERVISOR_ACCOUNT_NAME,
            "worker": WORKER_ACCOUNT_NAME,
            "socket_group": SOCKET_GROUP_NAME,
        },
        "exact_paths": {
            "release": str(PROTECTED_RELEASE_ROOT),
            "venv": str(PROTECTED_PYTHON.parent.parent),
            "configuration": str(BROKER_CONFIG_PATH),
            "public_key": str(SUPERVISOR_PUBLIC_KEY_PATH),
            "journal_root": str(NATIVE_JOURNAL_ROOT),
            "socket": str(BROKER_SOCKET_PATH),
            "service": str(SYSTEMD_ROOT / BROKER_SERVICE_NAME),
            "socket_unit": str(SYSTEMD_ROOT / "vixana-stage2-broker.socket"),
            "worker_slice": str(SYSTEMD_ROOT / "vixana-stage2.slice"),
            "tmpfiles": str(TMPFILES_ROOT / "vixana-stage2-broker.conf"),
            "dependency_lock_source": str(NATIVE_DEPENDENCY_LOCK),
        },
        "permitted_if_approved": [
            "create exact locked system identities and socket group",
            "install the committed native release and pinned local dependencies",
            "create exact root-owned directories without journal or anchor files",
            "install and label the reviewed SELinux policy and exact paths",
            "install reviewed inactive service, socket and tmpfiles artifacts",
            "run systemd daemon-reload and offline unit verification",
            "prove service and socket disabled, inactive and process-free",
        ],
        "still_prohibited": [
            "service or socket enablement or start",
            "protected journal or anchor creation, read or mutation",
            "production private-key creation or access",
            "genuine worker or coordinator execution",
            "dataset admission, token issuance or physical fitting",
            "R31 gate repetition or remote push",
        ],
        "post_install_stop_condition": (
            "units disabled and stopped; no broker process; no journal or anchor; "
            "no protected execution"
        ),
        "rollback_if_approved": [
            "prove service and socket stopped and disabled before rollback",
            "remove only exact installed native unit, tmpfiles and release paths",
            "remove only the vixana_stage2 SELinux module and exact file contexts",
            "remove dedicated identities only after proving no owned processes or files",
            "preserve protected journal, anchor and evidence unless separately authorized",
            "run daemon-reload and prove no Vixana unit or process remains",
        ],
    }


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(["git", *args], cwd=repo, check=False,
                            capture_output=True, timeout=30)
    if result.returncode != 0:
        raise PermissionError("native release Git identity failed")
    return result.stdout


def build_native_release_manifest(
        repo: Path, config: NativeDeploymentConfig,
        host_observation: dict[str, Any]) -> dict[str, Any]:
    """Bind exact committed native sources; dirty scoped paths fail closed."""
    repo = Path(repo).resolve()
    config.validate_structure()
    validate_native_host_observation(host_observation)
    commit = _git(repo, "rev-parse", "HEAD").decode().strip()
    tree = _git(repo, "show", "-s", "--format=%T", "HEAD").decode().strip()
    if _HEX40.fullmatch(commit) is None or _HEX40.fullmatch(tree) is None:
        raise PermissionError("native release commit identity malformed")
    rows = []
    for relative in NATIVE_SOURCE_PATHS:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise PermissionError("native release path escaped repository")
        committed = _git(repo, "show", "HEAD:" + relative)
        working = _regular_file_bytes(repo / relative, allow_empty=True)
        if committed != working:
            raise PermissionError("native release scoped source is uncommitted: " + relative)
        blob = _git(repo, "rev-parse", "HEAD:" + relative).decode().strip()
        if _HEX40.fullmatch(blob) is None:
            raise PermissionError("native release blob identity malformed")
        rows.append({
            "path": relative,
            "git_blob": blob,
            "bytes": len(committed),
            "sha256": hashlib.sha256(committed).hexdigest(),
        })
    return {
        "schema": NATIVE_MANIFEST_SCHEMA,
        "status": "COMMITTED_INACTIVE_NATIVE_RELEASE_NOT_INSTALLED",
        "architecture_id": NATIVE_ARCHITECTURE_ID,
        "git": {"commit": commit, "tree": tree},
        "configuration_sha256": canonical_digest(config.to_mapping()),
        "host_observation_sha256": canonical_digest(host_observation),
        "source_files": rows,
        "dependency_lock": {
            "path": str(NATIVE_DEPENDENCY_LOCK),
            "sha256": hashlib.sha256(
                _regular_file_bytes(repo / NATIVE_DEPENDENCY_LOCK)).hexdigest(),
        },
        "resource_policy": NativeResourcePolicy().to_mapping(),
        "privileged_installation_authorized": False,
        "service_started": False,
        "protected_execution_authorized": False,
        "physical_fit_authority": 0,
    }


def native_manifest_bytes(value: dict[str, Any]) -> bytes:
    if (type(value) is not dict or value.get("schema") != NATIVE_MANIFEST_SCHEMA
            or value.get("privileged_installation_authorized") is not False
            or value.get("service_started") is not False
            or value.get("protected_execution_authorized") is not False
            or value.get("physical_fit_authority") != 0):
        raise PermissionError("inert native release manifest required")
    return canonical_bytes(value) + b"\n"


def complete_disposable_config(config: NativeDeploymentConfig) -> NativeDeploymentConfig:
    """Test-only helper; returned policy remains inactive and non-authorizing."""
    config.validate_structure()
    return replace(
        config,
        supervisor_uid=61001,
        supervisor_gid=61001,
        worker_uid=61002,
        worker_gid=61002,
        owner_uid=61003,
        socket_gid=61001,
        supervisor_public_key_hex="1" * 64,
        source_manifest_sha256="2" * 64,
        dependency_lock_sha256="3" * 64,
        deployed_python_sha256="4" * 64,
        activation_digest="5" * 64,
        fold_plan_digests=("6" * 64, "7" * 64, "8" * 64),
        selinux_policy_sha256="9" * 64,
    )
