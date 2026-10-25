"""No-fit synthetic source/split adversarial checks and optional pinned-byte reference."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.stage3_b0_dataset_content import (
    VerifiedFoldCorrespondence, VerifiedSourceContent, inspect_arff_source,
    verify_index_correspondence,
)
from tools.release_engineering.stage3_benchmark_protocol import (
    BenchmarkProtocolDraft, proposed_b0_protocol_payload,
)
from tools.release_engineering.stage3_benchmark_readiness import (
    BenchmarkContractError, NormalizedBudget, build_safe_b0_comparison_matrix,
    build_safe_b0_dry_run, proposed_b0_registry,
)
from tools.release_engineering.stage3_official_split_evidence import parse_official_split_artifact

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "artifacts/stage3_b0_dataset_content"
HEADER = """@relation credit-g
@attribute feature numeric
@attribute marker {'red','blue'}
@attribute 'class' {good,bad}
@data
"""
SPLIT_HEADER = """@relation credit-g_splits
@attribute type {TRAIN,TEST}
@attribute rowid numeric
@attribute repeat numeric
@attribute fold numeric
@data
"""


class SyntheticDatasetContentTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "source.arff"
        self.task = proposed_b0_registry()[0]
        self.rows = [f"{i},{'red' if i % 2 else 'blue'},{'good' if i % 2 else 'bad'}"
                     for i in range(10)]
        self.path.write_text(HEADER + "\n".join(self.rows) + "\n")

    def inspect(self, text=None, target="class"):
        if text is not None:
            self.path.write_text(text)
        return inspect_arff_source(self.path, target)

    def split(self, text=None):
        rows = []
        for fold in range(10):
            for row in range(10):
                rows.append(f"{'TEST' if row == fold else 'TRAIN'},{row},0,{fold}")
        text = text if text is not None else SPLIT_HEADER + "\n".join(rows) + "\n"
        metadata = {"task": {"task_id": str(self.task.task_id), "input": [
            {"name": "source_data", "data_set": {"data_set_id": str(self.task.dataset_id),
                                                 "target_feature": self.task.target}},
            {"name": "estimation_procedure", "estimation_procedure": {
                "id": "1", "type": "crossvalidation",
                "data_splits_url": "https://openml.org/api_splits/get/168757/Task_168757_splits.arff",
                "parameter": [{"name": "number_repeats", "value": "1"},
                              {"name": "number_folds", "value": "10"}]}}]}}
        raw_metadata = json.dumps(metadata).encode()
        obs = deepcopy(proposed_b0_protocol_payload()["openml_observations"][0])
        obs["task_metadata_sha256"] = hashlib.sha256(raw_metadata).hexdigest()
        obs["split_artifact_sha256"] = None
        split_path = Path(self.temp.name) / "split.arff"
        split_path.write_text(text)
        return parse_official_split_artifact(
            split_path, self.task, obs, raw_metadata,
            effective_url="https://www.openml.org/api_splits/get/168757/Task_168757_splits.arff",
            redirects=[obs["split_source_url"],
                       "https://www.openml.org/api_splits/get/168757/Task_168757_splits.arff"])

    def bound(self, source=None, split=None):
        inspected = source or self.inspect()
        src = {**inspected, "task": self.task.primitive(),
               "dataset_version": self.task.dataset_version, "target": self.task.target}
        sp = (split or self.split()).primitive()
        return verify_index_correspondence(src, sp, self.task)

    def test_valid_streaming_source_and_exact_ten_fold_correspondence(self):
        src = self.inspect()
        self.assertEqual(src["row_count"], 10)
        self.assertEqual(src["target_index"], 2)
        self.assertEqual(src["target_declared_domain"], ["good", "bad"])
        self.assertEqual(src["target_observed_domain"], ["good", "bad"])
        self.assertEqual(src["row_ids_digest"], canonical_digest([str(i) for i in range(10)]))
        self.assertEqual(src["missing_counts"], [0, 0, 0])
        first = self.bound()
        self.assertEqual(len(first), 10)
        self.assertEqual([entry["test_count"] for entry in first], [1] * 10)
        self.assertEqual(first, self.bound())

    def test_wrong_version_target_digests_rows_and_task_rejected(self):
        src = {**self.inspect(), "task": self.task.primitive(),
               "dataset_version": 1, "target": "class"}
        sp = self.split().primitive()
        changes = [("dataset_version", 4), ("target", "other"),
                   ("row_count", 9), ("row_count", 11),
                   ("row_ids_digest", "0" * 64), ("schema_digest", "0" * 64),
                   ("content_sha256", "invalid"),
                   ("original_data_row_order_sha256", "invalid")]
        for key, value in changes:
            with self.subTest(key=key, value=value), self.assertRaises(BenchmarkContractError):
                verify_index_correspondence({**src, key: value}, sp, self.task)
        for key, value in (("row_index_min", 1), ("row_index_max", 10),
                           ("row_count_from_split", 9), ("row_ids_digest", "0" * 64)):
            with self.subTest(split_key=key), self.assertRaises(BenchmarkContractError):
                verify_index_correspondence(src, {**sp, key: value}, self.task)
        other_task = proposed_b0_registry()[1]
        with self.assertRaises(BenchmarkContractError):
            verify_index_correspondence(src, sp, other_task)
        changed = deepcopy(sp)
        changed["memberships"][0]["fold"] = 1
        with self.assertRaises(BenchmarkContractError):
            verify_index_correspondence(src, changed, self.task)
        changed = deepcopy(sp)
        changed["memberships"][0]["test_count"] = 2
        with self.assertRaises(BenchmarkContractError):
            verify_index_correspondence(src, changed, self.task)

    def test_wrong_raw_split_assignment_out_of_range_duplicate_and_cross_task(self):
        baseline = self.split().primitive()
        raw = (Path(self.temp.name) / "split.arff").read_text()
        for altered in (raw.replace("TEST,0,0,0", "TRAIN,0,0,0", 1),
                        raw.replace("TEST,0,0,0", "TEST,10,0,0", 1),
                        raw + "TEST,0,0,0\n"):
            with self.subTest(change=altered[-30:]), self.assertRaises(BenchmarkContractError):
                self.split(altered)
        self.assertEqual(self.split().primitive()["artifact_sha256"], baseline["artifact_sha256"])

    def test_wrong_order_missing_extra_duplicate_and_invalid_source(self):
        original = self.inspect()
        reordered = self.inspect(HEADER + "\n".join(reversed(self.rows)) + "\n")
        self.assertEqual(original["row_ids_digest"], reordered["row_ids_digest"])
        self.assertNotEqual(original["content_sha256"], reordered["content_sha256"])
        self.assertNotEqual(original["original_data_row_order_sha256"],
                            reordered["original_data_row_order_sha256"])
        for rows in (self.rows[:-1], self.rows + ["10,red,good"]):
            changed = self.inspect(HEADER + "\n".join(rows) + "\n")
            with self.assertRaises(BenchmarkContractError):
                self.bound(changed)
        duplicate = self.rows.copy()
        duplicate[1] = duplicate[0]
        duplicated = self.inspect(HEADER + "\n".join(duplicate) + "\n")
        self.assertNotEqual(duplicated["content_sha256"], original["content_sha256"])
        for raw in ("not arff", HEADER.replace("'class'", "'wrong'") + "\n".join(self.rows),
                    HEADER.replace("{good,bad}", "{good,good}") + "\n".join(self.rows),
                    HEADER + "0,red,unknown\n" + "\n".join(self.rows[1:]),
                    HEADER + "0,red,?\n" + "\n".join(self.rows[1:]),
                    HEADER + "0,red\n" + "\n".join(self.rows[1:]),
                    HEADER + "NaN,red,good\n" + "\n".join(self.rows[1:]),
                    HEADER + "{0 1}\n"):
            with self.subTest(raw=raw[:24]), self.assertRaises(BenchmarkContractError):
                self.inspect(raw)
        self.path.write_text(HEADER + "\n".join(self.rows) + "\n")
        with self.assertRaises(BenchmarkContractError):
            self.inspect(target="other")
        no_bad = [line.replace(",bad", ",good") for line in self.rows]
        with self.assertRaisesRegex(BenchmarkContractError, "class domains differ"):
            self.inspect(HEADER + "\n".join(no_bad) + "\n")
        quoted = HEADER.replace("{good,bad}", "{' good ',bad}")
        quoted_rows = [line.replace(",good", ",' good '") for line in self.rows]
        preserved = self.inspect(quoted + "\n".join(quoted_rows) + "\n")
        self.assertEqual(preserved["target_declared_domain"], [" good ", "bad"])


@unittest.skipUnless((EVIDENCE / "168757-source.arff").is_file(),
                     "ignored read-only evidence bytes unavailable")
class PinnedCreditContentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        plan = build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24))
        cls.protocol = BenchmarkProtocolDraft(proposed_b0_protocol_payload(plan), plan)
        cls.slot = next(slot for slot in build_safe_b0_comparison_matrix(plan)
                        if slot.task.task_id == 168757 and slot.comparator == "VIXANA_CORE")
        cls.task = cls.slot.task
        cls.dataset_meta = (EVIDENCE / "168757-dataset-metadata.json").read_bytes()
        cls.task_meta = (EVIDENCE / "168757-task-metadata.json").read_bytes()
        cls.retrieval = json.loads((EVIDENCE / "168757-retrieval.json").read_text())
        cls.split_retrieval = json.loads((EVIDENCE / "168757-split-retrieval.json").read_text())

    def source(self, **updates):
        return VerifiedSourceContent(EVIDENCE / "168757-source.arff", self.task,
                                     self.protocol, self.dataset_meta, self.task_meta,
                                     {**self.retrieval, **updates})

    def test_pinned_bytes_bound_to_official_fold_and_slot_without_admission(self):
        source = self.source()
        correspondence = VerifiedFoldCorrespondence(
            source, EVIDENCE / "168757-official-split.arff", self.task_meta,
            self.split_retrieval, self.protocol)
        self.assertEqual(source.primitive()["row_count"], 1000)
        self.assertEqual(source.primitive()["target_observed_domain"], ["good", "bad"])
        self.assertEqual(source.primitive()["positive_class_status"], "NOT_ESTABLISHED")
        self.assertEqual(correspondence.primitive()["formal_admission_status"], "NOT_ADMITTED")
        self.assertEqual(len(correspondence.primitive()["fold_bindings"]), 10)
        binding = correspondence.bind_slot(self.slot, self.protocol)
        self.assertEqual(binding["slot_digest"], self.slot.digest)
        self.assertEqual(binding["physical_fit_authority"], 0)
        mutated = source.primitive()
        mutated["formal_admission_status"] = "ADMITTED"
        self.assertEqual(source.primitive()["formal_admission_status"], "NOT_ADMITTED")
        caller_owned = deepcopy(self.retrieval)
        snapshot = VerifiedSourceContent(EVIDENCE / "168757-source.arff", self.task,
                                         self.protocol, self.dataset_meta, self.task_meta,
                                         caller_owned)
        caller_owned["headers"]["Content-Length"] = "1"
        self.assertEqual(snapshot.primitive()["response_headers"]["Content-Length"], "162291")
        other_slot = next(slot for slot in build_safe_b0_comparison_matrix(
            build_safe_b0_dry_run(budget=NormalizedBudget(240, 1024, 2, 20261019, 24)))
                          if slot.task.task_id == 7593)
        with self.assertRaises(BenchmarkContractError):
            correspondence.bind_slot(other_slot, self.protocol)

    def test_metadata_retrieval_rights_and_provenance_tampering_rejected(self):
        for key, value in (("sha256", "0" * 64), ("md5", "0" * 32),
                           ("status", 404), ("source_url", "https://other.example/data.arff"),
                           ("effective_url", "https://other.example/data.arff"),
                           ("byte_length", 999), ("declared_md5", "0" * 32)):
            with self.subTest(key=key), self.assertRaises(BenchmarkContractError):
                self.source(**{key: value})
        for claim in ("formal_admission_status", "provenance", "rights_approved"):
            with self.subTest(claim=claim), self.assertRaises(BenchmarkContractError):
                self.source(**{claim: "ADMITTED"})
        headers = deepcopy(self.retrieval["headers"])
        headers["Content-Length"] = "1"
        with self.assertRaises(BenchmarkContractError):
            self.source(headers=headers)
        altered = bytearray(self.dataset_meta)
        altered[-2] = ord(' ')
        with self.assertRaises(BenchmarkContractError):
            VerifiedSourceContent(EVIDENCE / "168757-source.arff", self.task,
                                  self.protocol, bytes(altered), self.task_meta, self.retrieval)
        with self.assertRaises(BenchmarkContractError):
            VerifiedSourceContent(EVIDENCE / "168757-source.arff", proposed_b0_registry()[1],
                                  self.protocol, self.dataset_meta, self.task_meta, self.retrieval)
        source = self.source()
        changed = deepcopy(self.split_retrieval)
        changed["sha256"] = "0" * 64
        with self.assertRaises(BenchmarkContractError):
            VerifiedFoldCorrespondence(source, EVIDENCE / "168757-official-split.arff",
                                       self.task_meta, changed, self.protocol)
