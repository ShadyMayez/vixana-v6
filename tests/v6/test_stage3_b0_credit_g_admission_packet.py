"""Metadata-only credit-g admission packet regression tests."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_credit_g_admission_packet import (
    OUTPUT_JSON, build_credit_g_admission_review,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import NOT_ADMITTED
from tools.release_engineering.stage3_benchmark_dataset_evidence import DATASET_SCHEMA, DatasetAdmissionEvidence
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError, proposed_b0_registry


class CreditGAdmissionPacketTests(unittest.TestCase):
    def test_packet_is_reproducible_and_remains_not_admitted(self):
        packet = build_credit_g_admission_review()
        saved = json.loads(OUTPUT_JSON.read_text(encoding="utf-8"))
        self.assertEqual(saved, packet)
        self.assertEqual(packet["status"], "FORMAL_ADMISSION_REVIEW_REQUIRED")
        self.assertEqual(packet["admission_contract"]["status"], NOT_ADMITTED)
        self.assertEqual(packet["experiment_binding"]["root_seed"], 42)
        self.assertEqual(packet["experiment_binding"]["derived_slot_seed"], 999734655)
        self.assertEqual(packet["experiment_binding"]["planned_fit_coordinates"], 17)
        self.assertEqual(packet["physical_fit_authority"], 0)
        self.assertIsNone(packet["decision"])
        self.assertIsNone(packet["admission_contract"]["content_sha256"])
        self.assertEqual(packet["bounded_verification"]["status"], "NOT_AUTHORIZED_FOR_RETRIEVAL")
        self.assertTrue(packet["bounded_verification"]["retrieval_authorization_required"])
        self.assertIn("<authorized-local-path>", packet["bounded_verification"]["retrieval_command_template"])
        self.assertEqual(
            packet["digest"],
            canonical_digest({key: value for key, value in packet.items() if key != "digest"}),
        )

    def test_packet_has_no_dataset_content_evidence(self):
        packet = build_credit_g_admission_review()
        self.assertFalse(packet["admission_contract"]["content_accessed"])
        self.assertIsNone(packet["admission_contract"]["schema_digest"])
        self.assertIsNone(packet["admission_contract"]["row_ids_digest"])
        for evidence in packet["source_evidence"]:
            self.assertIn(evidence["scope"], {
                "metadata_only", "platform_terms_and_attribution_guidance",
                "metadata_and_license_page_only",
            })

    def test_admission_claim_requires_content_hash_rights_decision_and_authority(self):
        task = proposed_b0_registry()[0]
        row_ids = [str(index) for index in range(2)]
        base = {
            "schema": DATASET_SCHEMA, "task": task.primitive(),
            "status": "ADMISSION_CLAIM_UNVERIFIED", "source_provenance": "OpenML",
            "source_provenance_ref": hashlib.sha256(b"source").hexdigest(),
            "content_sha256": hashlib.sha256(b"content").hexdigest(),
            "rights_license_ref": hashlib.sha256(b"rights").hexdigest(),
            "admission_decision_ref": hashlib.sha256(b"decision").hexdigest(),
            "admission_authority_ref": hashlib.sha256(b"authority").hexdigest(),
            "schema_digest": canonical_digest({"column_ids": ["feature", "class"], "target": "class"}),
            "row_ids": row_ids, "row_ids_digest": canonical_digest(row_ids),
            "column_ids": ["feature", "class"],
        }
        for field in ("content_sha256", "rights_license_ref", "admission_decision_ref",
                      "admission_authority_ref"):
            with self.subTest(field=field), self.assertRaises(BenchmarkContractError):
                DatasetAdmissionEvidence({**base, field: None}, task)
        with self.assertRaises(BenchmarkContractError):
            DatasetAdmissionEvidence({**base, "task": {**task.primitive(), "dataset_id": 32}}, task)


if __name__ == "__main__":
    unittest.main()
