"""Synthetic fail-closed tests for loader observation custody."""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.release_engineering.stage3_b0_loader_attestation import (
    AMLB_COMMIT, AMLB_PATCH_SHA256, SOURCE_MANIFEST_DIGEST,
    _source_semantic_digest, verify_loader_probe,
)
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError


class LoaderAttestationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source_path = Path(self.temp.name) / "synthetic.arff"
        self.source_path.write_text(
            "@relation synthetic\n@attribute x numeric\n@attribute color {red,blue}\n"
            "@attribute class {A,B}\n@data\n1,red,A\n2,blue,B\n?,red,A\n4,blue,B\n",
            encoding="utf-8")
        source_sha = hashlib.sha256(self.source_path.read_bytes()).hexdigest()
        attributes = [
            {"name": "x", "type": "numeric", "nominal_domain": None},
            {"name": "color", "type": "nominal", "nominal_domain": ["red", "blue"]},
            {"name": "class", "type": "nominal", "nominal_domain": ["A", "B"]},
        ]
        self.pinned = {
            "source_digest": "1" * 64, "correspondence_digest": "2" * 64,
            "source": {"task": {"task_id": 99, "dataset_id": 8, "dataset_version": 1},
                       "content_sha256": source_sha, "target": "class",
                       "target_index": 2, "column_ids": ["x", "color", "class"],
                       "attributes": attributes, "row_count": 4,
                       "missing_counts": [1, 0, 0],
                       "target_declared_domain": ["A", "B"]},
            "correspondence": {
                "official_split_artifact_sha256": "3" * 64,
                "fold_bindings": [
                    {"fold": i, "train_count": 2, "test_count": 2,
                     "train_rows_digest": str(i + 4) * 64,
                     "test_rows_digest": str(i + 6) * 64,
                     "dataset_to_fold_digest": str(i + 8) * 64}
                    for i in range(2)],
            },
        }
        semantic, count = _source_semantic_digest(self.source_path, attributes)
        self.assertEqual(count, 4)
        self.report = {
            "schema": "vixana.stage3.b0-loader-probe/1", "task_id": 99,
            "dataset_id": 8, "dataset_version": 1, "target": "class",
            "source_sha256": source_sha, "official_split_sha256": "3" * 64,
            "source_manifest_digest": SOURCE_MANIFEST_DIGEST,
            "source_digest": "1" * 64, "correspondence_digest": "2" * 64,
            "python_version": "3.11.15", "openml_version": "0.13.1",
            "numpy_version": "2.3.5", "pandas_version": "2.3.3",
            "arff_version": "2.5.0", "amlb_source_commit": AMLB_COMMIT,
            "amlb_compat_patch_sha256": AMLB_PATCH_SHA256,
            "openml_import_compatibility": "numpy-sctypes-startup-table-only",
            "amlb_import_mode": "loader-module-without-benchmark-package-init",
            "amlb_config": {"openml.infer_dtypes": False},
            "row_count": 4, "column_names": ["x", "color", "class"],
            "feature_names": ["x", "color"], "categorical_indicator": [False, True],
            "target_declared_domain": ["A", "B"],
            "loaded_target_categories": ["A", "B"],
            "observed_target_labels": ["A", "B"], "missing_counts": [1, 0, 0],
            "source_to_openml_semantic_rows_sha256": semantic,
            "amlb_fold_zero_semantic_rows_sha256": "a" * 64,
            "folds": [{key: value for key, value in fold.items()}
                      for fold in self.pinned["correspondence"]["fold_bindings"]],
            "array_target_encoding": {"0": "A", "1": "B"},
            "array_feature_numeric_precision_changes": {},
            "array_target_numeric_precision_changes": 0,
            "array_projection_status": "REVERSIBLE_CLASSES_FLOAT32_NUMERIC",
            "openml_loader_status": "OPENML_LOADER_OBSERVED",
            "amlb_loader_status": "AMLB_LOADER_OBSERVED",
            "correspondence_status": "LOADER_CORRESPONDENCE_VERIFIED",
            "formal_admission_status": "FORMAL_DATASET_ADMISSION_PENDING",
            "protected_execution_status": "PROTECTED_EXECUTION_NOT_AUTHORIZED",
            "physical_fit_authority": 0,
        }

    def test_synthetic_positive_control(self):
        verify_loader_probe(self.report, self.pinned, self.source_path)

    def test_adversarial_substitutions(self):
        changes = {
            "wrong task": ("task_id", 100),
            "wrong dataset": ("dataset_id", 9),
            "wrong source hash": ("source_sha256", "f" * 64),
            "row permutation": ("source_to_openml_semantic_rows_sha256", "f" * 64),
            "missing row": ("row_count", 3),
            "duplicate row": ("row_count", 5),
            "target substitution": ("target", "color"),
            "feature substitution": ("feature_names", ["color", "x"]),
            "class substitution": ("loaded_target_categories", ["B", "A"]),
            "nonreversible encoding": ("array_target_encoding", {"0": "A", "1": "A"}),
            "missing alteration": ("missing_counts", [0, 0, 0]),
            "wrong split": ("official_split_sha256", "f" * 64),
            "wrong loader version": ("openml_version", "0.14.0"),
            "wrong AMLB source": ("amlb_source_commit", "f" * 40),
            "wrong patch": ("amlb_compat_patch_sha256", "f" * 64),
            "false loader claim": ("amlb_loader_status", "SOURCE_INFERRED_ONLY"),
            "false admission": ("formal_admission_status", "ADMITTED"),
            "false protected authority": ("protected_execution_status", "AUTHORIZED"),
            "synthetic promotion": ("source_manifest_digest", "f" * 64),
        }
        for name, (field, value) in changes.items():
            with self.subTest(name=name), self.assertRaises(BenchmarkContractError):
                report = copy.deepcopy(self.report)
                report[field] = value
                verify_loader_probe(report, self.pinned, self.source_path)

    def test_fold_and_authority_mutations(self):
        for field, value in (("train_rows_digest", "f" * 64),
                             ("dataset_to_fold_digest", "f" * 64),
                             ("fold", 1)):
            with self.subTest(field=field), self.assertRaises(BenchmarkContractError):
                report = copy.deepcopy(self.report)
                report["folds"][0][field] = value
                verify_loader_probe(report, self.pinned, self.source_path)
        with self.assertRaises(BenchmarkContractError):
            report = copy.deepcopy(self.report)
            report["scientific_admission"] = True
            verify_loader_probe(report, self.pinned, self.source_path)

    def test_source_byte_change(self):
        self.source_path.write_text(self.source_path.read_text().replace("2,blue,B", "3,blue,B"))
        with self.assertRaises(BenchmarkContractError):
            verify_loader_probe(self.report, self.pinned, self.source_path)

    def test_committed_attestation_binds_all_authorized_tasks(self):
        path = Path(__file__).resolve().parents[2] / "docs/benchmark/stage3_b0_loader_attestation.json"
        record = __import__("json").loads(path.read_text(encoding="utf-8"))
        digest = record.pop("digest")
        from backend.automl.v6.canonical import canonical_digest
        self.assertEqual(digest, canonical_digest(record))
        self.assertEqual({item["task_id"] for item in record["tasks"]}, {168757, 7593, 362423})
        self.assertEqual(record["source_status"], "SOURCE_CONTENT_VERIFIED")
        self.assertEqual(record["correspondence_status"], "LOADER_CORRESPONDENCE_VERIFIED")
        self.assertEqual(record["formal_admission_status"], "FORMAL_DATASET_ADMISSION_PENDING")
        self.assertEqual(record["physical_fit_authority"], 0)


if __name__ == "__main__":
    unittest.main()
