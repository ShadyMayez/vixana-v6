from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

from backend.brain.v5.intake import IntakeFinding, validate_target
from backend.brain.v5.v5_pipeline import V5Pipeline


def _binary_frame(rows: int = 100) -> pd.DataFrame:
    # Positions 0 and 1 deliberately avoid the usual binary-label coincidence.
    target = [1, 0] + [index % 2 for index in range(2, rows)]
    return pd.DataFrame({"feature": range(rows), "target": target})


def test_i1_clean_data_passes_unchanged() -> None:
    frame = _binary_frame()

    report = validate_target(frame, "target")

    assert report.excluded_row_count == 0
    assert report.findings == []
    pd.testing.assert_frame_equal(report.frame, frame)


def test_i2_index_targets_are_detected_and_excluded_exactly() -> None:
    frame = _binary_frame()
    corrupt_positions = list(range(40, 48))
    frame.loc[corrupt_positions, "target"] = corrupt_positions
    frame.loc[1, "target"] = 1

    report = validate_target(frame, "target")

    assert report.excluded_row_count == len(corrupt_positions)
    assert report.findings[0].row_count == len(corrupt_positions)
    assert report.findings[0].pattern == "target_equals_positional_index"
    assert "index" in report.findings[0].description.lower()
    assert report.frame.index.tolist() == [index for index in frame.index if index not in corrupt_positions]
    assert 1 in report.frame.index


def test_i3_each_exclusion_has_a_typed_finding() -> None:
    frame = _binary_frame()
    index_positions = list(range(40, 46))
    frame.loc[index_positions, "target"] = index_positions
    frame.loc[[70, 71], "target"] = [8, 9]

    report = validate_target(frame, "target", task_type="binary")

    assert all(isinstance(finding, IntakeFinding) for finding in report.findings)
    assert all(finding.row_count > 0 and finding.pattern for finding in report.findings)
    assert sum(finding.row_count for finding in report.findings) == report.excluded_row_count


def test_i4_excluded_rows_are_dropped_not_relabelled() -> None:
    frame = _binary_frame()
    corrupt_positions = list(range(40, 48))
    frame.loc[corrupt_positions, "target"] = corrupt_positions

    report = validate_target(frame, "target")

    assert not set(corrupt_positions).intersection(report.frame.index)
    assert set(report.frame["target"].unique()) == {0, 1}


def test_i5_pipeline_infers_from_validated_target() -> None:
    clean = _binary_frame(100)
    clean.loc[:, "target"] = [1, 0] + [0] * 59 + [1] * 39
    corrupt_positions = list(range(100, 110))
    corrupted = pd.concat(
        [clean, pd.DataFrame({"feature": corrupt_positions, "target": corrupt_positions})],
        ignore_index=True,
    )
    pipeline = V5Pipeline(
        brain=MagicMock(),
        run_dir="/tmp/v5-intake-test",
        config={"custody_protected_reservation": "invalid"},
    )

    with pytest.raises(ValueError, match="must be a mapping"):
        pipeline.run(corrupted, "target")

    assert pipeline.task_type == "binary"
    assert pipeline.class_ratio == pytest.approx(1.5)
    assert pipeline.intake_report.excluded_row_count == len(corrupt_positions)


def test_i6_an_incidental_index_coincidence_is_not_excluded() -> None:
    frame = _binary_frame()
    frame.loc[1, "target"] = 1

    report = validate_target(frame, "target")

    assert report.excluded_row_count == 0
    assert report.findings == []
    pd.testing.assert_frame_equal(report.frame, frame)


def test_real_training_file_excludes_only_the_contiguous_corrupt_run() -> None:
    train_path = Path("test/nada test/train.csv")
    report = validate_target(pd.read_csv(train_path), "Drafted")

    assert report.excluded_row_count == 696
    assert len(report.frame) == 2781
    assert 1 in report.frame.index
    assert report.frame.loc[1, "Drafted"] == 1
