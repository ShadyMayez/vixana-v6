"""Synthetic R30 package inventory and tamper checks."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/recovery/package_r30_consolidated.py"
SPEC = importlib.util.spec_from_file_location("r30_package", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("R30 packager unavailable")
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)


def add(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name)
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    archive.writestr(info, data)


class PackageVerificationTests(unittest.TestCase):
    def test_complete_manifest_and_tamper(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.zip"
            original = b"synthetic-only\n"
            manifest = {"schema": "vixana.r30.sha256-manifest/1",
                        "members": {"receipt.txt": hashlib.sha256(original).hexdigest()}}
            with zipfile.ZipFile(path, "w") as archive:
                add(archive, "receipt.txt", original)
                add(archive, package.MANIFEST, json.dumps(manifest).encode())
            self.assertTrue(package.verify_archive(path)["verified"])
            with zipfile.ZipFile(path, "w") as archive:
                add(archive, "receipt.txt", b"changed\n")
                add(archive, package.MANIFEST, json.dumps(manifest).encode())
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                package.verify_archive(path)

    def test_unmanifested_member_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evidence.zip"
            with zipfile.ZipFile(path, "w") as archive:
                add(archive, "extra.txt", b"x")
                add(archive, package.MANIFEST, json.dumps({"members": {}}).encode())
            with self.assertRaisesRegex(ValueError, "inventory differs"):
                package.verify_archive(path)


if __name__ == "__main__":
    unittest.main()
