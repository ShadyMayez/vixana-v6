import hashlib
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.recovery import historical_stage2_bundle as verify_bundle
from tools.recovery.historical_stage2_bundle import verify, SecurityCustodyError

class BundleTests(unittest.TestCase):
    def make(self, root, body=b'fixture', entry='tests/fixture.txt', expected=None, external_attr=None, file_size=None):
        p = Path(root) / 'bundle.zip'
        with zipfile.ZipFile(p, 'w') as z:
            info = zipfile.ZipInfo(entry)
            if external_attr is not None:
                info.external_attr = external_attr
            if file_size is not None:
                info.file_size = file_size
            z.writestr(info, body)
            z.writestr('SHA256SUMS.json', json.dumps({entry: expected or hashlib.sha256(body).hexdigest()}))
        return p

    def test_valid(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(verify(self.make(t, entry='tests/fixture.txt'), enforce_candidate_manifest=False), 1)

    def test_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, expected='0' * 64), enforce_candidate_manifest=False)

    def test_traversal(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='../escape'), enforce_candidate_manifest=False)

    def test_absolute(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='/escape'), enforce_candidate_manifest=False)

    def test_windows_backslash(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='tests\\fixture.txt'), enforce_candidate_manifest=False)

    def test_drive_qualified(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='C:/tests/fixture.txt'), enforce_candidate_manifest=False)

    def test_symlink_member(self):
        with tempfile.TemporaryDirectory() as t:
            symlink_attr = (stat.S_IFLNK | 0o777) << 16
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='tests/link.txt', external_attr=symlink_attr), enforce_candidate_manifest=False)

    def test_directory_member(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='tests/subdir/'), enforce_candidate_manifest=False)

    def test_canonical_alias_collision(self):
        # Two members that normalize to the same path
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'bundle.zip'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('tests/fixture.txt', b'hello')
                z.writestr('tests/./fixture.txt', b'hello')
                z.writestr('SHA256SUMS.json', json.dumps({
                    'tests/fixture.txt': hashlib.sha256(b'hello').hexdigest(),
                    'tests/./fixture.txt': hashlib.sha256(b'hello').hexdigest(),
                }))
            with self.assertRaises(SecurityCustodyError):
                verify(p, enforce_candidate_manifest=False)

    def test_empty_component_collision(self):
        # Path containing empty component '//'
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'bundle.zip'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('tests/fixture.txt', b'hello')
                z.writestr('tests//fixture.txt', b'hello')
                z.writestr('SHA256SUMS.json', json.dumps({
                    'tests/fixture.txt': hashlib.sha256(b'hello').hexdigest(),
                    'tests//fixture.txt': hashlib.sha256(b'hello').hexdigest(),
                }))
            with self.assertRaises(SecurityCustodyError):
                verify(p, enforce_candidate_manifest=False)

    def test_case_folded_alias_collision(self):
        # Two members differing only in case
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'bundle.zip'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('tests/fixture.txt', b'hello')
                z.writestr('tests/Fixture.txt', b'hello')
                z.writestr('SHA256SUMS.json', json.dumps({
                    'tests/fixture.txt': hashlib.sha256(b'hello').hexdigest(),
                    'tests/Fixture.txt': hashlib.sha256(b'hello').hexdigest(),
                }))
            with self.assertRaises(SecurityCustodyError):
                verify(p, enforce_candidate_manifest=False)

    def test_git_member_rejected(self):
        # Reject entries under .git
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='.git/config'), enforce_candidate_manifest=False)
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='tests/.git/HEAD'), enforce_candidate_manifest=False)

    def test_unapproved_namespace_rejected(self):
        # Reject unapproved unexpected paths like config/private_credentials.txt
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='config/private_credentials.txt'), enforce_candidate_manifest=False)
            with self.assertRaises(SecurityCustodyError):
                verify(self.make(t, entry='unexpected_root.txt'), enforce_candidate_manifest=False)

    def test_forbidden_extension_case_insensitive(self):
        forbidden_test_exts = (
            '.key', '.KEY', '.Key', '.secret', '.SECRET', '.Secret',
            '.pem', '.PEM', '.p12', '.P12', '.pfx', '.PFX',
            '.lock', '.LOCK', '.sqlite', '.SQLITE', '.db', '.DB'
        )
        with tempfile.TemporaryDirectory() as t:
            for ext in forbidden_test_exts:
                with self.assertRaises(SecurityCustodyError):
                    verify(self.make(t, entry=f'tests/test_secret{ext}'), enforce_candidate_manifest=False)

    def test_forbidden_artifacts_dir_case_insensitive(self):
        forbidden_paths = (
            'artifacts/data.txt',
            'Artifacts/data.txt',
            'ARTIFACTS/data.txt',
            'tests/artifacts/data.txt',
            'tests/ARTIFACTS/nested/key.txt',
        )
        with tempfile.TemporaryDirectory() as t:
            for fpath in forbidden_paths:
                with self.assertRaises(SecurityCustodyError):
                    verify(self.make(t, entry=fpath), enforce_candidate_manifest=False)

    def test_missing_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'bundle.zip'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('tests/file.txt', b'hello')
            with self.assertRaises(SecurityCustodyError):
                verify(p, enforce_candidate_manifest=False)

    def test_duplicate_member(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'bundle.zip'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('tests/file.txt', b'hello')
                z.writestr('tests/file.txt', b'duplicate')
                z.writestr('SHA256SUMS.json', json.dumps({'tests/file.txt': hashlib.sha256(b'hello').hexdigest()}))
            with self.assertRaises(SecurityCustodyError):
                verify(p, enforce_candidate_manifest=False)

    def test_oversized_member(self):
        orig = verify_bundle.MAX_MEMBER_SIZE
        try:
            verify_bundle.MAX_MEMBER_SIZE = 5
            with tempfile.TemporaryDirectory() as t:
                with self.assertRaises(SecurityCustodyError):
                    verify(self.make(t, body=b'more_than_5_bytes'), enforce_candidate_manifest=False)
        finally:
            verify_bundle.MAX_MEMBER_SIZE = orig

    def test_oversized_archive(self):
        orig = verify_bundle.MAX_ARCHIVE_SIZE
        try:
            verify_bundle.MAX_ARCHIVE_SIZE = 10
            with tempfile.TemporaryDirectory() as t:
                with self.assertRaises(SecurityCustodyError):
                    verify(self.make(t, body=b'123456789012345'), enforce_candidate_manifest=False)
        finally:
            verify_bundle.MAX_ARCHIVE_SIZE = orig

if __name__ == '__main__':
    unittest.main()
