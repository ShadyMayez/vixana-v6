"""No-fit integration checks for B0 comparator candidates and H2O override."""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

from tools.release_engineering import stage3_b0_comparator_configs as candidate_module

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
            self.assertEqual(entry["candidate_build_status"], "CANDIDATE_UNRESOLVED")
            self.assertIsNone(entry["dependency_resolution_evidence"])
            self.assertIsNone(entry["dependency_lock_sha256"])
            self.assertFalse(entry["candidate_runtime"]["platform_compatibility_verified"])
            self.assertTrue(all(not item["distribution_bytes_verified"]
                                for item in entry["published_top_level_artifacts"]))
            self.assertEqual([t["task_id"] for t in entry["task_objectives"]],
                             [168757, 7593, 362423])
        self.assertEqual(manifest["physical_fit_authority"], 0)

    def test_published_candidate_identity_and_missing_closure_fail_closed(self):
        entries = {e["comparator"]: e for e in proposed_candidate_manifest()["comparators"]}
        expected = {
            "VIXANA_CORE": (("numpy", "2.3.5"), ("scikit-learn", "1.8.0"),
                            ("catboost", "1.2.10")),
            "VIXANA_SEMANTIC": (), "AUTOGLUON": (("autogluon.tabular", "1.6.3"),),
            "H2O_AUTOML": (("h2o", "3.46.0.12"),),
            "FLAML": (("flaml", "2.7.0"),),
            "GAMA": (("gama", "23.0.0.post1"),),
            "TUNED_RF": (("scikit-learn", "1.8.0"),),
        }
        for comparator, packages in expected.items():
            with self.subTest(comparator=comparator):
                entry = entries[comparator]
                self.assertEqual(tuple((a["package"], a["version"])
                                       for a in entry["published_top_level_artifacts"]), packages)
                self.assertTrue(all(len(a["published_sha256"]) == 64
                                    for a in entry["published_top_level_artifacts"]))
                self.assertEqual(entry["candidate_runtime"]["python"], "CPython 3.11")
        self.assertEqual(entries["VIXANA_SEMANTIC"]["candidate_configuration"]
                         ["production_selection_integration"], None)
        self.assertEqual(entries["VIXANA_CORE"]["candidate_configuration"]
                         ["finalist_selection"], "SINGLE_INNER_SEARCH_VALIDATION_METRIC_RANKING")
        self.assertEqual(entries["TUNED_RF"]["candidate_configuration"]
                         ["framework_params"], {"n_estimators": 2000})
        self.assertEqual(entries["VIXANA_CORE"]["vixana_source_snapshot"], {
            "commit": "88614807c1b4deda62b6d312170715924f0bbc6f",
            "tree": "d8579ee47f4c133c47c50833c674d1777adceabc",
        })
        self.assertIsNone(entries["VIXANA_SEMANTIC"]["adapter_source_path"])
        self.assertEqual(entries["VIXANA_SEMANTIC"]["required_runtime_dependencies_unpinned"], [])
        for comparator in ("AUTOGLUON", "H2O_AUTOML", "FLAML", "GAMA", "TUNED_RF"):
            self.assertEqual(entries[comparator]["adapter_source_revision"],
                             "73823c55d8674761aab25520a75cbeea065ca124")
            self.assertEqual(len(entries[comparator]["adapter_source_sha256"]), 64)
        for path, digest in entries["VIXANA_SEMANTIC"]["related_source_sha256"].items():
            self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(), digest)

        slot, binding, config = self.bound(362423, "AUTOGLUON")
        original_digest = config.digest
        self.assertEqual(self.bound(362423, "AUTOGLUON")[2].digest, original_digest)
        for field, value in (("candidate_build_status", "DEPENDENCIES_VERIFIED"),
                             ("candidate_build_digest", "0" * 64)):
            altered = config.primitive()
            altered[field] = value
            with self.subTest(field=field), self.assertRaises(BenchmarkContractError):
                BenchmarkComparatorConfiguration(altered, binding, self.protocol, slot)
        self.assertIsNone(entries["AUTOGLUON"]["dependency_resolution_evidence"])
        self.assertFalse(entries["AUTOGLUON"]["dependency_closure_verified"])
        with patch.dict(candidate_module._ARTIFACTS, {"autogluon.tabular":
                        ("1.6.4", "fabricated.whl", "0" * 64, ">=3.11")}):
            with self.assertRaisesRegex(BenchmarkContractError, "source policy"):
                candidate_manifest_sha256()
        with patch.dict(candidate_module._ARTIFACTS, {"autogluon.tabular":
                        ("1.6.3", "", "", None)}):
            with self.assertRaises(BenchmarkContractError):
                candidate_manifest_sha256()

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
                                  ("candidate_build_status", "DEPENDENCIES_VERIFIED"),
                                  ("candidate_build_digest", None),
                                  ("objective_binding_digest", "0" * 64)):
            altered = config.primitive()
            altered[field] = substitute
            with self.subTest(field=field), self.assertRaises(BenchmarkContractError):
                BenchmarkComparatorConfiguration(altered, binding, self.protocol, slot)
        altered = config.primitive()
        del altered["candidate_build_digest"]
        with self.assertRaises(BenchmarkContractError):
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
