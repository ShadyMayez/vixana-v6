"""Offline native inactive-to-active contract regressions; never activate."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering import stage2_local_broker_entrypoint as entrypoint
from tools.release_engineering.stage2_deployment import (
    CONFIG_SCHEMA, DeploymentConfig, NATIVE_ACTIVE_SCHEMA, NATIVE_RUNTIME_PATHS,
    NativeActiveDeploymentConfig, run_native_active_preflight,
    LOCAL_BROKER_SERVICE_SHA256, LOCAL_BROKER_SOCKET_SHA256,
    LOCAL_BROKER_TMPFILES_SHA256,
)
from tools.release_engineering.stage2_local_authorization import (
    LocalAuthorizationRecord, MAX_AUTH_TTL_MS,
)
from tools.release_engineering.stage2_native_fedora import (
    NativeDeploymentConfig, derive_native_active_configuration,
    native_owner_input_config,
)
from tools.release_engineering.stage2_native_installation import (
    NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS, NATIVE_LOCAL_RUNTIME_SOURCE_PATHS,
)


class NativeActiveContractTests(unittest.TestCase):
    def setUp(self):
        self.inactive = replace(
            native_owner_input_config(),
            supervisor_uid=61001, supervisor_gid=61001,
            worker_uid=61002, worker_gid=61002, owner_uid=1000,
            socket_gid=61001, source_manifest_sha256='1' * 64,
            dependency_lock_sha256='2' * 64,
            deployed_python_sha256='3' * 64,
            selinux_policy_sha256='4' * 64,
        )
        self.inactive_raw = self.inactive.to_bytes()
        self.active = derive_native_active_configuration(
            self.inactive_raw, fold_plan_digests=('5' * 64, '6' * 64, '7' * 64))

    def rewrite(self, **changes):
        value = self.active.to_mapping()
        value.update(changes)
        if 'activation_digest' not in changes:
            value['activation_digest'] = canonical_digest({
                key: item for key, item in value.items() if key != 'activation_digest'})
        return canonical_bytes(value) + b'\n'

    def test_inactive_is_valid_but_not_an_active_broker_config(self):
        self.assertEqual(NativeDeploymentConfig.from_bytes(self.inactive_raw), self.inactive)
        self.assertFalse(self.inactive.activation_enabled)
        with self.assertRaises(PermissionError):
            NativeActiveDeploymentConfig.from_bytes(self.inactive_raw)
        with self.assertRaises(PermissionError):
            derive_native_active_configuration(
                replace(self.inactive, activation_enabled=True).to_bytes(),
                fold_plan_digests=('5' * 64, '6' * 64, '7' * 64))

    def test_exact_active_transition_binds_inactive_bytes_and_local_unit(self):
        self.assertEqual(self.active.schema, NATIVE_ACTIVE_SCHEMA)
        self.assertEqual(self.active.inactive_config_sha256,
                         hashlib.sha256(self.inactive_raw).hexdigest())
        self.assertEqual(self.active.service_name, 'vixana-stage2-local-broker.service')
        self.assertEqual(self.active.socket_path, '/run/vixana-stage2/local-broker.sock')
        self.assertEqual(NativeActiveDeploymentConfig.from_bytes(self.active.to_bytes()),
                         self.active)
        self.assertEqual(self.active.local_policy().authorization_mode,
                         'LOCAL_ROOT_POLICY_PEER')
        with self.assertRaises(PermissionError):
            DeploymentConfig.from_bytes(self.active.to_bytes())
        self.assertEqual(CONFIG_SCHEMA, 'vixana.stage2.broker-deployment/3')

    def test_wrong_schema_fields_bindings_and_canonical_bytes_fail_closed(self):
        value = self.active.to_mapping()
        value['extra'] = 1
        with self.assertRaises(PermissionError):
            NativeActiveDeploymentConfig.from_bytes(canonical_bytes(value) + b'\n')
        value.pop('extra')
        value.pop('inactive_config_sha256')
        with self.assertRaises(PermissionError):
            NativeActiveDeploymentConfig.from_bytes(canonical_bytes(value) + b'\n')
        for change in (
            {'schema': CONFIG_SCHEMA}, {'activation_enabled': False},
            {'supervisor_public_key_hex': '9' * 64},
            {'source_manifest_sha256': None},
            {'dependency_lock_sha256': None},
            {'deployed_python_sha256': None},
            {'activation_digest': None},
            {'fold_plan_digests': None},
            {'authorization_operation': 'RUN_WORKER'},
            {'service_name': 'vixana-stage2-broker.service'},
            {'socket_path': '/run/vixana-stage2/broker.sock'},
        ):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                NativeActiveDeploymentConfig.from_bytes(self.rewrite(**change))
        with self.assertRaises(PermissionError):
            NativeActiveDeploymentConfig.from_bytes(self.active.to_bytes() + b'\n')
        with self.assertRaises(PermissionError):
            NativeActiveDeploymentConfig.from_bytes(
                self.active.to_bytes().replace(b'"schema"', b'"schema" '))

    def test_transition_refuses_unmeasured_or_keyed_inactive_input(self):
        for change in (
            {'source_manifest_sha256': None},
            {'dependency_lock_sha256': None},
            {'deployed_python_sha256': None},
            {'selinux_policy_sha256': None},
            {'supervisor_public_key_hex': '8' * 64},
            {'activation_digest': '9' * 64},
        ):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                derive_native_active_configuration(
                    replace(self.inactive, **change).to_bytes(),
                    fold_plan_digests=('5' * 64, '6' * 64, '7' * 64))

    def test_entrypoint_preflights_before_protected_authorization(self):
        with patch.object(entrypoint, 'load_native_active_config', return_value=self.active), \
             patch.object(entrypoint, 'run_native_active_preflight',
                          return_value={'status': 'REFUSED'}) as preflight, \
             patch.object(entrypoint, 'load_root_local_authorization') as authority:
            with self.assertRaises(PermissionError):
                entrypoint.run_once()
            preflight.assert_called_once_with(self.active, authorized=True)
            authority.assert_not_called()
        with self.assertRaises(PermissionError):
            run_native_active_preflight(self.active, authorized=False)

    def test_ttl_and_release_inventories_remain_bounded(self):
        self.assertEqual(MAX_AUTH_TTL_MS, 60_000)
        self.assertEqual(len(NATIVE_HISTORICAL_RUNTIME_SOURCE_PATHS), 19)
        self.assertEqual(len(NATIVE_LOCAL_RUNTIME_SOURCE_PATHS), 21)
        self.assertEqual(NATIVE_RUNTIME_PATHS, NATIVE_LOCAL_RUNTIME_SOURCE_PATHS)

    def test_native_preflight_checks_installed_source_dependency_and_interpreter(self):
        runtime_raw = b'exact-runtime-member'
        runtime_digest = hashlib.sha256(runtime_raw).hexdigest()
        dependency_raw = canonical_bytes({
            'schema': 'vixana.r21.selected-entrypoint-wheels/1',
            'complete_inventory': True, 'wheel_count': 15,
            'wheels': {f'package{i}': {'version': '1.0'} for i in range(15)},
        }) + b'\n'
        lock_raw = b'exact-lock\n'
        policy_raw = b'exact-policy'
        deployment_members = [
            {'path': 'deploy/stage2/r21-wheel-manifest.json',
             'sha256': hashlib.sha256(dependency_raw).hexdigest()},
            {'path': 'deploy/stage2/requirements-r21-selected-lock.txt',
             'sha256': hashlib.sha256(lock_raw).hexdigest()},
            *({'path': path, 'sha256': digest} for path, digest in (
                ('deploy/selinux/vixana_stage2.te', hashlib.sha256(policy_raw).hexdigest()),
                ('deploy/selinux/vixana_stage2.fc', hashlib.sha256(policy_raw).hexdigest()),
                ('deploy/systemd/vixana-stage2-local-broker.service', LOCAL_BROKER_SERVICE_SHA256),
                ('deploy/systemd/vixana-stage2-local-broker.socket', LOCAL_BROKER_SOCKET_SHA256),
                ('deploy/tmpfiles/vixana-stage2-local-broker.conf', LOCAL_BROKER_TMPFILES_SHA256),
            )),
        ]
        manifest = {
            'schema': 'vixana.stage2.native-installation-manifest/3',
            'runtime_sources': [
                {'path': path, 'bytes': len(runtime_raw), 'sha256': runtime_digest}
                for path in NATIVE_RUNTIME_PATHS],
            'runtime_import_closure': list(NATIVE_RUNTIME_PATHS),
            'deployment_members': deployment_members,
            'worker_payload_installed': False, 'physical_fit_authority': 0,
        }
        manifest['content_sha256'] = canonical_digest(manifest)
        manifest_raw = canonical_bytes(manifest) + b'\n'
        policy_digest = canonical_digest({
            row['path']: row['sha256'] for row in deployment_members
            if row['path'].startswith('deploy/selinux/')})
        inactive = replace(
            self.inactive,
            source_manifest_sha256=hashlib.sha256(manifest_raw).hexdigest(),
            dependency_lock_sha256=hashlib.sha256(lock_raw).hexdigest(),
            deployed_python_sha256='a' * 64,
            selinux_policy_sha256=policy_digest)
        active = derive_native_active_configuration(
            inactive.to_bytes(), fold_plan_digests=('5' * 64, '6' * 64, '7' * 64))

        def installed(path, *, limit=2 * 1024 * 1024):
            name = str(path)
            if name.endswith('/source.json'):
                return manifest_raw
            if name.endswith('/dependencies.json'):
                return dependency_raw
            if name.endswith('/requirements-r21-selected-lock.txt'):
                return lock_raw
            if name.endswith(('/vixana_stage2.te', '/vixana_stage2.fc')):
                return policy_raw
            if name.endswith(('/vixana-stage2-local-broker.service',
                              '/vixana-stage2-local-broker.socket',
                              '/vixana-stage2-local-broker.conf')):
                # Unit bytes are separately checked against source constants.
                return b'unit'
            return runtime_raw

        # Replace unit hashes in this isolated fixture with the actual checked-in
        # bytes, while still making the source manifest bind those hashes.
        root = Path(__file__).resolve().parents[2]
        unit_bytes = {
            '/etc/systemd/system/vixana-stage2-local-broker.service':
                (root / 'deploy/systemd/vixana-stage2-local-broker.service').read_bytes(),
            '/etc/systemd/system/vixana-stage2-local-broker.socket':
                (root / 'deploy/systemd/vixana-stage2-local-broker.socket').read_bytes(),
            '/etc/tmpfiles.d/vixana-stage2-local-broker.conf':
                (root / 'deploy/tmpfiles/vixana-stage2-local-broker.conf').read_bytes(),
        }
        base_installed = installed
        def installed(path, *, limit=2 * 1024 * 1024):
            return unit_bytes.get(str(path), base_installed(path, limit=limit))

        def metadata(path):
            mode = 0o040750 if str(path) == '/run/vixana-stage2' else 0o040700
            gid = 61001 if str(path) == '/run/vixana-stage2' else 0
            return SimpleNamespace(st_mode=mode, st_uid=0, st_gid=gid)

        def text(path):
            return ('1' if str(path) == '/sys/fs/selinux/enforce'
                    else active.selinux_broker_domain)

        with patch('tools.release_engineering.stage2_deployment._native_root_file_bytes',
                   side_effect=installed), \
             patch('tools.release_engineering.stage2_deployment._bounded_regular_sha256',
                   return_value='a' * 64), \
             patch('tools.release_engineering.stage2_deployment._native_distribution_exact',
                   return_value=True), \
             patch('tools.release_engineering.stage2_deployment._read_os_release',
                   return_value={'ID': 'fedora', 'VERSION_ID': '44'}), \
             patch('tools.release_engineering.stage2_deployment._native_selinux_type',
                   side_effect=lambda path: {
                       '/etc/vixana-stage2/broker.json': 'vixana_stage2_config_t',
                       '/opt/vixana-stage2/release': 'vixana_stage2_release_t',
                       '/var/lib/vixana-stage2': 'vixana_stage2_journal_t',
                       '/var/lib/vixana-stage2/runs': 'vixana_stage2_journal_t',
                       '/var/lib/vixana-stage2/authorization': 'vixana_stage2_journal_t',
                       '/run/vixana-stage2': 'vixana_stage2_runtime_t',
                   }.get(str(path),
                         'vixana_stage2_release_t' if str(path).startswith(
                             '/opt/vixana-stage2/release/') else 'systemd_unit_file_t')), \
             patch('tools.release_engineering.stage2_deployment._path_absent',
                   return_value=True), \
             patch('tools.release_engineering.stage2_deployment._systemd_fragment_path',
                   side_effect=lambda name: '/etc/systemd/system/' + name), \
             patch('tools.release_engineering.stage2_deployment._journal_pair_metadata',
                   return_value=True), \
             patch('tools.release_engineering.stage2_deployment._mount_observation',
                   return_value={'filesystem_type': 'btrfs'}), \
             patch('tools.release_engineering.stage2_deployment._process_security_observation',
                   return_value={key: True for key in (
                       'effective_capabilities_zero', 'bounding_capabilities_zero',
                       'no_new_privileges', 'seccomp_filter')}), \
             patch('tools.release_engineering.stage2_deployment.Path.lstat',
                   autospec=True, side_effect=metadata), \
             patch('tools.release_engineering.stage2_deployment.Path.read_text',
                   autospec=True, side_effect=text), \
             patch('tools.release_engineering.stage2_deployment.Path.is_dir',
                   return_value=True), \
             patch('tools.release_engineering.stage2_deployment.Path.is_file',
                   return_value=True), \
             patch('tools.release_engineering.stage2_deployment.os.geteuid',
                   return_value=0), \
             patch('tools.release_engineering.stage2_deployment.os.getegid',
                   return_value=0):
            self.assertEqual(run_native_active_preflight(active, authorized=True)['status'],
                             'PASS')
            wrong = self.rewrite(source_manifest_sha256='f' * 64)
            wrong_active = NativeActiveDeploymentConfig.from_bytes(wrong)
            self.assertEqual(run_native_active_preflight(
                wrong_active, authorized=True)['checks']['source_manifest'], False)


if __name__ == '__main__':
    unittest.main()
