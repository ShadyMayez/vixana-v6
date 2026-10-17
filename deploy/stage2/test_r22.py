"""R22 portable static/negative checks; never execute a VIXANA import."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from build_r22_first_import_context import sha256, verify_rows_against_git_tree
import build_r22_first_import_context as context_builder
from analyze_v6_import_closure import analyze
import r22_first_import_launcher as launcher
from rehearse_complete_workspace_transition import rehearse as rehearse_all_workspace

HERE = Path(__file__).resolve().parent


class R22PortableTests(unittest.TestCase):
    def test_launcher_default_is_synthetic(self) -> None:
        dockerfile = (HERE / "Dockerfile.r22-first-import").read_text()
        self.assertIn('CMD ["--self-test"]', dockerfile)
        self.assertIn("USER 2102:2102", dockerfile)

    def test_launcher_guard_precedes_application_import(self) -> None:
        tree = ast.parse((HERE / "r22_first_import_launcher.py").read_text())
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        guard = next(node.lineno for node in ast.walk(main)
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                     and node.func.id == "install_exec_guard")
        app_import = next(node.lineno for node in ast.walk(main)
                          if isinstance(node, ast.ImportFrom)
                          and node.module == "backend.automl.v6.canonical")
        self.assertLess(guard, app_import)
        top_imports = [node for node in tree.body if isinstance(node, ast.ImportFrom)
                       and node.module and node.module.startswith("backend")]
        self.assertFalse(top_imports)

    def test_launcher_allowlist_matches_accepted_git_closure(self) -> None:
        repo = HERE.parents[1]
        if not (repo / "backend/automl/v6/canonical.py").exists():
            self.skipTest("accepted Git object database required")
        graph = analyze(repo, "backend.automl.v6.canonical")
        self.assertEqual(set(graph["modules"]), launcher.EXPECTED_MODULES)
        self.assertEqual(graph["eager_external_import_roots"], ["rfc8785"])
        self.assertEqual(graph["dynamic_import_sites"], 0)

    def test_source_attestation_blob_tamper_is_rejected_against_git_tree(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Fixture"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "fixture@example.invalid"], check=True)
            path = repo / "backend/automl/v6/fixture.py"
            path.parent.mkdir(parents=True)
            path.write_text("x = 1\n")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", "fixture"], check=True)
            head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                                  check=True, capture_output=True, text=True).stdout.strip()
            blob = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD:backend/automl/v6/fixture.py"],
                                  check=True, capture_output=True, text=True).stdout.strip()
            rows = [{"path": "backend/automl/v6/fixture.py", "mode": "100644", "blob": blob}]
            with mock.patch.object(context_builder, "COMMIT", head):
                verify_rows_against_git_tree(repo, rows)
                with self.assertRaisesRegex(ValueError, "differs from accepted Git tree"):
                    verify_rows_against_git_tree(repo, [{**rows[0], "blob": "0" * 40}])

    def test_source_attestor_rejects_tamper_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = []
            for index in range(203):
                rel = f"backend/automl/v6/fixture_{index:03d}.py"
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                raw = f"# {index}\n".encode()
                path.write_bytes(raw)
                path.chmod(0o444)
                rows.append({"path": rel, "mode": "100644", "sha256": hashlib.sha256(raw).hexdigest()})
            manifest = root / "r22-source-manifest.json"
            manifest.write_text(json.dumps({"commit": "185f2add38055e91b4c76854456d249ce28a5e58",
                                            "tree": "7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab",
                                            "files": rows}))
            with mock.patch.object(launcher, "ROOT", root), mock.patch.object(launcher, "MANIFEST", manifest):
                self.assertEqual(launcher.verify_source()["files"], 203)
                victim = root / rows[0]["path"]
                victim.chmod(0o644)
                victim.write_bytes(b"tampered")
                victim.chmod(0o444)
                with self.assertRaisesRegex(ValueError, "source byte identity changed"):
                    launcher.verify_source()
                victim.unlink()
                victim.symlink_to(root / rows[1]["path"])
                with self.assertRaisesRegex(ValueError, "source file missing or wrong type"):
                    launcher.verify_source()

    def test_sha256_detects_tamper(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "artifact"
            path.write_bytes(b"one")
            first = sha256(path)
            self.assertEqual(first, hashlib.sha256(b"one").hexdigest())
            path.write_bytes(b"two")
            self.assertNotEqual(sha256(path), first)

    def test_manifest_has_no_private_path_inputs(self) -> None:
        source = (HERE / "build_r22_first_import_context.py").read_text()
        self.assertIn('row["path"].startswith("backend/automl/v6/")', source)
        self.assertNotIn("ls-files --others", source)

    def test_complete_workspace_rehearsal_covers_ignored_nested_and_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, target = root / "source", root / "target"
            subprocess.run(["git", "init", "-q", "-b", "main", str(source)], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.name", "Fixture"], check=True)
            subprocess.run(["git", "-C", str(source), "config", "user.email", "fixture@example.invalid"], check=True)
            (source / ".gitignore").write_text("cache/\n")
            (source / "mixed").mkdir()
            (source / "mixed/tracked.txt").write_text("tracked")
            subprocess.run(["git", "-C", str(source), "add", ".gitignore", "mixed/tracked.txt"], check=True)
            subprocess.run(["git", "-C", str(source), "commit", "-qm", "fixture"], check=True)
            subprocess.run(["git", "clone", "-q", "--no-local", str(source), str(target)], check=True)
            (source / "cache").mkdir()
            (source / "cache/private.txt").write_text("not read by rehearsal")
            (source / "mixed/extra").mkdir()
            (source / "mixed/extra/.git").mkdir()
            (source / "mixed/extra/.git/config").write_text("nested marker")
            (source / "symbolic").symlink_to("cache/private.txt")
            receipt = rehearse_all_workspace(source, target)
            self.assertEqual(receipt["unit_types"], {"directory": 2, "symlink": 1})
            self.assertTrue((source / "cache/private.txt").exists())
            self.assertTrue((source / "mixed/extra/.git/config").exists())
            self.assertTrue((source / "symbolic").is_symlink())
            self.assertFalse((target / "cache").exists())


if __name__ == "__main__":
    unittest.main()
