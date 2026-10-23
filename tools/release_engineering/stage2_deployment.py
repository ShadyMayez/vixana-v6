"""Inactive Stage 2 deployment configuration and preflight contracts.

Offline validation is pure.  Live host inspection is a separate, explicitly
authorized operation and is never performed while parsing configuration.
"""
from __future__ import annotations

from dataclasses import dataclass
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import socket
import stat
import subprocess
import sys
from typing import Any

from backend.automl.v6.canonical import canonical_bytes, canonical_digest

from .stage2_broker_plan import (
    FrozenBrokerPolicy, PROTECTED_BROKER_JOURNAL, PROTECTED_PYTHON,
    PROTECTED_RELEASE_ROOT, PROTECTED_RUN_PARENT, PROTECTED_SUPERVISOR_INBOX,
)


CONFIG_SCHEMA = 'vixana.stage2.broker-deployment/3'
PREFLIGHT_SCHEMA = 'vixana.stage2.broker-live-preflight/3'
OPTION_A_STATUS = 'APPROVE_OPTION_A_EXACT_DEPLOYMENT_POLICY'
TARGET_OS_ID = 'ubuntu'
TARGET_OS_VERSION_ID = '24.04'
TARGET_DEPLOYMENT_KIND = 'dedicated-vm'
SOCKET_ROOT = Path('/run/vixana-stage2')
CONFIG_ROOT = Path('/etc/vixana-stage2')
SYSTEMD_ROOT = Path('/etc/systemd/system')
TMPFILES_ROOT = Path('/etc/tmpfiles.d')
PROTECTED_BROKER_ANCHOR = PROTECTED_RUN_PARENT / 'broker.commit.json'
JOURNAL_ACCESS_MODE = 'EXPLICIT_ROOT_BROKER_PROCESS'
BROKER_ACCOUNT_NAME = 'root'
SUPERVISOR_ACCOUNT_NAME = 'vixana-stage2-runtime'
WORKER_ACCOUNT_NAME = 'vixana-stage2-worker'
ADMINISTRATOR_ACCOUNT_NAME = 'shady'
SOCKET_GROUP_NAME = 'vixana-stage2-read'
BROKER_SERVICE_NAME = 'vixana-stage2-broker.service'
BROKER_CONFIG_PATH = CONFIG_ROOT / 'broker.json'
BROKER_SOCKET_PATH = SOCKET_ROOT / 'broker.sock'
SUPERVISOR_PUBLIC_KEY_PATH = CONFIG_ROOT / 'supervisor-ed25519.pub'
SOURCE_MANIFEST_PATH = PROTECTED_RELEASE_ROOT / 'manifests/source.json'
DEPENDENCY_MANIFEST_PATH = PROTECTED_RELEASE_ROOT / 'manifests/dependencies.json'
JOURNAL_MOUNT_POINT = Path('/var/lib/vixana-stage2')
LOCAL_BROKER_SERVICE_NAME = 'vixana-stage2-local-broker.service'
LOCAL_BROKER_SOCKET_NAME = 'vixana-stage2-local-broker.socket'
LOCAL_BROKER_TMPFILES_NAME = 'vixana-stage2-local-broker.conf'
LOCAL_BROKER_SERVICE_PATH = SYSTEMD_ROOT / LOCAL_BROKER_SERVICE_NAME
LOCAL_BROKER_SOCKET_UNIT_PATH = SYSTEMD_ROOT / LOCAL_BROKER_SOCKET_NAME
LOCAL_BROKER_TMPFILES_PATH = TMPFILES_ROOT / LOCAL_BROKER_TMPFILES_NAME
# These are immutable source identities for the reviewed local candidate
# artifacts.  Tests bind them back to the checked-in deployment bytes.
LOCAL_BROKER_SERVICE_SHA256 = '7c00956d4b8b3aede7de83ada0bd039d44d1ab154dfed130efbfe7c3e0951b51'
LOCAL_BROKER_SOCKET_SHA256 = 'a7a7e826c3d484ae72cd361f255e89f3faa16d228f89d077ba5fe893ba556f0b'
LOCAL_BROKER_TMPFILES_SHA256 = '7d40f20bfc968eb6e5fa4ece97cb3bec35353dd64d0d4b744c9540ebd6624c23'
LOCAL_PREFLIGHT_SCHEMA = 'vixana.stage2.local-broker-live-preflight/1'
NATIVE_ACTIVE_SCHEMA = 'vixana.stage2.native-fedora-active-deployment/1'
NATIVE_INACTIVE_SCHEMA = 'vixana.stage2.native-fedora-deployment/1'
NATIVE_ACTIVE_PREFLIGHT_SCHEMA = 'vixana.stage2.native-active-live-preflight/1'
NATIVE_ACTIVE_FIELDS = frozenset({
    'schema', 'inactive_config_sha256', 'authorization_operation',
    'architecture_id', 'architecture_decision', 'target_os_id',
    'target_os_version_id', 'target_deployment_kind', 'service_name',
    'config_path', 'broker_uid', 'broker_gid', 'supervisor_uid',
    'supervisor_gid', 'worker_uid', 'worker_gid', 'owner_uid',
    'socket_path', 'socket_gid', 'supervisor_public_key_hex',
    'source_manifest_path', 'source_manifest_sha256',
    'dependency_manifest_path', 'dependency_lock_sha256',
    'deployed_python_sha256', 'activation_digest', 'fold_plan_digests',
    'release_root', 'python_path', 'run_parent', 'supervisor_inbox',
    'broker_journal', 'broker_anchor', 'journal_root',
    'journal_filesystem_policy', 'expected_filesystem_type',
    'resource_policy_sha256', 'selinux_policy_sha256',
    'selinux_broker_domain', 'selinux_worker_domain', 'activation_enabled',
    'broker_account_name', 'supervisor_account_name', 'worker_account_name',
    'administrator_account_name', 'socket_group_name',
    'supervisor_public_key_path',
})
NATIVE_RUNTIME_PATHS = tuple(sorted((
    'backend/__init__.py', 'backend/automl/__init__.py',
    'backend/automl/v6/__init__.py', 'backend/automl/v6/authorization.py',
    'backend/automl/v6/canonical.py', 'backend/automl/v6/contracts.py',
    'backend/automl/v6/lineage.py', 'backend/automl/v6/metric_registry.py',
    'backend/automl/v6/policies.py', 'tools/release_engineering/__init__.py',
    'tools/release_engineering/stage2_broker_adapter.py',
    'tools/release_engineering/stage2_broker_plan.py',
    'tools/release_engineering/stage2_broker_service.py',
    'tools/release_engineering/stage2_deployment.py',
    'tools/release_engineering/stage2_journal.py',
    'tools/release_engineering/stage2_local_authorization.py',
    'tools/release_engineering/stage2_local_broker_entrypoint.py',
    'tools/release_engineering/stage2_protocol.py',
    'tools/release_engineering/stage2_release_archive.py',
    'tools/release_engineering/stage2_release_install.py',
    'tools/release_engineering/stage2_resource_profile.py',
)))
REQUIRED_JOURNAL_MOUNT_OPTIONS = ('nodev', 'noexec', 'nosuid')
DISALLOWED_JOURNAL_FILESYSTEMS = ('9p', 'cifs', 'fuse', 'nfs', 'nfs4', 'overlay', 'tmpfs')
MAX_CONFIG_BYTES = 65_536
_HEX64 = re.compile(r'[0-9a-f]{64}\Z')
_SERVICE = re.compile(r'[a-z][a-z0-9-]{2,63}\.service\Z')
_SOCKET_NAME = re.compile(r'[a-z][a-z0-9-]{2,63}\.sock\Z')
_CONFIG_NAME = re.compile(r'[a-z][a-z0-9-]{2,63}\.json\Z')
_FIELDS = {
    'schema', 'service_name', 'config_path', 'broker_uid', 'broker_gid',
    'supervisor_uid', 'supervisor_gid', 'worker_uid', 'worker_gid', 'owner_uid',
    'socket_path', 'socket_gid', 'supervisor_public_key_hex',
    'source_manifest_path', 'source_manifest_sha256', 'dependency_manifest_path',
    'dependency_lock_sha256', 'deployed_python_sha256', 'activation_digest',
    'fold_plan_digests', 'release_root', 'python_path', 'run_parent',
    'supervisor_inbox', 'broker_journal', 'broker_anchor',
    'journal_access_mode', 'journal_mount_point', 'expected_filesystem_type',
    'expected_mount_options_sha256', 'requires_systemd', 'requires_cgroup_v2',
    'activation_enabled', 'target_os_id', 'target_os_version_id',
    'target_deployment_kind', 'option_a_status', 'broker_account_name',
    'supervisor_account_name', 'worker_account_name',
    'administrator_account_name', 'socket_group_name',
    'supervisor_public_key_path',
}
_OWNER_FIELDS = (
    'service_name', 'config_path', 'broker_uid', 'broker_gid', 'supervisor_uid',
    'supervisor_gid', 'worker_uid', 'worker_gid', 'owner_uid', 'socket_path',
    'socket_gid', 'supervisor_public_key_hex', 'source_manifest_path',
    'source_manifest_sha256', 'dependency_manifest_path', 'dependency_lock_sha256',
    'deployed_python_sha256', 'activation_digest', 'fold_plan_digests',
    'journal_mount_point', 'expected_filesystem_type',
    'expected_mount_options_sha256',
)
_LIVE_OBSERVATION_FIELDS = {
    'linux', 'af_unix', 'so_peercred', 'systemd', 'systemd_run', 'cgroup_v2',
    'broker_identity', 'source_manifest_sha256', 'dependency_manifest_sha256',
    'python_sha256', 'journal_parent_metadata', 'socket_parent_metadata',
    'journal_files_metadata', 'installed_service_unit_sha256',
    'installed_socket_unit_sha256', 'installed_tmpfiles_sha256',
    'systemd_fragment_path', 'systemd_socket_fragment_path', 'journal_mount',
    'os_release', 'virtualization', 'public_key_file_metadata',
    'public_key_hex', 'effective_capabilities_zero',
    'bounding_capabilities_zero', 'no_new_privileges', 'seccomp_filter',
    'journal_mount_metadata',
}
_LOCAL_LIVE_OBSERVATION_FIELDS = {
    'linux', 'af_unix', 'so_peercred', 'systemd', 'systemd_run', 'cgroup_v2',
    'broker_identity', 'source_manifest_sha256', 'dependency_manifest_sha256',
    'python_sha256', 'journal_parent_metadata', 'socket_parent_metadata',
    'journal_files_metadata', 'installed_service_unit_sha256',
    'installed_socket_unit_sha256', 'installed_tmpfiles_sha256',
    'systemd_fragment_path', 'systemd_socket_fragment_path', 'journal_mount',
    'os_release', 'virtualization', 'supervisor_public_key_absent',
    'activation_enabled', 'activation_digest', 'effective_capabilities_zero',
    'bounding_capabilities_zero', 'no_new_privileges', 'seccomp_filter',
    'journal_mount_metadata',
}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PermissionError('duplicate deployment configuration field')
        result[key] = value
    return result


