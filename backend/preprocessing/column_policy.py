from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import is_integer_dtype, is_numeric_dtype
from sklearn.feature_selection import mutual_info_classif, mutual_info_regression

ID_NAME_TOKENS = {
    "id",
    "uuid",
    "guid",
    "key",
    "code",
    "index",
    "row_id",
    "player_id",
    "user_id",
    "match_id",
    "transaction_id",
    "customer_id",
    "session_id",
}

ENTITY_NAME_TOKENS = {
    "player",
    "user",
    "customer",
    "school",
    "team",
    "match",
    "session",
    "season",
    "account",
    "member",
}

ID_EXACT_TOKENS = {"id", "uuid", "guid", "key", "index"}


@dataclass
class ColumnPolicyResult:
    drop_columns: list[str]
    keep_columns: list[str]
    warnings: list[str]
    id_like_columns: list[str]
    possible_leakage_columns: list[str]
    requires_group_validation: bool
    group_columns: list[str]
    high_cardinality_strategy: dict[str, str]
    metadata_columns: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "drop_columns": self.drop_columns,
            "keep_columns": self.keep_columns,
            "warnings": self.warnings,
            "id_like_columns": self.id_like_columns,
            "possible_leakage_columns": self.possible_leakage_columns,
            "requires_group_validation": self.requires_group_validation,
            "group_columns": self.group_columns,
            "high_cardinality_strategy": self.high_cardinality_strategy,
            "metadata_columns": self.metadata_columns,
        }


def evaluate_column_policy(
    X: pd.DataFrame,
    y: pd.Series | None = None,
    allow_id_features: bool = False,
) -> ColumnPolicyResult:
    id_like_columns: list[str] = []
    leakage_columns: list[str] = []
    warnings: list[str] = []
    group_columns: list[str] = []
    high_cardinality_strategy: dict[str, str] = {}

    n_rows = max(len(X), 1)
    for column in X.columns:
        series = X[column]
        unique_count = int(series.nunique(dropna=True))
        unique_ratio = float(unique_count / n_rows)
        column_name = column.lower()

        name_tokens = _name_tokens(column_name)
        normalized_name = "_".join(name_tokens)
        numeric = pd.to_numeric(series, errors="coerce")
        numeric_coverage = float(numeric.notna().mean()) if len(series) else 0.0
        integer_like = bool(
            numeric_coverage >= 0.95
            and len(numeric.dropna())
            and np.allclose(numeric.dropna(), np.round(numeric.dropna()))
        )
        name_suspicious = bool(set(name_tokens) & ID_EXACT_TOKENS) or normalized_name in ID_NAME_TOKENS
        integer_unique = bool(integer_like and unique_ratio >= 0.95)
        monotonic = _is_monotonic(series)
        mostly_unique = unique_ratio >= 0.98
        entity_like = bool(set(name_tokens) & ENTITY_NAME_TOKENS)

        suspicious_signal = _suspicious_predictive_signal(series, y)
        looks_like_row_index = integer_like and mostly_unique and monotonic
        looks_like_entity_identifier = integer_unique and entity_like
        suspicious_named_identifier = name_suspicious and (integer_like or monotonic or unique_ratio >= 0.2)
        is_id_like = suspicious_named_identifier or looks_like_row_index or looks_like_entity_identifier

        if is_id_like:
            id_like_columns.append(column)
            if entity_like:
                group_columns.append(column)
            warnings.append(
                f"Column '{column}' looks ID-like and will be excluded from training features."
            )
        if suspicious_signal:
            leakage_columns.append(column)

        if not is_id_like and series.dtype == "object":
            if unique_count <= 20:
                high_cardinality_strategy[column] = "one_hot"
            elif unique_count <= 100:
                high_cardinality_strategy[column] = "one_hot" if len(X) >= 5000 and unique_ratio <= 0.1 else "frequency"
            else:
                high_cardinality_strategy[column] = "frequency"

    drop_columns = [] if allow_id_features else sorted(dict.fromkeys(id_like_columns))
    keep_columns = [column for column in X.columns if column not in drop_columns]
    possible_leakage_columns = sorted(dict.fromkeys(leakage_columns + id_like_columns))
    requires_group_validation = bool(group_columns)

    if requires_group_validation:
        warnings.append("Entity-like identifiers were detected, so grouped validation is recommended.")
    if any(strategy != "one_hot" for strategy in high_cardinality_strategy.values()):
        warnings.append("High-cardinality categorical strategy selected to avoid one-hot explosion.")

    return ColumnPolicyResult(
        drop_columns=drop_columns,
        keep_columns=keep_columns,
        warnings=warnings,
        id_like_columns=sorted(dict.fromkeys(id_like_columns)),
        possible_leakage_columns=possible_leakage_columns,
        requires_group_validation=requires_group_validation,
        group_columns=sorted(dict.fromkeys(group_columns)),
        high_cardinality_strategy=high_cardinality_strategy,
        metadata_columns=sorted(dict.fromkeys(id_like_columns)),
    )


def _is_monotonic(series: pd.Series) -> bool:
    numeric = pd.to_numeric(series, errors="coerce")
    if numeric.notna().mean() < 0.95:
        return False
    numeric = numeric.dropna()
    if len(numeric) < 5:
        return False
    return bool(numeric.is_monotonic_increasing or numeric.is_monotonic_decreasing)


def _name_tokens(name: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", name.lower())


def _suspicious_predictive_signal(series: pd.Series, y: pd.Series | None) -> bool:
    if y is None or series.nunique(dropna=True) <= 1:
        return False

    numeric = pd.to_numeric(series, errors="coerce")
    try:
        if numeric.notna().mean() >= 0.95:
            aligned = pd.concat([numeric, y], axis=1).dropna()
            if len(aligned) >= 10 and is_numeric_dtype(y):
                correlation = abs(float(aligned.iloc[:, 0].corr(aligned.iloc[:, 1])))
                return correlation > 0.98
            if len(aligned) >= 10:
                mi = mutual_info_classif(aligned.iloc[:, [0]], aligned.iloc[:, 1].astype(str), discrete_features=False, random_state=42)
                return float(mi[0]) > 1.0
    except Exception:
        return False

    try:
        encoded = series.astype(str).factorize()[0].reshape(-1, 1)
        target = y
        if is_numeric_dtype(y):
            mi = mutual_info_regression(encoded, target, random_state=42)
        else:
            mi = mutual_info_classif(encoded, target.astype(str), discrete_features=True, random_state=42)
        return float(mi[0]) > 1.0
    except Exception:
        return False
