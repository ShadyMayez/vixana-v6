"""Unit tests for scoped OpenML startup compatibility; no data or model work."""
from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np

from tools.release_engineering import stage3_b0_core_runtime_compat as compat
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError


class ScopedOpenMLCompatibilityTests(unittest.TestCase):
    def test_numpy_state_is_restored_after_success_and_error(self):
        sentinel = object()
        original = getattr(np, "sctypes", sentinel)
        try:
            if original is not sentinel:
                delattr(np, "sctypes")
            with compat.scoped_openml_numpy_compatibility():
                self.assertEqual(np.sctypes, compat.numpy_sctypes_table(np))
            self.assertFalse(hasattr(np, "sctypes"))
            with self.assertRaisesRegex(RuntimeError, "synthetic import failure"):
                with compat.scoped_openml_numpy_compatibility():
                    self.assertEqual(np.sctypes, compat.numpy_sctypes_table(np))
                    raise RuntimeError("synthetic import failure")
            self.assertFalse(hasattr(np, "sctypes"))
        finally:
            if original is not sentinel:
                np.sctypes = original

    def test_openml_import_errors_are_wrapped_and_numpy_state_is_restored(self):
        sentinel = object()
        original = getattr(np, "sctypes", sentinel)
        try:
            if original is not sentinel:
                delattr(np, "sctypes")
            with (patch.object(compat, "NUMPY_VERSION", np.__version__),
                  patch.object(compat.importlib.metadata, "version", return_value=compat.OPENML_VERSION),
                  patch.object(compat.importlib, "import_module",
                               side_effect=ImportError("synthetic pinned OpenML import error"))):
                with self.assertRaisesRegex(BenchmarkContractError, "scoped OpenML") as raised:
                    compat.import_openml_scoped()
            self.assertIsInstance(raised.exception.__cause__, ImportError)
            self.assertFalse(hasattr(np, "sctypes"))
        finally:
            if original is not sentinel:
                np.sctypes = original

    def test_wrong_numpy_version_fails_before_import(self):
        with (patch.object(compat, "NUMPY_VERSION", "not-the-installed-version"),
              patch.object(compat.importlib.metadata, "version", return_value=compat.OPENML_VERSION),
              patch.object(compat.importlib, "import_module") as importer):
            with self.assertRaisesRegex(BenchmarkContractError, "requires pinned distribution versions"):
                compat.import_openml_scoped()
        importer.assert_not_called()


if __name__ == "__main__":
    unittest.main()