def _optional_path(value: Any, *, parent: Path, pattern: re.Pattern[str]) -> Path | None:
    if value is None:
        return None
    if type(value) is not str:
        raise PermissionError('deployment path must be a string or null')
    path = Path(value)
    if (not path.is_absolute() or '..' in path.parts or path.parent != parent
            or pattern.fullmatch(path.name) is None):
        raise PermissionError('deployment path is outside its reviewed parent')
    return path


@dataclass(frozen=True)
class DeploymentConfig:
    service_name: str | None
    config_path: Path | None
    broker_uid: int | None
    broker_gid: int | None
    supervisor_uid: int | None
    supervisor_gid: int | None
    worker_uid: int | None
    worker_gid: int | None
    owner_uid: int | None
    socket_path: Path | None
    socket_gid: int | None
    supervisor_public_key_hex: str | None
    source_manifest_path: Path | None
    source_manifest_sha256: str | None
    dependency_manifest_path: Path | None
    dependency_lock_sha256: str | None
    deployed_python_sha256: str | None
    activation_digest: str | None
    fold_plan_digests: tuple[str, str, str] | None
    journal_mount_point: Path | None
    expected_filesystem_type: str | None
    expected_mount_options_sha256: str | None
    activation_enabled: bool = False
    release_root: Path = PROTECTED_RELEASE_ROOT
    python_path: Path = PROTECTED_PYTHON
    run_parent: Path = PROTECTED_RUN_PARENT
    supervisor_inbox: Path = PROTECTED_SUPERVISOR_INBOX
    broker_journal: Path = PROTECTED_BROKER_JOURNAL
    broker_anchor: Path = PROTECTED_BROKER_ANCHOR
    journal_access_mode: str = JOURNAL_ACCESS_MODE
    requires_systemd: bool = True
    requires_cgroup_v2: bool = True
    target_os_id: str = TARGET_OS_ID
    target_os_version_id: str = TARGET_OS_VERSION_ID
    target_deployment_kind: str = TARGET_DEPLOYMENT_KIND
    option_a_status: str = OPTION_A_STATUS
    broker_account_name: str = BROKER_ACCOUNT_NAME
    supervisor_account_name: str = SUPERVISOR_ACCOUNT_NAME
    worker_account_name: str = WORKER_ACCOUNT_NAME
    administrator_account_name: str = ADMINISTRATOR_ACCOUNT_NAME
    socket_group_name: str = SOCKET_GROUP_NAME
    supervisor_public_key_path: Path = SUPERVISOR_PUBLIC_KEY_PATH

    @classmethod
    def from_bytes(cls, raw: bytes) -> 'DeploymentConfig':
        if (type(raw) is not bytes or not 0 < len(raw) <= MAX_CONFIG_BYTES
                or not raw.endswith(b'\n')):
            raise PermissionError('bounded newline-terminated deployment configuration required')
        try:
            value = json.loads(raw[:-1].decode('utf-8'), object_pairs_hook=_unique,
                               parse_constant=lambda item: (_ for _ in ()).throw(
                                   ValueError('nonfinite ' + item)))
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise PermissionError('invalid deployment configuration JSON') from exc
        if type(value) is not dict or set(value) != _FIELDS or value['schema'] != CONFIG_SCHEMA:
            raise PermissionError('deployment configuration fields or schema mismatch')
        if canonical_bytes(value) + b'\n' != raw:
            raise PermissionError('deployment configuration must use canonical JSON bytes')
        fixed_paths = {
            'release_root': PROTECTED_RELEASE_ROOT, 'python_path': PROTECTED_PYTHON,
            'run_parent': PROTECTED_RUN_PARENT,
            'supervisor_inbox': PROTECTED_SUPERVISOR_INBOX,
            'broker_journal': PROTECTED_BROKER_JOURNAL,
            'broker_anchor': PROTECTED_BROKER_ANCHOR,
        }
        if any(value[name] != str(path) for name, path in fixed_paths.items()):
            raise PermissionError('fixed deployment contract path substitution')
        fold = value['fold_plan_digests']
        if fold is not None:
            if type(fold) is not list or len(fold) != 3:
                raise PermissionError('three fold plan digests or null required')
            fold = tuple(fold)
        mount_value = value['journal_mount_point']
        if mount_value is not None and type(mount_value) is not str:
            raise PermissionError('journal mount point must be a string or null')
        if type(value['supervisor_public_key_path']) is not str:
            raise PermissionError('public-key reference path must be a string')
        config = cls(
            service_name=value['service_name'],
            config_path=_optional_path(value['config_path'], parent=CONFIG_ROOT,
                                       pattern=_CONFIG_NAME),
            broker_uid=value['broker_uid'], broker_gid=value['broker_gid'],
            supervisor_uid=value['supervisor_uid'], supervisor_gid=value['supervisor_gid'],
            worker_uid=value['worker_uid'], worker_gid=value['worker_gid'],
            owner_uid=value['owner_uid'],
            socket_path=_optional_path(value['socket_path'], parent=SOCKET_ROOT,
                                       pattern=_SOCKET_NAME),
            socket_gid=value['socket_gid'],
            supervisor_public_key_hex=value['supervisor_public_key_hex'],
            source_manifest_path=_optional_release_file(value['source_manifest_path']),
            source_manifest_sha256=value['source_manifest_sha256'],
            dependency_manifest_path=_optional_release_file(value['dependency_manifest_path']),
            dependency_lock_sha256=value['dependency_lock_sha256'],
            deployed_python_sha256=value['deployed_python_sha256'],
            activation_digest=value['activation_digest'], fold_plan_digests=fold,
            journal_mount_point=(None if mount_value is None else Path(mount_value)),
            expected_filesystem_type=value['expected_filesystem_type'],
            expected_mount_options_sha256=value['expected_mount_options_sha256'],
            activation_enabled=value['activation_enabled'],
            release_root=Path(value['release_root']), python_path=Path(value['python_path']),
            run_parent=Path(value['run_parent']),
            supervisor_inbox=Path(value['supervisor_inbox']),
            broker_journal=Path(value['broker_journal']),
            broker_anchor=Path(value['broker_anchor']),
            journal_access_mode=value['journal_access_mode'],
            requires_systemd=value['requires_systemd'],
            requires_cgroup_v2=value['requires_cgroup_v2'],
            target_os_id=value['target_os_id'],
            target_os_version_id=value['target_os_version_id'],
            target_deployment_kind=value['target_deployment_kind'],
            option_a_status=value['option_a_status'],
            broker_account_name=value['broker_account_name'],
            supervisor_account_name=value['supervisor_account_name'],
            worker_account_name=value['worker_account_name'],
            administrator_account_name=value['administrator_account_name'],
            socket_group_name=value['socket_group_name'],
            supervisor_public_key_path=Path(value['supervisor_public_key_path']),
        )
        config.validate_structure()
        return config

    def to_mapping(self) -> dict[str, Any]:
        return {
            'schema': CONFIG_SCHEMA,
            **{name: (str(value) if isinstance(value, Path) else value)
               for name, value in self.__dict__.items()
               if name != 'fold_plan_digests'},
            'fold_plan_digests': (None if self.fold_plan_digests is None
                                  else list(self.fold_plan_digests)),
        }

    def to_bytes(self) -> bytes:
        self.validate_structure()
        return canonical_bytes(self.to_mapping()) + b'\n'

    def unresolved_fields(self, *, local_candidate: bool = False) -> tuple[str, ...]:
        fields = tuple(name for name in _OWNER_FIELDS
                       if not (local_candidate and name == 'supervisor_public_key_hex'))
        return tuple(name for name in fields if getattr(self, name) is None)

    def validate_structure(self) -> None:
        if (type(self.activation_enabled) is not bool
                or self.journal_access_mode != JOURNAL_ACCESS_MODE
                or self.requires_systemd is not True or self.requires_cgroup_v2 is not True
                or self.target_os_id != TARGET_OS_ID
                or self.target_os_version_id != TARGET_OS_VERSION_ID
                or self.target_deployment_kind != TARGET_DEPLOYMENT_KIND
                or self.option_a_status != OPTION_A_STATUS
                or self.broker_account_name != BROKER_ACCOUNT_NAME
                or self.supervisor_account_name != SUPERVISOR_ACCOUNT_NAME
                or self.worker_account_name != WORKER_ACCOUNT_NAME
                or self.administrator_account_name != ADMINISTRATOR_ACCOUNT_NAME
                or self.socket_group_name != SOCKET_GROUP_NAME
                or self.supervisor_public_key_path != SUPERVISOR_PUBLIC_KEY_PATH
                or self.release_root != PROTECTED_RELEASE_ROOT
                or self.python_path != PROTECTED_PYTHON
                or self.run_parent != PROTECTED_RUN_PARENT
                or self.supervisor_inbox != PROTECTED_SUPERVISOR_INBOX
                or self.broker_journal != PROTECTED_BROKER_JOURNAL
                or self.broker_anchor != PROTECTED_BROKER_ANCHOR):
            raise PermissionError('deployment fixed policy differs from reviewed contract')
        if self.service_name is not None and (type(self.service_name) is not str
                                              or _SERVICE.fullmatch(self.service_name) is None
                                              or self.service_name != BROKER_SERVICE_NAME):
            raise PermissionError('invalid broker service name')
        if self.config_path is not None and (
                not isinstance(self.config_path, Path) or not self.config_path.is_absolute()
                or '..' in self.config_path.parts or self.config_path.parent != CONFIG_ROOT
                or _CONFIG_NAME.fullmatch(self.config_path.name) is None
                or self.config_path != BROKER_CONFIG_PATH):
            raise PermissionError('invalid broker configuration path')
        if self.socket_path is not None and (
                not isinstance(self.socket_path, Path) or not self.socket_path.is_absolute()
                or '..' in self.socket_path.parts or self.socket_path.parent != SOCKET_ROOT
                or _SOCKET_NAME.fullmatch(self.socket_path.name) is None
                or self.socket_path != BROKER_SOCKET_PATH):
            raise PermissionError('invalid broker socket path')
        for name in ('source_manifest_path', 'dependency_manifest_path'):
            path = getattr(self, name)
            if path is not None and (
                    not isinstance(path, Path) or not path.is_absolute()
                    or '..' in path.parts or not path.is_relative_to(self.release_root)
                    or path == self.release_root):
                raise PermissionError('invalid deployed manifest path')
        if (self.source_manifest_path is not None
                and self.source_manifest_path != SOURCE_MANIFEST_PATH):
            raise PermissionError('source manifest path differs from Option A policy')
        if (self.dependency_manifest_path is not None
                and self.dependency_manifest_path != DEPENDENCY_MANIFEST_PATH):
            raise PermissionError('dependency manifest path differs from Option A policy')
        for name in ('broker_uid', 'broker_gid', 'supervisor_uid', 'supervisor_gid',
                     'worker_uid', 'worker_gid', 'owner_uid', 'socket_gid'):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 0):
                raise PermissionError('invalid deployment numeric identity')
        for name in ('supervisor_public_key_hex', 'source_manifest_sha256',
                     'dependency_lock_sha256', 'deployed_python_sha256',
                     'activation_digest', 'expected_mount_options_sha256'):
            value = getattr(self, name)
            if value is not None and (type(value) is not str or _HEX64.fullmatch(value) is None):
                raise PermissionError('invalid deployment digest or public key')
        if self.fold_plan_digests is not None and (
                type(self.fold_plan_digests) is not tuple
                or len(self.fold_plan_digests) != 3
                or any(type(value) is not str or _HEX64.fullmatch(value) is None
                       for value in self.fold_plan_digests)):
            raise PermissionError('invalid fold plan identities')
        if self.expected_filesystem_type is not None and (
                type(self.expected_filesystem_type) is not str
                or re.fullmatch(r'[A-Za-z0-9_.+-]{1,32}', self.expected_filesystem_type) is None):
            raise PermissionError('invalid expected filesystem type')
        if self.journal_mount_point is not None and (
                not isinstance(self.journal_mount_point, Path)
                or not self.journal_mount_point.is_absolute()
                or '..' in self.journal_mount_point.parts
                or not self.run_parent.is_relative_to(self.journal_mount_point)
                or self.journal_mount_point != JOURNAL_MOUNT_POINT):
            raise PermissionError('journal mount point does not contain protected run parent')

    def require_complete(self, *, local_candidate: bool = False) -> None:
        self.validate_structure()
        missing = self.unresolved_fields(local_candidate=local_candidate)
        if missing:
            raise PermissionError('deployment configuration unresolved: ' + ','.join(missing))
        if (self.broker_uid != 0 or self.broker_gid != 0):
            raise PermissionError('protected 0700 journal requires explicitly approved root broker')
        positive = (self.supervisor_uid, self.supervisor_gid, self.worker_uid,
                    self.worker_gid, self.owner_uid, self.socket_gid)
        if any(type(value) is not int or value <= 0 for value in positive):
            raise PermissionError('non-broker identities must be positive')
        if len({self.supervisor_uid, self.worker_uid, self.owner_uid}) != 3:
            raise PermissionError('supervisor, worker and owner UIDs must be distinct')
        if self.socket_gid != self.supervisor_gid:
            raise PermissionError('broker socket access group must equal supervisor GID')

    def local_policy(self) -> FrozenBrokerPolicy:
        """Build the explicit keyless policy without weakening the historical path."""
        self.require_complete(local_candidate=True)
        if self.supervisor_public_key_hex is not None:
            raise PermissionError('local broker configuration must omit the historical public key')
        policy = FrozenBrokerPolicy(
            self.supervisor_uid, self.supervisor_gid, self.worker_uid,
            self.worker_gid, self.owner_uid, None,
            self.source_manifest_sha256, self.dependency_lock_sha256,
            self.deployed_python_sha256, self.activation_digest,
            self.fold_plan_digests, self.release_root, self.python_path,
            self.run_parent, self.supervisor_inbox, self.broker_journal,
            enabled=self.activation_enabled,
            authorization_mode='LOCAL_ROOT_POLICY_PEER',
        )
        policy.validate()
        return policy

    def policy(self) -> FrozenBrokerPolicy:
        self.require_complete()
        policy = FrozenBrokerPolicy(
            self.supervisor_uid, self.supervisor_gid, self.worker_uid,
            self.worker_gid, self.owner_uid, self.supervisor_public_key_hex,
            self.source_manifest_sha256, self.dependency_lock_sha256,
            self.deployed_python_sha256, self.activation_digest,
            self.fold_plan_digests, self.release_root, self.python_path,
            self.run_parent, self.supervisor_inbox, self.broker_journal,
            enabled=self.activation_enabled,
        )
        policy.validate()
        return policy


