from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import pytest

from backend.runtime_paths import OperationalPathError, load_operational_paths
from backend.studies.study_spec import (
    IncompleteStudySpec,
    UnknownStudy,
    available_studies,
    load_study_spec,
    validate_study_source,
)


REPO = Path(__file__).resolve().parents[2]
CLASSIFICATION_SOURCE_LITERAL = "test/nada test/train.csv"
REGRESSION_SOURCE_LITERAL = "docs/v6/fixtures/v6_regression_study.csv"


def _write_operational_manifest(
    repo_root: Path,
    *,
    classification_dataset: str = CLASSIFICATION_SOURCE_LITERAL,
    regression_dataset: str = REGRESSION_SOURCE_LITERAL,
) -> None:
    path = repo_root / "backend/config/operational_paths.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema_version": "vixana.operational-paths.1",
                "paths": {
                    "classification_dataset": classification_dataset,
                    "regression_dataset": regression_dataset,
                    "output_root": "outputs",
                    "obsidian_vault": ".runtime/obsidian",
                    "browser_worker_python": ".runtime/python",
                },
                "container_paths": {"obsidian_vault": "/app/obsidian"},
            }
        ),
        encoding="utf-8",
    )


def _write_study_manifest(
    repo_root: Path, *, study_id: str, source_path: str
) -> dict[str, object]:
    source_bytes = (
        b"feature,outcome,site_code,event_period\n"
        b"value,label,site-a,period-a\n"
    )
    source = repo_root / source_path
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(source_bytes)
    digest = sha256(source_bytes).hexdigest()
    row_ids = [f"{study_id}-search-row"]
    custody_path = repo_root / "docs/custody" / f"{study_id}.json"
    custody_path.parent.mkdir(parents=True, exist_ok=True)
    custody_path.write_text(
        json.dumps(
            {
                "study": study_id,
                "search": {"count": len(row_ids), "row_ids": row_ids},
            }
        ),
        encoding="utf-8",
    )
    payload: dict[str, object] = {
        "study_id": study_id,
        "source_path": source_path,
        "task_type": "binary",
        "target_column": "outcome",
        "target_normalization": None,
        "feature_exclusions": [],
        "group_key": "site_code",
        "time_key": "event_period",
        "time_policy": {
            "ordering": "ascending",
            "expected_order": ["period-a"],
        },
        "custody_receipt_path": custody_path.relative_to(repo_root).as_posix(),
        "expectations": {
            "dataset_sha256": {
                "binding_expectation": {
                    "value": digest,
                    "source": "test fixture bytes",
                    "reason": "test fixture binding",
                },
            },
            "row_count": len(source_bytes.splitlines()[1:]),
            "search_count": len(row_ids),
        },
    }
    manifest_path = repo_root / "docs/studies" / f"{study_id}.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def test_rp_1_classification_source_matches_pre_registry_literal() -> None:
    paths = load_operational_paths(repo_root=REPO)

    assert paths.study_source("v6_cls") == (REPO / CLASSIFICATION_SOURCE_LITERAL).resolve()


def test_rp_2_regression_source_matches_pre_registry_literal() -> None:
    paths = load_operational_paths(repo_root=REPO)

    assert paths.study_source("v6_reg") == (REPO / REGRESSION_SOURCE_LITERAL).resolve()


def test_rp_3_manifest_only_third_study_resolves_without_engine_edit(tmp_path: Path) -> None:
    source_literal = "fixtures/third-study.csv"
    _write_operational_manifest(tmp_path)
    _write_study_manifest(tmp_path, study_id="third_study", source_path=source_literal)

    paths = load_operational_paths(repo_root=tmp_path, environ={})
    spec = load_study_spec("third_study", repo_root=tmp_path)
    frame = validate_study_source(spec, repo_root=tmp_path)

    assert "recorded_evidence" not in spec.expectations["dataset_sha256"]
    assert paths.study_source("third_study") == (tmp_path / source_literal).resolve()
    assert frame.to_dict(orient="records") == [
        {
            "feature": "value",
            "outcome": "label",
            "site_code": "site-a",
            "event_period": "period-a",
        }
    ]


