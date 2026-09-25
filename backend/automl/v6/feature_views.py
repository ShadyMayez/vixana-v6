"""Serializable, replay-only feature views for the Vixana V6 CPU engine.

This module deliberately has no fitting API.  A fitted state must be supplied by
an authorized fitting worker (or by a scripted test), which makes an accidental
refit at prediction time impossible.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .contracts import FeatureValueType
from .lineage import ExclusionEvidence, ExclusionLineageAuthority, FitStageKind


FEATURE_VIEW_SCHEMA_VERSION = "vixana.v6.feature-view/1.0"


class FeatureViewKind(str, Enum):
    NATIVE_CATEGORICAL = "NATIVE_CATEGORICAL"
    ENHANCED_BOOSTING = "ENHANCED_BOOSTING"
    SPARSE_LINEAR = "SPARSE_LINEAR"


class FeatureViewError(ValueError):
    """The declared fitted feature view cannot be applied truthfully."""


@dataclass(frozen=True, slots=True)
class ColumnSpec:
    name: str
    value_type: FeatureValueType
    required: bool = True

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("feature column name is required")


@dataclass(frozen=True, slots=True)
class NumericState:
    column: str
    missing_value: float
    center: float = 0.0
    scale: float = 1.0

    def __post_init__(self) -> None:
        if not self.column.strip():
            raise ValueError("numeric-state column is required")
        if not all(math.isfinite(value) for value in (self.missing_value, self.center, self.scale)):
            raise ValueError("numeric fitted state must be finite")
        if self.scale <= 0.0:
            raise ValueError("numeric fitted scale must be positive")


@dataclass(frozen=True, slots=True)
class CategoricalState:
    column: str
    categories: tuple[str, ...]
    missing_token: str = "__MISSING__"
    unknown_token: str = "__UNKNOWN__"
    target_values: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        if not self.column.strip() or not self.categories:
            raise ValueError("categorical state requires a column and categories")
        if len(set(self.categories)) != len(self.categories):
            raise ValueError("categorical fitted categories must be unique")
        if self.missing_token == self.unknown_token:
            raise ValueError("missing and unknown categorical tokens must differ")
        target_categories = [category for category, _value in self.target_values]
        if len(set(target_categories)) != len(target_categories):
            raise ValueError("target-encoding categories must be unique")
        if any(not math.isfinite(value) for _category, value in self.target_values):
            raise ValueError("target-encoding state must be finite")


@dataclass(frozen=True, slots=True)
class DatetimeState:
    column: str
    formats: tuple[str, ...] = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d")
    components: tuple[str, ...] = ("year", "month", "day", "weekday")

    def __post_init__(self) -> None:
        allowed = {"year", "month", "day", "hour", "weekday", "ordinal"}
        if not self.column.strip() or not self.formats:
            raise ValueError("datetime state requires a column and parse formats")
        if not self.components or not set(self.components).issubset(allowed):
            raise ValueError("datetime components use the closed V6 vocabulary")
        if len(set(self.components)) != len(self.components):
            raise ValueError("datetime components must be unique")


@dataclass(frozen=True, slots=True)
class FittedFeatureView:
    view_id: str
    kind: FeatureViewKind
    columns: tuple[ColumnSpec, ...]
    numeric_states: tuple[NumericState, ...]
    categorical_states: tuple[CategoricalState, ...]
    datetime_states: tuple[DatetimeState, ...]
    training_partition_digest: str
    recipe_digest: str
    excluded_row_ids_digest: str | None = None
    exclusion_evidence: ExclusionEvidence | None = None
    schema_version: str = FEATURE_VIEW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.view_id.strip() or not self.columns:
            raise ValueError("fitted feature view requires identity and columns")
        names = [column.name for column in self.columns]
        if len(names) != len(set(names)):
            raise ValueError("feature-view columns must be unique")
        state_names = {
            *(state.column for state in self.numeric_states),
            *(state.column for state in self.categorical_states),
            *(state.column for state in self.datetime_states),
        }
        if not state_names.issubset(set(names)):
            raise ValueError("fitted state refers to an undeclared column")
        expected_numeric = {
            column.name
            for column in self.columns
            if column.value_type in {FeatureValueType.NUMERIC, FeatureValueType.BOOLEAN}
        }
        expected_categorical = {
            column.name
            for column in self.columns
            if column.value_type is FeatureValueType.CATEGORICAL
        }
        expected_datetime = {
            column.name
            for column in self.columns
            if column.value_type is FeatureValueType.DATETIME
        }
        if expected_numeric != {state.column for state in self.numeric_states}:
            raise ValueError("numeric columns require exact fitted state")
        if expected_categorical != {state.column for state in self.categorical_states}:
            raise ValueError("categorical columns require exact fitted state")
        if expected_datetime != {state.column for state in self.datetime_states}:
            raise ValueError("datetime columns require exact fitted state")
        for identity in (
            self.training_partition_digest,
            self.recipe_digest,
            self.excluded_row_ids_digest,
        ):
            if identity is not None and (
                len(identity) != 64 or any(ch not in "0123456789abcdef" for ch in identity)
            ):
                raise ValueError("feature-view lineage identities must be SHA-256 digests")
        if self.exclusion_evidence is not None and self.excluded_row_ids_digest is not None:
            proven_sets = self.exclusion_evidence.excluded_row_set_digests
            if len(proven_sets) != 1 or proven_sets[0] != self.excluded_row_ids_digest:
                raise ValueError(
                    "feature-view exclusion digest conflicts with authoritative evidence"
                )
        if self.exclusion_evidence is not None:
            if any(
                stage.training_membership_digest != self.training_partition_digest
                for stage in self.exclusion_evidence.stages
            ):
                raise ValueError(
                    "feature-view exclusion evidence belongs to another training partition"
                )
        if any(state.target_values for state in self.categorical_states):
            if self.exclusion_evidence is None:
                raise ValueError(
                    "target-derived fitted state requires authoritative exclusion evidence"
                )
            stage_kinds = {
                stage.stage_kind for stage in self.exclusion_evidence.stages
            }
            required_stage_kinds = {
                FitStageKind.PREPROCESSING,
                FitStageKind.TARGET_ENCODING,
            }
            if not required_stage_kinds.issubset(stage_kinds):
                raise ValueError(
                    "target-derived fitted state requires preprocessing and "
                    "target-encoding stage evidence"
                )

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FittedFeatureView":
        return cls(
            view_id=str(value["view_id"]),
            kind=FeatureViewKind(str(value["kind"])),
            columns=tuple(
                ColumnSpec(
                    name=str(item["name"]),
                    value_type=FeatureValueType(str(item["value_type"])),
                    required=bool(item.get("required", True)),
                )
                for item in value["columns"]
            ),
            numeric_states=tuple(NumericState(**item) for item in value["numeric_states"]),
            categorical_states=tuple(
                CategoricalState(
                    column=str(item["column"]),
                    categories=tuple(str(entry) for entry in item["categories"]),
                    missing_token=str(item.get("missing_token", "__MISSING__")),
                    unknown_token=str(item.get("unknown_token", "__UNKNOWN__")),
                    target_values=tuple(
                        (str(category), float(encoded))
                        for category, encoded in item.get("target_values", ())
                    ),
                )
                for item in value["categorical_states"]
            ),
            datetime_states=tuple(
                DatetimeState(
                    column=str(item["column"]),
                    formats=tuple(str(entry) for entry in item["formats"]),
                    components=tuple(str(entry) for entry in item["components"]),
                )
                for item in value["datetime_states"]
            ),
            training_partition_digest=str(value["training_partition_digest"]),
            recipe_digest=str(value["recipe_digest"]),
            excluded_row_ids_digest=(
                str(value["excluded_row_ids_digest"])
                if value.get("excluded_row_ids_digest") is not None
                else None
            ),
            exclusion_evidence=(
                ExclusionEvidence.from_dict(value["exclusion_evidence"])
                if value.get("exclusion_evidence") is not None
                else None
            ),
            schema_version=str(value.get("schema_version", FEATURE_VIEW_SCHEMA_VERSION)),
        )


@dataclass(frozen=True, slots=True)
class FeatureMatrix:
    row_ids: tuple[str, ...]
    feature_names: tuple[str, ...]
    values: tuple[tuple[object, ...], ...]
    sparse: bool
    fitted_state_digest: str

    def __post_init__(self) -> None:
        if not self.row_ids or len(set(self.row_ids)) != len(self.row_ids):
            raise ValueError("feature-matrix row identities must be non-empty and unique")
        if not self.feature_names or len(set(self.feature_names)) != len(self.feature_names):
            raise ValueError("feature-matrix names must be non-empty and unique")
        if len(self.values) != len(self.row_ids):
            raise ValueError("feature-matrix rows are misaligned")
        if any(len(row) != len(self.feature_names) for row in self.values):
            raise ValueError("feature-matrix width is inconsistent")


class FeatureViewTransformer:
    """Apply immutable fitted state; this object cannot learn or refit state."""

    def __init__(self, fitted: FittedFeatureView) -> None:
        self._fitted = fitted
        self._numeric = {state.column: state for state in fitted.numeric_states}
        self._categorical = {
            state.column: state for state in fitted.categorical_states
        }
        self._datetime = {state.column: state for state in fitted.datetime_states}

    def transform(
        self,
        *,
        row_ids: tuple[str, ...],
        rows: tuple[Mapping[str, object], ...],
        require_cross_fitted: bool = False,
    ) -> FeatureMatrix:
        if len(row_ids) != len(rows):
            raise FeatureViewError("row identities and feature rows are misaligned")
        if not row_ids or len(set(row_ids)) != len(row_ids):
            raise FeatureViewError("row identities must be non-empty and unique")
        required = {column.name for column in self._fitted.columns if column.required}
        for index, row in enumerate(rows):
            missing = required - set(row)
            if missing:
                raise FeatureViewError(
                    f"row {row_ids[index]!r} lacks required columns: {sorted(missing)}"
                )
        if require_cross_fitted and any(
            state.target_values for state in self._fitted.categorical_states
        ):
            authority = ExclusionLineageAuthority()
            authority.require_stage_kinds(
                self._fitted.exclusion_evidence,
                (FitStageKind.PREPROCESSING, FitStageKind.TARGET_ENCODING),
            )
            authority.require(self._fitted.exclusion_evidence, row_ids)

        feature_names = self._feature_names()
        matrix = tuple(self._transform_row(row) for row in rows)
        return FeatureMatrix(
            row_ids=row_ids,
            feature_names=feature_names,
            values=matrix,
            sparse=self._fitted.kind is FeatureViewKind.SPARSE_LINEAR,
            fitted_state_digest=self._fitted.digest,
        )

    def _feature_names(self) -> tuple[str, ...]:
        names: list[str] = []
        for column in self._fitted.columns:
            if column.value_type in {FeatureValueType.NUMERIC, FeatureValueType.BOOLEAN}:
                names.extend((column.name, f"{column.name}__missing"))
            elif column.value_type is FeatureValueType.DATETIME:
                state = self._datetime[column.name]
                names.extend(f"{column.name}__{component}" for component in state.components)
                names.append(f"{column.name}__missing")
            elif self._fitted.kind is FeatureViewKind.SPARSE_LINEAR:
                state = self._categorical[column.name]
                names.extend(
                    f"{column.name}=={category}"
                    for category in (*state.categories, state.unknown_token)
                )
                names.append(f"{column.name}__missing")
            else:
                names.extend((column.name, f"{column.name}__missing"))
        return tuple(names)

    def _transform_row(self, row: Mapping[str, object]) -> tuple[object, ...]:
        output: list[object] = []
        for column in self._fitted.columns:
            raw = row.get(column.name)
            missing = raw is None or (isinstance(raw, float) and math.isnan(raw))
            if column.value_type in {FeatureValueType.NUMERIC, FeatureValueType.BOOLEAN}:
                state = self._numeric[column.name]
                numeric = state.missing_value if missing else float(raw)  # type: ignore[arg-type]
                if not math.isfinite(numeric):
                    raise FeatureViewError(f"column {column.name!r} contains a non-finite value")
                if self._fitted.kind is FeatureViewKind.SPARSE_LINEAR:
                    numeric = (numeric - state.center) / state.scale
                output.extend((numeric, 1.0 if missing else 0.0))
            elif column.value_type is FeatureValueType.DATETIME:
                state = self._datetime[column.name]
                parsed = None if missing else _parse_datetime(raw, state)
                output.extend(
                    0.0 if parsed is None else float(_datetime_component(parsed, component))
                    for component in state.components
                )
                output.append(1.0 if missing else 0.0)
            else:
                state = self._categorical[column.name]
                category = state.missing_token if missing else str(raw)
                known = category in state.categories
                normalized = category if known else state.unknown_token
                if self._fitted.kind is FeatureViewKind.SPARSE_LINEAR:
                    output.extend(
                        1.0 if normalized == candidate else 0.0
                        for candidate in (*state.categories, state.unknown_token)
                    )
                elif self._fitted.kind is FeatureViewKind.ENHANCED_BOOSTING:
                    targets = dict(state.target_values)
                    if targets:
                        if normalized not in targets:
                            raise FeatureViewError(
                                f"target encoding lacks state for {column.name!r}/{normalized!r}"
                            )
                        output.append(targets[normalized])
                    else:
                        output.append(float((*state.categories, state.unknown_token).index(normalized)))
                else:
                    output.append(normalized)
                output.append(1.0 if missing else 0.0)
        return tuple(output)


def _parse_datetime(raw: object, state: DatetimeState) -> datetime:
    if isinstance(raw, datetime):
        return raw
    for declared_format in state.formats:
        try:
            return datetime.strptime(str(raw), declared_format)
        except ValueError:
            continue
    raise FeatureViewError(
        f"column {state.column!r} does not match its declared datetime formats"
    )


def _datetime_component(value: datetime, component: str) -> int:
    if component == "year":
        return value.year
    if component == "month":
        return value.month
    if component == "day":
        return value.day
    if component == "hour":
        return value.hour
    if component == "weekday":
        return value.weekday()
    if component == "ordinal":
        return value.toordinal()
    raise AssertionError(f"unreachable datetime component: {component}")
