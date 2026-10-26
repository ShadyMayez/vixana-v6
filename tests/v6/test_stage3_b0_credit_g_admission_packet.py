"""Metadata-only credit-g admission packet regression tests."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_credit_g_admission_packet import (
    OUTPUT_JSON, build_credit_g_admission_review,
)
from tools.release_engineering.stage3_benchmark_dataset_evidence import NOT_ADMITTED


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


if __name__ == "__main__":
    unittest.main()
