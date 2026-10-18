"""Synthetic tar inventory checks; no wheel is installed or imported."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy/stage2"))
from verify_wheelhouse_archive import verify, verify_directory


class WheelArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / "wheels.tar"
        self.manifest = self.root / "manifest.json"
        self.payload = b"synthetic wheel bytes"
        self.name = "example-1.0-py3-none-any.whl"
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_text(json.dumps({"complete_inventory": True, "wheel_count": 1,
            "wheels": {"example": {"filename": self.name, "size_bytes": len(self.payload),
                "sha256": hashlib.sha256(self.payload).hexdigest()}}}))

    def write_archive(self, entries):
        with tarfile.open(self.archive, "w") as stream:
            for name, payload, kind in entries:
                info = tarfile.TarInfo(name)
                if kind == "symlink":
                    info.type = tarfile.SYMTYPE
                    info.linkname = "elsewhere"
                    stream.addfile(info)
                else:
                    info.size = len(payload)
                    stream.addfile(info, io.BytesIO(payload))

    def test_exact_inventory_and_archive_digest(self):
        self.write_archive([(self.name, self.payload, "file")])
        expected = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        receipt = verify(self.archive, self.manifest, expected)
        self.assertEqual(receipt["wheel_count"], 1)
        self.assertFalse(receipt["extracted"])
        with self.assertRaisesRegex(ValueError, "archive hash"):
            verify(self.archive, self.manifest, "0" * 64)

    def test_extra_duplicate_and_link_rejected(self):
        for entries in (
            [(self.name, self.payload, "file"), ("extra.whl", b"x", "file")],
            [(self.name, self.payload, "file"), (self.name, self.payload, "file")],
            [(self.name, b"", "symlink")],
        ):
            with self.subTest(entries=entries):
                self.write_archive(entries)
                with self.assertRaises(ValueError):
                    verify(self.archive, self.manifest)

    def test_changed_bytes_and_missing_member_rejected(self):
        self.write_archive([(self.name, b"synthetic wheel bytez", "file")])
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify(self.archive, self.manifest)
        self.write_archive([])
        with self.assertRaisesRegex(ValueError, "missing wheels"):
            verify(self.archive, self.manifest)

    def test_empty_manifest_rejected(self):
        self.manifest.write_text(json.dumps({"complete_inventory": True, "wheel_count": 0,
                                             "wheels": {}}))
        self.write_archive([])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verify(self.archive, self.manifest)

    def test_directory_inventory_and_tampering(self):
        wheelhouse = self.root / "wheelhouse"
        wheelhouse.mkdir()
        wheel = wheelhouse / self.name
        wheel.write_bytes(self.payload)
        self.assertEqual(verify_directory(wheelhouse, self.manifest)["wheel_count"], 1)
        extra = wheelhouse / "extra.whl"
        extra.write_bytes(b"x")
        with self.assertRaisesRegex(ValueError, "inventory"):
            verify_directory(wheelhouse, self.manifest)
        extra.unlink()
        wheel.write_bytes(b"synthetic wheel bytez")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            verify_directory(wheelhouse, self.manifest)
        wheel.unlink()
        wheel.symlink_to(self.manifest)
        with self.assertRaisesRegex(ValueError, "type or size"):
            verify_directory(wheelhouse, self.manifest)
        alias = self.root / "wheelhouse-alias"
        alias.symlink_to(wheelhouse, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "non-symlink directory"):
            verify_directory(alias, self.manifest)


if __name__ == "__main__":
    unittest.main()
