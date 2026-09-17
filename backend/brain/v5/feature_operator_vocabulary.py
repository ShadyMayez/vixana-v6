"""Closed, typed feature-operator vocabulary.

This module accepts structured operator declarations only.  It deliberately has
no facility for accepting, compiling, or executing feature code.  The existing
``ast_validator`` remains the separate boundary for ``CodeFeatureCandidate``
objects; this vocabulary does not bridge to that code path.

Pass A operations are row-local.  Pass B operations fit statistics from a
training frame and replay those statistics onto later frames.  The small
service below exists to give those declarations one deterministic meaning; it
does not select operators, score models, or search a feature space.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from numbers import Real
from typing import Any, Mapping

import numpy as np
import pandas as pd


class OperatorPass(str, Enum):
    """Whether an operator is row-local or needs fold-local fitted state."""

    A = "pass_a"
    B = "pass_b"


class FeatureOperatorKind(str, Enum):
    """The complete, closed set of general-purpose feature operations."""

    RATIO = "ratio"
    PRODUCT = "product"
    SUM = "sum"
    DIFFERENCE = "difference"
    NORMALIZED_DIFFERENCE = "normalized_difference"
    MISSINGNESS_INDICATOR = "missingness_indicator"
    GROUP_MINMAX_POSITION = "group_minmax_position"
    FREQUENCY_TIER = "frequency_tier"
    GROUP_PERCENTILE_RANK = "group_percentile_rank"
    GROUP_Z_SCORE = "group_z_score"

    @property
    def declared_pass(self) -> OperatorPass:
        """The explicit pass declaration for this operator kind."""
        return _DECLARED_PASSES[self]


_DECLARED_PASSES: Mapping[FeatureOperatorKind, OperatorPass] = {
    FeatureOperatorKind.RATIO: OperatorPass.A,
    FeatureOperatorKind.PRODUCT: OperatorPass.A,
    FeatureOperatorKind.SUM: OperatorPass.A,
    FeatureOperatorKind.DIFFERENCE: OperatorPass.A,
    FeatureOperatorKind.NORMALIZED_DIFFERENCE: OperatorPass.A,
    FeatureOperatorKind.MISSINGNESS_INDICATOR: OperatorPass.A,
    FeatureOperatorKind.GROUP_MINMAX_POSITION: OperatorPass.B,
    FeatureOperatorKind.FREQUENCY_TIER: OperatorPass.B,
    FeatureOperatorKind.GROUP_PERCENTILE_RANK: OperatorPass.B,
    FeatureOperatorKind.GROUP_Z_SCORE: OperatorPass.B,
}


_BINARY_KINDS = frozenset(
    {
        FeatureOperatorKind.RATIO,
        FeatureOperatorKind.PRODUCT,
        FeatureOperatorKind.SUM,
        FeatureOperatorKind.DIFFERENCE,
        FeatureOperatorKind.NORMALIZED_DIFFERENCE,
    }
)
_GROUP_KINDS = frozenset(
    {
        FeatureOperatorKind.GROUP_MINMAX_POSITION,
        FeatureOperatorKind.GROUP_PERCENTILE_RANK,
        FeatureOperatorKind.GROUP_Z_SCORE,
    }
)


@dataclass(frozen=True)
class FeatureOperator:
    """One validated, parameterised feature operation.

    Column and group names are intentionally values rather than enum members:
    the vocabulary is closed while its useful parameterisation stays open.
    """

    kind: FeatureOperatorKind
    parameters: Mapping[str, Any]

    @classmethod
    def parse(cls, payload: Mapping[str, Any]) -> "FeatureOperator":
        """Parse one structured declaration and reject unknown kinds by name."""
        if not isinstance(payload, Mapping):
            raise ValueError("feature operator must be a mapping")
        raw_kind = payload.get("kind")
        try:
            kind = FeatureOperatorKind(raw_kind)
        except (TypeError, ValueError) as error:
            raise ValueError(f"unknown feature operator kind: {raw_kind!r}") from error
        raw_parameters = payload.get("parameters", {})
        if not isinstance(raw_parameters, Mapping):
            raise ValueError("feature operator parameters must be a mapping")
        parameters = dict(raw_parameters)
        _validate_parameters(kind, parameters)
        return cls(kind=kind, parameters=parameters)

    @classmethod
    def create(cls, kind: FeatureOperatorKind, **parameters: Any) -> "FeatureOperator":
        """Direct typed construction; useful to trusted deterministic callers."""
        return cls.parse({"kind": kind.value, "parameters": parameters})

    @property
    def declared_pass(self) -> OperatorPass:
        return self.kind.declared_pass

    def parameter(self, name: str) -> Any:
        return self.parameters[name]


def _validate_parameters(kind: FeatureOperatorKind, parameters: Mapping[str, Any]) -> None:
    if kind in _BINARY_KINDS:
        _validate_exact_keys(kind, parameters, {"left_column", "right_column", "epsilon"}, {"left_column", "right_column"})
        _validate_column(parameters, "left_column")
        _validate_column(parameters, "right_column")
        _validate_epsilon(parameters)
        return
    if kind is FeatureOperatorKind.MISSINGNESS_INDICATOR:
        _validate_exact_keys(kind, parameters, {"column"}, {"column"})
        _validate_column(parameters, "column")
        return
    if kind in _GROUP_KINDS:
        _validate_exact_keys(kind, parameters, {"value_column", "group_column", "epsilon"}, {"value_column", "group_column"})
        _validate_column(parameters, "value_column")
        _validate_column(parameters, "group_column")
        _validate_epsilon(parameters)
        return
    if kind is FeatureOperatorKind.FREQUENCY_TIER:
        _validate_exact_keys(kind, parameters, {"column", "unseen_value"}, {"column"})
        _validate_column(parameters, "column")
        if "unseen_value" in parameters and not _is_number(parameters["unseen_value"]):
            raise ValueError("frequency_tier parameter 'unseen_value' must be numeric")
        return
    raise ValueError(f"no parameter validator for feature operator kind: {kind.value}")


def _validate_exact_keys(
    kind: FeatureOperatorKind,
    parameters: Mapping[str, Any],
    allowed: set[str],
    required: set[str],
) -> None:
    missing = sorted(required - set(parameters))
    unknown = sorted(set(parameters) - allowed)
    if missing:
        raise ValueError(f"{kind.value} missing required parameters: {', '.join(missing)}")
    if unknown:
        raise ValueError(f"{kind.value} has unknown parameters: {', '.join(unknown)}")


def _validate_column(parameters: Mapping[str, Any], name: str) -> None:
    value = parameters[name]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"feature operator parameter '{name}' must be a non-empty column name")


def _validate_epsilon(parameters: Mapping[str, Any]) -> None:
    if "epsilon" in parameters and (
        not _is_number(parameters["epsilon"]) or float(parameters["epsilon"]) <= 0.0
    ):
        raise ValueError("feature operator parameter 'epsilon' must be a positive number")


def _is_number(value: Any) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)


def _epsilon(operator: FeatureOperator) -> float:
    return float(operator.parameters.get("epsilon", 1e-6))


def _require_columns(frame: pd.DataFrame, *columns: str) -> None:
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"frame is missing required columns: {', '.join(missing)}")


def _group_keys(series: pd.Series) -> pd.Series:
    """Use a stable sentinel so a missing group is a replayable group."""
    return series.astype("string").fillna("<missing>")


@dataclass(frozen=True)
class FittedFeatureOperator:
    """A Pass B operator paired with statistics fitted on one training frame."""

    operator: FeatureOperator
    state: Mapping[str, Any]

    def transform(self, frame: pd.DataFrame) -> pd.Series:
        """Replay the operator without deriving any new frame-level statistic."""
        if self.operator.declared_pass is OperatorPass.A:
            return FeatureOperatorService.transform_rowwise(self.operator, frame)
        return FeatureOperatorService._transform_fitted(self.operator, frame, self.state)


class FeatureOperatorService:
    """Deterministic semantics for the typed vocabulary, not a code executor."""

    @staticmethod
    def transform_rowwise(operator: FeatureOperator, frame: pd.DataFrame) -> pd.Series:
        """Apply a declared Pass A operator without inspecting other rows."""
        if operator.declared_pass is not OperatorPass.A:
            raise ValueError(f"{operator.kind.value} is {operator.declared_pass.value}, not row-wise")
        kind = operator.kind
        if kind is FeatureOperatorKind.MISSINGNESS_INDICATOR:
            column = str(operator.parameter("column"))
            _require_columns(frame, column)
            return frame[column].isna().astype(int)
        left = str(operator.parameter("left_column"))
        right = str(operator.parameter("right_column"))
        _require_columns(frame, left, right)
        left_values = pd.to_numeric(frame[left], errors="coerce")
        right_values = pd.to_numeric(frame[right], errors="coerce")
        if kind is FeatureOperatorKind.RATIO:
            return left_values / (right_values + _epsilon(operator))
        if kind is FeatureOperatorKind.PRODUCT:
            return left_values * right_values
        if kind is FeatureOperatorKind.SUM:
            return left_values + right_values
        if kind is FeatureOperatorKind.DIFFERENCE:
            return left_values - right_values
        if kind is FeatureOperatorKind.NORMALIZED_DIFFERENCE:
            denominator = left_values.abs() + right_values.abs() + _epsilon(operator)
            return (left_values - right_values) / denominator
        raise ValueError(f"no row-wise implementation for feature operator kind: {kind.value}")

    @staticmethod
    def fit(operator: FeatureOperator, train_frame: pd.DataFrame) -> FittedFeatureOperator:
        """Fit only the statistics explicitly required by a declared Pass B kind."""
        if operator.declared_pass is OperatorPass.A:
            return FittedFeatureOperator(operator=operator, state={})
        kind = operator.kind
        if kind is FeatureOperatorKind.FREQUENCY_TIER:
            column = str(operator.parameter("column"))
            _require_columns(train_frame, column)
            counts = _group_keys(train_frame[column]).value_counts().to_dict()
            return FittedFeatureOperator(operator=operator, state={"counts": counts})

        value_column = str(operator.parameter("value_column"))
        group_column = str(operator.parameter("group_column"))
        _require_columns(train_frame, value_column, group_column)
        values = pd.to_numeric(train_frame[value_column], errors="coerce")
        grouped = pd.DataFrame({"group": _group_keys(train_frame[group_column]), "value": values}).groupby("group")["value"]
        if kind is FeatureOperatorKind.GROUP_MINMAX_POSITION:
            state = {"minimum": grouped.min().to_dict(), "maximum": grouped.max().to_dict()}
        elif kind is FeatureOperatorKind.GROUP_PERCENTILE_RANK:
            state = {"values": {key: tuple(np.sort(series.dropna().to_numpy())) for key, series in grouped}}
        elif kind is FeatureOperatorKind.GROUP_Z_SCORE:
            std = grouped.std().fillna(1.0).replace(0.0, 1.0)
            state = {"mean": grouped.mean().to_dict(), "std": std.to_dict()}
        else:
            raise ValueError(f"no fitted implementation for feature operator kind: {kind.value}")
        return FittedFeatureOperator(operator=operator, state=state)

    @staticmethod
    def _transform_fitted(
        operator: FeatureOperator,
        frame: pd.DataFrame,
        state: Mapping[str, Any],
    ) -> pd.Series:
        kind = operator.kind
        if kind is FeatureOperatorKind.FREQUENCY_TIER:
            column = str(operator.parameter("column"))
            _require_columns(frame, column)
            unseen_value = float(operator.parameters.get("unseen_value", 1.0))
            return _group_keys(frame[column]).map(state["counts"]).fillna(unseen_value).astype(float)

        value_column = str(operator.parameter("value_column"))
        group_column = str(operator.parameter("group_column"))
        _require_columns(frame, value_column, group_column)
        values = pd.to_numeric(frame[value_column], errors="coerce")
        groups = _group_keys(frame[group_column])
        if kind is FeatureOperatorKind.GROUP_MINMAX_POSITION:
            minimum = groups.map(state["minimum"])
            maximum = groups.map(state["maximum"])
            return (values - minimum) / (maximum - minimum).replace(0.0, _epsilon(operator))
        if kind is FeatureOperatorKind.GROUP_Z_SCORE:
            mean = groups.map(state["mean"])
            std = groups.map(state["std"]).fillna(1.0).replace(0.0, 1.0)
            return (values - mean) / std
        if kind is FeatureOperatorKind.GROUP_PERCENTILE_RANK:
            distributions = state["values"]

            def percentile(value: float, group: str) -> float:
                values_for_group = distributions.get(group, ())
                if pd.isna(value) or not values_for_group:
                    return 0.5
                return float(np.searchsorted(values_for_group, value, side="right") / len(values_for_group))

            return pd.Series(
                [percentile(value, group) for value, group in zip(values, groups)],
                index=frame.index,
                dtype=float,
            )
        raise ValueError(f"no fitted transformation for feature operator kind: {kind.value}")
