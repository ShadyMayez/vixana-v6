"""Synthetic path and hash checks for the 45-record physical reconciliation."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/recovery/reconcile_untracked.py"
SPEC = importlib.util.spec_from_file_location("r30_untracked", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("untracked reconciler absent")
reconcile = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reconcile)


class PhysicalReconciliationTests(unittest.TestCase):
    def test_historical_copy_is_distinct_from_canonical_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            historical = "archive/backend/automl/v6/example.py"
            old = root / historical
            old.parent.mkdir(parents=True)
            old.write_bytes(b"VALUE = 1\n")
            canonical = root / "backend/automl/v6/example.py"
            canonical.parent.mkdir(parents=True)
            canonical.write_bytes(b"VALUE = 2\n")
            row = {"ID": "REC-X", "Intended Repo Path": historical,
                   "SHA256": hashlib.sha256(old.read_bytes()).hexdigest()}
            result = reconcile.inspect(row, root, {"backend/automl/v6/example.py"})
            self.assertEqual(result["Physical Git Status"], "UNTRACKED")
            self.assertEqual(result["Counterpart Tracked"], "yes")
            self.assertEqual(result["Same Bytes"], "no")
            self.assertEqual(result["Semantic Disposition"], "UNRESOLVED_HISTORICAL_VARIANT")

    def test_hash_drift_and_symlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "real.py"
            source.write_bytes(b"VALUE = 1\n")
            row = {"ID": "REC-Y", "Intended Repo Path": "real.py", "SHA256": "0" * 64}
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                reconcile.inspect(row, root, set())
            (root / "alias.py").symlink_to(source)
            row["Intended Repo Path"] = "alias.py"
            with self.assertRaisesRegex(ValueError, "nonregular"):
                reconcile.inspect(row, root, set())


if __name__ == "__main__":
    unittest.main()
