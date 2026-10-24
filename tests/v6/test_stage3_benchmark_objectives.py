"""Synthetic, no-fit tests for proposed B0 objective alignment."""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import unittest

import yaml

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_protocol import (
    BLOCKED, BenchmarkProtocolDraft, proposed_b0_protocol_payload,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2, SYNTHETIC,
    ValidatedBenchmarkResultReceipt,
)
from tools.release_engineering.stage3_benchmark_objectives import (
    MAPPING_ONLY, NOT_VERIFIED, PROPOSED, UNSUPPORTED,
    BenchmarkObjectiveBinding, candidate_config_sha256,
    proposed_objective_payload, verify_objective_receipt_reference,
)


class Stage3BenchmarkObjectiveTests(unittest.TestCase):
    def setUp(self):
        self.plan = build_safe_b0_dry_run(
            budget=NormalizedBudget(240, 1024, 2, 20261019, 24),
        )
        self.slots = build_safe_b0_comparison_matrix(self.plan)
        self.protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(self.plan), self.plan)

    def slot(self, task_id, comparator):
        return next(slot for slot in self.slots
                    if slot.task.task_id == task_id and slot.comparator == comparator)

    def binding(self, task_id, comparator):
        slot = self.slot(task_id, comparator)
        return BenchmarkObjectiveBinding(
            proposed_objective_payload(self.protocol, slot), self.protocol, slot,
        )

    def receipt(self, slot, schema):
        raw = {
            "schema": schema, "plan_digest": slot.plan_digest,
            "slot_digest": slot.digest, "slot": slot.primitive(),
            "metric": slot.task.metric,
            "metric_direction": "MAXIMIZE" if slot.task.metric == "roc_auc" else "MINIMIZE",
            "outcome": "SUCCESS", "score": 0.75,
            "failure_detail": None, "provenance": SYNTHETIC,
            "evidence": dict.fromkeys(EVIDENCE_KEYS),
        }
        if schema == RECEIPT_SCHEMA_V2:
            raw["development_evidence"] = {
                "dataset_admission": "a" * 64, "split_manifest": "b" * 64,
            }
        return raw

    def test_exact_metric_policy_direction_and_openml_measure_are_separate(self):
        expected = [
            (168757, "roc_auc", "MAXIMIZE", "predictive_accuracy", "auc"),
            (7593, "log_loss", "MINIMIZE", [], "logloss"),
            (362423, "mean_absolute_error", "MINIMIZE", "mean_absolute_error", "mae"),
        ]
        for task_id, metric, direction, openml_metric, amlb_metric in expected:
            with self.subTest(task_id=task_id):
                record = self.binding(task_id, "AUTOGLUON").primitive()
                self.assertEqual(record["primary_metric"], metric)
                self.assertEqual(record["primary_direction"], direction)
                self.assertEqual(record["openml_evaluation_measure"], openml_metric)
                self.assertEqual(record["amlb_task_metric"], amlb_metric)
                self.assertEqual(record["prediction_requirement"],
                                 "SCALAR" if task_id == 362423 else "CLASS_PROBABILITIES")
                self.assertEqual(record["governance_status"], PROPOSED)
                self.assertFalse(record["runtime_objective_verified"])
        self.assertEqual(self.protocol.readiness_status, BLOCKED)
        self.assertIn("metric_policy_decision_ref", self.protocol.unresolved_decisions)

    def test_amlb_candidate_yaml_parses_with_mae_first_and_stable_digest(self):
        path = Path("docs/benchmark/stage3_b0_amlb_candidate.yaml")
        raw = path.read_bytes()
        self.assertEqual(candidate_config_sha256(), hashlib.sha256(raw).hexdigest())
        definitions = yaml.safe_load(raw)
        self.assertEqual([item["openml_task_id"] for item in definitions],
                         [168757, 7593, 362423])
        self.assertEqual([item["metric"][0] for item in definitions],
                         ["auc", "logloss", "mae"])
        self.assertEqual([item["folds"] for item in definitions], [10, 10, 10])
        self.assertEqual(canonical_digest(definitions),
                         "12993019cffde428d7fe29cd1926f8512a18cefed4cbc08268661ee54cdbd696")

    def test_synthetic_amlb_taskconfig_metric_flow_detects_rmse_default(self):
        definitions = yaml.safe_load(Path(
            "docs/benchmark/stage3_b0_amlb_candidate.yaml").read_text(encoding="utf-8"))
        for definition in definitions:
            # Mirrors the pinned AMLB TaskConfig first-metric rule without importing AMLB.
            config_metric = definition["metric"][0]
            slot = self.slot(definition["openml_task_id"], "AUTOGLUON")
            self.assertEqual(proposed_objective_payload(
                self.protocol, slot)["amlb_task_metric"], config_metric)
        default_regression_metrics = ["rmse", "r2", "mae"]
        self.assertNotEqual(default_regression_metrics[0], definitions[2]["metric"][0])
        slot = self.slot(362423, "AUTOGLUON")
        substituted = proposed_objective_payload(self.protocol, slot)
        substituted["amlb_task_metric"] = default_regression_metrics[0]
        with self.assertRaises(BenchmarkContractError):
            BenchmarkObjectiveBinding(substituted, self.protocol, slot)

    def test_comparator_states_and_scoring_transforms_are_exact(self):
        expected = {
            "AUTOGLUON": ("mean_absolute_error", MAPPING_ONLY, "FRAMEWORK_INTERNAL_OR_IDENTITY"),
            "FLAML": ("mae", MAPPING_ONLY, "FRAMEWORK_INTERNAL_OR_IDENTITY"),
            "GAMA": ("neg_mean_absolute_error", MAPPING_ONLY, "NEGATE_LOSS_FOR_MAXIMIZING_SCORER"),
            "TUNED_RF": ("neg_mean_absolute_error", MAPPING_ONLY, "NEGATE_LOSS_FOR_MAXIMIZING_SCORER"),
            "H2O_AUTOML": ("mae", NOT_VERIFIED, "FRAMEWORK_INTERNAL_OR_IDENTITY"),
            "VIXANA_CORE": ("mae", NOT_VERIFIED, "FRAMEWORK_INTERNAL_OR_IDENTITY"),
            "VIXANA_SEMANTIC": (None, NOT_VERIFIED, None),
        }
        for comparator, result in expected.items():
            with self.subTest(comparator=comparator):
                record = self.binding(362423, comparator).primitive()
                self.assertEqual((record["runner_metric_argument"], record["support_state"],
                                  record["scoring_transform"]), result)
                self.assertIsNone(record["comparator_build_config_digest"])
        self.assertEqual(self.binding(168757, "FLAML").primitive()["scoring_transform"],
                         "ONE_MINUS_AUC_INTERNAL")
        self.assertEqual(self.binding(168757, "H2O_AUTOML").primitive()["selection_use"],
                         "SORT_AND_STOPPING_OVERRIDE_PROPOSED_RUNTIME_UNVERIFIED")

    def test_substitution_and_false_verification_rejected(self):
        slot = self.slot(362423, "AUTOGLUON")
        cases = {
            "primary_metric": "root_mean_squared_error",
            "primary_direction": "MAXIMIZE",
            "requested_optimization_objective": "rmse",
            "runner_metric_argument": "rmse",
            "support_state": "FULLY_VERIFIED",
            "runtime_objective_verified": True,
            "comparator": "GAMA",
            "slot_digest": "0" * 64,
            "protocol_digest": "0" * 64,
            "candidate_config_sha256": "0" * 64,
            "governance_status": "APPROVED",
        }
        for key, value in cases.items():
            with self.subTest(key=key):
                raw = proposed_objective_payload(self.protocol, slot)
                raw[key] = value
                with self.assertRaises(BenchmarkContractError):
                    BenchmarkObjectiveBinding(raw, self.protocol, slot)
        raw = proposed_objective_payload(self.protocol, slot)
        raw["task"]["task_id"] = 168757
        with self.assertRaises(BenchmarkContractError):
            BenchmarkObjectiveBinding(raw, self.protocol, slot)

    def test_immutable_binding_and_wrong_slot_rejected(self):
        slot = self.slot(168757, "AUTOGLUON")
        raw = proposed_objective_payload(self.protocol, slot)
        binding = BenchmarkObjectiveBinding(raw, self.protocol, slot)
        digest = binding.digest
        raw["task"]["dataset_id"] = 999
        binding.primitive()["task"]["dataset_id"] = 999
        self.assertEqual(binding.digest, digest)
        self.assertEqual(binding.primitive()["task"]["dataset_id"], 31)
        with self.assertRaises(BenchmarkContractError):
            BenchmarkObjectiveBinding(binding.primitive(), self.protocol,
                                      self.slot(168757, "FLAML"))

    def test_receipt_v1_v2_binding_and_unverified_objective_refusal(self):
        slot = self.slot(168757, "AUTOGLUON")
        binding = self.binding(168757, "AUTOGLUON")
        for schema in (RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2):
            with self.subTest(schema=schema):
                status, receipt = verify_objective_receipt_reference(
                    binding, self.protocol, slot, self.receipt(slot, schema),
                )
                self.assertEqual(status, "OBJECTIVE_REFERENCE_ONLY_SCIENCE_REVIEW_PENDING")
                self.assertEqual(receipt.evidence_status, "SYNTHETIC_DEVELOPMENT_ONLY")
        raw = self.receipt(slot, RECEIPT_SCHEMA)
        raw["metric"] = "accuracy"
        with self.assertRaises(BenchmarkContractError):
            verify_objective_receipt_reference(binding, self.protocol, slot, raw)
        for comparator in ("H2O_AUTOML", "VIXANA_CORE", "VIXANA_SEMANTIC"):
            unverified_slot = self.slot(362423, comparator)
            unverified = self.binding(362423, comparator)
            receipt = self.receipt(unverified_slot, RECEIPT_SCHEMA)
            self.assertEqual(ValidatedBenchmarkResultReceipt(
                receipt, unverified_slot).evidence_status, "SYNTHETIC_DEVELOPMENT_ONLY")
            with self.assertRaisesRegex(BenchmarkContractError, "unverified optimization"):
                verify_objective_receipt_reference(
                    unverified, self.protocol, unverified_slot, receipt,
                )

    def test_module_remains_no_fit(self):
        tree = ast.parse(Path("tools/release_engineering/stage3_benchmark_objectives.py")
                         .read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(imported.isdisjoint({
            "subprocess", "socket", "requests", "urllib", "openml", "sklearn",
            "autogluon", "flaml", "h2o", "gama",
        }))


if __name__ == "__main__":
    unittest.main()
