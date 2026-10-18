"""Disposable origin and Git comparisons for claimed supersession."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/recovery"))
from reconcile_superseded import git_blob_id, inspect, origin_bytes


class SupersessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()

    def test_exact_current_match_is_duplicate_not_inferred_supersession(self):
        data = b"x = 1\n"
        (self.evidence / "old.py").write_bytes(data)
        blob = subprocess.check_output(["git", "-C", str(self.repo), "hash-object", "-w",
                                        str(self.evidence / "old.py")], text=True).strip()
        self.assertEqual(git_blob_id(data), blob)
        row = {"ID": "REC-X", "Original Path": "disk:old.py",
               "Original SHA256": hashlib.sha256(data).hexdigest()}
        result = inspect(row, self.evidence, self.repo, {blob: ["current.py"]})
        self.assertEqual(result["Verified Disposition"], "DUPLICATE_VERIFIED")
        self.assertEqual(result["Historical Git Object Present"], "yes")
        self.assertEqual(result["Matched Current Path"], "current.py")

    def test_different_source_does_not_prove_functional_supersession(self):
        data = b"x = 2\n"
        (self.evidence / "old.py").write_bytes(data)
        row = {"ID": "REC-Y", "Original Path": "disk:old.py",
               "Original SHA256": hashlib.sha256(data).hexdigest()}
        result = inspect(row, self.evidence, self.repo, {})
        self.assertEqual(result["Verified Disposition"], "FUNCTIONAL_SUPERSESSION_UNPROVEN")
        row["Original SHA256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            inspect(row, self.evidence, self.repo, {})

    def test_archive_members_read_without_extraction(self):
        data = b"old\n"
        archive = self.evidence / "sources.zip"
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("source.py", data)
        self.assertEqual(origin_bytes("archive:sources.zip::source.py", self.evidence), data)
        with zipfile.ZipFile(archive, "a") as stream:
            stream.writestr("source.py", data)
        with self.assertRaisesRegex(ValueError, "nonunique"):
            origin_bytes("archive:sources.zip::source.py", self.evidence)
        tar = self.evidence / "sources.tar"
        with tarfile.open(tar, "w") as stream:
            entry = tarfile.TarInfo("source.py")
            entry.size = len(data)
            stream.addfile(entry, io.BytesIO(data))
        self.assertEqual(origin_bytes("archive:sources.tar::source.py", self.evidence), data)


if __name__ == "__main__":
    unittest.main()