def ubuntu_2404_owner_input_config() -> DeploymentConfig:
    """Return the Option A template without invented IDs, keys or measurements."""
    return DeploymentConfig(
        service_name=BROKER_SERVICE_NAME, config_path=BROKER_CONFIG_PATH,
        broker_uid=0, broker_gid=0,
        supervisor_uid=None, supervisor_gid=None, worker_uid=None, worker_gid=None,
        owner_uid=None, socket_path=BROKER_SOCKET_PATH, socket_gid=None,
        supervisor_public_key_hex=None, source_manifest_path=SOURCE_MANIFEST_PATH,
        source_manifest_sha256=None, dependency_manifest_path=DEPENDENCY_MANIFEST_PATH,
        dependency_lock_sha256=None, deployed_python_sha256=None,
        activation_digest=None, fold_plan_digests=None,
        journal_mount_point=JOURNAL_MOUNT_POINT,
        expected_filesystem_type=None, expected_mount_options_sha256=None,
    )


def _optional_release_file(value: Any) -> Path | None:
    if value is None:
        return None
    if type(value) is not str:
        raise PermissionError('release manifest path must be a string or null')
    path = Path(value)
    if (not path.is_absolute() or '..' in path.parts
            or not path.is_relative_to(PROTECTED_RELEASE_ROOT)
            or path == PROTECTED_RELEASE_ROOT):
        raise PermissionError('manifest path must be beneath fixed release root')
    return path


def offline_validate(config: DeploymentConfig) -> dict[str, Any]:
    if type(config) is not DeploymentConfig:
        raise TypeError('DeploymentConfig required')
    config.validate_structure()
    unresolved = config.unresolved_fields()
    complete = not unresolved
    if complete:
        config.require_complete()
    return {
        'schema': 'vixana.stage2.broker-offline-validation/1',
        'configuration_sha256': canonical_digest(config.to_mapping()),
        'status': 'VALIDATED_COMPLETE_INACTIVE' if complete and not config.activation_enabled
                  else ('VALIDATED_COMPLETE_ACTIVATION_REQUESTED' if complete
                        else 'VALIDATED_INCOMPLETE'),
        'unresolved_fields': list(unresolved),
        'ready_for_live_preflight': complete,
        'ready_for_activation': complete and config.activation_enabled,
        'root_broker_explicitly_required': True,
        'option_a_status': config.option_a_status,
        'approved_account_names': {
            'broker': config.broker_account_name,
            'supervisor': config.supervisor_account_name,
            'worker': config.worker_account_name,
            'administrator': config.administrator_account_name,
            'socket_group': config.socket_group_name,
        },
        'public_key_reference': str(config.supervisor_public_key_path),
        'external_signer_policy': external_signer_policy(config),
        'required_journal_mount_options': list(REQUIRED_JOURNAL_MOUNT_OPTIONS),
        'disallowed_journal_filesystems': list(DISALLOWED_JOURNAL_FILESYSTEMS),
        'protected_paths_observed': False,
        'service_started': False,
    }


def run_inactive_release_preflight(
        config: DeploymentConfig, *, bundle_root: Path,
        transfer_manifest_path: Path, authorization_path: Path,
        trusted_authorization_sha256: str,
        trusted_authorization_decision: str, destination: Path) -> dict[str, Any]:
    """Only deployment entrypoint that may stage an inactive release."""
    if type(config) is not DeploymentConfig:
        raise TypeError('DeploymentConfig required')
    config.validate_structure()
    if config.activation_enabled:
        raise PermissionError('release staging requires inactive deployment')
    from .stage2_release_install import authorized_inactive_release_preflight
    return authorized_inactive_release_preflight(
        bundle_root=bundle_root,
        transfer_manifest_path=transfer_manifest_path,
        authorization_path=authorization_path,
        trusted_authorization_sha256=trusted_authorization_sha256,
        trusted_authorization_decision=trusted_authorization_decision,
        destination=destination,
    )


