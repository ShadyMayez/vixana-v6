"""Adversarial offline fixtures for official split parsing; no network or dataset rows."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, proposed_b0_registry,
)
from tools.release_engineering.stage3_benchmark_protocol import proposed_b0_protocol_payload
from tools.release_engineering.stage3_official_split_evidence import parse_official_split_artifact


HEADER = """@relation credit-g_splits

@attribute type {TRAIN,TEST}
@attribute rowid numeric
@attribute repeat numeric
@attribute fold numeric

@data
"""
ROWS = """TRAIN,2,0,0
TRAIN,3,0,0
TEST,0,0,0
TEST,1,0,0
TRAIN,0,0,1
TRAIN,1,0,1
TEST,2,0,1
TEST,3,0,1
"""


class OfficialSplitEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.task = proposed_b0_registry()[0]
        self.observation = deepcopy(proposed_b0_protocol_payload()["openml_observations"][0])
        self.observation["fold_count"] = 2
        self.observation["split_artifact_sha256"] = None
        self.source = self.observation["split_source_url"]
        self.effective = "https://www.openml.org/api_splits/get/168757/Task_168757_splits.arff"
        self.metadata = {"task": {
            "task_id": "168757", "input": [
                {"name": "source_data", "data_set": {
                    "data_set_id": "31", "target_feature": "class"}},
                {"name": "estimation_procedure", "estimation_procedure": {
                    "id": "1", "type": "crossvalidation",
                    "data_splits_url": self.source,
                    "parameter": [{"name": "number_repeats", "value": "1"},
                                  {"name": "number_folds", "value": "2"}],
                }},
            ],
        }}

    def parse(self, text=HEADER + ROWS, *, metadata=None, observation=None,
              effective=None, redirects=None):
        meta = json.dumps(metadata if metadata is not None else self.metadata).encode()
        obs = deepcopy(observation if observation is not None else self.observation)
        obs["task_metadata_sha256"] = hashlib.sha256(meta).hexdigest()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "split.arff"
            path.write_text(text, encoding="ascii")
            return parse_official_split_artifact(
                path, self.task, obs, meta,
                effective_url=effective or self.effective,
                redirects=redirects or [self.source, self.effective],
            )

    def test_valid_memberships_are_deterministic(self):
        first = self.parse()
        second = self.parse()
        record = first.primitive()
        self.assertEqual(first.digest, second.digest)
        self.assertEqual(record["repeat_ids"], [0])
        self.assertEqual(record["fold_ids"], [0, 1])
        self.assertEqual(record["sample_ids"], [])
        self.assertEqual(record["row_count_from_split"], 4)
        self.assertEqual([x["test_count"] for x in record["memberships"]], [2, 2])
        self.assertEqual(record["dataset_content_correspondence"], "NOT_VERIFIED")

    def test_malformed_arff_and_missing_fold_rejected(self):
        for text in ("not arff", HEADER + ROWS.replace("TEST,3,0,1\n", ""),
                     HEADER + ROWS.replace("TEST,2,0,1\nTEST,3,0,1\n", "")):
            with self.subTest(text=text[:20]), self.assertRaises(BenchmarkContractError):
                self.parse(text)

    def test_duplicate_conflict_and_non_numeric_row_rejected(self):
        for extra in ("TEST,0,0,0\n", "TRAIN,0,0,0\n", "TEST,-1,0,0\n"):
            with self.subTest(extra=extra), self.assertRaises(BenchmarkContractError):
                self.parse(HEADER + ROWS + extra)

    def test_sample_field_requires_identity(self):
        header = HEADER.replace("\n@data", "\n@attribute sample numeric\n\n@data")
        rows = "\n".join(line + ",?" for line in ROWS.strip().splitlines()) + "\n"
        with self.assertRaises(BenchmarkContractError):
            self.parse(header + rows)

    def test_wrong_task_digest_origin_and_cross_task_substitution_rejected(self):
        meta = deepcopy(self.metadata)
        meta["task"]["task_id"] = "7593"
        with self.assertRaises(BenchmarkContractError):
            self.parse(metadata=meta)
        obs = deepcopy(self.observation)
        obs["split_source_url"] = "https://openml.org/api_splits/get/7593/Task_7593_splits.arff"
        with self.assertRaises(BenchmarkContractError):
            self.parse(observation=obs)
        obs = deepcopy(self.observation)
        obs["split_artifact_sha256"] = "0" * 64
        with self.assertRaisesRegex(BenchmarkContractError, "SHA-256 mismatch"):
            self.parse(observation=obs)
        with self.assertRaises(BenchmarkContractError):
            self.parse(effective="https://evil.example/api_splits/get/168757/Task_168757_splits.arff")
        with self.assertRaises(BenchmarkContractError):
            self.parse(redirects=[self.source, "https://evil.example/other"])


if __name__ == "__main__":
    unittest.main()
