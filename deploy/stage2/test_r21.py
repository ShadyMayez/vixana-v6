"""Portable R21 invariants; no application import or container launch."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from analyze_v6_import_closure import analyze
from build_r21_selected_context import build
from rehearse_git_self_containment import rehearse
from rehearse_supported_cutover import rehearse as rehearse_cutover
from rehearse_untracked_transition import move_noreplace

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("VIXANA_R21_REPO", HERE.parents[1]))


class R21PortableTests(unittest.TestCase):
    def test_disposable_git_migration_preserves_three_work_layers(self) -> None:
        receipt = rehearse()
        self.assertTrue(receipt["independent_git_directory"])
        self.assertIn("index", receipt["preserved"])
        self.assertIn("untracked", receipt["preserved"])
        self.assertFalse(receipt["live_repository_touched"])

    def test_supported_cutover_and_recovery_in_fixture(self) -> None:
        receipt = rehearse_cutover()
        self.assertTrue(receipt["linked_worktree_admin_repaired"])
        self.assertEqual(receipt["direct_git_pointer_overwrites"], 0)

    def test_create_only_move_refuses_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, target = root / "source", root / "target"
            source.write_bytes(b"original")
            target.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                move_noreplace(source, target)
            self.assertEqual(source.read_bytes(), b"original")
            self.assertEqual(target.read_bytes(), b"existing")

    def test_selected_graph_comes_from_accepted_git_objects(self) -> None:
        if not (REPO / "backend/automl/v6/stage2_execution_contract.py").exists():
            self.skipTest("accepted Git repository required for host-bound source graph")
        graph = analyze(REPO, "backend.automl.v6.stage2_execution_contract")
        self.assertEqual(graph["module_count"], 29)
        self.assertEqual(graph["vixana_modules_imported"], 0)
        self.assertIn("pyarrow", graph["eager_external_import_roots"])
        self.assertNotIn("mlflow", graph["eager_external_import_roots"])

    def test_hash_lock_and_manifest_agree(self) -> None:
        manifest = json.loads((HERE / "r21-wheel-manifest.json").read_text())
        self.assertEqual(manifest["wheel_count"], 15)
        lock = (HERE / "requirements-r21-selected-lock.txt").read_text().splitlines()[1:]
        self.assertEqual(lock, [f"{name}=={row['version']} --hash=sha256:{row['sha256']}"
                                for name, row in sorted(manifest["wheels"].items())])

    def test_missing_wheel_fails_before_output_creation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wheelhouse = root / "wheels"
            wheelhouse.mkdir()
            output = root / "out"
            with self.assertRaises(ValueError):
                build(wheelhouse, output, REPO, root / "unused-attestation")
            self.assertFalse(output.exists())

    def test_security_probe_contains_no_application_import(self) -> None:
        probe = (HERE / "synthetic_selected_abi_probe.py").read_text()
        self.assertNotIn("import backend", probe)
        self.assertNotIn("from backend", probe)
        self.assertIn("install_exec_guard()", probe)


if __name__ == "__main__":
    unittest.main()
