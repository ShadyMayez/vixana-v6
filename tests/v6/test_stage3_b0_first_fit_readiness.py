"""Adversarial no-fit checks for the Stage 3 B0 first-fit packet."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError
from tools.release_engineering.stage3_b0_first_fit_readiness import (
    FEATURE_EVIDENCE, build_first_fit_preflight, comparator_recommendation,
    protocol_recommendation, resource_policy_recommendation,
    statistical_policy_recommendation, verify_budget_seed_policy,
    verify_comparator_capability, verify_feature_metadata_evidence,
    verify_metric_policy,
)


class FirstFitReadinessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.metadata = verify_feature_metadata_evidence()

    def test_feature_metadata_is_bound_and_digest_pinned(self):
        self.assertEqual(self.metadata["physical_fit_authority"], 0)
        self.assertEqual(self.metadata["formal_admission_status"], "FORMAL_DATASET_ADMISSION_PENDING")
        self.assertEqual({row["task_id"] for row in self.metadata["tasks"]}, {168757, 7593, 362423})
        credit = next(row for row in self.metadata["tasks"] if row["task_id"] == 168757)
        self.assertEqual(credit["target_source_order"], ["good", "bad"])
        self.assertIn("class", credit["domain_order_differences"])

    def test_metadata_mutations_fail_closed(self):
        attacks = ("wrong_task", "wrong_dataset", "wrong_feature_order", "wrong_target", "wrong_missing", "wrong_domain", "ignore_substitute", "row_id_substitute")
        for attack in attacks:
            with self.subTest(attack=attack):
                forged = deepcopy(self.metadata)
                row = next(item for item in forged["tasks"] if item["task_id"] == 168757)
                if attack == "wrong_task":
                    row["task_id"] = 999
                elif attack == "wrong_dataset":
                    row["dataset_id"] = 999
                elif attack == "wrong_feature_order":
                    row["features"][0], row["features"][1] = row["features"][1], row["features"][0]
                elif attack == "wrong_target":
                    row["features"][20]["is_target"] = False
                elif attack == "wrong_missing":
                    row["features"][0]["number_of_missing_values"] = 1
                elif attack == "wrong_domain":
                    row["features"][0]["nominal_values"] = ["forged"]
                elif attack == "ignore_substitute":
                    row["features"][0]["is_ignore"] = True
                else:
                    row["features"][0]["is_row_identifier"] = True
                forged["digest"] = canonical_digest({k: v for k, v in forged.items() if k != "digest"})
                with self.assertRaises(BenchmarkContractError):
                    build_first_fit_preflight(feature_metadata=forged)

    def test_metric_policy_rejects_positive_class_and_probability_reversal(self):
        policy = protocol_recommendation()
        verify_metric_policy(policy)
        for key, value in (("positive_class", "good"), ("class_order", ["bad", "good"])):
            forged = deepcopy(policy)
            forged["tasks"][0][key] = value
            with self.assertRaises(BenchmarkContractError):
                verify_metric_policy(forged)

    def test_wrong_comparator_build_is_rejected(self):
        valid = {"comparator": "FLAML", "framework_version": "2.7.0", "candidate_manifest_digest": "42f5cb7d180f1a9698427d369d9f88160cbdfc0595fa54361cf37f2baba74e23", "framework_runtime_status": "VERIFIED_RUNTIME_CAPABILITY", "objective_status": "VERIFIED_OBJECTIVE_FLOW", "build_digest": "0" * 64}
        verify_comparator_capability(valid)
        for field, value in (("comparator", "H2O_AUTOML"), ("framework_version", "1.0"), ("candidate_manifest_digest", "1" * 64), ("build_digest", "not-a-digest")):
            forged = dict(valid)
            forged[field] = value
            with self.assertRaises(BenchmarkContractError):
                verify_comparator_capability(forged)

    def test_budget_seed_policy_rejects_missing_or_unbounded_values(self):
        valid = {"time_limit_seconds": 300, "memory_limit_mb": 4096, "cpu_cores": 2, "root_seed": 7, "parallelism": "serial"}
        verify_budget_seed_policy(valid)
        for field, value in (("time_limit_seconds", 0), ("root_seed", None), ("parallelism", "unbounded")):
            forged = dict(valid)
            forged[field] = value
            with self.assertRaises((BenchmarkContractError, TypeError)):
                verify_budget_seed_policy(forged)

    def test_preflight_is_blocked_and_never_authorizes_worker(self):
        report = build_first_fit_preflight()
        self.assertEqual(report["readiness_status"], "BLOCKED_FIRST_FIT_AUTHORIZATION")
        self.assertEqual(report["physical_fit_authority"], 0)
        self.assertFalse(report["worker_launch_allowed"])
        self.assertEqual(report["scientific_execution"], "NOT_PERFORMED")
        self.assertEqual({item["code"] for item in report["blockers"]}, {"COMPARATOR_OBJECTIVE_CAPABILITY", "RESOURCE_SEED_POLICY", "RIGHTS_FORMAL_ADMISSION", "PROTECTED_EXECUTION_AUTHORITY", "PREDICTION_CUSTODY_SCORING"})
        self.assertEqual(report["approval_fields"]["owner_engineering_scope"]["status"], "OWNER_APPROVED_SCOPE_ONLY")
        self.assertEqual(report["approval_fields"]["owner_engineering_scope"]["root_seed"], 42)
        self.assertEqual(next(item for item in report["requirements"] if item["code"] == "SCIENCE_PROTOCOL_APPROVAL")["status"], "NOT_REQUIRED_FOR_ENGINEERING_SMOKE")

    def test_forged_approvals_and_synthetic_promotion_do_not_clear_preflight(self):
        report = build_first_fit_preflight(approvals={"owner": "synthetic-signature", "science": "forged-science"})
        self.assertEqual(report["approval_fields"]["owner_engineering_scope"]["decision"], "APPROVE_OPTION_B_CORE_ONLY_ENGINEERING_SMOKE")
        forged = deepcopy(self.metadata)
        forged["physical_fit_authority"] = 1
        forged["formal_admission_status"] = "ADMITTED"
        forged["digest"] = canonical_digest({k: v for k, v in forged.items() if k != "digest"})
        with self.assertRaises(BenchmarkContractError):
            build_first_fit_preflight(feature_metadata=forged)

    def test_returned_approval_mutation_cannot_change_future_preflights(self):
        report = build_first_fit_preflight()
        expected_digest = report["digest"]
        report["approval_fields"]["owner_engineering_scope"]["root_seed"] = 43
        report["approval_fields"]["owner_engineering_scope"]["fit_coordinates_include"].clear()
        rebuilt = build_first_fit_preflight()
        self.assertEqual(rebuilt["digest"], expected_digest)
        self.assertEqual(rebuilt["approval_fields"]["owner_engineering_scope"]["root_seed"], 42)

    def test_recommendations_keep_unresolved_candidates_and_three_task_limits(self):
        rec = comparator_recommendation()
        self.assertIn("H2O_AUTOML", rec["B"])
        self.assertIn("GAMA", rec["B"])
        self.assertIn("VIXANA_SEMANTIC", rec["C"])
        self.assertIn("VIXANA_CORE", rec["A"])
        self.assertIn("three tasks", statistical_policy_recommendation()["limits"])
        self.assertEqual(resource_policy_recommendation()["scientific_b0_option"]["maximum_slots"], 120)


if __name__ == "__main__":
    unittest.main()