def external_signer_policy(config: DeploymentConfig) -> dict[str, Any]:
    config.validate_structure()
    return {
        'broker_private_key_access': False,
        'signer_runs_outside_broker_service': True,
        'private_key_provisioning': 'OWNER_CONTROLLED_UNRESOLVED',
        'public_key_path': str(config.supervisor_public_key_path),
        'public_key_encoding': 'LOWERCASE_HEX_RAW_ED25519_32_BYTES_NEWLINE',
        'public_key_owner': 'root',
        'public_key_group': 'root',
        'public_key_allowed_modes': ['0444', '0644'],
        'public_key_single_link_required': True,
        'key_change_requires_new_configuration_digest': True,
    }


def render_systemd_service(config: DeploymentConfig, *, active: bool = False) -> bytes:
    config.validate_structure()
    if (config.service_name is None or config.config_path is None
            or config.socket_path is None):
        raise PermissionError('fixed inactive service paths required')
    if type(active) is not bool or active and not config.activation_enabled:
        raise PermissionError('active service rendering requires approved activation configuration')
    if active:
        config.require_complete()
    elif config.activation_enabled:
        raise PermissionError('inactive service rendering requires inactive configuration')
    bootstrap = ("import sys; sys.path.insert(0," + repr(str(config.release_root))
                 + "); from tools.release_engineering.stage2_broker_service import main; "
                   "raise SystemExit(main())")
    argv = [str(config.python_path), '-I', '-B', '-c', bootstrap,
            '--config', str(config.config_path), '--systemd-socket']
    if active:
        argv += ['--activate', '--activation-digest', config.activation_digest]
    exec_start = ' '.join(_systemd_escape_argument(value) for value in argv)
    lines = [
        '[Unit]', ('Description=Vixana Stage 2 authenticated broker'
                   if active else
                   'Description=Vixana Stage 2 inactive authenticated broker'),
    ]
    if not active:
        lines.append('RefuseManualStart=yes')
    lines += [
        'After=local-fs.target',
        f'RequiresMountsFor={config.journal_mount_point}',
        f'ConditionPathIsMountPoint={config.journal_mount_point}',
        f'Requires={systemd_socket_unit_name(config)}',
        f'After={systemd_socket_unit_name(config)}', '', '[Service]', 'Type=simple',
        f'Sockets={systemd_socket_unit_name(config)}',
        f'User={config.broker_uid}', f'Group={config.broker_gid}',
        'SupplementaryGroups=',
        f'ExecStart={exec_start}', 'NoNewPrivileges=yes', 'PrivateNetwork=yes',
        'ProtectSystem=strict', 'ProtectHome=yes', 'ProtectControlGroups=yes',
        'ProtectKernelTunables=yes', 'ProtectKernelModules=yes',
        'ProtectKernelLogs=yes', 'ProtectClock=yes', 'ProtectHostname=yes',
        'PrivateDevices=yes', 'PrivateTmp=yes', 'ProtectProc=invisible',
        'ProcSubset=pid', 'RestrictNamespaces=yes', 'RestrictRealtime=yes',
        'RestrictSUIDSGID=yes', 'LockPersonality=yes',
        'MemoryDenyWriteExecute=yes', 'RemoveIPC=yes', 'DevicePolicy=closed',
        'RestrictAddressFamilies=AF_UNIX', 'IPAddressDeny=any', 'UMask=0077',
        'CapabilityBoundingSet=', 'AmbientCapabilities=',
        'SecureBits=noroot-locked',
        'SystemCallArchitectures=native',
        'SystemCallFilter=@system-service',
        'SystemCallFilter=~@module @mount @raw-io @reboot @swap',
        f'ReadWritePaths={config.run_parent}',
        f'ReadOnlyPaths={config.release_root} {config.config_path} '
        f'{config.supervisor_public_key_path}',
        'Restart=no', 'TimeoutStopSec=10s', '',
    ]
    return '\n'.join(lines).encode('utf-8')


def systemd_socket_unit_name(config: DeploymentConfig) -> str:
    config.validate_structure()
    if config.service_name is None:
        raise PermissionError('fixed service name required')
    return config.service_name[:-len('.service')] + '.socket'


def render_systemd_socket(config: DeploymentConfig, *, active: bool = False) -> bytes:
    """Render a socket-activation unit; the review form cannot be started."""
    config.validate_structure()
    if config.service_name is None or config.socket_path is None:
        raise PermissionError('fixed inactive socket paths required')
    if type(active) is not bool or active and not config.activation_enabled:
        raise PermissionError('active socket rendering requires approved activation configuration')
    if active:
        config.require_complete()
    elif config.activation_enabled:
        raise PermissionError('inactive socket rendering requires inactive configuration')
    lines = [
        '[Unit]', 'Description=Vixana Stage 2 authenticated broker socket',
    ]
    if not active:
        lines.append('RefuseManualStart=yes')
    lines.extend((
        '', '[Socket]', f'ListenStream={config.socket_path}',
        f'SocketUser={config.broker_account_name}',
        f'SocketGroup={config.socket_group_name}',
        'SocketMode=0660', 'DirectoryMode=0750', 'Accept=no',
        f'Service={config.service_name}', 'FileDescriptorName=stage2-broker',
        'RemoveOnStop=yes', '',
    ))
    if active:
        lines.extend(('[Install]', 'WantedBy=sockets.target', ''))
    return '\n'.join(lines).encode('utf-8')


def render_tmpfiles_config(config: DeploymentConfig) -> bytes:
    """Render reviewed runtime-directory metadata without creating it."""
    config.validate_structure()
    if config.journal_mount_point is None:
        raise PermissionError('fixed journal mount point required')
    lines = (
        f'd {CONFIG_ROOT} 0700 {config.broker_account_name} {config.broker_account_name} -',
        f'd {SOCKET_ROOT} 0750 {config.broker_account_name} {config.socket_group_name} -',
        f'd {config.journal_mount_point} 0700 {config.broker_account_name} '
        f'{config.broker_account_name} -',
        f'd {config.run_parent} 0700 {config.broker_account_name} '
        f'{config.broker_account_name} -',
        f'd {config.supervisor_inbox.parent} 0750 {config.broker_account_name} '
        f'{config.socket_group_name} -',
        f'd {config.supervisor_inbox} 0700 {config.supervisor_account_name} '
        f'{config.socket_group_name} -',
    )
    return ('\n'.join(lines) + '\n').encode('utf-8')


def tmpfiles_name(config: DeploymentConfig) -> str:
    config.require_complete()
    return config.service_name[:-len('.service')] + '.conf'


def _systemd_escape_argument(value: str) -> str:
    if type(value) is not str or not value or any(character in value for character in '\n\r\x00'):
        raise PermissionError('invalid systemd argument')
    escaped = value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%')
    return '"' + escaped + '"'


def load_deployment_config(path: Path) -> DeploymentConfig:
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise PermissionError('absolute deployment configuration path required')
    parent = path.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_gid != 0
            or stat.S_IMODE(parent.st_mode) != 0o700):
        raise PermissionError('deployment configuration parent metadata invalid')
    dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0)
                     | getattr(os, 'O_NOFOLLOW', 0))
    try:
        fd = os.open(path.name, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=dir_fd)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                    or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                    or not 0 < info.st_size <= MAX_CONFIG_BYTES):
                raise PermissionError('deployment configuration file metadata invalid')
            raw = _read_fd_bounded(fd, MAX_CONFIG_BYTES)
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)
    config = DeploymentConfig.from_bytes(raw)
    if config.config_path != path:
        raise PermissionError('configuration self-path mismatch')
    return config


