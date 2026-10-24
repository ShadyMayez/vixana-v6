"""No-fit checks for scoped B0 wheel evidence and slot binding."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.release_engineering import stage3_b0_dependency_evidence as evidence
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_protocol import (
    BenchmarkProtocolDraft, proposed_b0_protocol_payload,
)
from tools.release_engineering.stage3_benchmark_objectives import (
    BenchmarkObjectiveBinding, proposed_objective_payload,
)
from tools.release_engineering.stage3_b0_comparator_configs import (
    BenchmarkComparatorConfiguration, proposed_slot_configuration_payload,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2, SYNTHETIC,
)

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "docs/benchmark/stage3_b0_environments"
LOCAL = ROOT / "artifacts/stage3_b0_dependency_closure"


class DependencyGraphTests(unittest.TestCase):
    def test_graph_is_deterministic_and_closes_active_extras(self):
        metadata = {
            "root": ("1.0", ["child[fast]>=2; extra == 'needed'", "base==1"], ">=3.11"),
            "child": ("2.0", ["native==1; extra == 'fast'"], ">=3.10"),
            "base": ("1.0", [], None), "native": ("1.0", [], None),
        }
        expected = evidence._dependency_graph(["root[needed]==1"], metadata)
        self.assertEqual(expected, evidence._dependency_graph(["root[needed]==1"],
                                                           dict(reversed(list(metadata.items())))))
        self.assertEqual(expected[1]["child"], ["fast"])
        self.assertEqual(len(expected[0]), 3)
        with self.assertRaisesRegex(BenchmarkContractError, "missing transitive"):
            evidence._dependency_graph(["root[needed]==1"], {k: v for k, v in metadata.items() if k != "native"})
        bad = dict(metadata)
        bad["child"] = ("1.0", metadata["child"][1], ">=3.10")
        with self.assertRaisesRegex(BenchmarkContractError, "conflicting transitive"):
            evidence._dependency_graph(["root[needed]==1"], bad)
        with self.assertRaisesRegex(BenchmarkContractError, "orphan"):
            evidence._dependency_graph(["base==1"], metadata)
        bad = dict(metadata)
        bad["native"] = ("1.0", [], ">=3.12")
        with self.assertRaisesRegex(BenchmarkContractError, "unsupported target Python"):
            evidence._dependency_graph(["root[needed]==1"], bad)

    def test_binary_tag_and_exact_root_identity(self):
        with self.assertRaisesRegex(BenchmarkContractError, "no target-compatible"):
            evidence._preferred_wheel([{"url": "https://files.pythonhosted.org/pkg-1.0-cp312-cp312-win_amd64.whl"}])
        self.assertEqual(evidence._preferred_wheel([
            {"url": "https://files.pythonhosted.org/pkg-1.0-cp311-cp311-manylinux_2_28_x86_64.whl"}
        ])["url"].split("/")[-1], "pkg-1.0-cp311-cp311-manylinux_2_28_x86_64.whl")
        with self.assertRaisesRegex(BenchmarkContractError, "root requirement"):
            evidence._dependency_graph(["root==2"], {"root": ("1.0", [], None)})
        self.assertEqual(evidence._target_marker_environment()["implementation_version"], "3.11.15")


@unittest.skipUnless((LOCAL / "wheels").is_dir(), "local read-only package evidence absent")
class LocalByteEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.environments = {}
        for comparator, directory in evidence._ENVIRONMENT_DIRS.items():
            manifest = json.loads((SOURCE / directory / "manifest.json").read_text())
            kwargs = cls.kwargs(directory)
            cls.environments[comparator] = evidence.VerifiedDependencyEnvironment(manifest, **kwargs)

    @staticmethod
    def kwargs(directory):
        return dict(input_path=SOURCE / directory / "requirements.in",
                    pylock_path=SOURCE / directory / "pylock.toml",
                    wheel_dir=LOCAL / "wheels", metadata_dir=LOCAL / "metadata")

    def test_pinned_wheel_closures_and_runtime_limits(self):
        for comparator, env in self.environments.items():
            with self.subTest(comparator=comparator):
                record = env.primitive()
                self.assertEqual(env.digest, evidence.ENVIRONMENT_DIGESTS[comparator])
                self.assertEqual(record["python_distribution_status"], "DEPENDENCY_CLOSED_CANDIDATE")
                self.assertEqual(record["framework_runtime_status"], "NOT_VERIFIED")
                self.assertEqual(record["benchmark_executable_status"], "NOT_VERIFIED")
                self.assertEqual(record["physical_fit_authority"], 0)
                self.assertTrue(record["environment_scope"])
                self.assertTrue(all(p["published_sha256"] == p["verified_sha256"]
                                    for p in record["packages"]))

    def test_substituted_manifest_bytes_and_missing_provenance_rejected(self):
        directory = "tuned_rf"
        manifest = json.loads((SOURCE / directory / "manifest.json").read_text())
        kwargs = self.kwargs(directory)
        changed = copy.deepcopy(manifest)
        changed["packages"][0]["verified_sha256"] = "0" * 64
        with self.assertRaisesRegex(BenchmarkContractError, "canonical digest"):
            evidence.VerifiedDependencyEnvironment(changed, **kwargs)
        with patch.object(evidence, "_sha256", return_value="0" * 64):
            with self.assertRaisesRegex(BenchmarkContractError, "wheel bytes"):
                evidence.build_verified_environment_payload("TUNED_RF", **kwargs)
        with self.assertRaisesRegex(BenchmarkContractError, "wheel bytes"):
            evidence.build_verified_environment_payload(
                "TUNED_RF", **{**kwargs, "wheel_dir": ROOT / "nonexistent-wheels"})
        original = Path.read_bytes
        with patch.object(evidence.Path, "read_bytes", autospec=True) as read:
            def selective(path):
                if path.parent == kwargs["metadata_dir"]:
                    raise FileNotFoundError(path)
                return original(path)
            read.side_effect = selective
            with self.assertRaisesRegex(BenchmarkContractError, "PyPI provenance missing"):
                evidence.build_verified_environment_payload("TUNED_RF", **kwargs)

    def test_slot_binding_rejects_wrong_comparator_objective_and_source(self):
        plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(plan), plan)
        slots = build_safe_b0_comparison_matrix(plan)
        slot = next(s for s in slots if s.comparator == "AUTOGLUON" and s.task.task_id == 362423)
        objective = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, slot), protocol, slot)
        config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(objective, protocol, slot), objective, protocol, slot)
        env = self.environments["AUTOGLUON"]
        binding = evidence.DependencyEnvironmentBinding(env, config, objective, protocol, slot)
        self.assertEqual(binding.primitive()["runtime_status"], "NOT_VERIFIED")
        self.assertEqual(binding.primitive()["scientific_status"], "INDEPENDENT_SCIENCE_REVIEW_PENDING")
        for schema in (RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2):
            receipt = {
                "schema": schema, "plan_digest": slot.plan_digest, "slot_digest": slot.digest,
                "slot": slot.primitive(), "metric": slot.task.metric,
                "metric_direction": "MINIMIZE", "outcome": "SUCCESS", "score": 0.75,
                "failure_detail": None, "provenance": SYNTHETIC,
                "evidence": dict.fromkeys(EVIDENCE_KEYS),
            }
            if schema == RECEIPT_SCHEMA_V2:
                receipt["development_evidence"] = {
                    "dataset_admission": "a" * 64, "split_manifest": "b" * 64,
                }
            status, _ = evidence.verify_environment_receipt_reference(
                binding, env, config, objective, protocol, slot, receipt)
            self.assertEqual(status, "OBJECTIVE_REFERENCE_ONLY_SCIENCE_REVIEW_PENDING")
            receipt["metric"] = "rmse"
            with self.assertRaises(BenchmarkContractError):
                evidence.verify_environment_receipt_reference(
                    binding, env, config, objective, protocol, slot, receipt)
        wrong_slot = next(s for s in slots if s.comparator == "FLAML" and s.task.task_id == 362423)
        wrong_objective = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, wrong_slot),
                                                     protocol, wrong_slot)
        wrong_config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(wrong_objective, protocol, wrong_slot),
            wrong_objective, protocol, wrong_slot)
        with self.assertRaises(BenchmarkContractError):
            evidence.DependencyEnvironmentBinding(env, wrong_config, wrong_objective, protocol, wrong_slot)
        other_slot = next(s for s in slots if s.comparator == "AUTOGLUON" and s.task.task_id == 168757)
        other_objective = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, other_slot),
                                                    protocol, other_slot)
        with self.assertRaises(BenchmarkContractError):
            evidence.DependencyEnvironmentBinding(env, config, other_objective, protocol, slot)
        changed = copy.deepcopy(env.primitive())
        changed["adapter_source_sha256"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            evidence.VerifiedDependencyEnvironment(changed, **self.kwargs("autogluon"))
        changed = copy.deepcopy(env.primitive())
        changed["task_objective_digests"]["362423"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            evidence.VerifiedDependencyEnvironment(changed, **self.kwargs("autogluon"))
        changed = copy.deepcopy(env.primitive())
        changed["target"]["platform"] = "win_amd64"
        with self.assertRaises(BenchmarkContractError):
            evidence.VerifiedDependencyEnvironment(changed, **self.kwargs("autogluon"))


class UnresolvedEvidenceTests(unittest.TestCase):
    def test_source_blockers_and_semantic_remain_unresolved(self):
        record = json.loads((SOURCE / "unresolved.json").read_text())
        self.assertEqual(record["physical_fit_authority"], 0)
        by_name = {row["comparator"]: row for row in record["comparators"]}
        self.assertEqual(by_name["GAMA"]["exact_blocker"], "stopit>=1.1.1")
        self.assertEqual(by_name["H2O_AUTOML"]["exact_blocker"], "h2o==3.46.0.12")
        self.assertEqual(by_name["VIXANA_SEMANTIC"]["status"], "NO_ACTIVE_B0_COMPARATOR_BUILD")
        self.assertEqual(set(evidence.ENVIRONMENT_DIGESTS),
                         {"VIXANA_CORE", "TUNED_RF", "AUTOGLUON", "FLAML"})
