"""Adversarial tests for Stage 3 B0 runtime and first-fit closure evidence."""
from __future__ import annotations

from copy import deepcopy
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError
from tools.release_engineering.stage3_b0_runtime_qualification import (
    build_credit_g_smoke_plan,
    build_protected_execution_preflight,
    build_runtime_qualification_manifest,
    inspect_runtime_log_artifacts,
    verify_credit_g_smoke_plan,
    verify_protected_execution_preflight,
    verify_runtime_log_artifacts,
    verify_runtime_qualification_manifest,
)


class RuntimeQualificationTests(unittest.TestCase):
    def test_smoke_plan_binds_exact_credit_g_fold_zero_and_budget(self):
        plan = build_credit_g_smoke_plan()
        verify_credit_g_smoke_plan(plan)
        self.assertEqual(plan["task"]["task_id"], 168757)
        self.assertEqual(plan["task"]["dataset_id"], 31)
        self.assertEqual(plan["task"]["positive_class"], "bad")
        self.assertEqual(plan["official_fold"]["repeat"], 0)
        self.assertEqual(plan["official_fold"]["fold"], 0)
        self.assertEqual(plan["official_fold"]["test_count"], 100)
        self.assertEqual(plan["resource_policy"]["memory_limit_mb"], 4096)
        self.assertEqual(plan["resource_policy"]["time_limit_seconds"], 300)
        self.assertIsNone(plan["seed_policy"]["root_seed"])
        self.assertFalse(plan["fit_allowed"])

    def test_smoke_plan_rejects_task_fold_class_and_comparator_substitution(self):
        attacks = ("task", "fold", "positive_class", "class_order", "comparator")
        for attack in attacks:
            with self.subTest(attack=attack):
                forged = deepcopy(build_credit_g_smoke_plan())
                if attack == "task":
                    forged["task"]["task_id"] = 7593
                elif attack == "fold":
                    forged["official_fold"]["fold"] = 1
                elif attack == "positive_class":
                    forged["task"]["positive_class"] = "good"
                elif attack == "class_order":
                    forged["task"]["class_order"] = ["bad", "good"]
                else:
                    forged["comparators"][1]["comparator"] = "FLAML"
                forged["digest"] = canonical_digest({key: value for key, value in forged.items() if key != "digest"})
                with self.assertRaises(BenchmarkContractError):
                    verify_credit_g_smoke_plan(forged)

    def test_runtime_capability_is_explicitly_no_fit(self):
        manifest = build_runtime_qualification_manifest()
        verify_runtime_qualification_manifest(manifest)
        self.assertEqual(manifest["qualification_status"], "BLOCKED_RUNTIME_EVIDENCE_MISSING")
        self.assertEqual(manifest["physical_fit_authority"], 0)
        self.assertFalse(manifest["worker_launch_allowed"])
        self.assertEqual(len(manifest["environments"]), 2)
        self.assertEqual(manifest["environments"][0]["shim_import_status"], "PASS_IMPORT_ONLY")
        self.assertEqual(manifest["environments"][1]["production_runner_status"], "BLOCKED_COMPATIBILITY_PATCH_NOT_APPLIED")
        self.assertEqual(manifest["no_fit_attestation"]["predictions_generated"], False)

    def test_runtime_manifest_rejects_fit_or_synthetic_evidence_promotion(self):
        for field, value in (
            ("physical_fit_authority", 1),
            ("worker_launch_allowed", True),
            ("evidence_classification", "GENUINE_FIT_EVIDENCE"),
        ):
            with self.subTest(field=field):
                forged = deepcopy(build_runtime_qualification_manifest())
                forged[field] = value
                forged["digest"] = canonical_digest({key: item for key, item in forged.items() if key != "digest"})
                with self.assertRaises(BenchmarkContractError):
                    verify_runtime_qualification_manifest(forged)
        forged = deepcopy(build_runtime_qualification_manifest())
        forged["no_fit_attestation"]["predictions_generated"] = True
        forged["digest"] = canonical_digest({key: item for key, item in forged.items() if key != "digest"})
        with self.assertRaises(BenchmarkContractError):
            verify_runtime_qualification_manifest(forged)

    def test_runtime_manifest_rejects_runner_identity_or_digest_mutation(self):
        forged = deepcopy(build_runtime_qualification_manifest())
        forged["environments"][0]["runner_closure"]["sha256"] = "0" * 64
        forged["digest"] = canonical_digest({key: item for key, item in forged.items() if key != "digest"})
        with self.assertRaises(BenchmarkContractError):
            verify_runtime_qualification_manifest(forged)
        forged = build_runtime_qualification_manifest()
        forged["digest"] = "1" * 64
        with self.assertRaises(BenchmarkContractError):
            verify_runtime_qualification_manifest(forged)

    def test_protected_preflight_requires_authority_and_receipts(self):
        preflight = build_protected_execution_preflight()
        verify_protected_execution_preflight(preflight)
        self.assertEqual(preflight["status"], "BLOCKED_PROTECTED_EXECUTION_NOT_AUTHORIZED")
        self.assertFalse(preflight["worker_launch_allowed"])
        self.assertEqual(preflight["physical_fit_authority"], 0)
        checks = {row["code"]: row for row in preflight["checks"]}
        self.assertEqual(checks["GATE6_AUTHORIZATION"]["status"], "BLOCKED")
        self.assertEqual(checks["FAILURE_RECEIPTS"]["status"], "PASS_CONTRACT_ONLY")
        self.assertEqual(checks["NATIVE_HOST_QUALIFICATION"]["status"], "DEFERRED")
        self.assertEqual(preflight["future_path"][-1]["status"], "NO_RUNTIME_RECEIPT")

    def test_protected_preflight_digest_and_authority_mutations_fail_closed(self):
        forged = deepcopy(build_protected_execution_preflight())
        forged["worker_launch_allowed"] = True
        forged["digest"] = canonical_digest({key: item for key, item in forged.items() if key != "digest"})
        with self.assertRaises(BenchmarkContractError):
            verify_protected_execution_preflight(forged)
        forged = build_protected_execution_preflight()
        forged["digest"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            verify_protected_execution_preflight(forged)

    def test_import_only_log_hashes_are_custodied(self):
        status = verify_runtime_log_artifacts()
        self.assertEqual(status, inspect_runtime_log_artifacts())
        self.assertEqual(status["status"], "MISSING_CUSTODY_ARTIFACTS")
        self.assertEqual(
            status["missing"],
            ["core_direct", "core_shim", "tuned_both", "tuned_direct", "tuned_sctypes"],
        )
        self.assertEqual(status["changed"], [])


if __name__ == "__main__":
    unittest.main()
