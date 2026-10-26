"""No-fit tests for the owner-authorized credit-g admission verifier."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.release_engineering.stage3_b0_credit_g_admission_verify import (
    DATASET_URL, METADATA_URL, TASK_URL, build_bounded_retrieval_plan,
    verify_retrieved_artifact,
)
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

ROOT = Path(__file__).resolve().parents[2]
FEATURES = json.loads((ROOT / "docs/benchmark/stage3_b0_feature_metadata.json").read_text())
CREDIT_G = next(item for item in FEATURES["tasks"] if item["dataset_id"] == 31)


def _fixture_text(row_count: int = 1000) -> str:
    lines = ["@relation credit-g"]
    for feature in CREDIT_G["features"]:
        if feature["data_type"] == "numeric":
            declared = "numeric"
        else:
            values = list(feature["nominal_values"])
            if feature["name"] == "class":
                values = ["good", "bad"]
            declared = "{" + ",".join(values) + "}"
        lines.append(f"@attribute {feature['name']} {declared}")
    lines.append("@data")
    for index in range(row_count):
        values = []
        for feature in CREDIT_G["features"]:
            if feature["data_type"] == "numeric":
                values.append(str(index + 1))
            elif feature["name"] == "class":
                values.append("good" if index % 2 else "bad")
            else:
                values.append(feature["nominal_values"][0])
        lines.append(",".join(values))
    return "\n".join(lines) + "\n"


def _metadata() -> dict[str, object]:
    return {
        "dataset_id": 31, "dataset_version": 1, "task_id": 168757, "source": "OpenML",
        "source_url": DATASET_URL, "effective_url": DATASET_URL,
        "redirects": [DATASET_URL], "status": "HTTP_200_COMPLETE",
        "retrieved_at_utc": "2026-10-26T00:00:00Z",
        "tool_versions": {"python": "3.12", "vixana": "test-fixture"},
        "metadata_url": METADATA_URL, "task_url": TASK_URL,
        "dataset_metadata_sha256": "0" * 64, "task_metadata_sha256": "1" * 64,
    }


class CreditGAdmissionVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "credit-g.arff"
        self.path.write_text(_fixture_text(), encoding="utf-8")

    def test_plan_is_no_download_and_reproducible(self):
        first = build_bounded_retrieval_plan()
        second = build_bounded_retrieval_plan()
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "NOT_AUTHORIZED_FOR_RETRIEVAL")
        self.assertFalse(first["execution_allowed"])
        self.assertFalse(first["dataset_content_accessed"])
        self.assertEqual(first["physical_fit_authority"], 0)
        self.assertEqual(first["source_urls"]["dataset"], DATASET_URL)

    def test_retrieval_requires_explicit_owner_authorization_before_read(self):
        with self.assertRaisesRegex(BenchmarkContractError, "authorization"):
            verify_retrieved_artifact(self.path, _metadata())

    def test_authorized_fixture_returns_hashes_and_structural_facts_only(self):
        result = verify_retrieved_artifact(self.path, _metadata(), retrieval_authorized=True)
        self.assertEqual(result["status"], "VERIFIED_FOR_ADMISSION_REVIEW")
        self.assertEqual(result["admission_status"], "NOT_ADMITTED")
        self.assertFalse(result["fit_allowed"])
        self.assertEqual(result["physical_fit_authority"], 0)
        self.assertEqual(result["row_identity"]["row_count"], 1000)
        self.assertTrue(result["schema_evidence"]["target_domain_verified"])
        self.assertEqual(result["official_split"]["train_count"], 900)
        self.assertEqual(result["official_split"]["test_count"], 100)
        self.assertNotIn("labels", result)
        self.assertNotIn("rows", result)

    def test_identity_and_schema_mismatches_fail_closed(self):
        metadata = _metadata()
        for key, value in (("dataset_id", 32), ("task_id", 7), ("source_url", "https://www.openml.org/data/v1/download/32/x.arff")):
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                verify_retrieved_artifact(self.path, {**metadata, key: value}, retrieval_authorized=True)
        changed = self.path.read_text(encoding="utf-8").replace("@attribute class", "@attribute outcome", 1)
        self.path.write_text(changed, encoding="utf-8")
        with self.assertRaises(BenchmarkContractError):
            verify_retrieved_artifact(self.path, metadata, retrieval_authorized=True)


if __name__ == "__main__":
    unittest.main()
