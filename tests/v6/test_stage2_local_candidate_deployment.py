"""Static contract checks for the explicit local candidate deployment path."""
from pathlib import Path
import hashlib
import unittest
from unittest.mock import Mock, patch

from tools.release_engineering.stage2_deployment import (
    DeploymentConfig, LOCAL_BROKER_SERVICE_SHA256, LOCAL_BROKER_SOCKET_SHA256,
    LOCAL_BROKER_TMPFILES_SHA256, evaluate_local_live_preflight,
)
from tools.release_engineering.stage2_local_authorization import (
    LOCAL_AUTHORIZATION_ROOT, LOCAL_SOCKET_PATH,
)


ROOT = Path(__file__).resolve().parents[2]


class LocalCandidateDeploymentTests(unittest.TestCase):
    def _config(self):
        return DeploymentConfig(
            service_name='vixana-stage2-broker.service',
            config_path=Path('/etc/vixana-stage2/broker.json'),
            broker_uid=0, broker_gid=0,
            supervisor_uid=1001, supervisor_gid=1001,
            worker_uid=1002, worker_gid=1002, owner_uid=1003,
            socket_path=Path('/run/vixana-stage2/broker.sock'), socket_gid=1001,
            supervisor_public_key_hex=None,
            source_manifest_path=Path('/opt/vixana-stage2/release/manifests/source.json'),
            source_manifest_sha256='1' * 64,
            dependency_manifest_path=Path('/opt/vixana-stage2/release/manifests/dependencies.json'),
            dependency_lock_sha256='2' * 64, deployed_python_sha256='3' * 64,
            activation_digest='4' * 64,
            fold_plan_digests=('5' * 64, '6' * 64, '7' * 64),
            journal_mount_point=Path('/var/lib/vixana-stage2'),
            expected_filesystem_type='ext4', expected_mount_options_sha256='8' * 64,
            activation_enabled=True,
        )

    def _passing_observations(self, config):
        return {
            'linux': True, 'af_unix': True, 'so_peercred': True, 'systemd': True,
            'systemd_run': True, 'cgroup_v2': True, 'broker_identity': True,
            'source_manifest_sha256': config.source_manifest_sha256,
            'dependency_manifest_sha256': config.dependency_lock_sha256,
            'python_sha256': config.deployed_python_sha256,
            'journal_parent_metadata': True, 'socket_parent_metadata': True,
            'journal_files_metadata': True, 'journal_mount_metadata': True,
            'installed_service_unit_sha256': LOCAL_BROKER_SERVICE_SHA256,
            'installed_socket_unit_sha256': LOCAL_BROKER_SOCKET_SHA256,
            'installed_tmpfiles_sha256': LOCAL_BROKER_TMPFILES_SHA256,
            'systemd_fragment_path': '/etc/systemd/system/vixana-stage2-local-broker.service',
            'systemd_socket_fragment_path': '/etc/systemd/system/vixana-stage2-local-broker.socket',
            'os_release': {'ID': 'fedora', 'VERSION_ID': '44'},
            'virtualization': 'none', 'supervisor_public_key_absent': True,
            'activation_enabled': True, 'activation_digest': config.activation_digest,
            'effective_capabilities_zero': True, 'bounding_capabilities_zero': True,
            'no_new_privileges': True, 'seccomp_filter': True,
            'journal_mount': {
                'mount_point': str(config.journal_mount_point),
                'filesystem_type': config.expected_filesystem_type,
                'options': ['nodev', 'noexec', 'nosuid', 'rw'],
                'options_sha256': config.expected_mount_options_sha256,
            },
        }

    def test_candidate_units_are_distinct_and_inactive(self):
        service = (ROOT / "deploy/systemd/vixana-stage2-local-broker.service").read_text()
        sock = (ROOT / "deploy/systemd/vixana-stage2-local-broker.socket").read_text()
        self.assertIn("vixana-stage2-local-broker.socket", service)
        self.assertIn("stage2_local_broker_entrypoint", service)
        self.assertIn("--activate", service)
        self.assertIn("--systemd-socket", service)
        self.assertIn("RefuseManualStart=yes", service)
        self.assertNotIn("[Install]", service)
        self.assertNotIn("supervisor-ed25519.pub", service)
        self.assertIn(f"ListenStream={LOCAL_SOCKET_PATH}", sock)
        self.assertIn("FileDescriptorName=stage2-local-broker", sock)
        self.assertNotIn("vixana-stage2-broker.socket", sock)
        self.assertNotIn("[Install]", sock)
        tmpfiles = (ROOT / "deploy/tmpfiles/vixana-stage2-local-broker.conf").read_text()
        self.assertIn("d /var/lib/vixana-stage2/authorization 0700 root root -", tmpfiles)
        self.assertNotIn("broker.jsonl", tmpfiles)

    def test_candidate_uses_fixed_policy_and_ledger_paths(self):
        entrypoint = (ROOT / "tools/release_engineering/stage2_local_broker_entrypoint.py").read_text()
        self.assertIn(str(LOCAL_AUTHORIZATION_ROOT), entrypoint)
        self.assertIn("LOCAL_LEDGER_ROOT", entrypoint)
        self.assertIn("LOCAL_SOCKET_PATH", entrypoint)
        self.assertIn("load_root_local_authorization", entrypoint)
        self.assertNotIn("os.environ.get(\"VIXANA", entrypoint)

    def test_historical_unit_and_verifier_remain_separate(self):
        historical = (ROOT / "deploy/systemd/vixana-stage2-broker.service").read_text()
        self.assertIn("stage2_broker_service", historical)
        self.assertIn("supervisor-ed25519.pub", historical)
        self.assertNotIn("stage2_local_broker_entrypoint", historical)

    def test_candidate_artifact_digests_are_bound_to_checked_in_bytes(self):
        for relative, expected in (
            ('deploy/systemd/vixana-stage2-local-broker.service', LOCAL_BROKER_SERVICE_SHA256),
            ('deploy/systemd/vixana-stage2-local-broker.socket', LOCAL_BROKER_SOCKET_SHA256),
            ('deploy/tmpfiles/vixana-stage2-local-broker.conf', LOCAL_BROKER_TMPFILES_SHA256),
        ):
            self.assertEqual(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest(), expected)

    def test_local_preflight_rejects_installed_byte_or_key_drift(self):
        config = self._config()
        self.assertEqual(config.local_policy().authorization_mode, 'LOCAL_ROOT_POLICY_PEER')
        passing = self._passing_observations(config)
        self.assertEqual(evaluate_local_live_preflight(config, observations=passing)['status'], 'PASS')
        for field, value in (
            ('installed_service_unit_sha256', 'f' * 64),
            ('installed_socket_unit_sha256', 'f' * 64),
            ('installed_tmpfiles_sha256', 'f' * 64),
            ('supervisor_public_key_absent', False),
            ('activation_digest', 'f' * 64),
            ('systemd_fragment_path', '/etc/systemd/system/substitute.service'),
        ):
            candidate = dict(passing)
            candidate[field] = value
            with self.subTest(field=field):
                self.assertEqual(
                    evaluate_local_live_preflight(config, observations=candidate)['status'],
                    'REFUSED')

    def test_entrypoint_refuses_before_loading_authorization_when_preflight_fails(self):
        from tools.release_engineering import stage2_local_broker_entrypoint as entrypoint
        deployment = Mock(supervisor_public_key_hex=None)
        with patch.object(entrypoint, 'load_native_active_config', return_value=deployment), \
             patch.object(entrypoint, 'run_native_active_preflight', side_effect=PermissionError('drift')), \
             patch.object(entrypoint, 'load_root_local_authorization') as load_authorization:
            with self.assertRaises(PermissionError):
                entrypoint.run_once()
            load_authorization.assert_not_called()


if __name__ == "__main__":
    unittest.main()
