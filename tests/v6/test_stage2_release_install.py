"""Safe Stage 2 release staging tests; no deployment or protected paths."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from backend.automl.v6.canonical import canonical_bytes
from tools.release_engineering.stage2_release_archive import build_release_archive
from tools.release_engineering.stage2_release_install import (
    DEPENDENCY_MANIFEST_SCHEMA, REQUIRED_TRANSFER_ROLES,
    SOURCE_MANIFEST_SCHEMA, TRANSFER_MANIFEST_SCHEMA,
    TransferAuthorization,
    dependency_manifest_bytes, source_manifest_bytes,
    stage_verified_release, verify_transfer_bundle,
)


REPO = Path(__file__).resolve().parents[2]
EVIDENCE = REPO / 'docs/engineering/recovery/STAGE2_PRIORITY_A_RELEASE_ARCHIVE_EVIDENCE.json'


class ReleaseInstallTests(unittest.TestCase):
    def setUp(self):
        self.archive, _ = build_release_archive(REPO)
        self.evidence = json.loads(EVIDENCE.read_bytes())

    def inputs(self, root: Path):
        archive_path = root / 'release.ustar'
        evidence_path = root / 'evidence.json'
        archive_path.write_bytes(self.archive)
        evidence_path.write_bytes(EVIDENCE.read_bytes())
        return archive_path, evidence_path

    def test_verified_release_stages_exact_members_and_modes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive, evidence = self.inputs(root)
            destination = root / 'staging'
            destination.mkdir()
            receipt = stage_verified_release(
                archive_path=archive, evidence_path=evidence,
                destination=destination.resolve())
            self.assertEqual(receipt['status'], 'STAGED_VERIFIED_NOT_INSTALLED')
            self.assertEqual(receipt['member_count'], 21)
            self.assertFalse(receipt['service_started'])
            for row in self.evidence['members']:
                path = destination / row['path']
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row['sha256'])
                self.assertEqual(path.stat().st_mode & 0o777,
                                 int(row['archive_mode'], 8))

    def test_staging_refuses_nonempty_symlink_and_tamper_without_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive, evidence = self.inputs(root)
            nonempty = root / 'nonempty'
            nonempty.mkdir()
            marker = nonempty / 'preserve'
            marker.write_text('user data')
            with self.assertRaises(PermissionError):
                stage_verified_release(archive_path=archive, evidence_path=evidence,
                                       destination=nonempty.resolve())
            self.assertEqual(marker.read_text(), 'user data')
            real = root / 'real'
            real.mkdir()
            link = root / 'link'
            link.symlink_to(real, target_is_directory=True)
            with self.assertRaises(PermissionError):
                stage_verified_release(archive_path=archive, evidence_path=evidence,
                                       destination=link.absolute())
            tampered = bytearray(self.archive)
            tampered[513] ^= 1
            archive.write_bytes(tampered)
            empty = root / 'empty'
            empty.mkdir()
            with self.assertRaises(PermissionError):
                stage_verified_release(archive_path=archive, evidence_path=evidence,
                                       destination=empty.resolve())
            self.assertEqual(list(empty.iterdir()), [])

    def test_source_and_dependency_manifests_are_canonical_and_strict(self):
        source = json.loads(source_manifest_bytes(self.evidence))
        self.assertEqual(source['schema'], SOURCE_MANIFEST_SCHEMA)
        self.assertEqual(len(source['members']), 21)
        packages = (
            {'name': 'rfc8785', 'version': '0.1.4', 'artifact': 'rfc8785.whl',
             'sha256': '2' * 64},
            {'name': 'cryptography', 'version': '46.0.3',
             'artifact': 'cryptography.whl', 'sha256': '1' * 64},
        )
        dependency = dependency_manifest_bytes(python_sha256='3' * 64,
                                               packages=packages)
        parsed = json.loads(dependency)
        self.assertEqual(parsed['schema'], DEPENDENCY_MANIFEST_SCHEMA)
        self.assertEqual([row['name'] for row in parsed['packages']],
                         ['cryptography', 'rfc8785'])
        with self.assertRaises(PermissionError):
            dependency_manifest_bytes(python_sha256='3' * 64,
                                      packages=packages[:1])

    def test_complete_transfer_bundle_refuses_missing_extra_and_tamper(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = []
            for index, role in enumerate(REQUIRED_TRANSFER_ROLES):
                name = f'{index}-{role}.bin'
                raw = role.encode('ascii')
                (root / name).write_bytes(raw)
                rows.append({'role': role, 'name': name, 'bytes': len(raw),
                             'sha256': hashlib.sha256(raw).hexdigest()})
            manifest = {'schema': TRANSFER_MANIFEST_SCHEMA, 'artifacts': rows}
            authority = TransferAuthorization(
                raw_sha256='1' * 64, decision='disposable-test-decision',
                authorization_id='disposable-test',
                release={}, artifacts=tuple(rows))
            self.assertEqual(
                verify_transfer_bundle(root, manifest, authority=authority)[
                    'artifact_count'], 7)
            (root / rows[0]['name']).write_bytes(b'tamper')
            with self.assertRaises(PermissionError):
                verify_transfer_bundle(root, manifest, authority=authority)
            (root / rows[0]['name']).write_bytes(REQUIRED_TRANSFER_ROLES[0].encode())
            (root / 'extra').write_bytes(b'x')
            with self.assertRaises(PermissionError):
                verify_transfer_bundle(root, manifest, authority=authority)
            (root / 'extra').unlink()
            duplicate = json.loads(json.dumps(manifest))
            duplicate['artifacts'][1]['name'] = duplicate['artifacts'][0]['name']
            with self.assertRaises(PermissionError):
                verify_transfer_bundle(root, duplicate, authority=authority)
            outside = root / 'outside'
            outside.mkdir()
            link = root / 'bundle-link'
            link.symlink_to(outside, target_is_directory=True)
            with self.assertRaises(PermissionError):
                verify_transfer_bundle(link, manifest, authority=authority)


if __name__ == '__main__':
    unittest.main()
