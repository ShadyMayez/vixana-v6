"""Synthetic provenance checks for the R30 recovery register builder."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/recovery/build_r30_register.py"
SPEC = importlib.util.spec_from_file_location("r30_register", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
register = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(register)


def row(identifier: str, source: str, content: bytes) -> dict[str, str]:
    return {
        "ID": identifier,
        "Integrated Status": "NOT_INTEGRATED",
        "Original Path": source,
        "SHA256": hashlib.sha256(content).hexdigest(),
    }


class RecoveryOriginTests(unittest.TestCase):
    def test_disk_bytes_are_verified(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "candidate.py"
            source.write_bytes(b"reviewed source\n")
            candidate = row("REC-1", "disk:candidate.py", source.read_bytes())
            self.assertEqual(register.verify_origins([candidate], root), {"REC-1": True})
            source.write_bytes(b"changed source\n")
            self.assertEqual(register.verify_origins([candidate], root), {"REC-1": False})

    def test_symlink_origin_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "target.py").write_bytes(b"safe")
            (root / "link.py").symlink_to("target.py")
            candidate = row("REC-2", "disk:link.py", b"safe")
            self.assertEqual(register.verify_origins([candidate], root), {"REC-2": False})
            (root / "real").mkdir()
            (root / "real" / "nested.py").write_bytes(b"safe")
            (root / "alias").symlink_to("real", target_is_directory=True)
            nested = row("REC-2b", "disk:alias/nested.py", b"safe")
            self.assertEqual(register.verify_origins([nested], root), {"REC-2b": False})

    def test_archive_member_must_be_unique_and_exact(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "candidate.zip"
            source = "archive:candidate.zip::module.py"
            candidate = row("REC-3", source, b"expected")
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("module.py", b"expected")
            self.assertEqual(register.verify_origins([candidate], root), {"REC-3": True})
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(archive, "a") as output:
                    output.writestr("module.py", b"expected")
            self.assertEqual(register.verify_origins([candidate], root), {"REC-3": False})

    def test_origin_outside_evidence_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = row("REC-4", "disk:../outside.py", b"anything")
            self.assertEqual(register.verify_origins([candidate], root), {"REC-4": False})
            self.assertFalse(register.repo_file_matches(root, "../outside.py", candidate["SHA256"]))


if __name__ == "__main__":
    unittest.main()
