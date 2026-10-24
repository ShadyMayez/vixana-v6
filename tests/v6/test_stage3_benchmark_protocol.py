"""Synthetic-only B0 protocol and read-only provenance verification tests."""

from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
from pathlib import Path
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run, proposed_b0_registry,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    ADMISSION_CLAIM, DATASET_SCHEMA, NOT_ADMITTED, SPLIT_SCHEMA, SYNTHETIC_DATASET,
    SYNTHETIC_SPLIT, DatasetAdmissionEvidence, EvaluationSplitEvidence,
)
from tools.release_engineering.stage3_benchmark_protocol import (
    BLOCKED, INDEPENDENTLY_VERIFIED_ADMISSION, BenchmarkProtocolDraft,
    proposed_b0_protocol_payload,
    verify_benchmark_evidence_chain, verify_dataset_custody_references,
    verify_official_split_reference, verify_split_provenance,
)
from tools.release_engineering.stage3_official_split_evidence import (
    OfficialOpenMLSplitEvidence, pinned_official_splits,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, RECEIPT_SCHEMA, RECEIPT_SCHEMA_V2, SYNTHETIC,
    ValidatedBenchmarkResultReceipt,
)


class Stage3BenchmarkProtocolTests(unittest.TestCase):
    def setUp(self):
        self.plan = build_safe_b0_dry_run(
            budget=NormalizedBudget(240, 1024, 2, 20261019, 24),
        )
        self.slots = build_safe_b0_comparison_matrix(self.plan)
        self.slot = self.slots[0]
        self.protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(self.plan), self.plan)
        self.rows = ["r0", "r1", "r2", "r3", "r4"]

    def dataset_raw(self):
        columns = ["feature", "class"]
        return {
            "schema": DATASET_SCHEMA, "task": self.slot.task.primitive(),
            "status": SYNTHETIC_DATASET, "source_provenance": "SYNTHETIC_FIXTURE",
            "source_provenance_ref": None,
            "content_sha256": hashlib.sha256(b"synthetic only").hexdigest(),
            "rights_license_ref": None, "admission_decision_ref": None,
            "admission_authority_ref": None,
            "schema_digest": canonical_digest({"column_ids": columns, "target": "class"}),
            "row_ids": self.rows.copy(), "row_ids_digest": canonical_digest(self.rows),
            "column_ids": columns,
        }

    def dataset(self):
        return DatasetAdmissionEvidence(self.dataset_raw(), self.slot.task)

    def split_raw(self, dataset):
        return {
            "schema": SPLIT_SCHEMA, "task": self.slot.task.primitive(),
            "dataset_digest": dataset.digest, "plan_digest": self.plan.digest,
            "split_id": self.slot.task.split_id, "seed": self.slot.budget.seed,
            "strategy_version": "synthetic-explicit-folds/1",
            "strategy_reference": None, "status": SYNTHETIC_SPLIT,
            "folds": [{
                "fold_id": "synthetic-fold-0", "train_rows": ["r0", "r1"],
                "validation_rows": ["r2"], "outer_evaluation_rows": ["r3", "r4"],
                "preprocessing_fit_rows": ["r0", "r1"],
                "candidate_selection_rows": ["r0", "r1", "r2"],
            }],
        }

    def split(self, dataset):
        return EvaluationSplitEvidence(
            self.split_raw(dataset), self.slot, dataset,
            expected_fold_ids=("synthetic-fold-0",),
        )

    def receipt_raw(self, dataset, split):
        return {
            "schema": RECEIPT_SCHEMA_V2, "plan_digest": self.plan.digest,
            "slot_digest": self.slot.digest, "slot": self.slot.primitive(),
            "metric": "roc_auc", "metric_direction": "MAXIMIZE",
            "outcome": "SUCCESS", "score": 0.75, "failure_detail": None,
            "provenance": SYNTHETIC, "evidence": dict.fromkeys(EVIDENCE_KEYS),
            "development_evidence": {
                "dataset_admission": dataset.digest, "split_manifest": split.digest,
            },
        }

    def test_protocol_exact_registry_metadata_and_blocked_status(self):
        p = self.protocol.primitive()
        self.assertEqual(p["tasks"], [task.primitive() for task in proposed_b0_registry()])
        self.assertEqual([x["fold_count"] for x in p["openml_observations"]], [10, 10, 10])
        self.assertEqual([x["repeats"] for x in p["openml_observations"]], [1, 1, 1])
        self.assertEqual([x["official_fold_ids"] for x in p["openml_observations"]],
                         [[str(i) for i in range(10)]] * 3)
        self.assertEqual(p["openml_observations"][1]["openml_evaluation_measure"], [])
        self.assertEqual(p["openml_observations"][2]["dataset_license_metadata"], "public")
        self.assertIn("openml.org//api_splits", p["openml_observations"][2]["split_source_url"])
        self.assertEqual(p["metric_policy"][2]["metric"], "mean_absolute_error")
        self.assertEqual(p["metric_policy"][2]["amlb_default_metric"],
                         "root_mean_squared_error")
        self.assertEqual(self.protocol.readiness_status, BLOCKED)
        self.assertNotIn("official_split:168757", self.protocol.unresolved_decisions)
        self.assertIn("metric_policy_decision_ref", self.protocol.unresolved_decisions)
        self.assertIsNone(proposed_b0_protocol_payload()["budget"])

    def test_protocol_digest_determinism_and_immutable_inputs(self):
        raw = proposed_b0_protocol_payload(self.plan)
        first = BenchmarkProtocolDraft(raw, self.plan)
        self.assertEqual(first.digest, self.protocol.digest)
        self.assertEqual(first.digest, canonical_digest(first.primitive()))
        raw["tasks"][0]["task_id"] = 999
        raw["comparators"][0] = "OTHER"
        first.primitive()["openml_observations"][0]["fold_count"] = 1
        self.assertEqual(first.digest, self.protocol.digest)
        self.assertEqual(first.primitive()["tasks"][0]["task_id"], 168757)

    def test_protocol_substitution_rejected(self):
        cases = [
            ("tasks", 0, "dataset_version", 9),
            ("comparators", 0, None, "OTHER"),
            ("metric_policy", 0, "metric", "accuracy"),
            ("metric_policy", 1, "direction", "MAXIMIZE"),
            ("openml_observations", 0, "fold_count", 5),
            ("openml_observations", 1, "dataset_id", 31),
        ]
        for key, index, subkey, value in cases:
            with self.subTest(key=key, subkey=subkey):
                raw = proposed_b0_protocol_payload(self.plan)
                if subkey is None:
                    raw[key][index] = value
                else:
                    raw[key][index][subkey] = value
                with self.assertRaises(BenchmarkContractError):
                    BenchmarkProtocolDraft(raw, self.plan)
        for key, value in (("plan_digest", "a" * 64), ("budget", {"seed": 1})):
            raw = proposed_b0_protocol_payload(self.plan)
            raw[key] = value
            with self.assertRaises(BenchmarkContractError):
                BenchmarkProtocolDraft(raw, self.plan)
        raw = proposed_b0_protocol_payload(self.plan)
        raw["budget"]["time_limit_seconds"] = 240.0
        with self.assertRaises(BenchmarkContractError):
            BenchmarkProtocolDraft(raw, self.plan)

    def test_official_fold_claim_requires_count_and_artifact_commitment(self):
        raw = proposed_b0_protocol_payload(self.plan)
        raw["openml_observations"][0]["official_fold_ids"] = ["fold-0"]
        with self.assertRaises(BenchmarkContractError):
            BenchmarkProtocolDraft(raw, self.plan)
        raw["openml_observations"][0]["split_artifact_sha256"] = "a" * 64
        with self.assertRaises(BenchmarkContractError):
            BenchmarkProtocolDraft(raw, self.plan)
        raw["openml_observations"][0]["official_fold_ids"] = [str(i) for i in range(10)]
        with self.assertRaises(BenchmarkContractError):
            BenchmarkProtocolDraft(raw, self.plan)

    def test_pinned_official_split_binds_unadmitted_dataset_and_slot(self):
        raw = self.dataset_raw()
        raw.update(status=NOT_ADMITTED, source_provenance="OPENML_METADATA_ONLY",
                   content_sha256=None, schema_digest=None, row_ids=[],
                   row_ids_digest=None, column_ids=[])
        dataset = DatasetAdmissionEvidence(raw, self.slot.task)
        pin = pinned_official_splits()[168757]
        self.assertEqual(verify_official_split_reference(
            self.protocol, self.slot, dataset, pin,
        ), "OFFICIAL_SPLIT_STRUCTURALLY_VERIFIED_DATASET_UNADMITTED")
        altered = pin.primitive()
        altered["artifact_sha256"] = "a" * 64
        with self.assertRaises(BenchmarkContractError):
            verify_official_split_reference(
                self.protocol, self.slot, dataset, OfficialOpenMLSplitEvidence(altered),
            )
        altered = pin.primitive()
        altered["memberships"][0]["test_rows_digest"] = "b" * 64
        with self.assertRaises(BenchmarkContractError):
            verify_official_split_reference(
                self.protocol, self.slot, dataset, OfficialOpenMLSplitEvidence(altered),
            )
        with self.assertRaises(BenchmarkContractError):
            verify_official_split_reference(
                self.protocol, self.slot, dataset, pinned_official_splits()[7593],
            )

    def test_synthetic_custody_and_split_remain_development_only(self):
        dataset = self.dataset()
        split = self.split(dataset)
        self.assertEqual(
            verify_dataset_custody_references(self.protocol, self.slot, dataset),
            "SYNTHETIC_DEVELOPMENT",
        )
        self.assertNotEqual(
            verify_dataset_custody_references(self.protocol, self.slot, dataset),
            INDEPENDENTLY_VERIFIED_ADMISSION,
        )
        self.assertEqual(verify_split_provenance(self.protocol, self.slot, dataset, split),
                         "SYNTHETIC_DEVELOPMENT")
        state, receipt = verify_benchmark_evidence_chain(
            self.protocol, self.slot, dataset, split, self.receipt_raw(dataset, split),
        )
        self.assertEqual(state, "SYNTHETIC_DEVELOPMENT")
        self.assertEqual(receipt.evidence_status, "SYNTHETIC_DEVELOPMENT_ONLY")
        self.assertEqual(self.protocol.readiness_status, BLOCKED)

    def test_planned_dataset_metadata_is_not_admission(self):
        raw = self.dataset_raw()
        raw.update(status=NOT_ADMITTED, source_provenance="OPENML_METADATA_ONLY",
                   content_sha256=None, schema_digest=None, row_ids=[],
                   row_ids_digest=None, column_ids=[])
        dataset = DatasetAdmissionEvidence(raw, self.slot.task)
        self.assertEqual(verify_dataset_custody_references(
            self.protocol, self.slot, dataset,
        ), "PLANNED_METADATA")

    def test_authority_mismatch_and_real_split_without_source_pin_refused(self):
        ds = self.dataset_raw()
        ds["status"] = ADMISSION_CLAIM
        ds["source_provenance"] = "OpenML"
        for key in ("source_provenance_ref", "rights_license_ref",
                    "admission_decision_ref", "admission_authority_ref"):
            ds[key] = "a" * 64
        dataset = DatasetAdmissionEvidence(ds, self.slot.task)
        self.assertEqual(verify_dataset_custody_references(self.protocol, self.slot, dataset),
                         "REAL_ADMISSION_CLAIM_UNVERIFIED")
        self.assertNotEqual(verify_dataset_custody_references(self.protocol, self.slot, dataset),
                            INDEPENDENTLY_VERIFIED_ADMISSION)
        p = proposed_b0_protocol_payload(self.plan)
        p["admission_authority_refs"][str(self.slot.task.task_id)] = "b" * 64
        with self.assertRaises(BenchmarkContractError):
            verify_dataset_custody_references(BenchmarkProtocolDraft(p, self.plan),
                                              self.slot, dataset)
        sp = self.split_raw(dataset)
        sp["status"] = "SPLIT_CLAIM_UNVERIFIED"
        sp["strategy_reference"] = "c" * 64
        split = EvaluationSplitEvidence(sp, self.slot, dataset,
                                        expected_fold_ids=("synthetic-fold-0",))
        with self.assertRaisesRegex(BenchmarkContractError, "official split provenance"):
            verify_split_provenance(self.protocol, self.slot, dataset, split)

    def test_wrong_slot_parent_and_receipt_reference_refused(self):
        dataset = self.dataset()
        split = self.split(dataset)
        with self.assertRaises(BenchmarkContractError):
            verify_dataset_custody_references(self.protocol, self.slots[7], dataset)
        with self.assertRaises(BenchmarkContractError):
            verify_split_provenance(self.protocol, self.slots[7], dataset, split)
        raw = self.receipt_raw(dataset, split)
        raw["development_evidence"]["split_manifest"] = "a" * 64
        with self.assertRaises(BenchmarkContractError):
            verify_benchmark_evidence_chain(self.protocol, self.slot, dataset, split, raw)
        other_plan = build_safe_b0_dry_run(budget=NormalizedBudget(120, 1024, 2, 20261019, 24))
        other_slot = build_safe_b0_comparison_matrix(other_plan)[0]
        with self.assertRaises(BenchmarkContractError):
            verify_dataset_custody_references(self.protocol, other_slot, dataset)

    def test_overlap_and_outer_evaluation_selection_refused(self):
        dataset = self.dataset()
        for field, rows in (("train_rows", ["r0", "r3"]),
                            ("candidate_selection_rows", ["r0", "r3"]),
                            ("preprocessing_fit_rows", ["r0", "r3"])):
            raw = self.split_raw(dataset)
            raw["folds"][0][field] = rows
            with self.assertRaises(BenchmarkContractError):
                EvaluationSplitEvidence(raw, self.slot, dataset,
                                        expected_fold_ids=("synthetic-fold-0",))

    def test_v1_receipt_compatibility_and_v2_required_for_chain(self):
        dataset = self.dataset()
        split = self.split(dataset)
        raw = self.receipt_raw(dataset, split)
        legacy = deepcopy(raw)
        legacy["schema"] = RECEIPT_SCHEMA
        del legacy["development_evidence"]
        self.assertEqual(ValidatedBenchmarkResultReceipt(legacy, self.slot).evidence_status,
                         "SYNTHETIC_DEVELOPMENT_ONLY")
        with self.assertRaises(BenchmarkContractError):
            verify_benchmark_evidence_chain(self.protocol, self.slot, dataset, split, legacy)

    def test_protocol_module_has_no_dataset_or_execution_clients(self):
        tree = ast.parse(Path("tools/release_engineering/stage3_benchmark_protocol.py")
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
