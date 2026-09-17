from __future__ import annotations

import builtins
import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from backend.brain.v5 import v6_arms
from backend.studies import (
    DuplicateStudyId,
    IncompleteStudySpec,
    SourceValidationError,
    StudyIdMismatch,
    StudySpec,
    UnknownNormalization,
    UnknownStudy,
    UnknownTaskType,
    available_studies,
    load_study_spec,
    validate_study_source,
)


REPO = Path(__file__).resolve().parents[2]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _source_expectation(value: str) -> dict[str, object]:
    return {
        "binding_expectation": {
            "value": value,
            "source": "synthetic source bytes",
            "reason": "validate the bytes declared by source_path",
        },
        "recorded_evidence": {
            "value": value,
            "source": "synthetic custody evidence",
            "status": "UNRESOLVED_OUT_OF_SCOPE",
        },
    }


def _manifest(
    study_id: str = "synthetic",
    *,
    source_path: str = "fixtures/source.csv",
    custody_path: str = "fixtures/custody.json",
    dataset_sha256: str = "0" * 64,
    row_count: int = 2,
    search_count: int = 1,
) -> dict[str, Any]:
    return {
        "study_id": study_id,
        "source_path": source_path,
        "task_type": "regression",
        "target_column": "target",
        "target_normalization": None,
        "feature_exclusions": [],
        "group_key": None,
        "time_key": None,
        "time_policy": {"ordering": None, "expected_order": None},
        "custody_receipt_path": custody_path,
        "expectations": {
            "dataset_sha256": _source_expectation(dataset_sha256),
            "row_count": row_count,
            "search_count": search_count,
        },
    }


def _write_manifest(root: Path, filename_id: str, payload: dict[str, Any]) -> Path:
    path = root / "docs" / "studies" / f"{filename_id}.json"
    _write_json(path, payload)
    return path


def _write_valid_synthetic_study(
    root: Path,
    *,
    study_id: str = "synthetic",
    columns: dict[str, list[object]] | None = None,
    manifest_updates: dict[str, object] | None = None,
) -> tuple[dict[str, Any], Path]:
    source = root / "fixtures" / "source.csv"
    source.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(columns or {"feature": [10, 20], "target": [1.5, 2.5]})
    frame.to_csv(source, index=False)
    custody = root / "fixtures" / "custody.json"
    _write_json(custody, {"study": study_id, "search": {"count": 1, "row_ids": ["r0"]}})
    payload = _manifest(
        study_id,
        dataset_sha256=_sha256(source),
        row_count=len(frame),
        search_count=1,
    )
    if manifest_updates:
        payload.update(manifest_updates)
    _write_manifest(root, study_id, payload)
    return payload, source


def _remove_dotted(payload: dict[str, Any], dotted: str) -> None:
    parts = dotted.split(".")
    parent: dict[str, Any] = payload
    for part in parts[:-1]:
        parent = parent[part]
    parent.pop(parts[-1])


def test_ss_1_v6_cls_reproduces_current_hardcoded_source_target_and_custody() -> None:
    spec = load_study_spec("v6_cls", repo_root=REPO)

    assert isinstance(spec, StudySpec)
    assert spec.study_id == "v6_cls"
    # External literals. Comparing against v6_arms would be circular now that it is
    # itself manifest-driven: the manifest would be checked against itself.
    assert spec.source_path == (REPO / "test/nada test/train.csv").resolve()
    assert spec.custody_receipt_path == (REPO / "docs/v6/custody/v6_cls_search_membership.json").resolve()
    assert spec.target_column == "Drafted"
    assert spec.target_normalization == "binary_int_isin_0_1"
    assert spec.task_type == "binary"
    assert spec.feature_exclusions == ()


def test_ss_2_v6_reg_reproduces_current_hardcoded_behavior() -> None:
    spec = load_study_spec("v6_reg", repo_root=REPO)

    assert spec.study_id == "v6_reg"
    assert spec.source_path == (REPO / "docs/v6/fixtures/v6_regression_study.csv").resolve()
    assert spec.custody_receipt_path == (REPO / "docs/v6/custody/v6_reg_search_membership.json").resolve()
    assert spec.target_column == "yield_grams"
    assert spec.target_normalization is None
    assert spec.task_type == "regression"
    assert spec.group_key is None
    assert spec.time_key is None
    assert spec.time_policy == {"ordering": None, "expected_order": None}
    assert spec.feature_exclusions == ()


