"""Deterministic Stage 2 release archive tests; no deployment execution."""
import ast
from io import BytesIO
import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from tools.release_engineering.stage2_release_archive import (
    APPROVED_PATHS, ARCHIVE_FORMAT, EXPECTED_ARCHIVE_SHA256,
    FROZEN_COMMIT, FROZEN_TREE,
    build_release_archive, verify_release_archive,
    verify_release_archive_evidence,
)


REPO = Path(__file__).resolve().parents[2]


class Stage2ReleaseArchiveTests(unittest.TestCase):
    def test_allowlist_exactly_matches_frozen_deployment_manifest(self):
        source = (REPO / 'tools/release_engineering'
                  / 'stage2_deployment_manifest.py').read_text()
        tree = ast.parse(source)
        value = None
        for statement in tree.body:
            if (isinstance(statement, ast.Assign)
                    and any(isinstance(target, ast.Name)
                            and target.id == 'APPROVED_SOURCE_PATHS'
                            for target in statement.targets)):
                value = ast.literal_eval(statement.value)
                break
        self.assertIsNotNone(value)
        self.assertEqual(set(APPROVED_PATHS), set(value))
        self.assertEqual(len(APPROVED_PATHS), len(value))

    def test_build_is_byte_reproducible_and_bound_to_frozen_source(self):
        first, evidence = build_release_archive(REPO)
        second, repeated = build_release_archive(REPO)
        self.assertEqual(first, second)
        self.assertEqual(evidence, repeated)
        self.assertEqual(evidence['format'], ARCHIVE_FORMAT)
        self.assertEqual(evidence['commit'], FROZEN_COMMIT)
        self.assertEqual(evidence['tree'], FROZEN_TREE)
        self.assertEqual(evidence['member_count'], 21)
        self.assertEqual(evidence['archive_sha256'], EXPECTED_ARCHIVE_SHA256)
        self.assertEqual([row['path'] for row in evidence['members']],
                         list(APPROVED_PATHS))

    def test_members_are_only_exact_regular_fixed_metadata_files(self):
        archive, evidence = build_release_archive(REPO)
        with tarfile.open(fileobj=BytesIO(archive), mode='r:') as handle:
            members = handle.getmembers()
            self.assertEqual([item.name for item in members], list(APPROVED_PATHS))
            for info, expected in zip(members, evidence['members'], strict=True):
                with self.subTest(path=info.name):
                    self.assertTrue(info.isfile())
                    self.assertFalse(info.issym())
                    self.assertFalse(info.islnk())
                    self.assertEqual(info.linkname, '')
                    self.assertEqual(info.uid, 0)
                    self.assertEqual(info.gid, 0)
                    self.assertEqual(info.mtime, 0)
                    self.assertEqual(info.uname, '')
                    self.assertEqual(info.gname, '')
                    self.assertFalse(info.pax_headers)
                    self.assertEqual(format(info.mode, '04o'), expected['archive_mode'])
            self.assertEqual(handle.next(), None)

    def test_byte_tamper_and_appended_member_are_refused(self):
        archive, _ = build_release_archive(REPO)
        changed = bytearray(archive)
        changed[600] ^= 1
        with self.assertRaisesRegex(PermissionError, 'not canonical'):
            verify_release_archive(REPO, bytes(changed))
        with tempfile.TemporaryFile() as stream:
            with tarfile.open(fileobj=stream, mode='w:', format=tarfile.USTAR_FORMAT) as handle:
                info = tarfile.TarInfo('../escape')
                info.size = 1
                handle.addfile(info, BytesIO(b'x'))
            stream.seek(0)
            hostile = stream.read()
        with self.assertRaisesRegex(PermissionError, 'not canonical'):
            verify_release_archive(REPO, hostile)

    def test_symlink_hardlink_and_duplicate_inventory_cannot_verify(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            with self.subTest(kind=kind), tempfile.TemporaryFile() as stream:
                with tarfile.open(fileobj=stream, mode='w:', format=tarfile.USTAR_FORMAT) as handle:
                    info = tarfile.TarInfo(APPROVED_PATHS[0])
                    info.type = kind
                    info.linkname = APPROVED_PATHS[1]
                    handle.addfile(info)
                stream.seek(0)
                with self.assertRaisesRegex(PermissionError, 'not canonical'):
                    verify_release_archive(REPO, stream.read())

    def test_networkless_verifier_uses_complete_pinned_member_evidence(self):
        archive, _ = build_release_archive(REPO)
        path = (REPO / 'docs/engineering/recovery'
                / 'STAGE2_PRIORITY_A_RELEASE_ARCHIVE_EVIDENCE.json')
        evidence = json.loads(path.read_bytes())
        result = verify_release_archive_evidence(archive, evidence)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['archive_sha256'], EXPECTED_ARCHIVE_SHA256)
        changed = json.loads(path.read_bytes())
        changed['members'][0]['path'] = '../escape'
        with self.assertRaises(PermissionError):
            verify_release_archive_evidence(archive, changed)

    def test_amendment_binds_recipe_evidence_and_preserves_boundaries(self):
        recovery = REPO / 'docs/engineering/recovery'
        evidence_path = recovery / 'STAGE2_PRIORITY_A_RELEASE_ARCHIVE_EVIDENCE.json'
        amendment_path = recovery / 'STAGE2_PRIORITY_A_RELEASE_ARCHIVE_AMENDMENT_3.json'
        evidence_raw = evidence_path.read_bytes()
        evidence = json.loads(evidence_raw)
        amendment = json.loads(amendment_path.read_bytes())
        archive, generated = build_release_archive(REPO)
        self.assertEqual(evidence['artifact']['sha256'], EXPECTED_ARCHIVE_SHA256)
        self.assertEqual(evidence['artifact']['size_bytes'], len(archive))
        self.assertEqual(evidence['members'], generated['members'])
        recipe = amendment['deterministic_recipe']
        self.assertEqual(recipe['evidence_raw_sha256'],
                         hashlib.sha256(evidence_raw).hexdigest())
        self.assertEqual(amendment['change_from_amendment_2']['new_sha256'],
                         EXPECTED_ARCHIVE_SHA256)
        self.assertEqual(amendment['change_from_amendment_2']['member_count'], 21)
        self.assertFalse(amendment['change_from_amendment_2']['source_allowlist_changed'])
        self.assertFalse(amendment['authorization_effect']['current_infrastructure_resume_authorized'])
        self.assertFalse(amendment['authorization_effect']['attempt_reserved'])


if __name__ == '__main__':
    unittest.main()