@dataclass(frozen=True)
class NativeActiveDeploymentConfig:
    """The separately authorized Fedora-local activation record.

    The 45-field native installation record remains inactive-only.  This
    distinct schema adds an exact inactive-byte binding and operation.  Its
    activation digest commits to every other active field, avoiding a
    self-referential hash while binding the source, dependencies and folds.
    """

    _items: tuple[tuple[str, Any], ...]

    def __post_init__(self) -> None:
        if (type(self._items) is not tuple
                or any(type(row) is not tuple or len(row) != 2
                       or type(row[0]) is not str
                       or (type(row[1]) not in (str, int, bool, tuple, type(None)))
                       for row in self._items)):
            raise PermissionError('native active configuration representation invalid')
        value = self.to_mapping()
        if len(self._items) != len(value) or set(value) != NATIVE_ACTIVE_FIELDS:
            raise PermissionError('native active configuration fields invalid')
        self._validate(value)

    @classmethod
    def from_bytes(cls, raw: bytes) -> 'NativeActiveDeploymentConfig':
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_CONFIG_BYTES or not raw.endswith(b'\n'):
            raise PermissionError('bounded canonical native active configuration required')
        try:
            value = json.loads(raw[:-1].decode('utf-8'), object_pairs_hook=_unique,
                               parse_constant=lambda item: (_ for _ in ()).throw(ValueError(item)))
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise PermissionError('invalid native active configuration JSON') from exc
        if (type(value) is not dict or set(value) != NATIVE_ACTIVE_FIELDS
                or canonical_bytes(value) + b'\n' != raw):
            raise PermissionError('native active configuration fields or canonical bytes mismatch')
        cls._validate(value)
        return cls(tuple(sorted((key, tuple(item) if key == 'fold_plan_digests' else item)
                                for key, item in value.items())))

    @staticmethod
    def _validate(value: dict[str, Any]) -> None:
        fixed = {
            'schema': NATIVE_ACTIVE_SCHEMA,
            'authorization_operation': 'PARK_FROZEN_FOLD',
            'architecture_id': 'VIXANA_V6_STAGE2_NATIVE_FEDORA_1',
            'architecture_decision': 'APPROVE_STAGE2_NATIVE_FEDORA_ARCHITECTURE',
            'target_os_id': 'fedora', 'target_os_version_id': '44',
            'target_deployment_kind': 'native-host',
            'service_name': LOCAL_BROKER_SERVICE_NAME,
            'config_path': str(BROKER_CONFIG_PATH),
            'broker_uid': 0, 'broker_gid': 0,
            'socket_path': str(SOCKET_ROOT / 'local-broker.sock'),
            'supervisor_public_key_hex': None,
            'source_manifest_path': str(SOURCE_MANIFEST_PATH),
            'dependency_manifest_path': str(DEPENDENCY_MANIFEST_PATH),
            'release_root': str(PROTECTED_RELEASE_ROOT),
            'python_path': str(PROTECTED_PYTHON),
            'run_parent': str(PROTECTED_RUN_PARENT),
            'supervisor_inbox': str(PROTECTED_SUPERVISOR_INBOX),
            'broker_journal': str(PROTECTED_BROKER_JOURNAL),
            'broker_anchor': str(PROTECTED_BROKER_ANCHOR),
            'journal_root': str(JOURNAL_MOUNT_POINT),
            'journal_filesystem_policy': 'SAME_HOST_LOCAL_FILESYSTEM_ROOT_OWNED_0700',
            'selinux_broker_domain': 'system_u:system_r:vixana_stage2_broker_t:s0',
            'selinux_worker_domain': 'system_u:system_r:vixana_stage2_worker_t:s0',
            'activation_enabled': True,
            'broker_account_name': BROKER_ACCOUNT_NAME,
            'supervisor_account_name': SUPERVISOR_ACCOUNT_NAME,
            'worker_account_name': WORKER_ACCOUNT_NAME,
            'administrator_account_name': ADMINISTRATOR_ACCOUNT_NAME,
            'socket_group_name': SOCKET_GROUP_NAME,
            'supervisor_public_key_path': str(SUPERVISOR_PUBLIC_KEY_PATH),
        }
        if any(value.get(name) != expected or type(value.get(name)) is not type(expected)
               for name, expected in fixed.items()):
            raise PermissionError('native active fixed deployment identity mismatch')
        positive = ('supervisor_uid', 'supervisor_gid', 'worker_uid',
                    'worker_gid', 'owner_uid', 'socket_gid')
        if (any(type(value[name]) is not int or value[name] <= 0 for name in positive)
                or len({value['supervisor_uid'], value['worker_uid'], value['owner_uid']}) != 3
                or value['socket_gid'] != value['supervisor_gid']):
            raise PermissionError('native active account identities invalid')
        digests = ('inactive_config_sha256', 'source_manifest_sha256',
                   'dependency_lock_sha256', 'deployed_python_sha256',
                   'activation_digest', 'resource_policy_sha256',
                   'selinux_policy_sha256')
        if any(type(value[name]) is not str or _HEX64.fullmatch(value[name]) is None
               for name in digests):
            raise PermissionError('native active digest missing or malformed')
        folds = value['fold_plan_digests']
        if (type(folds) is not list or len(folds) != 3
                or any(type(item) is not str or _HEX64.fullmatch(item) is None for item in folds)
                or len(set(folds)) != 3):
            raise PermissionError('native active fold identities invalid')
        if (type(value['expected_filesystem_type']) is not str
                or re.fullmatch(r'[A-Za-z0-9_.+-]{1,32}', value['expected_filesystem_type']) is None
                or value['expected_filesystem_type'] in DISALLOWED_JOURNAL_FILESYSTEMS):
            raise PermissionError('native active filesystem identity invalid')
        unsigned = dict(value)
        activation_digest = unsigned.pop('activation_digest')
        if activation_digest != canonical_digest(unsigned):
            raise PermissionError('native active activation identity mismatch')

    def to_mapping(self) -> dict[str, Any]:
        return {key: list(value) if key == 'fold_plan_digests' else value
                for key, value in self._items}

    def to_bytes(self) -> bytes:
        return canonical_bytes(self.to_mapping()) + b'\n'

    def __getattr__(self, name: str) -> Any:
        if name in NATIVE_ACTIVE_FIELDS:
            value = dict(self._items)[name]
            if name == 'fold_plan_digests':
                return tuple(value)
            if name in ('broker_journal', 'broker_anchor'):
                return Path(value)
            return value
        raise AttributeError(name)

    def local_policy(self) -> FrozenBrokerPolicy:
        value = self.to_mapping()
        policy = FrozenBrokerPolicy(
            value['supervisor_uid'], value['supervisor_gid'], value['worker_uid'],
            value['worker_gid'], value['owner_uid'], None,
            value['source_manifest_sha256'], value['dependency_lock_sha256'],
            value['deployed_python_sha256'], value['activation_digest'],
            tuple(value['fold_plan_digests']), PROTECTED_RELEASE_ROOT,
            PROTECTED_PYTHON, PROTECTED_RUN_PARENT, PROTECTED_SUPERVISOR_INBOX,
            PROTECTED_BROKER_JOURNAL, enabled=True,
            authorization_mode='LOCAL_ROOT_POLICY_PEER')
        policy.validate()
        return policy


def load_native_active_config(path: Path) -> NativeActiveDeploymentConfig:
    """Read only exact root-owned active bytes through the protected directory."""
    if Path(path) != BROKER_CONFIG_PATH:
        raise PermissionError('fixed native active configuration path required')
    parent = path.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_gid != 0
            or stat.S_IMODE(parent.st_mode) != 0o700):
        raise PermissionError('native active configuration parent metadata invalid')
    dir_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                    or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                    or not 0 < info.st_size <= MAX_CONFIG_BYTES):
                raise PermissionError('native active configuration metadata invalid')
            raw = _read_fd_bounded(fd, MAX_CONFIG_BYTES)
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)
    return NativeActiveDeploymentConfig.from_bytes(raw)


def _native_root_file_bytes(path: Path, *, limit: int = 2 * 1024 * 1024) -> bytes:
    """Read a bounded root-controlled regular file without following a link."""
    if not path.is_absolute() or '..' in path.parts or path == Path('/'):
        raise PermissionError('native installed file path invalid')
    current = Path('/')
    for component in path.parts[1:-1]:
        current /= component
        info = current.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) & 0o022):
            raise PermissionError('native installed file parent is mutable or unsafe')
    dir_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                    or info.st_gid != 0 or info.st_nlink != 1
                    or stat.S_IMODE(info.st_mode) & 0o022
                    or not 0 <= info.st_size <= limit):
                raise PermissionError('native installed file metadata invalid')
            raw = _read_fd_bounded(fd, limit)
            if len(raw) != info.st_size:
                raise PermissionError('native installed file changed during read')
            return raw
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)


def _native_selinux_type(path: Path) -> str:
    try:
        label = os.getxattr(path, 'security.selinux', follow_symlinks=False)
        parts = label.rstrip(b'\x00').decode('ascii').split(':')
    except (OSError, UnicodeError) as exc:
        raise PermissionError('native SELinux label unreadable') from exc
    if len(parts) != 4:
        raise PermissionError('native SELinux label malformed')
    return parts[2]


def _native_distribution_exact(name: str, version: str) -> bool:
    """Verify installed wheel RECORD SHA-256 entries, not just versions."""
    if (type(name) is not str or re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', name) is None
            or type(version) is not str or not version):
        raise PermissionError('invalid native dependency identity')
    try:
        distribution = importlib.metadata.distribution(name)
    except importlib.metadata.PackageNotFoundError as exc:
        raise PermissionError('native dependency distribution missing') from exc
    if distribution.version != version or not distribution.files:
        return False
    prefix = Path(sys.prefix)
    if prefix != Path('/opt/vixana-stage2/venv'):
        return False
    checked = 0
    for member in distribution.files:
        target = Path(distribution.locate_file(member))
        if (not target.is_absolute() or '..' in target.parts
                or not target.is_relative_to(prefix)):
            return False
        # CPython's Fedora venv uses one fixed root-owned lib64 -> lib alias.
        # Resolve only this reviewed alias; every other link still fails in
        # _native_root_file_bytes.
        alias = prefix / 'lib64'
        if target.is_relative_to(alias):
            info = alias.lstat()
            if (not stat.S_ISLNK(info.st_mode) or info.st_uid != 0
                    or info.st_gid != 0 or os.readlink(alias) != 'lib'):
                return False
            target = prefix / 'lib' / target.relative_to(alias)
        if member.hash is None:
            if target.name != 'RECORD':
                return False
            continue
        if member.hash.mode != 'sha256':
            return False
        raw = _native_root_file_bytes(target, limit=128 * 1024 * 1024)
        digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b'=').decode()
        if digest != member.hash.value or (member.size is not None and len(raw) != member.size):
            return False
        checked += 1
    return checked > 0


