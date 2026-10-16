"""Safety and identity tests for the no-fit Foundation 5.10B metadata checker."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from scripts.corpus_metadata_reconcile_5_10b import reconcile


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    root = tmp_path / "corpus_run"
    source = repo / "backend/automl/v6/example.py"
    source.parent.mkdir(parents=True)
    source.write_text("VERSION = 1\n", encoding="utf-8")
    _write(root / "acquisition/metadata_1.json", {"id": "1", "license": "synthetic"})
    acquisition = {
        "datasets": [{"dataset_id": "1", "family": "family_1", "split": "train", "metadata_sha256": _sha(root / "acquisition/metadata_1.json")}],
        "split_assignments": {"family_1": "train"},
        "quarantine": [],
    }
    _write(root / "acquisition_manifest.json", acquisition)
    _write(root / "frozen_inputs.json", {"sources": {"backend/automl/v6/example.py": _sha(source)}})
    _write(root / "stage_results.json", [{"stage": "render", "exit_code": 0}])
    _write(root / "evaluation_plan.json", {"acquisition_manifest_sha256": _sha(root / "acquisition_manifest.json")})
    _write(root / "execution_results.json", [{"dataset_id": "1", "exit_code": 0}])
    _write(root / "corpus/preflight.json", {
        "record_count": 1,
        "split_counts": {"train": 1, "validation": 0, "held_out": 0},
        "family_count": 1,
        "family_lists": {"train": ["family_1"], "validation": [], "held_out": []},
        "pending_certifications": ["source_rights_and_run_reproduction"],
    })
    _write(root / "corpus/token_census.json", {"record_count": 1, "records": [{"example_id": "ex_1", "split": "train"}]})
    _write(root / "corpus/family_splits.json", {"family_1": "train"})
    _write(root / "corpus/sha256_manifest.json", {
        name: _sha(root / "corpus" / name)
        for name in ("preflight.json", "token_census.json", "family_splits.json")
    })
    # An empty receipt is sufficient: the checker may test existence, never parse it.
    (root / "evaluations").mkdir()
    (root / "evaluations/1.json").write_text("NOT JSON", encoding="utf-8")
    return root, repo


def test_metadata_checker_does_not_need_corpus_or_evaluation_bodies(tmp_path: Path) -> None:
    root, repo = _fixture(tmp_path)
    # No raw, train, validation, or held-out body exists in this fixture.
    result = reconcile(root, repo)
    assert result["metadata_status"] == "PASS"
    assert result["certified_for_training"] is False
    assert result["unique_census_ids"] == 1
    assert result["missing_evaluation_receipt_paths"] == []


def test_source_drift_and_metadata_hash_failure_are_reported(tmp_path: Path) -> None:
    root, repo = _fixture(tmp_path)
    (repo / "backend/automl/v6/example.py").write_text("VERSION = 2\n", encoding="utf-8")
    (root / "corpus/family_splits.json").write_text('{"family_1":"held_out"}', encoding="utf-8")
    result = reconcile(root, repo)
    assert result["metadata_status"] == "FAIL"
    assert len(result["source_drift"]) == 1
    assert result["checks"]["corpus_metadata_hashes_match"] is False
    assert result["checks"]["acquisition_and_corpus_family_assignments_match"] is False
    assert result["certified_for_training"] is False


def test_duplicate_ids_and_missing_stage_remain_unadmitted(tmp_path: Path) -> None:
    root, repo = _fixture(tmp_path)
    census = {"record_count": 2, "records": [{"example_id": "ex_1", "split": "train"}] * 2}
    _write(root / "corpus/token_census.json", census)
    preflight = json.loads((root / "corpus/preflight.json").read_text())
    preflight["record_count"] = 2
    preflight["split_counts"]["train"] = 2
    _write(root / "corpus/preflight.json", preflight)
    hashes = json.loads((root / "corpus/sha256_manifest.json").read_text())
    for name in ("token_census.json", "preflight.json"):
        hashes[name] = _sha(root / "corpus" / name)
    _write(root / "corpus/sha256_manifest.json", hashes)
    result = reconcile(root, repo)
    assert result["duplicate_census_ids"] == 1
    assert result["checks"]["census_ids_unique"] is False
    assert result["certified_for_training"] is False

    (root / "stage_results.json").unlink()
    missing = reconcile(root, repo)
    assert missing["metadata_status"] == "INCOMPLETE"
    assert missing["certified_for_training"] is False


def test_family_in_two_splits_fails_even_with_matching_hash(tmp_path: Path) -> None:
    root, repo = _fixture(tmp_path)
    preflight = json.loads((root / "corpus/preflight.json").read_text())
    preflight["family_lists"]["held_out"] = ["family_1"]
    _write(root / "corpus/preflight.json", preflight)
    hashes = json.loads((root / "corpus/sha256_manifest.json").read_text())
    hashes["preflight.json"] = _sha(root / "corpus/preflight.json")
    _write(root / "corpus/sha256_manifest.json", hashes)
    result = reconcile(root, repo)
    assert result["checks"]["corpus_metadata_hashes_match"] is True
    assert result["checks"]["rendered_family_lists_disjoint_and_assigned"] is False
    assert result["certified_for_training"] is False
