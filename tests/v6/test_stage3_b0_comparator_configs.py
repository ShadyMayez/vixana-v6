"""No-fit integration checks for B0 comparator candidates and H2O override."""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import unittest

from tools.release_engineering.stage3_benchmark_readiness import (
    ALLOWED_COMPARATORS, BenchmarkContractError, NormalizedBudget,
    build_safe_b0_comparison_matrix, build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_protocol import (
    BLOCKED, BenchmarkProtocolDraft, proposed_b0_protocol_payload,
)
from tools.release_engineering.stage3_benchmark_objectives import (
    BenchmarkObjectiveBinding, proposed_objective_payload,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2, SYNTHETIC,
)
from tools.release_engineering.stage3_b0_comparator_configs import (
    BenchmarkComparatorConfiguration, MANIFEST_SHA256, candidate_manifest_sha256,
    proposed_candidate_manifest, proposed_slot_configuration_payload,
    verify_configured_receipt_reference,
)
from tools.release_engineering.stage3_h2o_b0_objective import (
    H2OB0ObjectiveOverride, h2o_constructor_objectives, proposed_h2o_override,
)


class B0ComparatorConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        self.slots = build_safe_b0_comparison_matrix(self.plan)
        self.protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(self.plan), self.plan)

    def bound(self, task_id, comparator):
        slot = next(s for s in self.slots if s.task.task_id == task_id and s.comparator == comparator)
        binding = BenchmarkObjectiveBinding(proposed_objective_payload(self.protocol, slot),
                                            self.protocol, slot)
        config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(binding, self.protocol, slot),
            binding, self.protocol, slot)
        return slot, binding, config

    @staticmethod
    def receipt(slot, schema):
        payload = {
            "schema": schema, "plan_digest": slot.plan_digest,
            "slot_digest": slot.digest, "slot": slot.primitive(),
            "metric": slot.task.metric,
            "metric_direction": "MAXIMIZE" if slot.task.metric == "roc_auc" else "MINIMIZE",
            "outcome": "SUCCESS", "score": 0.75, "failure_detail": None,
            "provenance": SYNTHETIC, "evidence": dict.fromkeys(EVIDENCE_KEYS),
        }
        if schema == RECEIPT_SCHEMA_V2:
            payload["development_evidence"] = {
                "dataset_admission": "a" * 64, "split_manifest": "b" * 64,
            }
        return payload

    def test_manifest_has_exact_seven_and_three_explicit_objectives(self):
        self.assertEqual(candidate_manifest_sha256(), MANIFEST_SHA256)
        self.assertEqual(hashlib.sha256(Path("docs/benchmark/stage3_b0_comparator_candidates.json")
                                        .read_bytes()).hexdigest(), MANIFEST_SHA256)
        manifest = proposed_candidate_manifest()
        self.assertEqual(tuple(e["comparator"] for e in manifest["comparators"]), ALLOWED_COMPARATORS)
        self.assertEqual(self.protocol.readiness_status, BLOCKED)
        for entry in manifest["comparators"]:
            self.assertIsNone(entry["exact_build_artifact"])
            self.assertFalse(entry["dependency_closure_verified"])
            self.assertEqual(entry["runtime_verification_status"], "NOT_VERIFIED")
            self.assertEqual([t["task_id"] for t in entry["task_objectives"]],
                             [168757, 7593, 362423])
        self.assertEqual(manifest["physical_fit_authority"], 0)

    def test_h2o_config_forwards_sort_and_stopping_without_fallback(self):
        expected = {
            168757: ("roc_auc", "auc", "AUC", "AUC"),
            7593: ("log_loss", "logloss", "logloss", "logloss"),
            362423: ("mean_absolute_error", "mae", "mae", "MAE"),
        }
        for task_id, (metric, amlb, sort_metric, stopping_metric) in expected.items():
            with self.subTest(task_id=task_id):
                override = H2OB0ObjectiveOverride(proposed_h2o_override(task_id, metric))
                args = h2o_constructor_objectives(override, amlb)
                seen = []
                def fake_h2o_automl(**kwargs):
                    seen.append(kwargs)
                fake_h2o_automl(**args)
                self.assertEqual(seen, [{"sort_metric": sort_metric,
                                         "stopping_metric": stopping_metric}])
                slot, binding, config = self.bound(task_id, "H2O_AUTOML")
                self.assertEqual(config.primitive()["h2o_override_digest"], override.digest)
                self.assertEqual(binding.primitive()["runner_metric_argument"], sort_metric)
                self.assertFalse(config.primitive()["runtime_objective_verified"])
                with self.assertRaises(BenchmarkContractError):
                    h2o_constructor_objectives(override, "rmse")
        with self.assertRaises(BenchmarkContractError):
            proposed_h2o_override(362423, "rmse")
        with self.assertRaises(BenchmarkContractError):
            proposed_h2o_override(999, "mean_absolute_error")
        bad = proposed_h2o_override(362423, "mean_absolute_error")
        bad["framework_params"]["stopping_metric"] = "RMSE"
        with self.assertRaises(BenchmarkContractError):
            H2OB0ObjectiveOverride(bad)

    def test_configuration_identity_and_receipt_v1_v2_remain_reference_only(self):
        slot, binding, config = self.bound(362423, "GAMA")
        record = config.primitive()
        self.assertEqual(record["runner_objective"], "neg_mean_absolute_error")
        self.assertEqual(record["direction"], "MINIMIZE")
        self.assertEqual(binding.primitive()["runner_metric_direction"], "MAXIMIZE")
        self.assertEqual(binding.primitive()["scoring_transform"],
                         "NEGATE_LOSS_FOR_MAXIMIZING_SCORER")
        self.assertIsNone(record["exact_build_artifact"])
        for schema in (RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2):
            status, receipt = verify_configured_receipt_reference(
                config, binding, self.protocol, slot, self.receipt(slot, schema))
            self.assertEqual(status, "OBJECTIVE_REFERENCE_ONLY_SCIENCE_REVIEW_PENDING")
            self.assertEqual(receipt.evidence_status, "SYNTHETIC_DEVELOPMENT_ONLY")
        wrong = self.receipt(slot, RECEIPT_SCHEMA)
        wrong["metric"] = "rmse"
        with self.assertRaises(BenchmarkContractError):
            verify_configured_receipt_reference(config, binding, self.protocol, slot, wrong)
        for field, substitute in (("comparator", "FLAML"), ("task_id", 168757),
                                  ("primary_metric", "rmse"), ("direction", "MAXIMIZE"),
                                  ("runtime_objective_verified", True),
                                  ("exact_build_artifact", "fabricated"),
                                  ("manifest_sha256", "0" * 64),
                                  ("objective_binding_digest", "0" * 64)):
            altered = config.primitive()
            altered[field] = substitute
            with self.subTest(field=field), self.assertRaises(BenchmarkContractError):
                BenchmarkComparatorConfiguration(altered, binding, self.protocol, slot)
        self.assertEqual(config.primitive(), record)
        other_slot, _, _ = self.bound(168757, "GAMA")
        with self.assertRaises(BenchmarkContractError):
            BenchmarkComparatorConfiguration(record, binding, self.protocol, other_slot)

    def test_unverified_core_semantic_h2o_cannot_claim_receipt(self):
        for comparator in ("VIXANA_CORE", "VIXANA_SEMANTIC", "H2O_AUTOML"):
            slot, binding, config = self.bound(362423, comparator)
            with self.subTest(comparator=comparator), self.assertRaisesRegex(
                    BenchmarkContractError, "unverified optimization"):
                verify_configured_receipt_reference(
                    config, binding, self.protocol, slot, self.receipt(slot, RECEIPT_SCHEMA_V2))

    def test_contract_modules_remain_no_fit(self):
        for name in ("stage3_b0_comparator_configs.py", "stage3_h2o_b0_objective.py"):
            tree = ast.parse((Path("tools/release_engineering") / name).read_text())
            imports = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.add(node.module.split(".")[0])
            self.assertTrue(imports.isdisjoint({"h2o", "autogluon", "flaml", "gama",
                                                "sklearn", "subprocess", "requests", "urllib"}))