def run_native_active_preflight(config: NativeActiveDeploymentConfig, *,
                                authorized: bool = False) -> dict[str, Any]:
    """Verify installed Fedora bytes before opening authorization or journal.

    This does not read, initialize or create protected authority.  The live
    broker must call it before the local authorization loader.
    """
    if authorized is not True or type(config) is not NativeActiveDeploymentConfig:
        raise PermissionError('authorized exact native active preflight required')
    NativeActiveDeploymentConfig._validate(config.to_mapping())
    manifest_raw = _native_root_file_bytes(SOURCE_MANIFEST_PATH)
    try:
        manifest = json.loads(manifest_raw)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PermissionError('installed native source manifest malformed') from exc
    if (type(manifest) is not dict or canonical_bytes(manifest) + b'\n' != manifest_raw
            or manifest.get('schema') != 'vixana.stage2.native-installation-manifest/3'
            or manifest.get('worker_payload_installed') is not False
            or manifest.get('physical_fit_authority') != 0):
        raise PermissionError('installed native source manifest contract invalid')
    manifest_content = dict(manifest)
    content_digest = manifest_content.pop('content_sha256', None)
    rows = manifest.get('runtime_sources')
    if (content_digest != canonical_digest(manifest_content)
            or type(rows) is not list or len(rows) != len(NATIVE_RUNTIME_PATHS)
            or tuple(row.get('path') for row in rows if type(row) is dict)
            != NATIVE_RUNTIME_PATHS
            or manifest.get('runtime_import_closure') != list(NATIVE_RUNTIME_PATHS)):
        raise PermissionError('installed native runtime inventory invalid')
    runtime_exact = True
    for row in rows:
        relative = row['path']
        if (type(relative) is not str or PurePosixPath(relative).as_posix() != relative
                or '..' in PurePosixPath(relative).parts
                or type(row.get('sha256')) is not str
                or _HEX64.fullmatch(row['sha256']) is None
                or type(row.get('bytes')) is not int or row['bytes'] < 0):
            raise PermissionError('installed native runtime member invalid')
        raw = _native_root_file_bytes(PROTECTED_RELEASE_ROOT / relative)
        runtime_exact &= (len(raw) == row['bytes']
                          and hashlib.sha256(raw).hexdigest() == row['sha256']
                          and _native_selinux_type(PROTECTED_RELEASE_ROOT / relative)
                          == 'vixana_stage2_release_t')
    dependency_raw = _native_root_file_bytes(DEPENDENCY_MANIFEST_PATH)
    lock_raw = _native_root_file_bytes(
        PROTECTED_RELEASE_ROOT / 'manifests/requirements-r21-selected-lock.txt')
    try:
        dependencies = json.loads(dependency_raw)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PermissionError('installed dependency manifest malformed') from exc
    wheels = dependencies.get('wheels') if type(dependencies) is dict else None
    if (dependencies.get('schema') != 'vixana.r21.selected-entrypoint-wheels/1'
            or dependencies.get('complete_inventory') is not True
            or dependencies.get('wheel_count') != 15
            or type(wheels) is not dict or len(wheels) != 15):
        raise PermissionError('installed dependency inventory invalid')
    versions_exact = all(
        type(row) is dict and _native_distribution_exact(name, row.get('version'))
        for name, row in wheels.items())
    deployment_rows = manifest.get('deployment_members')
    if type(deployment_rows) is not list:
        raise PermissionError('installed native deployment inventory invalid')
    policy_rows = {row['path']: row['sha256'] for row in deployment_rows
                   if type(row) is dict and type(row.get('path')) is str
                   and row['path'].startswith('deploy/selinux/')}
    expected_units = {
        'deploy/systemd/vixana-stage2-local-broker.service':
            (LOCAL_BROKER_SERVICE_PATH, LOCAL_BROKER_SERVICE_SHA256),
        'deploy/systemd/vixana-stage2-local-broker.socket':
            (LOCAL_BROKER_SOCKET_UNIT_PATH, LOCAL_BROKER_SOCKET_SHA256),
        'deploy/tmpfiles/vixana-stage2-local-broker.conf':
            (LOCAL_BROKER_TMPFILES_PATH, LOCAL_BROKER_TMPFILES_SHA256),
    }
    deployment_by_path = {row['path']: row for row in deployment_rows
                          if type(row) is dict and type(row.get('path')) is str}
    dependency_manifest_exact = (
        deployment_by_path.get('deploy/stage2/r21-wheel-manifest.json', {}).get('sha256')
        == hashlib.sha256(dependency_raw).hexdigest())
    dependency_lock_exact = (
        deployment_by_path.get('deploy/stage2/requirements-r21-selected-lock.txt', {}).get('sha256')
        == hashlib.sha256(lock_raw).hexdigest())
    installed_policy = {
        'deploy/selinux/vixana_stage2.te':
            PROTECTED_RELEASE_ROOT / 'policy/vixana_stage2.te',
        'deploy/selinux/vixana_stage2.fc':
            PROTECTED_RELEASE_ROOT / 'policy/vixana_stage2.fc',
    }
    policy_exact = all(
        policy_rows.get(source) == hashlib.sha256(_native_root_file_bytes(path)).hexdigest()
        for source, path in installed_policy.items())
    unit_exact = all(
        deployment_by_path.get(source, {}).get('sha256') == digest
        and hashlib.sha256(_native_root_file_bytes(path, limit=1024 * 1024)).hexdigest()
        == digest for source, (path, digest) in expected_units.items())
    checks = {
        'source_manifest': hashlib.sha256(manifest_raw).hexdigest()
            == config.source_manifest_sha256,
        'runtime_21': runtime_exact,
        'dependency_lock': dependency_lock_exact
            and hashlib.sha256(lock_raw).hexdigest() == config.dependency_lock_sha256,
        'dependencies_15': versions_exact and dependency_manifest_exact,
        'interpreter': _bounded_regular_sha256(PROTECTED_PYTHON)
            == config.deployed_python_sha256,
        'local_units': unit_exact,
        'selinux_policy': policy_exact and canonical_digest(policy_rows)
            == config.selinux_policy_sha256,
        'selinux_enforcing': Path('/sys/fs/selinux/enforce').read_text().strip() == '1',
        'broker_domain': Path('/proc/self/attr/current').read_text().strip()
            == config.selinux_broker_domain,
        'selinux_labels': all(
            _native_selinux_type(path) == expected for path, expected in (
                (BROKER_CONFIG_PATH, 'vixana_stage2_config_t'),
                (PROTECTED_RELEASE_ROOT, 'vixana_stage2_release_t'),
                (SOURCE_MANIFEST_PATH, 'vixana_stage2_release_t'),
                (DEPENDENCY_MANIFEST_PATH, 'vixana_stage2_release_t'),
                (PROTECTED_RELEASE_ROOT / 'manifests/requirements-r21-selected-lock.txt',
                 'vixana_stage2_release_t'),
                (PROTECTED_RELEASE_ROOT / 'policy/vixana_stage2.te',
                 'vixana_stage2_release_t'),
                (PROTECTED_RELEASE_ROOT / 'policy/vixana_stage2.fc',
                 'vixana_stage2_release_t'),
                (JOURNAL_MOUNT_POINT, 'vixana_stage2_journal_t'),
                (PROTECTED_RUN_PARENT, 'vixana_stage2_journal_t'),
                (JOURNAL_MOUNT_POINT / 'authorization', 'vixana_stage2_journal_t'),
                (SOCKET_ROOT, 'vixana_stage2_runtime_t'),
                (LOCAL_BROKER_SERVICE_PATH, 'systemd_unit_file_t'),
                (LOCAL_BROKER_SOCKET_UNIT_PATH, 'systemd_unit_file_t'))),
        'fedora_44': _read_os_release() == {'ID': 'fedora', 'VERSION_ID': '44'},
        'root_broker': os.geteuid() == 0 and os.getegid() == 0,
        'systemd': Path('/run/systemd/system').is_dir(),
        'cgroup_v2': Path('/sys/fs/cgroup/cgroup.controllers').is_file(),
        'peercred': hasattr(socket, 'SO_PEERCRED'),
        'historical_key_absent': _path_absent(SUPERVISOR_PUBLIC_KEY_PATH),
        'fragment_path': _systemd_fragment_path(LOCAL_BROKER_SERVICE_NAME)
            == str(LOCAL_BROKER_SERVICE_PATH),
        'socket_fragment_path': _systemd_fragment_path(LOCAL_BROKER_SOCKET_NAME)
            == str(LOCAL_BROKER_SOCKET_UNIT_PATH),
    }
    mount = _mount_observation(PROTECTED_RUN_PARENT)
    journal_root = JOURNAL_MOUNT_POINT.lstat()
    run_parent = PROTECTED_RUN_PARENT.lstat()
    checks['journal_root'] = (stat.S_ISDIR(journal_root.st_mode)
                              and journal_root.st_uid == journal_root.st_gid == 0
                              and not stat.S_IMODE(journal_root.st_mode) & 0o007)
    checks['journal_parent'] = (stat.S_ISDIR(run_parent.st_mode)
                                and run_parent.st_uid == run_parent.st_gid == 0
                                and stat.S_IMODE(run_parent.st_mode) == 0o700)
    ledger_root = (JOURNAL_MOUNT_POINT / 'authorization').lstat()
    checks['ledger_root_metadata'] = (
        stat.S_ISDIR(ledger_root.st_mode)
        and ledger_root.st_uid == ledger_root.st_gid == 0
        and stat.S_IMODE(ledger_root.st_mode) == 0o700)
    checks['journal_files_metadata'] = _journal_pair_metadata(config)
    checks['native_filesystem'] = (mount['filesystem_type']
                                   == config.expected_filesystem_type
                                   and mount['filesystem_type']
                                   not in DISALLOWED_JOURNAL_FILESYSTEMS)
    socket_parent = LOCAL_BROKER_SOCKET_UNIT_PATH.parent.lstat()
    checks['unit_parent'] = (stat.S_ISDIR(socket_parent.st_mode)
                             and socket_parent.st_uid == 0
                             and not stat.S_IMODE(socket_parent.st_mode) & 0o022)
    local_socket_parent = SOCKET_ROOT.lstat()
    checks['local_socket_parent'] = (
        stat.S_ISDIR(local_socket_parent.st_mode)
        and local_socket_parent.st_uid == 0
        and local_socket_parent.st_gid == config.socket_gid
        and stat.S_IMODE(local_socket_parent.st_mode) == 0o750)
    security = _process_security_observation()
    checks['process_hardening'] = all(security.get(name) is True for name in (
        'effective_capabilities_zero', 'bounding_capabilities_zero',
        'no_new_privileges', 'seccomp_filter'))
    return {
        'schema': NATIVE_ACTIVE_PREFLIGHT_SCHEMA,
        'status': 'PASS' if all(checks.values()) else 'REFUSED',
        'checks': checks,
        'protected_authorization_accessed': False,
        'protected_journal_contents_read': False,
        'worker_launched': False,
    }


