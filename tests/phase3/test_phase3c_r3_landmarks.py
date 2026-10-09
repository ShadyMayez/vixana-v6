"""Custody and deterministic replay checks for the isolated R3 landmark input."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import modeling_dataset_phase3c_r3_landmarks as mod


def example():
    n = 30
    payload = {"source_family_id": "test:authorized", "source_dataset_id": "test:one",
               "task_type": "BINARY", "targets": ["A" if i % 2 else "B" for i in range(n)],
               "data": {"feature_0": [float(i) for i in range(n)],
                        "feature_1": ["x" if i % 3 else "y" for i in range(n)]},
               "numeric_columns": ["feature_0"], "categorical_columns": ["feature_1"]}
    raw = mod.canonical_bytes(payload)
    boundary = mod.AuthorizedTrainingBoundary(
        family_id="test:authorized", dataset_id="test:one",
        dataset_version_sha256=hashlib.sha256(raw).hexdigest(),
        allowed_row_ids_sha256=mod.digest([f"r{i}" for i in range(n)]),
        expected_feature_schema_sha256=mod.digest({"columns": ["feature_0", "feature_1"],
                                                   "numeric": ["feature_0"], "categorical": ["feature_1"]}),
        expected_target_schema_sha256=mod.digest({"task": "BINARY", "classes": ["A", "B"],
                                                  "target_type": "string_labels"}),
        role="TEST_AUTHORIZED_TRAINING", allowed_family_ids=frozenset({"test:authorized"}),
        sealed_confirmatory_family_ids=frozenset({"sealed:one"}),
        protected_row_ids=frozenset(), authority_manifest_sha256="a" * 64)
    return raw, boundary


def test_replay_and_internal_fold_cost_receipts():
    raw, boundary = example()
    first = mod.compute_selector_evidence(raw, boundary, code_sha256="b" * 64)
    again = mod.compute_selector_evidence(raw, boundary, code_sha256="b" * 64)
    assert first["deterministic_feature_sha256"] == again["deterministic_feature_sha256"]
    assert first["provenance"]["authorized_training_partition_sha256"] == again["provenance"]["authorized_training_partition_sha256"]
    assert len(first["fold_receipts"]) == 5 * 6
    assert {x["fold_digest"] for x in first["fold_receipts"]} == {x["fold_digest"] for x in again["fold_receipts"]}
    assert all(x["preprocessing_fit_row_ids_sha256"] == x["fit_sample_row_ids_sha256"]
               for x in first["fold_receipts"])
    assert all(x["runtime_seconds"] >= 0 and x["metric"] == "1-minus-ROC-AUC"
               for x in first["fold_receipts"])
    assert first["cost"]["total_wall_seconds"] >= first["cost"]["landmark_fit_score_wall_seconds"]
    core = dict(first)
    receipt_sha = core.pop("evidence_generation_receipt_sha256")
    core.pop("deterministic_feature_sha256")
    assert mod.digest(core) == receipt_sha


def test_protected_and_sealed_access_denied_and_protected_labels_irrelevant():
    raw, boundary = example()
    protected_labels = ["secret-A", "secret-B"]
    first = mod.compute_selector_evidence(raw, boundary, code_sha256="b" * 64)
    protected_labels[0] = "different-secret"
    again = mod.compute_selector_evidence(raw, boundary, code_sha256="b" * 64)
    assert first["deterministic_feature_sha256"] == again["deterministic_feature_sha256"]
    with pytest.raises(ValueError, match="PROTECTED_LABEL_ACCESS_DENIED"):
        mod.compute_selector_evidence(raw, replace(boundary, protected_row_ids=frozenset({"r0"})), code_sha256="b" * 64)
    with pytest.raises(ValueError, match="SEALED_CONFIRMATORY_ACCESS_DENIED"):
        mod.compute_selector_evidence(raw, replace(boundary, sealed_confirmatory_family_ids=frozenset({"test:authorized"})), code_sha256="b" * 64)
    with pytest.raises(ValueError, match="UNAUTHORIZED_PARTITION_ROLE"):
        mod.compute_selector_evidence(raw, replace(boundary, role="PROTECTED_EVALUATION"), code_sha256="b" * 64)


def test_partition_schema_and_candidate_outcome_rejected():
    raw, boundary = example()
    with pytest.raises(ValueError, match="INPUT_PARTITION_DIGEST_MISMATCH"):
        mod.compute_selector_evidence(raw + b" ", boundary, code_sha256="b" * 64)
    with pytest.raises(ValueError, match="FEATURE_SCHEMA_DIGEST_MISMATCH"):
        mod.compute_selector_evidence(raw, replace(boundary, expected_feature_schema_sha256="0" * 64), code_sha256="b" * 64)
    with pytest.raises(ValueError, match="TARGET_SCHEMA_DIGEST_MISMATCH"):
        mod.compute_selector_evidence(raw, replace(boundary, expected_target_schema_sha256="0" * 64), code_sha256="b" * 64)
    payload = json.loads(raw)
    payload["candidate_oof_results"] = {"winner": "forbidden"}
    altered = mod.canonical_bytes(payload)
    with pytest.raises(ValueError, match="FORBIDDEN_SELECTOR_INPUT_FIELD"):
        mod.compute_selector_evidence(altered, replace(boundary, dataset_version_sha256=hashlib.sha256(altered).hexdigest()), code_sha256="b" * 64)


def test_preprocessing_fit_rows_exclude_internal_validation(monkeypatch):
    raw, boundary = example()
    original = mod.encoder
    observed = []

    class Spy:
        def __init__(self, inner):
            self.inner = inner
            self.fit_rows = None

        def fit_transform(self, frame):
            self.fit_rows = set(frame.index)
            return self.inner.fit_transform(frame)

        def transform(self, frame):
            observed.append((self.fit_rows, set(frame.index)))
            return self.inner.transform(frame)

    monkeypatch.setattr(mod, "encoder", lambda numeric, categorical: Spy(original(numeric, categorical)))
    result = mod.compute_selector_evidence(raw, boundary, code_sha256="b" * 64)
    assert len(observed) == 5
    assert all(fit and valid and fit.isdisjoint(valid) for fit, valid in observed)
    assert result["provenance"]["feature_schema_sha256"] == boundary.expected_feature_schema_sha256
