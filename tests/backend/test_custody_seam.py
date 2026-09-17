from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal
from sklearn.model_selection import GroupShuffleSplit, train_test_split

from backend.brain.branch_executor import BranchExecutor
from backend.brain.stage1_preparation import split_stage1_dataset
from backend.brain.v5 import v5_pipeline
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.governance.custody import CustodyBoundary
from backend.main import split_dataset


class _StopAfterPartition(RuntimeError):
    pass


class _CaptureSplitter:
    captured: list[pd.DataFrame] = []

    def __init__(self, *args, **kwargs) -> None:
        pass

    def split(self, dataframe: pd.DataFrame, labels: pd.Series):
        self.captured.append(dataframe.copy())
        raise _StopAfterPartition


def _dataset() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "row_id": list(range(60)),
            "feature": [index * 0.5 for index in range(60)],
            "target": [index % 2 for index in range(60)],
            "group": [f"group-{index // 3}" for index in range(60)],
            "time": list(range(60)),
        }
    )


def _assert_same_frames(actual: pd.DataFrame, expected: pd.DataFrame) -> None:
    assert_frame_equal(actual.sort_values("row_id").reset_index(drop=True), expected.sort_values("row_id").reset_index(drop=True))


def _v5_pipeline(config: dict[str, object], run_dir: Path) -> V5Pipeline:
    pipeline = V5Pipeline.__new__(V5Pipeline)
    pipeline.config = config
    pipeline.ledger = SimpleNamespace(latest=lambda: None)
    pipeline.run_dir = str(run_dir)
    return pipeline


def _run_v5_to_partition(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    config: dict[str, object],
) -> pd.DataFrame:
    _CaptureSplitter.captured = []
    monkeypatch.setattr(v5_pipeline, "StratifiedKFold", _CaptureSplitter)
    with pytest.raises(_StopAfterPartition):
        _v5_pipeline(config, tmp_path).run(_dataset(), "target")
    assert len(_CaptureSplitter.captured) == 1
    return _CaptureSplitter.captured[0]


def _v5_input_with_tracking() -> pd.DataFrame:
    dataframe = _dataset().copy()
    dataframe["_row_id"] = [f"real_{index}" for index in range(len(dataframe))]
    dataframe["_exclude_from_oof"] = False
    return dataframe


