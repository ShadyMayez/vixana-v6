"""Integrated, inert Stage 2 release authority and staging tests."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from backend.automl.v6.canonical import canonical_bytes
from tools.release_engineering.stage2_deployment import (
    DeploymentConfig, run_inactive_release_preflight,
)
from tools.release_engineering.stage2_deployment_manifest import APPROVED_SOURCE_PATHS
from tools.release_engineering.stage2_release_archive import APPROVED_PATHS
from tools.release_engineering.stage2_release_candidate import build_candidate
from tools.release_engineering.stage2_release_install import (
    REQUIRED_TRANSFER_ROLES, TRANSFER_AUTHORIZATION_DECISION,
    TRANSFER_AUTHORIZATION_SCHEMA, TRANSFER_MANIFEST_SCHEMA,
    dependency_expectation_manifest_bytes, source_manifest_bytes,
    load_transfer_authorization,
)


REPO = Path(__file__).resolve().parents[2]
SOURCE_COMMIT = '7e0783ccbc7c8bd9dafa9afd4669eb46397f6567'
SOURCE_TREE = 'aea68a019a9733ef6925a78ccec5020925e4fad2'


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: dict) -> bytes:
    return canonical_bytes(value) + b'\n'


class FinalReleaseIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive, cls.evidence = build_candidate(REPO, SOURCE_COMMIT)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.bundle = self.root / 'bundle'
        self.bundle.mkdir()
        self.destination = self.root / 'staging'
        self.destination.mkdir()

        release = {
            'source_commit': SOURCE_COMMIT,
            'source_tree': SOURCE_TREE,
            'archive_sha256': digest(self.archive),
            'archive_size_bytes': len(self.archive),
            'member_count': 21,
        }
        evidence_raw = canonical(self.evidence)
        source_raw = source_manifest_bytes(self.evidence, release_identity=release)
        wheel_raw = b'disposable synthetic rfc8785 wheel fixture\n'
        requirements_raw = (
            'rfc8785==0.1.4 --hash=sha256:' + digest(wheel_raw) + '\n'
        ).encode()
        dependency_raw = dependency_expectation_manifest_bytes(
            apt_sources={
                'allowed_suites': ['noble', 'noble-updates', 'noble-security'],
                'allowed_components': ['main', 'universe'],
                'architectures': ['amd64'],
                'archive_keyring': '/usr/share/keyrings/ubuntu-archive-keyring.gpg',
                'third_party_apt_sources_allowed': False,
            },
            direct_versions=[
                'python3=3.12.3-0ubuntu2.1',
                'python3-venv=3.12.3-0ubuntu2.1',
                'python3.12-venv=3.12.3-1ubuntu0.17',
                'python3-pip=24.0+dfsg-1ubuntu1.3',
                'python3-cryptography=41.0.7-4ubuntu0.4',
                'openssh-server=1:9.6p1-3ubuntu13.20',
                'systemd=255.4-1ubuntu8.17',
                'ca-certificates=20260601~24.04.1',
            ],
            wheel={
                'name': 'rfc8785', 'version': '0.1.4',
                'filename': 'rfc8785-0.1.4-py3-none-any.whl',
                'sha256': digest(wheel_raw),
            },
            requirements={
                'filename': 'requirements-stage2.lock',
                'sha256': digest(requirements_raw),
                'exact_content': requirements_raw.decode(),
            },
        )
        files = {
            'release_archive': ('release.ustar', self.archive),
            'archive_verifier': ('stage2_release_candidate.py', b'inert verifier\n'),
            'archive_evidence': ('release-evidence.json', evidence_raw),
            'source_manifest': ('source.json', source_raw),
            'dependency_manifest': ('dependencies.json', dependency_raw),
            'requirements_lock': ('requirements-stage2.lock', requirements_raw),
            'rfc8785_wheel': ('rfc8785-0.1.4-py3-none-any.whl', wheel_raw),
        }
        self.rows = []
        for role in REQUIRED_TRANSFER_ROLES:
            name, raw = files[role]
            (self.bundle / name).write_bytes(raw)
            self.rows.append({
                'role': role, 'name': name, 'sha256': digest(raw),
                'bytes': len(raw),
            })
        self.manifest_path = self.root / 'transfer.json'
        self.manifest_path.write_bytes(canonical({
            'schema': TRANSFER_MANIFEST_SCHEMA, 'artifacts': self.rows,
        }))
        self.authorization_path = self.root / 'owner-authorization.json'
        authorization = {
            'schema': TRANSFER_AUTHORIZATION_SCHEMA,
            'decision_requested': TRANSFER_AUTHORIZATION_DECISION,
            'authorization_status': 'OWNER_AUTHORIZATION_REQUIRED',
            'authorization_id': 'disposable-owner-authorization-fixture',
            'context': {
                'historical_release': {}, 'guest_release_difference': {},
                'host_tools_not_installed': [], 'stage3_excluded': True,
                'dependency_policy': {}, 'operational_boundary': {},
            },
            'release': release,
            'artifacts': self.rows,
            'prohibitions': {
                'service_activation': True, 'protected_qualification': True,
                'worker_launch': True, 'physical_fit': True,
            },
        }
        authorization_raw = canonical(authorization)
        self.authorization_path.write_bytes(authorization_raw)
        self.authorization_sha256 = digest(authorization_raw)
        by_role = {row['role']: row for row in self.rows}
        self.config = DeploymentConfig(
            service_name='vixana-stage2-broker.service',
            config_path=Path('/etc/vixana-stage2/broker.json'),
            broker_uid=0, broker_gid=0, supervisor_uid=1001,
            supervisor_gid=1001, worker_uid=1002, worker_gid=1002,
            owner_uid=1000, socket_path=Path('/run/vixana-stage2/broker.sock'),
            socket_gid=1001, supervisor_public_key_hex='11' * 32,
            source_manifest_path=Path('/opt/vixana-stage2/release/manifests/source.json'),
            source_manifest_sha256=by_role['source_manifest']['sha256'],
            dependency_manifest_path=Path('/opt/vixana-stage2/release/manifests/dependencies.json'),
            dependency_lock_sha256=by_role['dependency_manifest']['sha256'],
            deployed_python_sha256='22' * 32, activation_digest='33' * 32,
            fold_plan_digests=('44' * 32, '55' * 32, '66' * 32),
            journal_mount_point=Path('/var/lib/vixana-stage2'),
            expected_filesystem_type='ext4',
            expected_mount_options_sha256='77' * 32,
            activation_enabled=False,
        )

    def tearDown(self):
        self.temporary.cleanup()

    def preflight(self, *, config=None):
        return run_inactive_release_preflight(
            self.config if config is None else config,
            bundle_root=self.bundle,
            transfer_manifest_path=self.manifest_path,
            authorization_path=self.authorization_path,
            trusted_authorization_sha256=self.authorization_sha256,
            trusted_authorization_decision=TRANSFER_AUTHORIZATION_DECISION,
            destination=self.destination,
        )

    def assert_refused_before_staging(self):
        with self.assertRaises(PermissionError):
            self.preflight()
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_actual_deployment_preflight_binds_authority_then_stages(self):
        result = self.preflight()
        self.assertEqual(
            result['status'],
            'AUTHORIZED_BUNDLE_VERIFIED_AND_STAGED_NOT_INSTALLED')
        self.assertEqual(result['bundle']['artifact_count'], 7)
        self.assertEqual(result['staging']['member_count'], 21)
        self.assertFalse(result['service_started'])
        self.assertFalse(result['installation_performed'])
        self.assertFalse(result['protected_path_accessed'])
        self.assertEqual(
            tuple(sorted(APPROVED_SOURCE_PATHS)), tuple(sorted(APPROVED_PATHS)))
        self.assertNotIn(
            'tools/release_engineering/stage2_release_install.py', APPROVED_PATHS)
        self.assertFalse(any('stage3' in path.lower() for path in APPROVED_PATHS))

    def test_amendment_four_requires_exact_external_owner_decision(self):
        packet = (REPO / 'docs/engineering/recovery'
                  / 'STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4.json')
        expected = 'f07dd7cc7b4b3d6dc332fc33697fa6ab3d64b01bdf0a059d0b86a6712e05ad60'
        self.assertEqual(digest(packet.read_bytes()), expected)
        authority = load_transfer_authorization(
            authorization_path=packet, trusted_raw_sha256=expected,
            trusted_decision=TRANSFER_AUTHORIZATION_DECISION)
        self.assertEqual(authority.release['archive_sha256'], digest(self.archive))
        with self.assertRaises(PermissionError):
            load_transfer_authorization(
                authorization_path=packet, trusted_raw_sha256=expected,
                trusted_decision='DOCUMENTATION_IS_NOT_AUTHORIZATION')

    def test_self_consistent_unauthorized_replacement_is_refused(self):
        row = self.rows[1]
        replacement = b'internally consistent but unauthorized verifier\n'
        (self.bundle / row['name']).write_bytes(replacement)
        substituted = json.loads(self.manifest_path.read_bytes())
        substituted['artifacts'][1]['bytes'] = len(replacement)
        substituted['artifacts'][1]['sha256'] = digest(replacement)
        self.manifest_path.write_bytes(canonical(substituted))
        self.assert_refused_before_staging()

    def test_dependency_substitution_and_config_substitution_are_refused(self):
        row = self.rows[4]
        replacement = b'{"internally":"consistent","schema":"substitute"}\n'
        (self.bundle / row['name']).write_bytes(replacement)
        substituted = json.loads(self.manifest_path.read_bytes())
        substituted['artifacts'][4]['bytes'] = len(replacement)
        substituted['artifacts'][4]['sha256'] = digest(replacement)
        self.manifest_path.write_bytes(canonical(substituted))
        self.assert_refused_before_staging()

        self.destination = self.root / 'staging-two'
        self.destination.mkdir()
        original = canonical({'schema': TRANSFER_MANIFEST_SCHEMA,
                              'artifacts': self.rows})
        self.manifest_path.write_bytes(original)
        (self.bundle / row['name']).write_bytes(
            dependency_expectation_manifest_bytes(
                apt_sources={
                    'allowed_suites': ['noble'], 'allowed_components': ['main'],
                    'architectures': ['amd64'], 'archive_keyring': '/untrusted',
                    'third_party_apt_sources_allowed': False,
                }, direct_versions=['python3=0'],
                wheel={'name': 'rfc8785', 'version': '0', 'filename': 'x.whl',
                       'sha256': 'a' * 64},
                requirements={'filename': 'x.lock', 'sha256': digest(b'x'),
                              'exact_content': 'x'}))
        self.assert_refused_before_staging()

        self.destination = self.root / 'staging-three'
        self.destination.mkdir()
        bad_config = replace(self.config, source_manifest_sha256='99' * 32)
        with self.assertRaises(PermissionError):
            self.preflight(config=bad_config)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_role_manifest_and_authorization_substitution_are_refused(self):
        swapped = json.loads(self.manifest_path.read_bytes())
        swapped['artifacts'][0]['role'], swapped['artifacts'][1]['role'] = (
            swapped['artifacts'][1]['role'], swapped['artifacts'][0]['role'])
        self.manifest_path.write_bytes(canonical(swapped))
        self.assert_refused_before_staging()

        self.destination = self.root / 'staging-two'
        self.destination.mkdir()
        self.manifest_path.write_bytes(canonical({
            'schema': TRANSFER_MANIFEST_SCHEMA, 'artifacts': self.rows,
        }))
        substituted_authority = json.loads(self.authorization_path.read_bytes())
        substituted_authority['authorization_id'] = 'manifest-substitution'
        self.authorization_path.write_bytes(canonical(substituted_authority))
        self.assert_refused_before_staging()

    def test_links_overwrite_activation_and_in_bundle_authority_are_refused(self):
        row = self.rows[1]
        original = self.bundle / row['name']
        copy = self.root / 'same-bytes'
        copy.write_bytes(original.read_bytes())
        original.unlink()
        os.link(copy, original)
        self.assert_refused_before_staging()

        original.unlink()
        original.symlink_to(copy)
        self.assert_refused_before_staging()

        original.unlink()
        original.write_bytes(copy.read_bytes())
        self.destination.joinpath('preserve').write_text('user data')
        with self.assertRaises(PermissionError):
            self.preflight()
        self.assertEqual(
            self.destination.joinpath('preserve').read_text(), 'user data')

        self.destination = self.root / 'staging-two'
        self.destination.mkdir()
        with self.assertRaises(PermissionError):
            self.preflight(config=replace(self.config, activation_enabled=True))
        self.assertEqual(list(self.destination.iterdir()), [])

        self.destination = self.root / 'staging-three'
        self.destination.mkdir()
        in_bundle = self.bundle / 'authority.json'
        in_bundle.write_bytes(self.authorization_path.read_bytes())
        with self.assertRaises(PermissionError):
            run_inactive_release_preflight(
                self.config, bundle_root=self.bundle,
                transfer_manifest_path=self.manifest_path,
                authorization_path=in_bundle,
                trusted_authorization_sha256=self.authorization_sha256,
                trusted_authorization_decision=TRANSFER_AUTHORIZATION_DECISION,
                destination=self.destination)
        self.assertEqual(list(self.destination.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
