"""Synthetic, non-fitting contract tests for Stage 3 result receipts."""

from __future__ import annotations

from copy import deepcopy
import unittest

from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run,
)
from tools.release_engineering.stage3_benchmark_receipts import (
    EVIDENCE_KEYS, EXECUTION_CLAIM, RECEIPT_SCHEMA, SYNTHETIC,
    ValidatedBenchmarkResultReceipt, validate_receipt_set,
)


class Stage3BenchmarkReceiptTests(unittest.TestCase):
    def setUp(self):
        plan = build_safe_b0_dry_run(
            budget=NormalizedBudget(240, 1024, 2, 20261019, 24),
        )
        self.slots = build_safe_b0_comparison_matrix(plan)
        self.slot = self.slots[0]

    def payload(self, slot=None):
        slot = slot or self.slot
        return {
            "schema": RECEIPT_SCHEMA,
            "plan_digest": slot.plan_digest,
            "slot_digest": slot.digest,
            "slot": slot.primitive(),
            "metric": slot.task.metric,
            "metric_direction": "MAXIMIZE" if slot.task.metric == "roc_auc" else "MINIMIZE",
            "outcome": "SUCCESS",
            "score": 0.75 if slot.task.metric == "roc_auc" else 0.5,
            "failure_detail": None,
            "provenance": SYNTHETIC,
            "evidence": dict.fromkeys(EVIDENCE_KEYS),
        }

    def assert_rejected(self, payload, slot=None):
        with self.assertRaises(BenchmarkContractError):
            ValidatedBenchmarkResultReceipt(payload, slot or self.slot)

    def test_exact_slot_and_deterministic_canonical_digest(self):
        first = ValidatedBenchmarkResultReceipt(self.payload(), self.slot)
        second = ValidatedBenchmarkResultReceipt(self.payload(), self.slot)
        self.assertEqual(first.digest, second.digest)
        self.assertEqual(first.canonical_bytes, second.canonical_bytes)
        self.assertEqual(first.evidence_status, "SYNTHETIC_DEVELOPMENT_ONLY")
        self.assertEqual(len(first.digest), 64)

    def test_snapshot_survives_caller_and_export_mutation(self):
        raw = self.payload()
        receipt = ValidatedBenchmarkResultReceipt(raw, self.slot)
        digest = receipt.digest
        raw["slot"]["task"]["dataset_id"] = 999
        raw["evidence"]["authorization"] = "0" * 64
        receipt.primitive()["slot"]["budget"]["seed"] = 0
        self.assertEqual(receipt.digest, digest)
        self.assertEqual(receipt.primitive()["slot"]["task"]["dataset_id"], 31)
        self.assertEqual(receipt.primitive()["slot"]["budget"]["seed"], 20261019)

    def test_identity_substitutions_rejected(self):
        cases = [
            ("slot", "task", "task_id", 999),
            ("slot", "task", "dataset_version", 99),
            ("slot", "task", "target", "other"),
            ("slot", "comparator", "other"),
            ("slot", "task", "split_id", "other"),
            ("slot", "budget", "seed", 0),
            ("slot", "budget", "memory_limit_mb", 1),
            ("slot", "budget", "time_limit_seconds", 1),
            ("slot", "budget", "max_total_fold_fits", 1),
        ]
        for path in cases:
            with self.subTest(path=path):
                raw = self.payload()
                if len(path) == 3:
                    raw[path[0]][path[1]] = path[2]
                else:
                    raw[path[0]][path[1]][path[2]] = path[3]
                self.assert_rejected(raw)

    def test_wrong_plan_slot_metric_and_direction_rejected(self):
        for key, value in (
            ("plan_digest", "0" * 64), ("slot_digest", "0" * 64),
            ("metric", "accuracy"), ("metric_direction", "MINIMIZE"),
        ):
            with self.subTest(key=key):
                raw = self.payload()
                raw[key] = value
                self.assert_rejected(raw)
        for metric_slot in (self.slots[7], self.slots[14]):
            self.assertEqual(
                ValidatedBenchmarkResultReceipt(self.payload(metric_slot), metric_slot).primitive()["metric"],
                metric_slot.task.metric,
            )
        self.assert_rejected(self.payload(self.slots[1]))
        raw = self.payload()
        raw["slot_digest"] = self.slots[1].digest
        self.assert_rejected(raw, self.slots[1])

    def test_schema_shape_and_types_rejected(self):
        for key in self.payload():
            with self.subTest(missing=key):
                raw = self.payload()
                del raw[key]
                self.assert_rejected(raw)
        raw = self.payload()
        raw["extra"] = True
        self.assert_rejected(raw)
        for key, value in (("schema", "vixana.stage3.benchmark-result-receipt/2"),
                           ("slot_digest", "A" * 64), ("outcome", 1),
                           ("score", True), ("score", "0.75")):
            raw = self.payload()
            raw[key] = value
            self.assert_rejected(raw)
        raw = self.payload()
        raw["slot"]["budget"]["seed"] = True
        self.assert_rejected(raw)

    def test_nonfinite_and_metric_domain_rejected(self):
        for score in (float("nan"), float("inf"), float("-inf"), 10**1000, -0.1, 1.1):
            raw = self.payload()
            raw["score"] = score
            self.assert_rejected(raw)
        for slot in (self.slots[7], self.slots[14]):
            raw = self.payload(slot)
            raw["score"] = -0.1
            self.assert_rejected(raw, slot)

    def test_unsuccessful_outcomes_have_no_score(self):
        for outcome in ("FAILED", "TIMEOUT", "RESOURCE_EXHAUSTED", "INCOMPLETE_EVIDENCE"):
            raw = self.payload()
            raw.update(outcome=outcome, score=None, failure_detail="synthetic failure")
            self.assertEqual(ValidatedBenchmarkResultReceipt(raw, self.slot).primitive()["score"], None)
            raw["score"] = 0
            self.assert_rejected(raw)
        raw = self.payload()
        raw.update(outcome="FAILED", score=None, failure_detail="")
        self.assert_rejected(raw)

    def test_synthetic_cannot_promote_and_execution_claim_remains_unverified(self):
        raw = self.payload()
        raw["evidence"]["authorization"] = "a" * 64
        self.assert_rejected(raw)
        raw = self.payload()
        raw["provenance"] = EXECUTION_CLAIM
        self.assert_rejected(raw)
        raw["evidence"] = dict.fromkeys(EVIDENCE_KEYS, "a" * 64)
        claim = ValidatedBenchmarkResultReceipt(raw, self.slot)
        self.assertEqual(claim.evidence_status, "EXECUTION_CLAIM_UNVERIFIED")
        raw["evidence"]["predictions"] = "invalid"
        self.assert_rejected(raw)

    def test_success_receipt_requires_prediction_custody_and_every_other_reference(self):
        raw = self.payload()
        raw["provenance"] = EXECUTION_CLAIM
        raw["evidence"] = {key: "a" * 64 for key in EVIDENCE_KEYS}
        ValidatedBenchmarkResultReceipt(raw, self.slot)
        for missing in EVIDENCE_KEYS:
            with self.subTest(missing=missing):
                candidate = deepcopy(raw)
                candidate["evidence"][missing] = None
                self.assert_rejected(candidate)

    def test_duplicate_conflict_unknown_and_incomplete_matrix_rejected(self):
        raw = self.payload()
        self.assertEqual(len(validate_receipt_set([raw], self.slots)), 1)
        with self.assertRaises(BenchmarkContractError):
            validate_receipt_set([raw, deepcopy(raw)], self.slots)
        other = deepcopy(raw)
        other["score"] = 0.7
        with self.assertRaises(BenchmarkContractError):
            validate_receipt_set([raw, other], self.slots)
        with self.assertRaises(BenchmarkContractError):
            validate_receipt_set([raw], self.slots, require_complete=True)
        all_receipts = [self.payload(slot) for slot in self.slots]
        self.assertEqual(len(validate_receipt_set(all_receipts, self.slots, require_complete=True)), 21)
        unknown = self.payload()
        unknown["slot_digest"] = "a" * 64
        with self.assertRaises(BenchmarkContractError):
            validate_receipt_set([unknown], self.slots)


if __name__ == "__main__":
    unittest.main()