def test_v5_default_branch_invokes_custody_and_routes_three_way_split(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    retain_calls: list[pd.DataFrame] = []
    split_calls: list[tuple[pd.DataFrame, dict[str, object]]] = []
    original = CustodyBoundary.retain_all_rows
    original_split = CustodyBoundary.train_test_split

    def retain_all_rows(dataframe: pd.DataFrame) -> tuple[pd.DataFrame, None]:
        retain_calls.append(dataframe.copy())
        return original(dataframe)

    def custody_train_test_split(dataframe: pd.DataFrame, **kwargs: object) -> tuple[pd.DataFrame, pd.DataFrame]:
        split_calls.append((dataframe.copy(), dict(kwargs)))
        return original_split(dataframe, **kwargs)

    monkeypatch.setattr(CustodyBoundary, "retain_all_rows", staticmethod(retain_all_rows))
    monkeypatch.setattr(CustodyBoundary, "train_test_split", staticmethod(custody_train_test_split))

    _CaptureSplitter.captured = []
    monkeypatch.setattr(v5_pipeline, "StratifiedKFold", _CaptureSplitter)
    pipeline = _v5_pipeline({}, tmp_path)
    with pytest.raises(_StopAfterPartition):
        pipeline.run(_dataset(), "target")

    assert len(_CaptureSplitter.captured) == 1
    actual_train = _CaptureSplitter.captured[0]
    assert retain_calls == []
    assert len(split_calls) == 2
    _assert_same_frames(split_calls[0][0], _v5_input_with_tracking())
    assert len(actual_train) == pipeline.partition_commitment["search"]["row_count"]
    assert sum(item["row_count"] for item in pipeline.partition_commitment.values()) == len(_v5_input_with_tracking())


def test_v5_nondefault_branch_invokes_custody_and_matches_pre_seam_split(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[pd.DataFrame, dict[str, object]]] = []
    original = CustodyBoundary.train_test_split

    def custody_train_test_split(dataframe: pd.DataFrame, **kwargs: object) -> tuple[pd.DataFrame, pd.DataFrame]:
        calls.append((dataframe.copy(), dict(kwargs)))
        return original(dataframe, **kwargs)

    monkeypatch.setattr(CustodyBoundary, "train_test_split", staticmethod(custody_train_test_split))
    actual_train = _run_v5_to_partition(
        monkeypatch,
        tmp_path,
        {"disable_internal_holdout": False, "seed": 17},
    )
    actual_train_repeat = _run_v5_to_partition(
        monkeypatch,
        tmp_path,
        {"disable_internal_holdout": False, "seed": 17},
    )

    reference_input = _v5_input_with_tracking()
    expected_train, _ = train_test_split(
        reference_input,
        test_size=0.20,
        random_state=17,
        stratify=reference_input["target"],
    )
    assert len(calls) == 2
    _assert_same_frames(calls[0][0], reference_input)
    assert calls[0][1]["random_state"] == 17
    _assert_same_frames(actual_train, expected_train)
    _assert_same_frames(actual_train_repeat, actual_train)


def test_routes_two_to_four_invoke_custody_and_preserve_outputs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []
    original = CustodyBoundary.train_test_split

    def custody_train_test_split(dataframe: pd.DataFrame, **kwargs: object) -> tuple[pd.DataFrame, pd.DataFrame]:
        calls.append(dict(kwargs))
        return original(dataframe, **kwargs)

    monkeypatch.setattr(CustodyBoundary, "train_test_split", staticmethod(custody_train_test_split))
    dataframe = _dataset()
    profile = {"task_type": "classification"}

    expected_train, expected_val = train_test_split(
        dataframe, test_size=0.2, random_state=42, stratify=dataframe["target"]
    )

    route_two = split_dataset(dataframe, "target", profile, {})
    route_two_repeat = split_dataset(dataframe, "target", profile, {})
    route_three = split_stage1_dataset(dataframe, "target", profile, {})
    route_three_repeat = split_stage1_dataset(dataframe, "target", profile, {})
    route_four = BranchExecutor()._split(dataframe, "target", "classification")
    route_four_repeat = BranchExecutor()._split(dataframe, "target", "classification")

    for train_df, val_df, strategy in (route_two, route_two_repeat, route_three, route_three_repeat):
        _assert_same_frames(train_df, expected_train)
        _assert_same_frames(val_df, expected_val)
        assert strategy == "stratified_holdout"
    for train_df, val_df in (route_four, route_four_repeat):
        _assert_same_frames(train_df, expected_train)
        _assert_same_frames(val_df, expected_val)
    assert len(calls) == 6


def _production_train_test_split_violations(backend_root: Path) -> list[str]:
    """Find direct sklearn train_test_split calls in all production candidates.

    Everything in backend/ is scanned; this deliberately has no allow-list of
    known routes.
    """
    violations: list[str] = []
    for source_path in backend_root.rglob("*.py"):
        relative_path = source_path.relative_to(backend_root)
        if any(part.startswith(".venv") for part in relative_path.parts):
            continue
        if relative_path.parts[:2] == ("brain", "v4"):
            continue
        if relative_path == Path("governance/custody.py"):
            continue
        tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
        direct_names = {"train_test_split"}
        custody_names = {"CustodyBoundary"}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module == "sklearn.model_selection":
                    direct_names.update(
                        alias.asname or alias.name
                        for alias in node.names
                        if alias.name == "train_test_split"
                    )
                if node.module in {"backend.governance.custody", "governance.custody"}:
                    custody_names.update(
                        alias.asname or alias.name
                        for alias in node.names
                        if alias.name == "CustodyBoundary"
                    )

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            is_direct = isinstance(function, ast.Name) and function.id in direct_names
            is_attribute = isinstance(function, ast.Attribute) and function.attr == "train_test_split"
            is_custody_call = (
                is_attribute
                and isinstance(function.value, ast.Name)
                and function.value.id in custody_names
            )
            if (is_direct or is_attribute) and not is_custody_call:
                violations.append(f"{relative_path}:{node.lineno}")
    return violations


def test_no_production_train_test_split_outside_custody_boundary() -> None:
    backend_root = Path(__file__).resolve().parents[2] / "backend"
    assert _production_train_test_split_violations(backend_root) == []


def test_partition_scanner_flags_a_deliberate_noncompliant_call() -> None:
    backend_root = Path(__file__).resolve().parents[2] / "backend"
    probe = backend_root / "_custody_w3_probe.py"
    probe.write_text(
        "from sklearn.model_selection import train_test_split\n"
        "def bad_partition(dataframe):\n"
        "    return train_test_split(dataframe, test_size=0.2)\n",
        encoding="utf-8",
    )
    try:
        violations = _production_train_test_split_violations(backend_root)
        assert "_custody_w3_probe.py:3" in violations
    finally:
        probe.unlink(missing_ok=True)
