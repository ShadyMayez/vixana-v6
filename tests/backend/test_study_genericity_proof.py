"""E1/E2 — the Phase 2.5 genericity proof.

Two controls, because one is not enough:

  E1  group_key and time_key both null. Proves the null policy path.
  E2  a temporal/grouped study using ``event_period`` and ``site_code`` with an
      ordering that is not 2009-2015. This one is load-bearing: a null-only fixture
      never exercises the temporal or grouped path, so a surviving ``Year``/``School``
      dependency would sit untested and pass.

Neither fixture is shaped like v6. Both declare a single digest, no
``recorded_evidence``, and no reassignment provenance.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pytest

from backend.accuracy.measurement import _dataset_content_digest, load_study_search
from backend.brain.v5 import v6_arms
from backend.brain.v5.split_policy import binding_feature_columns, row_content_binding
from backend.studies import load_study_spec, validate_study_source

E1_ROWS = 40
E2_ROWS = 60
E2_PERIODS = (2101, 2102, 2103, 2104)


def _write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _custody(root: Path, study: str, frame, target: str, ids: list[str]) -> Path:
    """Write a custody receipt the way a producer would, for a brand-new study."""
    ordered = frame.set_index("_row_id", drop=False).loc[ids]
    features = binding_feature_columns(ordered.columns, target)
    empty = hashlib.sha256(b"").hexdigest()
    payload = {
        "study": study,
        "dataset_sha256": hashlib.sha256(
            (root / "data" / f"{study}.csv").read_bytes()
        ).hexdigest(),
        "task_type": "binary",
        "exclusions": {"excluded_count": 0},
        "search": {
            "count": len(ids),
            "row_ids": ids,
            "membership_digest": hashlib.sha256(study.encode()).hexdigest(),
            "row_content_bindings": {
                str(row["_row_id"]): row_content_binding(row, features)
                for _label, row in ordered.iterrows()
            },
            # Computed with the project's own canonical rule, not a re-invented one.
            # A second digest definition agrees until one of them changes.
            "content_digest": _dataset_content_digest(ordered),
        },
        "sealed": {
            "confirmation": {"count": 0, "content_digest": empty},
            "terminal": {"count": 0, "content_digest": empty},
        },
    }
    path = root / "custody" / f"{study}.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _manifest(root: Path, study: str, *, source: Path, target: str,
              group_key: str | None, time_key: str | None,
              expected_order: list[int] | None, rows: int) -> None:
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (root / "docs" / "studies" / f"{study}.json").write_text(
        json.dumps({
            "study_id": study,
            "source_path": str(source.relative_to(root)),
            "task_type": "binary",
            "target_column": target,
            "target_normalization": None,
            "feature_exclusions": [],
            "group_key": group_key,
            "time_key": time_key,
            "time_policy": {
                "ordering": "ascending" if time_key else None,
                "expected_order": expected_order,
            },
            "custody_receipt_path": f"custody/{study}.json",
            "expectations": {
                "dataset_sha256": {"binding_expectation": {
                    "value": digest, "source": "genericity proof", "reason": "genericity proof"}},
                "row_count": rows,
                "search_count": rows,
            },
        }, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _phase0_manifest(root: Path, study: str, source: Path, rows: int) -> None:
    """Minimal Phase-0 provenance record for a new study."""
    (root / "docs" / "accuracy").mkdir(parents=True, exist_ok=True)
    path = root / "docs" / "accuracy" / "phase0_provenance_manifest.json"
    payload = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"studies": {}}
    payload.setdefault("studies", {})[study] = {
        "dataset": {
            "path": str(source.relative_to(root)),
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "row_count": rows,
        }
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _scaffold(root: Path) -> None:
    for part in ("docs/studies", "custody", "data", "backend/config"):
        (root / part).mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    (root / "backend" / "config" / "operational_paths.json").write_text(
        (repo / "backend" / "config" / "operational_paths.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def _build(root: Path, study: str, *, group_key: str | None, time_key: str | None):
    _scaffold(root)
    if study == "e1_null_policy":
        header = ["sample_ref", "sensor_x", "sensor_y", "flag"]
        rows = [[i, i * 0.25, (i % 7) * 1.5, i % 2] for i in range(E1_ROWS)]
        target, n, order = "flag", E1_ROWS, None
    else:
        header = ["sample_ref", "event_period", "site_code", "sensor_x", "flag"]
        rows = [[i, E2_PERIODS[i % len(E2_PERIODS)], f"SITE_{i % 5}", i * 0.5, i % 2]
                for i in range(E2_ROWS)]
        target, n, order = "flag", E2_ROWS, list(E2_PERIODS)
    source = root / "data" / f"{study}.csv"
    _write_csv(source, header, rows)
    _manifest(root, study, source=source, target=target, group_key=group_key,
              time_key=time_key, expected_order=order, rows=n)
    _phase0_manifest(root, study, source, n)
    spec = load_study_spec(study, repo_root=root)
    frame, resolved_target = v6_arms._committed_source_frame(study, repo_root=root)
    _custody(root, study, frame, resolved_target, [f"r{i}" for i in range(n)])
    return spec, n


@pytest.mark.parametrize(
    ("study", "group_key", "time_key", "expected_rows"),
    [
        ("e1_null_policy", None, None, E1_ROWS),
        ("e2_grouped_temporal", "site_code", "event_period", E2_ROWS),
    ],
)
def test_e_phase0_and_phase1_paths_run_on_a_new_study_without_engine_edits(
    tmp_path: Path, study: str, group_key: str | None, time_key: str | None,
    expected_rows: int,
) -> None:
    spec, rows = _build(tmp_path, study, group_key=group_key, time_key=time_key)

    # Phase 0 path: explicit source validation against the declared expectations.
    frame = validate_study_source(spec, repo_root=tmp_path)
    assert len(frame) == rows
    assert spec.group_key == group_key
    assert spec.time_key == time_key

    # Phase 1 path: the SEARCH loader, custody-bound, on a study it has never seen.
    dataset = load_study_search(study, repo_root=tmp_path)
    assert len(dataset.frame) == expected_rows
    assert dataset.target == "flag"
    assert len(dataset.row_ids) == expected_rows


def test_e2_uses_a_time_domain_that_is_not_the_v6_years(tmp_path: Path) -> None:
    """The control that catches a surviving Year/School dependency.

    E1 alone cannot: with both keys null the temporal and grouped paths never run.
    """
    spec, _rows = _build(tmp_path, "e2_grouped_temporal",
                         group_key="site_code", time_key="event_period")
    assert spec.time_key == "event_period"
    assert spec.group_key == "site_code"
    assert tuple(spec.time_policy["expected_order"]) == E2_PERIODS
    assert 2009 not in E2_PERIODS
    frame = validate_study_source(spec, repo_root=tmp_path)
    assert set(frame["event_period"]) == set(E2_PERIODS)
    assert "Year" not in frame.columns and "School" not in frame.columns
