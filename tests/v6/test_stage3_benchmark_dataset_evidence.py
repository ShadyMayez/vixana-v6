"""Synthetic-only membership and receipt-link tests; no dataset acquisition or fit."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, EXECUTION_CLAIM, RECEIPT_SCHEMA_V2, SYNTHETIC,
    ValidatedBenchmarkResultReceipt,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import (
    ADMISSION_CLAIM, DATASET_SCHEMA, NOT_ADMITTED, SPLIT_CLAIM, SPLIT_SCHEMA,
    SYNTHETIC_DATASET, SYNTHETIC_SPLIT, DatasetAdmissionEvidence,
    EvaluationSplitEvidence, validate_bound_benchmark_receipt,
)


class Stage3DatasetEvidenceTests(unittest.TestCase):
    def setUp(self):
        plan = build_safe_b0_dry_run(
            budget=NormalizedBudget(240, 1024, 2, 20261019, 24),
        )
        self.slots = build_safe_b0_comparison_matrix(plan)
        self.slot = self.slots[0]
        self.rows = ["r0", "r1", "r2", "r3", "r4"]
        self.columns = ["feature", "class"]

    def dataset_payload(self, status=SYNTHETIC_DATASET):
        present = status != NOT_ADMITTED
        return {
            "schema": DATASET_SCHEMA,
            "task": self.slot.task.primitive(),
            "status": status,
            "source_provenance": "SYNTHETIC_FIXTURE" if present else "OPENML_METADATA_ONLY",
            "source_provenance_ref": None,
            "content_sha256": hashlib.sha256(b"five synthetic rows only").hexdigest() if present else None,
            "rights_license_ref": None,
            "admission_decision_ref": None,
            "admission_authority_ref": None,
            "schema_digest": canonical_digest({"column_ids": self.columns, "target": "class"}) if present else None,
            "row_ids": self.rows.copy() if present else [],
            "row_ids_digest": canonical_digest(self.rows) if present else None,
            "column_ids": self.columns.copy() if present else [],
        }

    def dataset(self):
        return DatasetAdmissionEvidence(self.dataset_payload(), self.slot.task)

    def split_payload(self, dataset):
        return {
            "schema": SPLIT_SCHEMA,
            "task": self.slot.task.primitive(),
            "dataset_digest": dataset.digest,
            "plan_digest": self.slot.plan_digest,
            "split_id": self.slot.task.split_id,
            "seed": self.slot.budget.seed,
            "strategy_version": "synthetic-explicit-folds/1",
            "strategy_reference": None,
            "status": SYNTHETIC_SPLIT,
            "folds": [{
                "fold_id": "synthetic-fold-0",
                "train_rows": ["r0", "r1"],
                "validation_rows": ["r2"],
                "outer_evaluation_rows": ["r3", "r4"],
                "preprocessing_fit_rows": ["r0", "r1"],
                "candidate_selection_rows": ["r0", "r1", "r2"],
            }],
        }

    def split(self, dataset):
        return EvaluationSplitEvidence(
            self.split_payload(dataset), self.slot, dataset,
            expected_fold_ids=("synthetic-fold-0",),
        )

    def receipt_payload(self, dataset, split):
        return {
            "schema": RECEIPT_SCHEMA_V2,
            "plan_digest": self.slot.plan_digest,
            "slot_digest": self.slot.digest,
            "slot": self.slot.primitive(),
            "metric": "roc_auc",
            "metric_direction": "MAXIMIZE",
            "outcome": "SUCCESS",
            "score": 0.75,
            "failure_detail": None,
            "provenance": SYNTHETIC,
            "evidence": dict.fromkeys(EVIDENCE_KEYS),
            "development_evidence": {
                "dataset_admission": dataset.digest,
                "split_manifest": split.digest,
            },
        }

    def assert_dataset_rejected(self, raw):
        with self.assertRaises(BenchmarkContractError):
            DatasetAdmissionEvidence(raw, self.slot.task)

    def assert_split_rejected(self, raw, dataset=None):
        with self.assertRaises(BenchmarkContractError):
            EvaluationSplitEvidence(
                raw, self.slot, dataset or self.dataset(),
                expected_fold_ids=("synthetic-fold-0",),
            )

    def test_planned_metadata_is_explicitly_not_admitted(self):
        planned = DatasetAdmissionEvidence(self.dataset_payload(NOT_ADMITTED), self.slot.task)
        self.assertEqual(planned.status, NOT_ADMITTED)
        self.assertIsNone(planned.primitive()["content_sha256"])
        raw = self.dataset_payload(NOT_ADMITTED)
        raw["content_sha256"] = "a" * 64
        self.assert_dataset_rejected(raw)
        raw = self.dataset_payload(NOT_ADMITTED)
        raw["status"] = ADMISSION_CLAIM
        self.assert_dataset_rejected(raw)
        self.assert_split_rejected(self.split_payload(planned), planned)

    def test_dataset_identity_digest_and_immutable_snapshot(self):
        raw = self.dataset_payload()
        first = DatasetAdmissionEvidence(raw, self.slot.task)
        self.assertEqual(first.digest, self.dataset().digest)
        self.assertEqual(first.status, SYNTHETIC_DATASET)
        original = first.digest
        raw["row_ids"][0] = "changed"
        raw["task"]["dataset_id"] = 999
        first.primitive()["column_ids"][0] = "changed"
        self.assertEqual(first.digest, original)
        self.assertEqual(first.primitive()["row_ids"], self.rows)
        self.assertEqual(first.primitive()["column_ids"], self.columns)

    def test_each_b0_task_can_bind_synthetic_dataset_identity(self):
        for slot in (self.slots[0], self.slots[7], self.slots[14]):
            with self.subTest(task=slot.task.task_id):
                raw = self.dataset_payload()
                raw["task"] = slot.task.primitive()
                raw["column_ids"] = ["feature", slot.task.target]
                raw["schema_digest"] = canonical_digest({
                    "column_ids": raw["column_ids"], "target": slot.task.target,
                })
                self.assertEqual(DatasetAdmissionEvidence(raw, slot.task).status,
                                 SYNTHETIC_DATASET)

    def test_dataset_substitution_and_invalid_provenance_rejected(self):
        for path, value in (
            (("task", "dataset_id"), 999),
            (("task", "dataset_id"), 31.0),
            (("task", "dataset_version"), 9),
            (("task", "target"), "other"),
            (("task", "task_id"), 999),
            (("schema",), "wrong"),
            (("status",), "ADMITTED"),
            (("source_provenance",), "OpenML"),
            (("schema_digest",), "a" * 64),
            (("row_ids_digest",), "a" * 64),
        ):
            with self.subTest(path=path):
                raw = self.dataset_payload()
                if len(path) == 1:
                    raw[path[0]] = value
                else:
                    raw[path[0]][path[1]] = value
                self.assert_dataset_rejected(raw)
        for key in self.dataset_payload():
            raw = self.dataset_payload()
            del raw[key]
            self.assert_dataset_rejected(raw)
        raw = self.dataset_payload()
        raw["extra"] = True
        self.assert_dataset_rejected(raw)
        raw = self.dataset_payload()
        raw["row_ids"].append("r0")
        self.assert_dataset_rejected(raw)
        raw = self.dataset_payload()
        raw["row_ids"] = tuple(raw["row_ids"])
        self.assert_dataset_rejected(raw)
        raw = self.dataset_payload()
        raw["column_ids"].remove("class")
        self.assert_dataset_rejected(raw)
        raw = self.dataset_payload()
        raw["rights_license_ref"] = "a" * 64
        self.assert_dataset_rejected(raw)

    def test_unverified_admission_claim_requires_all_references(self):
        raw = self.dataset_payload(ADMISSION_CLAIM)
        raw["source_provenance"] = "OpenML"
        for name in ("source_provenance_ref", "rights_license_ref",
                     "admission_decision_ref", "admission_authority_ref"):
            raw[name] = "a" * 64
        claim = DatasetAdmissionEvidence(raw, self.slot.task)
        self.assertEqual(claim.status, ADMISSION_CLAIM)
        raw["admission_authority_ref"] = None
        self.assert_dataset_rejected(raw)

    def test_split_fold_membership_and_digest_stability(self):
        dataset = self.dataset()
        raw = self.split_payload(dataset)
        first = EvaluationSplitEvidence(raw, self.slot, dataset,
                                        expected_fold_ids=("synthetic-fold-0",))
        self.assertEqual(first.digest, self.split(dataset).digest)
        raw["folds"][0]["outer_evaluation_rows"][0] = "r0"
        first.primitive()["folds"][0]["train_rows"][0] = "mutated"
        self.assertEqual(first.primitive()["folds"][0]["train_rows"], ["r0", "r1"])
        self.assertEqual(first.digest, self.split(dataset).digest)

    def test_split_refuses_missing_extra_duplicate_and_overlapping_rows(self):
        dataset = self.dataset()
        for field, rows in (
            ("train_rows", ["r0", "r0"]),
            ("train_rows", ["r0"]),
            ("train_rows", ["r0", "unknown"]),
            ("validation_rows", ["r0"]),
            ("outer_evaluation_rows", ["r2", "r4"]),
            ("preprocessing_fit_rows", ["r0", "r3"]),
            ("candidate_selection_rows", ["r2", "r3"]),
        ):
            with self.subTest(field=field, rows=rows):
                raw = self.split_payload(dataset)
                raw["folds"][0][field] = rows
                self.assert_split_rejected(raw, dataset)
        raw = self.split_payload(dataset)
        raw["folds"] = []
        self.assert_split_rejected(raw, dataset)
        raw = self.split_payload(dataset)
        raw["folds"].append(deepcopy(raw["folds"][0]))
        self.assert_split_rejected(raw, dataset)
        raw = self.split_payload(dataset)
        raw["folds"][0]["fold_id"] = "other"
        self.assert_split_rejected(raw, dataset)
        raw = self.split_payload(dataset)
        raw["folds"][0]["extra"] = True
        self.assert_split_rejected(raw, dataset)

    def test_split_refuses_wrong_parent_seed_strategy_and_status(self):
        dataset = self.dataset()
        for key, value in (
            ("dataset_digest", "a" * 64), ("plan_digest", "a" * 64),
            ("split_id", "other"), ("seed", 0), ("strategy_version", ""),
            ("seed", float(self.slot.budget.seed)),
            ("strategy_reference", "a" * 64), ("status", SPLIT_CLAIM),
        ):
            with self.subTest(key=key):
                raw = self.split_payload(dataset)
                raw[key] = value
                self.assert_split_rejected(raw, dataset)
        raw = self.split_payload(dataset)
        raw["task"]["dataset_version"] = 99
        self.assert_split_rejected(raw, dataset)
        with self.assertRaises(BenchmarkContractError):
            EvaluationSplitEvidence(self.split_payload(dataset), self.slots[7], dataset,
                                    expected_fold_ids=("synthetic-fold-0",))

    def test_v2_receipt_links_to_exact_evidence_and_slot(self):
        dataset = self.dataset()
        split = self.split(dataset)
        raw = self.receipt_payload(dataset, split)
        receipt = validate_bound_benchmark_receipt(raw, self.slot, dataset, split)
        self.assertEqual(receipt.evidence_status, "SYNTHETIC_DEVELOPMENT_ONLY")
        self.assertEqual(receipt.digest, ValidatedBenchmarkResultReceipt(raw, self.slot).digest)
        peer = self.slots[1]
        peer_raw = deepcopy(raw)
        peer_raw["slot"] = peer.primitive()
        peer_raw["slot_digest"] = peer.digest
        self.assertEqual(
            validate_bound_benchmark_receipt(peer_raw, peer, dataset, split).evidence_status,
            "SYNTHETIC_DEVELOPMENT_ONLY",
        )
        for key in ("dataset_admission", "split_manifest"):
            altered = deepcopy(raw)
            altered["development_evidence"][key] = "a" * 64
            with self.assertRaises(BenchmarkContractError):
                validate_bound_benchmark_receipt(altered, self.slot, dataset, split)
        with self.assertRaises(BenchmarkContractError):
            validate_bound_benchmark_receipt(raw, self.slots[1], dataset, split)
        altered = deepcopy(raw)
        altered["provenance"] = EXECUTION_CLAIM
        with self.assertRaises(BenchmarkContractError):
            validate_bound_benchmark_receipt(altered, self.slot, dataset, split)
        altered["evidence"] = dict.fromkeys(EVIDENCE_KEYS, "c" * 64)
        altered["evidence"].update(altered["development_evidence"])
        with self.assertRaises(BenchmarkContractError):
            validate_bound_benchmark_receipt(altered, self.slot, dataset, split)
        altered = deepcopy(raw)
        altered["schema"] = "vixana.stage3.benchmark-result-receipt/1"
        with self.assertRaises(BenchmarkContractError):
            validate_bound_benchmark_receipt(altered, self.slot, dataset, split)

    def test_v2_real_claim_refs_still_do_not_qualify(self):
        ds_raw = self.dataset_payload(ADMISSION_CLAIM)
        ds_raw["source_provenance"] = "OpenML"
        for name in ("source_provenance_ref", "rights_license_ref",
                     "admission_decision_ref", "admission_authority_ref"):
            ds_raw[name] = "a" * 64
        dataset = DatasetAdmissionEvidence(ds_raw, self.slot.task)
        sp_raw = self.split_payload(dataset)
        sp_raw["status"] = SPLIT_CLAIM
        sp_raw["strategy_reference"] = "b" * 64
        split = EvaluationSplitEvidence(sp_raw, self.slot, dataset,
                                        expected_fold_ids=("synthetic-fold-0",))
        raw = self.receipt_payload(dataset, split)
        raw["provenance"] = EXECUTION_CLAIM
        raw["evidence"] = dict.fromkeys(EVIDENCE_KEYS, "c" * 64)
        raw["evidence"].update(raw["development_evidence"])
        receipt = validate_bound_benchmark_receipt(raw, self.slot, dataset, split)
        self.assertEqual(receipt.evidence_status, "EXECUTION_CLAIM_UNVERIFIED")
        raw["evidence"]["split_manifest"] = "c" * 64
        with self.assertRaises(BenchmarkContractError):
            validate_bound_benchmark_receipt(raw, self.slot, dataset, split)


if __name__ == "__main__":
    unittest.main()