def test_rp_4_unknown_study_fails_closed_with_recoverable_reason() -> None:
    paths = load_operational_paths(repo_root=REPO)
    resolved: Path | None = None

    with pytest.raises(OperationalPathError) as caught:
        resolved = paths.study_source("unknown_study")

    assert resolved is None
    assert resolved != (REPO / REGRESSION_SOURCE_LITERAL).resolve()
    assert "unknown study_id 'unknown_study'" in str(caught.value)
    assert isinstance(caught.value.__cause__, UnknownStudy)


def test_rp_5_legacy_dataset_accessors_delegate_to_study_source() -> None:
    paths = load_operational_paths(repo_root=REPO)

    assert paths.classification_dataset == paths.study_source("v6_cls")
    assert paths.regression_dataset == paths.study_source("v6_reg")


def test_rp_6_legacy_manifest_drift_fails_closed_and_names_both_values(tmp_path: Path) -> None:
    legacy_value = "fixtures/legacy-classification.csv"
    manifest_value = "fixtures/manifest-classification.csv"
    _write_operational_manifest(tmp_path, classification_dataset=legacy_value)
    _write_study_manifest(tmp_path, study_id="v6_cls", source_path=manifest_value)
    paths = load_operational_paths(repo_root=tmp_path, environ={})

    with pytest.raises(OperationalPathError) as caught:
        paths.study_source("v6_cls")

    assert legacy_value in str(caught.value)
    assert manifest_value in str(caught.value)


def test_rp_7_every_available_study_resolves() -> None:
    paths = load_operational_paths(repo_root=REPO)

    for study_id in available_studies(REPO):
        assert paths.study_source(study_id) == load_study_spec(
            study_id, repo_root=REPO
        ).source_path


def test_rp_8_v6_arm_sources_match_pre_registry_literals() -> None:
    from backend.brain.v5 import v6_arms

    # v6_arms no longer holds module-level source constants; it resolves per study.
    # The literals remain the external reference.
    from backend.studies import load_study_spec

    assert load_study_spec("v6_cls", repo_root=REPO).source_path == (REPO / CLASSIFICATION_SOURCE_LITERAL).resolve()
    assert load_study_spec("v6_reg", repo_root=REPO).source_path == (REPO / REGRESSION_SOURCE_LITERAL).resolve()


def test_rp_9_binding_only_study_validates_end_to_end(tmp_path: Path) -> None:
    source_literal = "fixtures/binding-only.csv"
    _write_operational_manifest(tmp_path)
    _write_study_manifest(tmp_path, study_id="binding_only", source_path=source_literal)

    spec = load_study_spec("binding_only", repo_root=tmp_path)
    frame = validate_study_source(spec, repo_root=tmp_path)

    assert spec.source_path == (tmp_path / source_literal).resolve()
    assert set(spec.expectations["dataset_sha256"]) == {"binding_expectation"}
    assert frame["outcome"].tolist() == ["label"]


def test_rp_10_missing_binding_expectation_fails_closed_and_named(tmp_path: Path) -> None:
    source_literal = "fixtures/missing-binding.csv"
    _write_operational_manifest(tmp_path)
    payload = _write_study_manifest(
        tmp_path, study_id="missing_binding", source_path=source_literal
    )
    dataset_sha256 = payload["expectations"]["dataset_sha256"]
    dataset_sha256.pop("binding_expectation")
    manifest_path = tmp_path / "docs/studies/missing_binding.json"
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")
    paths = load_operational_paths(repo_root=tmp_path, environ={})

    with pytest.raises(OperationalPathError) as caught:
        paths.study_source("missing_binding")

    assert "expectations.dataset_sha256.binding_expectation" in str(caught.value)
    assert isinstance(caught.value.__cause__, IncompleteStudySpec)
