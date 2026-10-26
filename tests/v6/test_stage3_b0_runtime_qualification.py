"""Adversarial tests for Stage 3 B0 runtime and first-fit closure evidence."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError
from tools.release_engineering.stage3_b0_runtime_qualification import (
    build_credit_g_smoke_plan,
    build_protected_execution_preflight,
    build_runtime_qualification_manifest,
    inspect_runtime_log_artifacts,
    inspect_historical_runtime_log_artifacts,
    verify_credit_g_smoke_plan,
    verify_protected_execution_preflight,
    verify_runtime_log_artifacts,
    verify_runtime_qualification_manifest,
)
from tools.release_engineering import stage3_b0_candidate_import_probe as candidate_probe
from tools.release_engineering import stage3_b0_runner_import_probe as runner_probe
from tools.release_engineering import stage3_b0_core_candidate_identity as core_candidate_identity


class RuntimeQualificationTests(unittest.TestCase):
    def test_candidate_library_imports_are_separate_from_runner_qualification(self):
        evidence = candidate_probe.load_candidate_import_observations()
        self.assertEqual(candidate_probe.inspect_candidate_import_observations()["status"], "VERIFIED")
        self.assertEqual(evidence["physical_fit_authority"], 0)
        self.assertEqual(
            evidence["purpose"],
            "CANDIDATE_MODEL_LIBRARY_IMPORTS_ONLY_NOT_AMLB_RUNNER_QUALIFICATION",
        )
        self.assertEqual(evidence["observations"]["VIXANA_CORE"]["status"], "PASS_IMPORT_ONLY")
        self.assertEqual(evidence["observations"]["TUNED_RF"]["status"], "PASS_IMPORT_ONLY")
        manifest = build_runtime_qualification_manifest()
        self.assertEqual(manifest["qualification_status"], "BLOCKED_RUNTIME_CAPABILITY")
        self.assertEqual(manifest["candidate_library_import_evidence"]["status"], "VERIFIED")
        self.assertEqual(manifest["candidate_adapter_source_evidence"]["VIXANA_CORE"]["status"], "SOURCE_CHANGED")
        self.assertEqual(manifest["candidate_adapter_source_evidence"]["TUNED_RF"]["status"], "MATCH")
        self.assertEqual(manifest["fresh_runner_import_evidence"]["status"], "VERIFIED")
        self.assertEqual(manifest["core_mainline_import_evidence"]["status"], "VERIFIED_CORE_ADAPTER_SCORER_NO_FIT")
        self.assertEqual(
            manifest["core_mainline_import_evidence"]["adapter_ids"],
            ["logistic_regression", "hist_gradient_boosting", "extra_trees", "catboost"],
        )
        self.assertEqual(
            manifest["core_mainline_import_evidence"]["synthetic_objective_check"]["positive_class"],
            "bad",
        )
        self.assertEqual(
            manifest["core_production_candidate_identity"]["status"],
            "IDENTITY_BOUND_REVIEW_REQUIRED_NOT_QUALIFIED",
        )
        self.assertEqual(manifest["environments"][0]["production_runner_status"],
                         "MAINLINE_IMPORT_PASS_CORE_EXECUTION_SCOPE_SOURCE_PIN_DRIFT")
        self.assertEqual(manifest["historical_runtime_log_evidence"]["status"], "MISSING_HISTORICAL_ARTIFACTS")

    def test_fresh_runner_imports_record_exact_blockers_without_fit(self):
        evidence = runner_probe.inspect_runner_import_observations()
        self.assertEqual(evidence["status"], "VERIFIED")
        self.assertEqual(set(evidence["log_digests"]), set(runner_probe.LOGS))
        self.assertEqual(evidence["outcomes"]["core_production"]["outcome"], "IMPORT_FAILED")
        production_log = json.loads((runner_probe.ROOT / runner_probe.OUTPUT_DIR / "core_production.log").read_text())
        self.assertFalse(production_log["production_mainline_imported"])
        self.assertFalse(production_log["openml_imported_by_production_mainline"])
        self.assertIn("rfc8785", evidence["outcomes"]["core_production"]["exception_message"])
        self.assertEqual(evidence["outcomes"]["core_shim"]["outcome"], "IMPORTS_SUCCEEDED")
        self.assertEqual(evidence["outcomes"]["tuned_sctypes"]["exception_message"], "No module named 'pip'")
        self.assertEqual(evidence["outcomes"]["tuned_both"]["exception_message"], "No module named 'pip'")

    def test_core_candidate_identity_binds_current_source_and_locked_scope_without_qualification(self):
        record = core_candidate_identity.inspect_candidate_identity()
        self.assertEqual(record["execution_qualification"], "NOT_ESTABLISHED_BY_IMPORT_ONLY_EVIDENCE")
        self.assertEqual(record["evidence"]["physical_fit_authority"], 0)
        self.assertFalse(record["evidence"]["fit_called"])
        self.assertEqual(record["environment"]["package_count"], 25)
        self.assertEqual(len(record["source_closure_sha256"]), 41)

    def test_fresh_runner_import_custody_rejects_missing_and_changed_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report = root / "docs/benchmark/stage3_b0_runner_import_observations.json"
            report.parent.mkdir(parents=True)
            shutil.copyfile(runner_probe.ROOT / "docs/benchmark/stage3_b0_runner_import_observations.json", report)
            out = root / runner_probe.OUTPUT_DIR
            out.mkdir(parents=True)
            for key in runner_probe.LOGS:
                source = runner_probe.ROOT / runner_probe.OUTPUT_DIR / f"{key}.log"
                shutil.copyfile(source, out / f"{key}.log")
            missing_path = out / "tuned_both.log"
            missing_path.unlink()
            with patch.object(runner_probe, "ROOT", root):
                status = runner_probe.inspect_runner_import_observations(repo_root=root)
                self.assertEqual(status["status"], "MISSING_CUSTODY_ARTIFACTS")
                self.assertEqual(status["missing"], ["tuned_both"])
                missing_path.write_text("altered\n")
                status = runner_probe.inspect_runner_import_observations(repo_root=root)
                self.assertEqual(status["status"], "INVALID_CUSTODY_ARTIFACTS")
                self.assertEqual(status["changed"], ["tuned_both"])

    def _candidate_evidence_fixture(self, root: Path):
        evidence_path = Path("docs/benchmark/stage3_b0_candidate_library_import_observations.json")
        (root / evidence_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(candidate_probe.ROOT / evidence_path, root / evidence_path)
        for directory in ("core", "tuned_rf"):
            source = candidate_probe.ROOT / "docs/benchmark/stage3_b0_environments" / directory
            target = root / "docs/benchmark/stage3_b0_environments" / directory
            target.mkdir(parents=True, exist_ok=True)
            for name in ("manifest.json", "pylock.toml"):
                shutil.copyfile(source / name, target / name)
        output = root / candidate_probe.OBSERVATION_DIR
        output.mkdir(parents=True, exist_ok=True)
        for directory in ("core", "tuned_rf"):
            shutil.copyfile(
                candidate_probe.ROOT / candidate_probe.OBSERVATION_DIR / f"{directory}.jsonl",
                output / f"{directory}.jsonl",
            )
        return json.loads((root / evidence_path).read_text())

    def test_candidate_import_custody_rejects_missing_or_altered_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._candidate_evidence_fixture(root)
            tuned_log = root / candidate_probe.OBSERVATION_DIR / "tuned_rf.jsonl"
            tuned_log.unlink()
            with patch.object(candidate_probe, "ROOT", root):
                status = candidate_probe.inspect_candidate_import_observations(repo_root=root)
                self.assertEqual(status["status"], "MISSING_CUSTODY_ARTIFACTS")
                self.assertEqual(status["missing"], ["TUNED_RF"])
                tuned_log.write_text("altered\n")
                status = candidate_probe.inspect_candidate_import_observations(repo_root=root)
                self.assertEqual(status["status"], "INVALID_CUSTODY_ARTIFACTS")
                self.assertEqual(status["changed"], ["TUNED_RF"])

    def test_candidate_import_custody_rejects_wrong_identity_and_lock(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = self._candidate_evidence_fixture(root)
            evidence["observations"]["VIXANA_CORE"]["observed"]["comparator"] = "TUNED_RF"
            evidence["digest"] = canonical_digest({k: v for k, v in evidence.items() if k != "digest"})
            path = root / "docs/benchmark/stage3_b0_candidate_library_import_observations.json"
            path.write_text(json.dumps(evidence))
            with patch.object(candidate_probe, "ROOT", root):
                with self.assertRaises(BenchmarkContractError):
                    candidate_probe.verify_candidate_import_observations(evidence, repo_root=root)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            evidence = self._candidate_evidence_fixture(root)
            lock = root / "docs/benchmark/stage3_b0_environments/core/pylock.toml"
            lock.write_text(lock.read_text() + "\n# changed\n")
            with patch.object(candidate_probe, "ROOT", root):
                with self.assertRaises(BenchmarkContractError):
                    candidate_probe.verify_candidate_import_observations(evidence, repo_root=root)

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
        self.assertEqual(plan["seed_policy"]["root_seed"], 42)
        self.assertEqual(plan["seed_policy"]["derived_slot_seed"], 999734655)
        self.assertEqual(plan["status"], "OWNER_APPROVED_SCOPE_AND_SEED_PENDING_GATES")
        self.assertEqual(plan["owner_scope_decision"]["decision"], "APPROVE_OPTION_B_CORE_ONLY_ENGINEERING_SMOKE")
        self.assertEqual([row["comparator"] for row in plan["comparators"]], ["VIXANA_CORE"])
        self.assertEqual(plan["comparators"][0]["fit_coordinates_per_slot"], 17)
        self.assertFalse(plan["owner_scope_decision"]["fit_authority_granted"])
        self.assertFalse(plan["fit_allowed"])

    def test_smoke_plan_rejects_task_fold_class_and_comparator_substitution(self):
        attacks = ("task", "fold", "positive_class", "class_order", "comparator", "root_seed", "derived_seed")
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
                elif attack == "root_seed":
                    forged["seed_policy"]["root_seed"] = 43
                elif attack == "derived_seed":
                    forged["seed_policy"]["derived_slot_seed"] += 1
                else:
                    forged["comparators"][0]["comparator"] = "FLAML"
                forged["digest"] = canonical_digest({key: value for key, value in forged.items() if key != "digest"})
                with self.assertRaises(BenchmarkContractError):
                    verify_credit_g_smoke_plan(forged)

    def test_returned_owner_decision_cannot_mutate_future_plans(self):
        plan = build_credit_g_smoke_plan()
        expected_digest = plan["digest"]
        plan["owner_scope_decision"]["root_seed"] = 43
        plan["owner_scope_decision"]["fit_coordinates_include"].clear()
        rebuilt = build_credit_g_smoke_plan()
        self.assertEqual(rebuilt["digest"], expected_digest)
        self.assertEqual(rebuilt["owner_scope_decision"]["root_seed"], 42)
        self.assertEqual(rebuilt["owner_scope_decision"]["fit_coordinates_include"], ["internal_search", "locked_refit"])

    def test_runtime_capability_is_explicitly_no_fit(self):
        manifest = build_runtime_qualification_manifest()
        verify_runtime_qualification_manifest(manifest)
        self.assertEqual(manifest["qualification_status"], "BLOCKED_RUNTIME_CAPABILITY")
        self.assertEqual(manifest["physical_fit_authority"], 0)
        self.assertFalse(manifest["worker_launch_allowed"])
        self.assertEqual(len(manifest["environments"]), 2)
        self.assertEqual(
            manifest["environments"][0]["shim_import_status"],
            "OPENML_LOADER_PASS_IMPORT_ONLY_SCOPED_STATE_RESTORED",
        )
        self.assertEqual(manifest["environments"][1]["production_runner_status"], "BLOCKED_RUNNER_BOOTSTRAP_PIP_MISSING_AND_COMPATIBILITY_PATCH_NOT_APPLIED")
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
        self.assertEqual(status["status"], "VERIFIED")
        self.assertEqual(status["missing"], [])
        self.assertEqual(status["changed"], [])
        historical = inspect_historical_runtime_log_artifacts()
        self.assertEqual(historical["status"], "MISSING_HISTORICAL_ARTIFACTS")
        self.assertEqual(historical["missing"], ["core_direct", "core_shim", "tuned_both", "tuned_direct", "tuned_sctypes"])


if __name__ == "__main__":
    unittest.main()
