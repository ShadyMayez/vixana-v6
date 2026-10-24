"""Synthetic, no-fit task-to-Core-reference-to-receipt integration."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, BenchmarkExecutionRefused, NormalizedBudget,
    build_safe_b0_comparison_matrix, build_safe_b0_dry_run,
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
from tools.release_engineering.stage3_b0_dependency_evidence import (
    DependencyEnvironmentBinding, VerifiedDependencyEnvironment,
)
from tools.release_engineering.stage3_b0_core_scopes import VerifiedCoreScope
from tools.release_engineering.stage3_official_split_evidence import pinned_official_splits
from tools.release_engineering.stage3_b0_core_adapter import (
    CoreB0AdapterContract, FUTURE_INPUT_SCHEMA, FUTURE_OUTPUT_SCHEMA,
)
from tools.release_engineering import stage3_b0_core_adapter as adapter_module
from tools.release_engineering import stage3_benchmark_objectives as objectives_module
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA_V2, SYNTHETIC,
)

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "artifacts/stage3_b0_dependency_closure"
SOURCE = ROOT / "docs/benchmark/stage3_b0_environments/core"


@unittest.skipUnless((EVIDENCE / "wheels").is_dir(), "ignored wheel bytes unavailable")
class CoreB0AdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        cls.protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(plan), plan)
        cls.slots = build_safe_b0_comparison_matrix(plan)
        cls.environment = VerifiedDependencyEnvironment(
            json.loads((SOURCE / "manifest.json").read_text()),
            input_path=SOURCE / "requirements.in", pylock_path=SOURCE / "pylock.toml",
            wheel_dir=EVIDENCE / "wheels", metadata_dir=EVIDENCE / "metadata")
        cls.splits = pinned_official_splits()
        cls.scopes = {}
        for scope in ("core_no_fit", "core_execution"):
            source = SOURCE.parent / scope
            cls.scopes[scope] = VerifiedCoreScope(
                json.loads((source / "manifest.json").read_text()),
                input_path=source / "requirements.in", lock_path=source / "pylock.toml",
                wheel_dir=EVIDENCE / "wheels", metadata_dir=EVIDENCE / "metadata")

    def bound(self, task_id, comparator="VIXANA_CORE", protocol=None, fold=0, split=None,
              environment=None):
        protocol = protocol or self.protocol
        slot = next(s for s in self.slots if s.task.task_id == task_id
                    and s.comparator == comparator)
        objective = BenchmarkObjectiveBinding(proposed_objective_payload(protocol, slot), protocol, slot)
        config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(objective, protocol, slot),
            objective, protocol, slot)
        env = environment or self.environment
        if comparator != "VIXANA_CORE":
            return CoreB0AdapterContract(protocol, slot, objective, config, env,
                                         None, split or self.splits[task_id],
                                         self.scopes["core_no_fit"], self.scopes["core_execution"],
                                         fold=fold)
        binding = DependencyEnvironmentBinding(env, config, objective, protocol, slot)
        return CoreB0AdapterContract(protocol, slot, objective, config, env,
                                     binding, split or self.splits[task_id],
                                     self.scopes["core_no_fit"], self.scopes["core_execution"],
                                     fold=fold)

    def receipt(self, adapter, slot):
        synthetic_dataset = canonical_digest({"synthetic_fixture": "no dataset admitted"})
        return synthetic_dataset, {
            "schema": RECEIPT_SCHEMA_V2, "plan_digest": slot.plan_digest,
            "slot_digest": slot.digest, "slot": slot.primitive(),
            "metric": slot.task.metric,
            "metric_direction": "MAXIMIZE" if slot.task.metric == "roc_auc" else "MINIMIZE",
            "outcome": "INCOMPLETE_EVIDENCE", "score": None,
            "failure_detail": "synthetic no-fit integration reference only",
            "provenance": SYNTHETIC, "evidence": dict.fromkeys(EVIDENCE_KEYS),
            "development_evidence": {
                "dataset_admission": synthetic_dataset,
                "split_manifest": adapter.primitive()["official_split_digest"],
            },
        }

    def test_three_task_no_fit_chain_and_reference_only_receipt(self):
        for task_id, metric, core_type in [(168757, "roc_auc", "BINARY"),
                                           (7593, "log_loss", "MULTICLASS"),
                                           (362423, "mae", "REGRESSION")]:
            with self.subTest(task_id=task_id):
                adapter = self.bound(task_id)
                record = adapter.primitive()
                self.assertEqual(record["core_task_type"], core_type)
                self.assertEqual(record["core_metric_id"], metric)
                labels = ("no", "yes") if task_id == 168757 else (
                    ("a", "b", "c") if task_id == 7593 else ())
                task_spec = adapter.build_core_task_spec(class_labels=labels)
                self.assertEqual(task_spec.metric.metric_id, metric)
                self.assertEqual(task_spec.task_id, str(task_id))
                self.assertEqual(record["preprocessing_mode"], "RAW_PROPOSED_SCIENCE_REVIEW_PENDING")
                self.assertEqual(record["physical_fit_authority"], 0)
                slot = next(s for s in self.slots if s.task.task_id == task_id
                            and s.comparator == "VIXANA_CORE")
                fake_dataset, receipt = self.receipt(adapter, slot)
                trace = adapter.synthetic_trace(slot, receipt, synthetic_dataset_reference=fake_dataset)
                self.assertEqual(trace["status"], "SYNTHETIC_DEVELOPMENT_REFERENCE_ONLY")
                self.assertEqual(trace["adapter_digest"], adapter.digest)
                self.assertIsNone(receipt["evidence"]["predictions"])
                with self.assertRaises(BenchmarkExecutionRefused):
                    adapter.execute()

    def test_substituted_task_comparator_split_environment_and_protocol_rejected(self):
        with self.assertRaises(BenchmarkContractError):
            self.bound(168757, comparator="FLAML")
        with self.assertRaises(BenchmarkContractError):
            self.bound(168757, split=self.splits[7593])
        with self.assertRaises(BenchmarkContractError):
            self.bound(168757, protocol=self._other_protocol())
        with self.assertRaises(BenchmarkContractError):
            self.bound(168757, fold=10)
        with self.assertRaises(BenchmarkContractError):
            self._bind_with_wrong_scope()
        flaml_source = SOURCE.parent / "flaml"
        flaml_environment = VerifiedDependencyEnvironment(
            json.loads((flaml_source / "manifest.json").read_text()),
            input_path=flaml_source / "requirements.in",
            pylock_path=flaml_source / "pylock.toml",
            wheel_dir=EVIDENCE / "wheels", metadata_dir=EVIDENCE / "metadata")
        with self.assertRaises(BenchmarkContractError):
            self.bound(168757, environment=flaml_environment)
        with patch.object(objectives_module, "_CORE_SOURCE_SHA256", "0" * 64):
            with self.assertRaisesRegex(BenchmarkContractError, "source changed"):
                self.bound(168757)
        original_manifest = adapter_module.proposed_candidate_manifest
        def changed_manifest():
            manifest = original_manifest()
            for entry in manifest["comparators"]:
                if entry["comparator"] == "VIXANA_CORE":
                    entry["candidate_configuration"]["preprocessing"] = "SUBSTITUTED"
            return manifest
        with patch.object(adapter_module, "proposed_candidate_manifest", changed_manifest):
            with self.assertRaises(BenchmarkContractError):
                self.bound(168757)
        adapter = self.bound(168757)
        slot = next(s for s in self.slots if s.task.task_id == 168757
                    and s.comparator == "VIXANA_CORE")
        other = next(s for s in self.slots if s.task.task_id == 7593
                    and s.comparator == "VIXANA_CORE")
        fake_dataset, receipt = self.receipt(adapter, slot)
        with self.assertRaises(BenchmarkContractError):
            adapter.synthetic_trace(other, receipt, synthetic_dataset_reference=fake_dataset)
        wrong = copy.deepcopy(receipt)
        wrong["metric"] = "log_loss"
        with self.assertRaises(BenchmarkContractError):
            adapter.synthetic_trace(slot, wrong, synthetic_dataset_reference=fake_dataset)
        wrong = copy.deepcopy(receipt)
        wrong["development_evidence"]["split_manifest"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            adapter.synthetic_trace(slot, wrong, synthetic_dataset_reference=fake_dataset)
        wrong = copy.deepcopy(receipt)
        wrong["provenance"] = "EXECUTION_CLAIM_UNVERIFIED"
        with self.assertRaises(BenchmarkContractError):
            adapter.synthetic_trace(slot, wrong, synthetic_dataset_reference=fake_dataset)
        wrong = copy.deepcopy(receipt)
        wrong["evidence"]["predictions"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            adapter.synthetic_trace(slot, wrong, synthetic_dataset_reference=fake_dataset)
        wrong = copy.deepcopy(receipt)
        wrong["score"] = 0.5
        with self.assertRaises(BenchmarkContractError):
            adapter.synthetic_trace(slot, wrong, synthetic_dataset_reference=fake_dataset)

    def _other_protocol(self):
        plan = build_safe_b0_dry_run(budget=NormalizedBudget(241, 1024, 2, 20261019, 24))
        return BenchmarkProtocolDraft(proposed_b0_protocol_payload(plan), plan)

    def _bind_with_wrong_scope(self):
        slot = next(s for s in self.slots if s.task.task_id == 168757
                    and s.comparator == "VIXANA_CORE")
        objective = BenchmarkObjectiveBinding(proposed_objective_payload(self.protocol, slot),
                                              self.protocol, slot)
        config = BenchmarkComparatorConfiguration(
            proposed_slot_configuration_payload(objective, self.protocol, slot),
            objective, self.protocol, slot)
        binding = DependencyEnvironmentBinding(self.environment, config, objective,
                                               self.protocol, slot)
        return CoreB0AdapterContract(
            self.protocol, slot, objective, config, self.environment, binding,
            self.splits[168757], self.scopes["core_execution"], self.scopes["core_no_fit"], fold=0)

    def test_future_input_requires_all_reference_identities_and_budget(self):
        adapter = self.bound(362423, fold=9)
        current = adapter.primitive()
        task_spec = adapter.build_core_task_spec(class_labels=())
        payload = {"schema": FUTURE_INPUT_SCHEMA, "adapter_digest": adapter.digest,
                   "task_spec_digest": task_spec.digest,
                   "official_split_digest": current["official_split_digest"],
                   "outer_train_rows_digest": current["outer_train_rows_digest"],
                   "outer_evaluation_rows_digest": current["outer_evaluation_rows_digest"],
                   "preprocessing_mode": "RAW", "execution_status": "REFERENCE_ONLY_NOT_AUTHORIZED"}
        for key in ("dataset_admission_digest", "dataset_content_digest",
                    "nested_split_digest", "role_assignment_digest", "workload_authorization_digest",
                    "resource_policy_digest", "budget_approval_digest"):
            payload[key] = "a" * 64
        payload["class_order_digest"] = canonical_digest(list(task_spec.class_labels))
        self.assertEqual(adapter.future_input_reference(payload, task_spec=task_spec), payload)
        for key in ("budget_approval_digest", "workload_authorization_digest", "dataset_admission_digest"):
            bad = dict(payload)
            bad.pop(key)
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                adapter.future_input_reference(bad, task_spec=task_spec)
        for key, value in (("adapter_digest", "0" * 64),
                           ("official_split_digest", "0" * 64),
                           ("preprocessing_mode", "OOF"),
                           ("execution_status", "VERIFIED")):
            bad = dict(payload)
            bad[key] = value
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                adapter.future_input_reference(bad, task_spec=task_spec)
        bad = dict(payload)
        bad["task_spec_digest"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            adapter.future_input_reference(bad, task_spec=task_spec)
        with self.assertRaises(BenchmarkContractError):
            adapter.build_core_task_spec(class_labels=("a", "b"))
        wrong_metric = TaskSpec(
            task_spec.task_id, TaskType.REGRESSION, task_spec.target_column,
            MetricSpec("rmse", MetricDirection.FAVOR_LOWER, "B0_SUBSTITUTED", "rmse"), ())
        with self.assertRaises(BenchmarkContractError):
            adapter.future_input_reference(payload, task_spec=wrong_metric)
        with self.assertRaises(BenchmarkExecutionRefused):
            adapter.execute(payload)
        output = {"schema": FUTURE_OUTPUT_SCHEMA, "adapter_digest": adapter.digest,
                  "outer_evaluation_rows_digest": current["outer_evaluation_rows_digest"],
                  "metric_id": current["core_metric_id"],
                  "evidence_status": "REFERENCE_ONLY_NOT_VERIFIED", "score": None}
        for key in ("core_result_digest", "locked_refit_digest", "prediction_bundle_digest",
                    "independent_metric_digest", "resource_accounting_digest",
                    "workload_authorization_digest", "class_order_digest"):
            output[key] = "b" * 64
        output["workload_authorization_digest"] = payload["workload_authorization_digest"]
        output["class_order_digest"] = payload["class_order_digest"]
        self.assertEqual(adapter.future_output_reference(output, input_reference=payload,
                                                         task_spec=task_spec), output)
        for key, value in (("metric_id", "rmse"), ("score", 0.5),
                           ("evidence_status", "VERIFIED_EXECUTION"),
                           ("prediction_bundle_digest", None)):
            bad = dict(output)
            bad[key] = value
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                adapter.future_output_reference(bad, input_reference=payload,
                                                task_spec=task_spec)