def run_live_preflight(config: DeploymentConfig, *, service_unit: bytes | None,
                       socket_unit: bytes | None,
                       authorized: bool = False,
                       local_candidate: bool = False) -> dict[str, Any]:
    """Inspect only explicit deployment paths after separate authorization."""
    if authorized is not True:
        raise PermissionError('live deployment preflight is not authorized')
    if local_candidate:
        config.require_complete(local_candidate=True)
        observations = collect_live_observations(config, local_candidate=True)
        return evaluate_local_live_preflight(config, observations=observations)
    config.require_complete()
    if type(service_unit) is not bytes or type(socket_unit) is not bytes:
        raise PermissionError('historical live preflight requires rendered unit bytes')
    observations = collect_live_observations(config)
    return evaluate_live_preflight(config, service_unit=service_unit,
                                   socket_unit=socket_unit,
                                   observations=observations)


def collect_live_observations(config: DeploymentConfig, *,
                              local_candidate: bool = False) -> dict[str, Any]:
    """Perform the read-only host inspection used only by authorized preflight."""
    config.require_complete(local_candidate=local_candidate)
    observations: dict[str, Any] = {
        'linux': sys.platform.startswith('linux'),
        'af_unix': hasattr(socket, 'AF_UNIX'),
        'so_peercred': hasattr(socket, 'SO_PEERCRED'),
        'systemd': Path('/run/systemd/system').is_dir(),
        'systemd_run': Path('/usr/bin/systemd-run').is_file(),
        'cgroup_v2': Path('/sys/fs/cgroup/cgroup.controllers').is_file(),
        'broker_identity': os.geteuid() == config.broker_uid and os.getegid() == config.broker_gid,
        'os_release': _read_os_release(),
        'virtualization': _detect_virtualization(),
    }
    observations.update(_process_security_observation())
    for label, path, expected in (
        ('source_manifest', config.source_manifest_path, config.source_manifest_sha256),
        ('dependency_manifest', config.dependency_manifest_path, config.dependency_lock_sha256),
        ('python', config.python_path, config.deployed_python_sha256),
    ):
        observed = _bounded_regular_sha256(path)
        observations[label + '_sha256'] = observed
    parent = config.run_parent.lstat()
    observations['journal_parent_metadata'] = (
        stat.S_ISDIR(parent.st_mode) and parent.st_uid == 0 and parent.st_gid == 0
        and stat.S_IMODE(parent.st_mode) == 0o700)
    mount_point = config.journal_mount_point.lstat()
    observations['journal_mount_metadata'] = (
        stat.S_ISDIR(mount_point.st_mode) and mount_point.st_uid == 0
        and mount_point.st_gid == 0 and stat.S_IMODE(mount_point.st_mode) == 0o700)
    socket_parent = config.socket_path.parent.lstat()
    observations['socket_parent_metadata'] = (
        stat.S_ISDIR(socket_parent.st_mode) and socket_parent.st_uid == 0
        and socket_parent.st_gid == config.socket_gid
        and stat.S_IMODE(socket_parent.st_mode) == 0o750)
    observations['journal_files_metadata'] = _journal_pair_metadata(config)
    observations['journal_mount'] = _mount_observation(config.run_parent)
    if local_candidate:
        observations['supervisor_public_key_absent'] = _path_absent(
            config.supervisor_public_key_path)
        observations['activation_enabled'] = config.activation_enabled
        observations['activation_digest'] = config.activation_digest
        observations['installed_service_unit_sha256'] = _bounded_regular_sha256(
            LOCAL_BROKER_SERVICE_PATH, limit=1024 * 1024)
        observations['installed_socket_unit_sha256'] = _bounded_regular_sha256(
            LOCAL_BROKER_SOCKET_UNIT_PATH, limit=1024 * 1024)
        observations['installed_tmpfiles_sha256'] = _bounded_regular_sha256(
            LOCAL_BROKER_TMPFILES_PATH, limit=1024 * 1024)
        observations['systemd_fragment_path'] = _systemd_fragment_path(
            LOCAL_BROKER_SERVICE_NAME)
        observations['systemd_socket_fragment_path'] = _systemd_fragment_path(
            LOCAL_BROKER_SOCKET_NAME)
        return observations
    public_key_hex, public_key_metadata = _read_public_key(config.supervisor_public_key_path)
    observations['public_key_hex'] = public_key_hex
    observations['public_key_file_metadata'] = public_key_metadata
    unit_path = SYSTEMD_ROOT / config.service_name
    observations['installed_service_unit_sha256'] = _bounded_regular_sha256(
        unit_path, limit=1024 * 1024)
    socket_path = SYSTEMD_ROOT / systemd_socket_unit_name(config)
    observations['installed_socket_unit_sha256'] = _bounded_regular_sha256(
        socket_path, limit=1024 * 1024)
    observations['installed_tmpfiles_sha256'] = _bounded_regular_sha256(
        TMPFILES_ROOT / tmpfiles_name(config), limit=1024 * 1024)
    observations['systemd_fragment_path'] = _systemd_fragment_path(config.service_name)
    observations['systemd_socket_fragment_path'] = _systemd_fragment_path(
        systemd_socket_unit_name(config))
    return observations


def evaluate_local_live_preflight(config: DeploymentConfig, *,
                                  observations: dict[str, Any]) -> dict[str, Any]:
    """Evaluate the keyless candidate against exact installed-byte identities."""
    config.require_complete(local_candidate=True)
    if config.supervisor_public_key_hex is not None:
        raise PermissionError('local candidate configuration carries a historical public key')
    if type(observations) is not dict or set(observations) != _LOCAL_LIVE_OBSERVATION_FIELDS:
        raise PermissionError('local live preflight observation fields missing or unexpected')
    checks = {
        name: observations[name] is True for name in (
            'linux', 'af_unix', 'so_peercred', 'systemd', 'systemd_run',
            'cgroup_v2', 'broker_identity', 'journal_parent_metadata',
            'socket_parent_metadata', 'journal_files_metadata',
            'journal_mount_metadata', 'effective_capabilities_zero',
            'bounding_capabilities_zero', 'no_new_privileges', 'seccomp_filter',
            'supervisor_public_key_absent', 'activation_enabled')
    }
    checks.update({
        'source_manifest_identity': (
            observations['source_manifest_sha256'] == config.source_manifest_sha256),
        'dependency_manifest_identity': (
            observations['dependency_manifest_sha256'] == config.dependency_lock_sha256),
        'python_identity': observations['python_sha256'] == config.deployed_python_sha256,
        'activation_identity': observations['activation_digest'] == config.activation_digest,
        'installed_local_service_unit': (
            observations['installed_service_unit_sha256'] == LOCAL_BROKER_SERVICE_SHA256),
        'installed_local_socket_unit': (
            observations['installed_socket_unit_sha256'] == LOCAL_BROKER_SOCKET_SHA256),
        'installed_local_tmpfiles': (
            observations['installed_tmpfiles_sha256'] == LOCAL_BROKER_TMPFILES_SHA256),
        'systemd_fragment_path': (
            observations['systemd_fragment_path'] == str(LOCAL_BROKER_SERVICE_PATH)),
        'systemd_socket_fragment_path': (
            observations['systemd_socket_fragment_path'] == str(LOCAL_BROKER_SOCKET_UNIT_PATH)),
    })
    mount = observations['journal_mount']
    if type(mount) is not dict or set(mount) != {
            'mount_point', 'filesystem_type', 'options', 'options_sha256'}:
        raise PermissionError('malformed local journal mount observation')
    checks['journal_mount'] = (
        mount['mount_point'] == str(config.journal_mount_point)
        and mount['filesystem_type'] == config.expected_filesystem_type
        and _journal_filesystem_allowed(mount['filesystem_type'])
        and type(mount['options']) is list
        and all(type(value) is str for value in mount['options'])
        and set(REQUIRED_JOURNAL_MOUNT_OPTIONS).issubset(mount['options'])
        and mount['options_sha256'] == config.expected_mount_options_sha256)
    status = 'PASS' if all(checks.values()) else 'REFUSED'
    return {
        'schema': LOCAL_PREFLIGHT_SCHEMA, 'status': status, 'checks': checks,
        'observations': observations, 'service_unit_sha256': LOCAL_BROKER_SERVICE_SHA256,
        'socket_unit_sha256': LOCAL_BROKER_SOCKET_SHA256,
        'protected_journal_contents_read': False, 'service_started': False,
    }