def test_ss_3_unknown_study_fails_without_producing_a_frame_or_regression_spec(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reads: list[object] = []
    original_read_csv = pd.read_csv

    def recording_read_csv(*args: object, **kwargs: object) -> pd.DataFrame:
        reads.append(args[0] if args else kwargs.get("filepath_or_buffer"))
        return original_read_csv(*args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", recording_read_csv)
    produced: list[StudySpec] = []
    with pytest.raises(UnknownStudy, match="unknown_attack_study"):
        produced.append(load_study_spec("unknown_attack_study", repo_root=REPO))

    assert produced == []
    assert reads == []


_REQUIRED_FIELDS = (
    "study_id",
    "source_path",
    "task_type",
    "target_column",
    "target_normalization",
    "feature_exclusions",
    "group_key",
    "time_key",
    "time_policy",
    "time_policy.ordering",
    "time_policy.expected_order",
    "custody_receipt_path",
    "expectations",
    "expectations.dataset_sha256",
    "expectations.dataset_sha256.binding_expectation",
    "expectations.dataset_sha256.binding_expectation.value",
    "expectations.dataset_sha256.binding_expectation.source",
    "expectations.dataset_sha256.binding_expectation.reason",
    "expectations.dataset_sha256.recorded_evidence.value",
    "expectations.dataset_sha256.recorded_evidence.source",
    "expectations.dataset_sha256.recorded_evidence.status",
    "expectations.row_count",
    "expectations.search_count",
)


@pytest.mark.parametrize("missing_field", _REQUIRED_FIELDS, ids=_REQUIRED_FIELDS)
def test_ss_4_every_required_field_fails_closed(
    tmp_path: Path,
    missing_field: str,
) -> None:
    payload = _manifest()
    _remove_dotted(payload, missing_field)
    _write_manifest(tmp_path, "synthetic", payload)

    with pytest.raises(IncompleteStudySpec, match=missing_field.replace(".", r"\.")):
        load_study_spec("synthetic", repo_root=tmp_path)


@pytest.mark.parametrize("recorded_evidence", (pytest.param("absent"), pytest.param(None)))
def test_ss_4_recorded_evidence_is_optional(
    tmp_path: Path,
    recorded_evidence: str | None,
) -> None:
    payload = _manifest()
    dataset_sha256 = payload["expectations"]["dataset_sha256"]
    if recorded_evidence == "absent":
        dataset_sha256.pop("recorded_evidence")
    else:
        dataset_sha256["recorded_evidence"] = None
    _write_manifest(tmp_path, "synthetic", payload)

    spec = load_study_spec("synthetic", repo_root=tmp_path)

    if recorded_evidence == "absent":
        assert "recorded_evidence" not in spec.expectations["dataset_sha256"]
    else:
        assert spec.expectations["dataset_sha256"]["recorded_evidence"] is None


def test_ss_5_null_group_and_time_are_valid_but_temporal_request_fails_closed(tmp_path: Path) -> None:
    payload = _manifest()
    _write_manifest(tmp_path, "synthetic", payload)
    spec = load_study_spec("synthetic", repo_root=tmp_path)
    assert spec.group_key is None
    assert spec.time_key is None
    assert spec.time_policy == {"ordering": None, "expected_order": None}

    payload["time_policy"] = {"ordering": "ascending", "expected_order": [1, 2]}
    _write_manifest(tmp_path, "synthetic", payload)
    with pytest.raises(IncompleteStudySpec, match="time_key"):
        load_study_spec("synthetic", repo_root=tmp_path)


@pytest.mark.parametrize(
    "unsafe_path",
    ("/tmp/absolute-source.csv", "fixtures/../source.csv"),
    ids=("absolute", "parent-traversal"),
)
def test_ss_6_unsafe_source_paths_are_rejected(tmp_path: Path, unsafe_path: str) -> None:
    payload = _manifest(source_path=unsafe_path)
    _write_manifest(tmp_path, "synthetic", payload)

    with pytest.raises(IncompleteStudySpec, match="source_path"):
        load_study_spec("synthetic", repo_root=tmp_path)


def test_ss_7_available_studies_is_derived_from_manifest_files(tmp_path: Path) -> None:
    _write_manifest(tmp_path, "alpha", _manifest("alpha"))
    assert available_studies(tmp_path) == ("alpha",)

    _write_manifest(tmp_path, "later_added", _manifest("later_added"))
    assert available_studies(tmp_path) == ("alpha", "later_added")


def test_ss_8a_load_succeeds_when_declared_source_does_not_exist(tmp_path: Path) -> None:
    payload = _manifest(source_path="sealed/missing.csv")
    _write_manifest(tmp_path, "synthetic", payload)

    spec = load_study_spec("synthetic", repo_root=tmp_path)
    assert spec.source_path == (tmp_path / "sealed/missing.csv").resolve()
    assert spec.source_path.exists() is False


def test_ss_8b_load_records_zero_source_reads_with_delegating_wrappers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_path = (REPO / "test/nada test/train.csv").resolve()
    source_reads: list[tuple[str, str]] = []
    original_read_csv = pd.read_csv
    original_open = builtins.open

    def recording_read_csv(*args: object, **kwargs: object) -> pd.DataFrame:
        candidate = args[0] if args else kwargs.get("filepath_or_buffer")
        if isinstance(candidate, (str, os.PathLike)) and Path(candidate).resolve() == source_path:
            source_reads.append(("pandas.read_csv", str(candidate)))
        return original_read_csv(*args, **kwargs)

    def recording_open(file: object, *args: object, **kwargs: object):
        if isinstance(file, (str, os.PathLike)) and Path(file).resolve() == source_path:
            source_reads.append(("builtins.open", str(file)))
        return original_open(file, *args, **kwargs)

    monkeypatch.setattr(pd, "read_csv", recording_read_csv)
    monkeypatch.setattr(builtins, "open", recording_open)

    spec = load_study_spec("v6_cls", repo_root=REPO)
    assert spec.source_path == source_path
    assert source_reads == []


@pytest.mark.parametrize(
    ("requested_id", "filename_id", "internal_id"),
    (
        ("request_id", "request_id", "internal_id"),
        ("request_id", "filename_id", "request_id"),
        ("request_id", "filename_id", "internal_id"),
    ),
    ids=("requested-vs-internal", "requested-vs-filename", "all-three-pairings"),
)
def test_ss_9_requested_filename_and_internal_study_ids_must_agree(
    tmp_path: Path,
    requested_id: str,
    filename_id: str,
    internal_id: str,
) -> None:
    _write_manifest(tmp_path, filename_id, _manifest(internal_id))

    with pytest.raises(StudyIdMismatch) as caught:
        load_study_spec(requested_id, repo_root=tmp_path)
    message = str(caught.value)
    assert f"requested={requested_id!r}" in message
    assert f"filename={filename_id!r}" in message
    assert f"internal={internal_id!r}" in message


def test_ss_10_duplicate_internal_study_ids_fail_closed(tmp_path: Path) -> None:
    _write_manifest(tmp_path, "first", _manifest("duplicate"))
    _write_manifest(tmp_path, "second", _manifest("duplicate"))

    with pytest.raises(DuplicateStudyId, match="duplicate"):
        load_study_spec("duplicate", repo_root=tmp_path)


def test_ss_11_unknown_task_type_never_defaults_to_regression(tmp_path: Path) -> None:
    payload = _manifest()
    payload["task_type"] = "mystery_task"
    _write_manifest(tmp_path, "synthetic", payload)

    with pytest.raises(UnknownTaskType, match="mystery_task"):
        load_study_spec("synthetic", repo_root=tmp_path)


@pytest.mark.parametrize(
    "payload_value",
    ("lambda x: x", "os.system", "__import__('os')", {"call": "os.system"}, ["os.system"]),
    ids=("lambda", "os-system", "import-expression", "dict", "list"),
)
def test_ss_12_unknown_normalization_payloads_never_execute(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    payload_value: object,
) -> None:
    payload = _manifest()
    payload["target_normalization"] = payload_value
    _write_manifest(tmp_path, "synthetic", payload)
    sentinel = tmp_path / "payload-executed"
    original_eval = builtins.eval
    original_exec = builtins.exec
    original_import = builtins.__import__
    original_system = os.system

    def mark() -> None:
        sentinel.write_text("executed", encoding="utf-8")

    def recording_eval(*args: object, **kwargs: object):
        mark()
        return original_eval(*args, **kwargs)

    def recording_exec(*args: object, **kwargs: object):
        mark()
        return original_exec(*args, **kwargs)

    def recording_import(name: str, *args: object, **kwargs: object):
        if name == "os":
            mark()
        return original_import(name, *args, **kwargs)

    def recording_system(command: str) -> int:
        mark()
        return original_system(command)

    monkeypatch.setattr(builtins, "eval", recording_eval)
    monkeypatch.setattr(builtins, "exec", recording_exec)
    monkeypatch.setattr(builtins, "__import__", recording_import)
    monkeypatch.setattr(os, "system", recording_system)

    with pytest.raises(UnknownNormalization, match="target_normalization"):
        load_study_spec("synthetic", repo_root=tmp_path)
    assert sentinel.exists() is False


def test_ss_13_missing_source_fails_only_during_source_validation(tmp_path: Path) -> None:
    payload = _manifest(source_path="sealed/missing.csv")
    _write_manifest(tmp_path, "synthetic", payload)
    spec = load_study_spec("synthetic", repo_root=tmp_path)

    with pytest.raises(SourceValidationError) as caught:
        validate_study_source(spec, repo_root=tmp_path)
    assert "synthetic" in str(caught.value)
    assert "sealed/missing.csv" in str(caught.value)


def test_ss_14_absent_target_column_fails_closed(tmp_path: Path) -> None:
    _write_valid_synthetic_study(tmp_path, columns={"feature": [10, 20], "wrong": [1.5, 2.5]})
    spec = load_study_spec("synthetic", repo_root=tmp_path)

    with pytest.raises(SourceValidationError, match="target"):
        validate_study_source(spec, repo_root=tmp_path)


@pytest.mark.parametrize("mismatch", ("row_count", "dataset_sha256"))
def test_ss_15_bound_row_count_and_source_digest_mismatches_record_exact_values(
    tmp_path: Path,
    mismatch: str,
) -> None:
    payload, source = _write_valid_synthetic_study(tmp_path)
    actual_digest = _sha256(source)
    recorded_custody_value = "f" * 64
    payload["expectations"]["dataset_sha256"]["recorded_evidence"]["value"] = recorded_custody_value
    if mismatch == "row_count":
        payload["expectations"]["row_count"] = 3
        expected_value = "3"
        actual_value = "2"
    else:
        payload["expectations"]["dataset_sha256"]["binding_expectation"]["value"] = "e" * 64
        expected_value = "e" * 64
        actual_value = actual_digest
    _write_manifest(tmp_path, "synthetic", payload)
    spec = load_study_spec("synthetic", repo_root=tmp_path)

    assert spec.expectations["dataset_sha256"]["recorded_evidence"]["value"] == recorded_custody_value
    with pytest.raises(SourceValidationError) as caught:
        validate_study_source(spec, repo_root=tmp_path)
    assert expected_value in str(caught.value)
    assert actual_value in str(caught.value)


@pytest.mark.parametrize("declared_key", ("group_key", "time_key"))
def test_ss_16_absent_declared_group_or_time_schema_key_fails_closed(
    tmp_path: Path,
    declared_key: str,
) -> None:
    updates: dict[str, object] = {declared_key: f"missing_{declared_key}"}
    if declared_key == "time_key":
        updates["time_policy"] = {"ordering": "ascending", "expected_order": [1, 2]}
    _write_valid_synthetic_study(tmp_path, manifest_updates=updates)
    spec = load_study_spec("synthetic", repo_root=tmp_path)

    with pytest.raises(SourceValidationError, match=f"missing_{declared_key}"):
        validate_study_source(spec, repo_root=tmp_path)


def test_ss_17_real_v6_cls_and_v6_reg_sources_validate_cleanly() -> None:
    cls = validate_study_source(load_study_spec("v6_cls", repo_root=REPO), repo_root=REPO)
    reg = validate_study_source(load_study_spec("v6_reg", repo_root=REPO), repo_root=REPO)

    assert cls.shape == (2781, 16)
    assert cls["Drafted"].dtype.kind == "i"
    assert sorted(cls["Drafted"].unique().tolist()) == [0, 1]
    assert reg.shape == (14400, 9)
    assert reg["yield_grams"].nunique() == 14263
