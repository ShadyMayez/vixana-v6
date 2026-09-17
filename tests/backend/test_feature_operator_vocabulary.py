"""Acceptance coverage for the closed typed feature-operator vocabulary."""

from __future__ import annotations

import ast
import inspect

import numpy as np
import pandas as pd
import pytest

from backend.brain.v5 import feature_operator_vocabulary as vocabulary
from backend.brain.v5.feature_operator_vocabulary import (
    FeatureOperator,
    FeatureOperatorKind,
    FeatureOperatorService,
    OperatorPass,
)


def _example_parameters(kind: FeatureOperatorKind) -> dict[str, object]:
    if kind in {
        FeatureOperatorKind.RATIO,
        FeatureOperatorKind.PRODUCT,
        FeatureOperatorKind.SUM,
        FeatureOperatorKind.DIFFERENCE,
        FeatureOperatorKind.NORMALIZED_DIFFERENCE,
    }:
        return {"left_column": "left", "right_column": "right", "epsilon": 0.25}
    if kind is FeatureOperatorKind.MISSINGNESS_INDICATOR:
        return {"column": "maybe_missing"}
    if kind is FeatureOperatorKind.FREQUENCY_TIER:
        return {"column": "category", "unseen_value": 0.0}
    return {"value_column": "value", "group_column": "group", "epsilon": 0.25}


def _frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "left": [10.0, 4.0, 2.0, 8.0],
            "right": [2.0, 5.0, 1.0, 4.0],
            "maybe_missing": [np.nan, 3.0, 4.0, 5.0],
            "category": ["alpha", "alpha", "beta", "gamma"],
            "group": ["a", "a", "b", "b"],
            "value": [5.0, 1.0, 3.0, 9.0],
        }
    )


def _perturb_other_rows(frame: pd.DataFrame, kind: FeatureOperatorKind) -> pd.DataFrame:
    changed = frame.copy()
    if kind is FeatureOperatorKind.FREQUENCY_TIER:
        changed.loc[1, "category"] = "beta"
    elif kind.declared_pass is OperatorPass.B:
        changed.loc[1, "value"] = 100.0
    else:
        changed.loc[1:, ["left", "right"]] = [[40.0, 50.0], [60.0, 70.0], [80.0, 90.0]]
        changed.loc[1:, "maybe_missing"] = [np.nan, np.nan, np.nan]
    return changed


@pytest.mark.parametrize("kind", list(FeatureOperatorKind))
def test_declared_pass_matches_computed_dependence(kind: FeatureOperatorKind) -> None:
    """Changing other rows proves, rather than assumes, each pass declaration."""
    operator = FeatureOperator.create(kind, **_example_parameters(kind))
    original = _frame()
    changed = _perturb_other_rows(original, kind)

    if operator.declared_pass is OperatorPass.A:
        original_value = FeatureOperatorService.transform_rowwise(operator, original).iloc[0]
        changed_value = FeatureOperatorService.transform_rowwise(operator, changed).iloc[0]
        assert original_value == changed_value
    else:
        original_value = FeatureOperatorService.fit(operator, original).transform(original).iloc[0]
        changed_value = FeatureOperatorService.fit(operator, changed).transform(changed).iloc[0]
        assert original_value != changed_value


def test_vocabulary_is_closed_and_rejects_unknown_kind_by_name() -> None:
    with pytest.raises(ValueError, match="unknown feature operator kind: 'invented_operator'"):
        FeatureOperator.parse({"kind": "invented_operator", "parameters": {}})


def test_parameterisation_is_open_for_columns_and_numeric_stabilizers() -> None:
    first = FeatureOperator.parse(
        {
            "kind": "ratio",
            "parameters": {"left_column": "height", "right_column": "weight", "epsilon": 0.001},
        }
    )
    second = FeatureOperator.parse(
        {
            "kind": "ratio",
            "parameters": {"left_column": "speed", "right_column": "time", "epsilon": 0.5},
        }
    )
    assert first.kind is second.kind is FeatureOperatorKind.RATIO
    assert first != second


@pytest.mark.parametrize(
    "kind",
    [kind for kind in FeatureOperatorKind if kind.declared_pass is OperatorPass.B],
)
def test_pass_b_replays_fitted_training_state_without_refitting_validation(
    kind: FeatureOperatorKind,
) -> None:
    operator = FeatureOperator.create(kind, **_example_parameters(kind))
    fitted = FeatureOperatorService.fit(operator, _frame())
    validation = _frame()
    changed_validation = _perturb_other_rows(validation, kind)

    original_value = fitted.transform(validation).iloc[0]
    changed_value = fitted.transform(changed_validation).iloc[0]

    assert original_value == changed_value


def _called_name(node: ast.Call) -> str | None:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def test_vocabulary_module_has_no_dynamic_execution_calls() -> None:
    source = inspect.getsource(vocabulary)
    tree = ast.parse(source)
    call_names = []
    unresolved = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _called_name(node)
        if name is None:
            unresolved.append(f"line {getattr(node, 'lineno', '?')}: <dynamic call>")
        else:
            call_names.append(name)
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            assert node.func.value.id != "importlib"
    assert not unresolved, f"unresolved dynamic calls at lines: {unresolved}"
    assert not ({"eval", "exec", "compile", "__import__", "importlib"} & set(call_names))


@pytest.mark.parametrize("kind", list(FeatureOperatorKind))
def test_every_declared_kind_has_a_direct_valid_constructor(kind: FeatureOperatorKind) -> None:
    operator = FeatureOperator.create(kind, **_example_parameters(kind))
    assert operator.kind is kind