def evaluate_live_preflight(config: DeploymentConfig, *, service_unit: bytes,
                            socket_unit: bytes,
                            observations: dict[str, Any]) -> dict[str, Any]:
    """Pure evaluation for inert tests and later authorized host observations."""
    config.require_complete()
    expected_unit = render_systemd_service(config, active=config.activation_enabled)
    expected_socket = render_systemd_socket(config, active=config.activation_enabled)
    if (type(service_unit) is not bytes or service_unit != expected_unit
            or type(socket_unit) is not bytes or socket_unit != expected_socket):
        raise PermissionError('systemd configuration differs from rendered contract')
    if type(observations) is not dict or set(observations) != _LIVE_OBSERVATION_FIELDS:
        raise PermissionError('live preflight observation fields missing or unexpected')
    checks = {
        name: observations[name] is True for name in (
            'linux', 'af_unix', 'so_peercred', 'systemd', 'systemd_run',
            'cgroup_v2', 'broker_identity', 'journal_parent_metadata',
            'socket_parent_metadata', 'journal_files_metadata',
            'journal_mount_metadata',
            'effective_capabilities_zero', 'bounding_capabilities_zero',
            'no_new_privileges', 'seccomp_filter')
    }
    checks.update({
        'source_manifest_identity': observations['source_manifest_sha256'] == config.source_manifest_sha256,
        'dependency_manifest_identity': observations['dependency_manifest_sha256'] == config.dependency_lock_sha256,
        'python_identity': observations['python_sha256'] == config.deployed_python_sha256,
        'installed_service_unit': (
            observations['installed_service_unit_sha256']
            == hashlib.sha256(expected_unit).hexdigest()),
        'installed_socket_unit': (
            observations['installed_socket_unit_sha256']
            == hashlib.sha256(expected_socket).hexdigest()),
        'installed_tmpfiles': (
            observations['installed_tmpfiles_sha256']
            == hashlib.sha256(render_tmpfiles_config(config)).hexdigest()),
        'systemd_fragment_path': (
            observations['systemd_fragment_path']
            == str(SYSTEMD_ROOT / config.service_name)),
        'systemd_socket_fragment_path': (
            observations['systemd_socket_fragment_path']
            == str(SYSTEMD_ROOT / systemd_socket_unit_name(config))),
        'ubuntu_24_04': observations['os_release'] == {
            'ID': TARGET_OS_ID, 'VERSION_ID': TARGET_OS_VERSION_ID},
        'virtual_machine_detected': (
            type(observations['virtualization']) is str
            and observations['virtualization'] not in ('', 'none')),
        'public_key_file_metadata': observations['public_key_file_metadata'] is True,
        'public_key_identity': observations['public_key_hex'] == config.supervisor_public_key_hex,
    })
    mount = observations['journal_mount']
    if type(mount) is not dict or set(mount) != {
            'mount_point', 'filesystem_type', 'options', 'options_sha256'}:
        raise PermissionError('malformed journal mount observation')
    checks['journal_mount'] = (
        mount['mount_point'] == str(config.journal_mount_point)
        and mount['filesystem_type'] == config.expected_filesystem_type
        and _journal_filesystem_allowed(mount['filesystem_type'])
        and type(mount['options']) is list
        and all(type(value) is str for value in mount['options'])
        and set(REQUIRED_JOURNAL_MOUNT_OPTIONS).issubset(mount['options'])
        and mount['options_sha256'] == config.expected_mount_options_sha256)
    status = 'PASS' if all(checks.values()) else 'REFUSED'
    return {
        'schema': PREFLIGHT_SCHEMA, 'status': status, 'checks': checks,
        'observations': observations,
        'service_unit_sha256': hashlib.sha256(service_unit).hexdigest(),
        'socket_unit_sha256': hashlib.sha256(socket_unit).hexdigest(),
        'protected_journal_contents_read': False, 'service_started': False,
    }


def _bounded_regular_sha256(path: Path, *, limit: int = 256 * 1024 * 1024) -> str:
    parent = path.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0
            or stat.S_IMODE(parent.st_mode) & 0o022):
        raise PermissionError('deployment identity parent metadata invalid')
    dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0)
                     | getattr(os, 'O_NOFOLLOW', 0))
    try:
        fd = os.open(path.name, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=dir_fd)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_gid != 0
                    or stat.S_IMODE(info.st_mode) & 0o022 or info.st_nlink != 1
                    or info.st_size <= 0 or info.st_size > limit):
                raise PermissionError('deployment identity file metadata or size invalid')
            digest = hashlib.sha256()
            while True:
                block = os.read(fd, 65_536)
                if not block:
                    return digest.hexdigest()
                digest.update(block)
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)


def _read_fd_bounded(fd: int, limit: int) -> bytes:
    result = bytearray()
    while True:
        block = os.read(fd, min(65_536, limit + 1 - len(result)))
        if not block:
            return bytes(result)
        result.extend(block)
        if len(result) > limit:
            raise PermissionError('bounded file read exceeded')


def _journal_pair_metadata(config: DeploymentConfig) -> bool:
    results = []
    for path in (config.broker_journal, config.broker_anchor):
        try:
            info = path.lstat()
        except FileNotFoundError:
            results.append(None)
            continue
        results.append(
            stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_gid == 0
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)
    return results in ([None, None], [True, True])


def _systemd_fragment_path(service_name: str) -> str:
    result = subprocess.run(
        ['/usr/bin/systemctl', 'show', '--property=FragmentPath', '--value', '--',
         service_name], check=False, capture_output=True, timeout=10)
    if result.returncode != 0 or len(result.stdout) > 4096:
        raise PermissionError('systemd service fragment lookup failed')
    try:
        value = result.stdout.decode('utf-8').strip()
    except UnicodeError as exc:
        raise PermissionError('invalid systemd service fragment path') from exc
    path = Path(value)
    if (not value or not path.is_absolute() or '..' in path.parts
            or path != Path('/etc/systemd/system') / service_name):
        raise PermissionError('systemd service fragment differs from reviewed path')
    return value


def _read_os_release() -> dict[str, str]:
    raw = Path('/etc/os-release').read_bytes()
    if not 0 < len(raw) <= 65_536:
        raise PermissionError('os-release exceeds bound')
    values = {}
    for line in raw.decode('utf-8').splitlines():
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        if key in ('ID', 'VERSION_ID'):
            values[key] = value.strip().strip('"')
    if set(values) != {'ID', 'VERSION_ID'}:
        raise PermissionError('os-release identity is incomplete')
    return values


def _read_public_key(path: Path) -> tuple[str, bool]:
    parent = path.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_gid != 0
            or stat.S_IMODE(parent.st_mode) != 0o700):
        raise PermissionError('public-key parent metadata invalid')
    dir_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        try:
            info = os.fstat(fd)
            metadata = (stat.S_ISREG(info.st_mode) and info.st_uid == 0
                        and info.st_gid == 0 and info.st_nlink == 1
                        and stat.S_IMODE(info.st_mode) in (0o444, 0o644)
                        and info.st_size == 65)
            raw = _read_fd_bounded(fd, 65)
        finally:
            os.close(fd)
    finally:
        os.close(dir_fd)
    if not metadata or re.fullmatch(rb'[0-9a-f]{64}\n', raw) is None:
        raise PermissionError('pinned public-key file invalid')
    return raw[:-1].decode('ascii'), True


def _path_absent(path: Path) -> bool:
    """Return true only when the fixed path has no directory entry."""
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    except OSError as exc:
        raise PermissionError('fixed path absence could not be verified') from exc
    return False


def _process_security_observation() -> dict[str, bool]:
    raw = Path('/proc/self/status').read_bytes()
    if not 0 < len(raw) <= 1024 * 1024:
        raise PermissionError('process status exceeds bound')
    values = {}
    for line in raw.decode('ascii').splitlines():
        name, separator, value = line.partition(':')
        if separator and name in ('CapEff', 'CapBnd', 'NoNewPrivs', 'Seccomp'):
            values[name] = value.strip()
    if set(values) != {'CapEff', 'CapBnd', 'NoNewPrivs', 'Seccomp'}:
        raise PermissionError('process security status is incomplete')
    if (re.fullmatch(r'[0-9A-Fa-f]+', values['CapEff']) is None
            or re.fullmatch(r'[0-9A-Fa-f]+', values['CapBnd']) is None
            or values['NoNewPrivs'] not in ('0', '1')
            or values['Seccomp'] not in ('0', '1', '2')):
        raise PermissionError('process security status is malformed')
    return {
        'effective_capabilities_zero': int(values['CapEff'], 16) == 0,
        'bounding_capabilities_zero': int(values['CapBnd'], 16) == 0,
        'no_new_privileges': values['NoNewPrivs'] == '1',
        'seccomp_filter': values['Seccomp'] == '2',
    }


def _journal_filesystem_allowed(value: Any) -> bool:
    return (type(value) is str and value not in DISALLOWED_JOURNAL_FILESYSTEMS
            and not value.startswith('fuse.'))


def _detect_virtualization() -> str:
    result = subprocess.run(
        ['/usr/bin/systemd-detect-virt', '--vm'], check=False,
        capture_output=True, timeout=10)
    if result.returncode not in (0, 1) or len(result.stdout) > 4096:
        raise PermissionError('virtualization detection failed')
    try:
        value = result.stdout.decode('utf-8').strip()
    except UnicodeError as exc:
        raise PermissionError('invalid virtualization identity') from exc
    if not value or re.fullmatch(r'[a-z0-9_.+-]{1,64}', value) is None:
        raise PermissionError('malformed virtualization identity')
    return value


def _mount_observation(path: Path) -> dict[str, Any]:
    raw = Path('/proc/self/mountinfo').read_bytes()
    if len(raw) > 4 * 1024 * 1024:
        raise PermissionError('mount table exceeds bound')
    candidates = []
    for line in raw.decode('utf-8').splitlines():
        left, separator, right = line.partition(' - ')
        if not separator:
            raise PermissionError('malformed mount table')
        fields, after = left.split(), right.split()
        if len(fields) < 6 or len(after) < 3:
            raise PermissionError('malformed mount record')
        mount_point = Path(fields[4].replace('\\040', ' '))
        if path == mount_point or path.is_relative_to(mount_point):
            candidates.append((len(mount_point.parts), mount_point, after[0],
                               ','.join(sorted(set(fields[5].split(',') + after[2].split(','))))))
    if not candidates:
        raise PermissionError('journal mount not found')
    _depth, mount_point, filesystem_type, options = max(candidates, key=lambda item: item[0])
    option_values = options.split(',')
    return {'mount_point': str(mount_point), 'filesystem_type': filesystem_type,
            'options': option_values,
            'options_sha256': hashlib.sha256(options.encode('utf-8')).hexdigest()}
