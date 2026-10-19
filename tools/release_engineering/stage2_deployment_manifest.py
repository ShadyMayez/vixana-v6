"""Allowlisted, non-executable Stage 2 deployment identity manifest."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
from typing import Any

from backend.automl.v6.canonical import canonical_bytes, canonical_digest

from .stage2_deployment import (
    DISALLOWED_JOURNAL_FILESYSTEMS, REQUIRED_JOURNAL_MOUNT_OPTIONS,
    DeploymentConfig, external_signer_policy, offline_validate,
    render_systemd_service,
    render_systemd_socket, render_tmpfiles_config,
)


MANIFEST_SCHEMA = 'vixana.stage2.deployment-identity-manifest/3'
APPROVED_SOURCE_PATHS = (
    'tools/release_engineering/__init__.py',
    'tools/release_engineering/stage2_broker_adapter.py',
    'tools/release_engineering/stage2_broker_service.py',
    'tools/release_engineering/stage2_deployment.py',
    'tools/release_engineering/stage2_deployment_manifest.py',
    'tools/release_engineering/stage2_external_signer.py',
    'tools/release_engineering/stage2_journal.py',
    'tools/release_engineering/stage2_collector_custody.py',
    'tools/release_engineering/stage2_protocol.py',
    'tools/release_engineering/stage2_broker_plan.py',
    'tools/release_engineering/stage2_resource_profile.py',
    'backend/automl/v6/canonical.py',
    'backend/__init__.py',
    'backend/automl/__init__.py',
    'backend/automl/v6/__init__.py',
    'backend/automl/v6/authorization.py',
    'backend/automl/v6/contracts.py',
    'backend/automl/v6/lineage.py',
    'backend/automl/v6/metric_registry.py',
    'backend/automl/v6/policies.py',
    'docs/engineering/recovery/STAGE2_PRIORITY_A_OPTION_A_CONFIG.json',
)
REQUIRED_DEPENDENCIES = ('python', 'cryptography', 'rfc8785')
_HEX40 = re.compile(r'[0-9a-f]{40}\Z')
_HEX64 = re.compile(r'[0-9a-f]{64}\Z')
_OBSERVED_FIELDS = {
    'source_manifest_sha256', 'dependency_lock_sha256', 'python_sha256',
    'service_unit_sha256', 'socket_unit_sha256', 'tmpfiles_sha256',
    'mount_point', 'filesystem_type', 'mount_options_sha256',
    'os_id', 'os_version_id', 'deployment_kind', 'vm_identifier',
    'systemd_version', 'kernel_release', 'preflight_status',
    'public_key_sha256',
}


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(
        ['git', *args], cwd=repo, check=False, capture_output=True, timeout=15)
    if result.returncode != 0:
        raise PermissionError('Git identity command failed')
    return result.stdout


def _source_identities(repo: Path) -> list[dict[str, str]]:
    identities = []
    for relative in APPROVED_SOURCE_PATHS:
        if (relative.startswith('/') or '..' in Path(relative).parts
                or (not relative.endswith('.py')
                    and relative !=
                    'docs/engineering/recovery/STAGE2_PRIORITY_A_OPTION_A_CONFIG.json')):
            raise PermissionError('invalid approved deployment source path')
        committed = _git(repo, 'show', 'HEAD:' + relative)
        if len(committed) > 2 * 1024 * 1024:
            raise PermissionError('approved deployment source exceeds bound')
        working = (repo / relative).read_bytes()
        if working != committed:
            raise PermissionError('deployment source differs from committed bytes: ' + relative)
        blob = _git(repo, 'rev-parse', 'HEAD:' + relative).decode().strip()
        if _HEX40.fullmatch(blob) is None:
            raise PermissionError('invalid Git blob identity')
        identities.append({
            'path': relative, 'git_blob': blob,
            'sha256': hashlib.sha256(committed).hexdigest(),
        })
    return identities


def _observation_status(expected: Any, observed: Any) -> str:
    if observed is None:
        return 'UNVERIFIED'
    if expected is None:
        return 'UNVERIFIED'
    return 'PASS' if observed == expected else 'MISMATCH'


def generate_deployment_manifest(
        repo: Path, config: DeploymentConfig,
        *, observed: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bind committed allowlisted sources; never inspect a deployment host."""
    repo = Path(repo).resolve()
    if type(config) is not DeploymentConfig or not (repo / '.git').exists():
        raise TypeError('repository and DeploymentConfig required')
    validation = offline_validate(config)
    commit = _git(repo, 'rev-parse', 'HEAD').decode().strip()
    tree = _git(repo, 'rev-parse', 'HEAD^{tree}').decode().strip()
    if _HEX40.fullmatch(commit) is None or _HEX40.fullmatch(tree) is None:
        raise PermissionError('invalid repository commit or tree identity')
    if observed is not None:
        if type(observed) is not dict or set(observed) != _OBSERVED_FIELDS:
            raise PermissionError('observed deployment fields missing or unexpected')
        for name in ('source_manifest_sha256', 'dependency_lock_sha256', 'python_sha256',
                     'service_unit_sha256', 'socket_unit_sha256', 'tmpfiles_sha256',
                     'mount_options_sha256', 'public_key_sha256'):
            value = observed[name]
            if value is not None and (type(value) is not str or _HEX64.fullmatch(value) is None):
                raise PermissionError('malformed observed deployment digest')
        if observed['preflight_status'] not in ('PASS', 'REFUSED'):
            raise PermissionError('invalid observed preflight status')
        for name in ('os_id', 'os_version_id', 'deployment_kind', 'vm_identifier',
                     'systemd_version', 'kernel_release'):
            value = observed[name]
            if value is not None and (type(value) is not str or not value
                                      or len(value.encode('utf-8')) > 256):
                raise PermissionError('malformed observed runtime identity')
    values = {} if observed is None else observed
    service_unit_sha256 = None
    socket_unit_sha256 = None
    tmpfiles_sha256 = None
    if not config.activation_enabled or validation['ready_for_live_preflight']:
        service_unit_sha256 = hashlib.sha256(
            render_systemd_service(config, active=config.activation_enabled)).hexdigest()
        socket_unit_sha256 = hashlib.sha256(
            render_systemd_socket(config, active=config.activation_enabled)).hexdigest()
        tmpfiles_sha256 = hashlib.sha256(render_tmpfiles_config(config)).hexdigest()
    expected = {
        'source_manifest_sha256': config.source_manifest_sha256,
        'dependency_lock_sha256': config.dependency_lock_sha256,
        'python_sha256': config.deployed_python_sha256,
        'service_unit_sha256': service_unit_sha256,
        'socket_unit_sha256': socket_unit_sha256,
        'tmpfiles_sha256': tmpfiles_sha256,
        'mount_point': (None if config.journal_mount_point is None
                        else str(config.journal_mount_point)),
        'filesystem_type': config.expected_filesystem_type,
        'mount_options_sha256': config.expected_mount_options_sha256,
        'os_id': config.target_os_id,
        'os_version_id': config.target_os_version_id,
        'deployment_kind': config.target_deployment_kind,
        'vm_identifier': None,
        'systemd_version': None,
        'kernel_release': None,
        'public_key_sha256': (
            None if config.supervisor_public_key_hex is None else
            hashlib.sha256(bytes.fromhex(config.supervisor_public_key_hex)).hexdigest()),
    }
    measurements = {
        name: {
            'expected': expected[name], 'observed': values.get(name),
            'status': _observation_status(expected[name], values.get(name)),
        }
        for name in expected
    }
    return {
        'schema': MANIFEST_SCHEMA,
        'status': 'OFFLINE_IDENTITY_MANIFEST_NOT_EXECUTION_READY',
        'executable_proposal': False,
        'attempt_reserved': False,
        'git': {'commit': commit, 'tree': tree},
        'source_files': _source_identities(repo),
        'configuration': {
            'sha256': canonical_digest(config.to_mapping()),
            'offline_status': validation['status'],
            'unresolved_fields': validation['unresolved_fields'],
            'root_broker_explicitly_required': True,
            'option_a_status': config.option_a_status,
            'account_names': validation['approved_account_names'],
            'service_name': config.service_name,
            'socket_unit_name': (None if config.service_name is None else
                                 config.service_name.removesuffix('.service') + '.socket'),
            'config_path': None if config.config_path is None else str(config.config_path),
            'socket_path': None if config.socket_path is None else str(config.socket_path),
            'public_key_reference': str(config.supervisor_public_key_path),
            'external_signer_policy': external_signer_policy(config),
            'journal_mount_policy': {
                'required_options': list(REQUIRED_JOURNAL_MOUNT_OPTIONS),
                'disallowed_filesystems': list(DISALLOWED_JOURNAL_FILESYSTEMS),
            },
        },
        'required_dependencies': list(REQUIRED_DEPENDENCIES),
        'measurements': measurements,
        'live_preflight_status': values.get('preflight_status', 'UNVERIFIED'),
        'protected_journal_accessed': False,
        'service_started': False,
        'worker_launched': False,
    }


def manifest_bytes(manifest: dict[str, Any]) -> bytes:
    if (type(manifest) is not dict or manifest.get('schema') != MANIFEST_SCHEMA
            or manifest.get('executable_proposal') is not False
            or manifest.get('attempt_reserved') is not False):
        raise PermissionError('non-executable deployment manifest required')
    return canonical_bytes(manifest) + b'\n'
