"""Synthetic, no-fit tests for AMLB runner source-build and closure evidence."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering import stage3_b0_runner_closure as runner
from tools.release_engineering.stage3_b0_dependency_evidence import _dependency_graph, _preferred_wheel
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix, build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_protocol import BenchmarkProtocolDraft, proposed_b0_protocol_payload
from tools.release_engineering.stage3_benchmark_objectives import BenchmarkObjectiveBinding, proposed_objective_payload
from tools.release_engineering.stage3_b0_comparator_configs import BenchmarkComparatorConfiguration, proposed_slot_configuration_payload

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/benchmark"
SOURCE = DOCS / "stage3_b0_environments"
ARTIFACTS = ROOT / "artifacts/stage3_b0_runner_closure"
WHEELS = ROOT / "artifacts/stage3_b0_dependency_closure/wheels"
METADATA = ROOT / "artifacts/stage3_b0_dependency_closure/metadata"


def arguments(name: str) -> dict:
    return dict(input_path=DOCS / f"stage3_b0_runner_inputs/{name}_compat_runner.in",
                pylock_path=SOURCE / name / "runner_pylock.toml",
                wheel_dir=WHEELS, metadata_dir=METADATA, artifact_dir=ARTIFACTS,
                build=json.loads((SOURCE / "source_build.json").read_text()))


class SyntheticRunnerContracts(unittest.TestCase):
    def test_source_hash_identity_provenance_and_status_fail_closed(self):
        good = arguments("core")["build"]
        self.assertEqual(canonical_digest(good), runner.BUILD_DIGEST)
        changed = copy.deepcopy(good)
        changed["sources"][0]["sha256"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            runner.verify_source_build(changed, artifact_dir=ARTIFACTS)
        changed = copy.deepcopy(good)
        del changed["isolation"]
        with self.assertRaises(BenchmarkContractError):
            runner.verify_source_build(changed, artifact_dir=ARTIFACTS)
        changed = copy.deepcopy(good)
        changed["sources"][0]["version"] = "0.13.2"
        with self.assertRaises(BenchmarkContractError):
            runner.verify_source_build(changed, artifact_dir=ARTIFACTS)
        changed = copy.deepcopy(good)
        changed["wheels"][0]["sha256"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            runner.verify_source_build(changed, artifact_dir=ARTIFACTS)
        changed = copy.deepcopy(good)
        changed["runtime_status"] = "VERIFIED"
        with self.assertRaises(BenchmarkContractError):
            runner.verify_source_build(changed, artifact_dir=ARTIFACTS)

    def test_target_tags_edges_and_conflicts(self):
        with self.assertRaisesRegex(BenchmarkContractError, "no target-compatible"):
            _preferred_wheel([{"url": "https://files.pythonhosted.org/wrong-1-cp312-cp312-win_amd64.whl"}])
        graph = {"root": ("1", ["child>=2"], ">=3.11"), "child": ("2", [], ">=3.11")}
        self.assertEqual(len(_dependency_graph(["root==1"], graph)[0]), 1)
        with self.assertRaisesRegex(BenchmarkContractError, "missing transitive"):
            _dependency_graph(["root==1"], {"root": graph["root"]})
        with self.assertRaisesRegex(BenchmarkContractError, "conflicting transitive"):
            _dependency_graph(["root==1"], {**graph, "child": ("1", [], ">=3.11")})
        with self.assertRaisesRegex(BenchmarkContractError, "unsupported target Python"):
            _dependency_graph(["root==1"], {**graph, "child": ("2", [], ">=3.12")})

    def test_wrong_amlb_revision_source_wheel_and_target_rejected(self):
        kwargs = arguments("core")
        readiness_path = DOCS / "stage3_b0_runner_readiness.json"
        original = Path.read_bytes
        bad_readiness = json.loads(original(readiness_path))
        bad_readiness["source_commit"] = "0" * 40
        with patch.object(runner, "verify_source_build"), patch.object(Path, "read_bytes", autospec=True) as read:
            read.side_effect = lambda path: json.dumps(bad_readiness).encode() if path == readiness_path else original(path)
            with self.assertRaisesRegex(BenchmarkContractError, "incorrect AMLB source identity"):
                runner.build_runner_payload("VIXANA_CORE", **kwargs)
        import tomllib
        lock = tomllib.loads(kwargs["pylock_path"].read_text())
        arff = next(p for p in lock["packages"] if p["name"] == "liac-arff")
        substituted = copy.deepcopy(arff)
        substituted["wheels"][0]["url"] = "file:///tmp/liac_arff-2.5.0-py3-none-any.whl"
        with patch.object(runner, "verify_source_build"), patch.object(runner.tomllib, "loads", return_value={
            "lock-version": "1.0", "created-by": "uv", "requires-python": ">=3.11.15",
            "packages": [substituted],
        }):
            with self.assertRaisesRegex(BenchmarkContractError, "source-built wheel URL substitution"):
                runner.build_runner_payload("VIXANA_CORE", **kwargs)
        with patch.object(runner, "verify_source_build"), patch.object(runner.tomllib, "loads", return_value={
            "lock-version": "1.0", "created-by": "uv", "requires-python": ">=3.12",
            "packages": [arff],
        }):
            with self.assertRaisesRegex(BenchmarkContractError, "runner target"):
                runner.build_runner_payload("VIXANA_CORE", **kwargs)

    def test_pinned_source_and_compatibility_patch_are_separate(self):
        readiness = json.loads((DOCS / "stage3_b0_runner_readiness.json").read_text())
        self.assertEqual(readiness["source_commit"], runner.SOURCE_COMMIT)
        patch_text = (DOCS / "stage3_b0_amlb_compat.patch").read_text()
        self.assertIn("np.nan", patch_text)
        self.assertIn("pd.concat", patch_text)
        self.assertIn("a/amlb/results.py", patch_text)
        self.assertIn("a/amlb/datautils.py", patch_text)


@unittest.skipUnless(ARTIFACTS.is_dir() and WHEELS.is_dir(), "ignored local bytes unavailable")
class LocalRunnerBytes(unittest.TestCase):
    def test_four_pinned_runner_closures(self):
        for comparator, directory in runner.DIRECTORIES.items():
            with self.subTest(comparator=comparator):
                payload = json.loads((SOURCE / directory / "runner_closure.json").read_text())
                record = runner.VerifiedRunnerClosure(payload, **arguments(directory))
                self.assertEqual(record.digest, runner.RUNNER_DIGESTS[comparator])
                self.assertEqual(record.primitive()["runner_runtime_status"], "NOT_VERIFIED")
                self.assertEqual(record.primitive()["physical_fit_authority"], 0)
                self.assertEqual({x["name"] for x in payload["packages"] if x["provenance"] == "VERIFIED_SOURCE_BUILD"},
                                 {"openml", "liac-arff"})

    def test_binding_rejects_comparator_objective_and_slot_substitution(self):
        payload = json.loads((SOURCE / "core/runner_closure.json").read_text())
        # This test checks the binding boundary; byte re-verification is covered above.
        with patch.object(runner, "build_runner_payload", return_value=payload):
            record = runner.VerifiedRunnerClosure(payload, **arguments("core"))
        plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(plan), plan)
        slots = build_safe_b0_comparison_matrix(plan)
        slot = next(x for x in slots if x.comparator == "VIXANA_CORE" and x.task.task_id == 362423)
        objective = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, slot), protocol, slot)
        config = BenchmarkComparatorConfiguration(proposed_slot_configuration_payload(objective, protocol, slot), objective, protocol, slot)
        binding = runner.bind_runner_to_slot(record, config, objective, protocol, slot)
        self.assertEqual(binding["runner_digest"], runner.RUNNER_DIGESTS["VIXANA_CORE"])
        self.assertEqual(binding["runtime_status"], "NOT_VERIFIED")
        other = next(x for x in slots if x.comparator == "TUNED_RF" and x.task.task_id == 362423)
        other_obj = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, other), protocol, other)
        other_config = BenchmarkComparatorConfiguration(proposed_slot_configuration_payload(other_obj, protocol, other), other_obj, protocol, other)
        with self.assertRaises(BenchmarkContractError):
            runner.bind_runner_to_slot(record, other_config, other_obj, protocol, other)
        wrong = next(x for x in slots if x.comparator == "VIXANA_CORE" and x.task.task_id == 168757)
        wrong_obj = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, wrong), protocol, wrong)
        with self.assertRaises(BenchmarkContractError):
            runner.bind_runner_to_slot(record, config, wrong_obj, protocol, slot)
        changed = copy.deepcopy(payload)
        changed["runner_runtime_status"] = "VERIFIED"
        with patch.object(runner, "build_runner_payload", return_value=payload):
            with self.assertRaises(BenchmarkContractError):
                runner.VerifiedRunnerClosure(changed, **arguments("core"))
