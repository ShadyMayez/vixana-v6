from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd
from pandas.api.types import is_numeric_dtype


@dataclass
class DataQualityResult:
    cleaned_df: pd.DataFrame
    dropped_row_indices: list[int]
    warnings: list[str]
    suspicious_columns: dict[str, list[int]]
    summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dropped_row_indices": self.dropped_row_indices,
            "warnings": self.warnings,
            "suspicious_columns": self.suspicious_columns,
            "summary": self.summary,
        }


class DataQualityGuard:
    """Drops obviously malformed rows before task inference and training."""

    def inspect_and_clean(self, df: pd.DataFrame, target_col: str) -> DataQualityResult:
        suspicious_columns: dict[str, list[int]] = {}
        suspicious_rows: set[int] = set()

        for column in df.columns:
            if column == target_col:
                continue
            series = df[column]
            bad_rows = self._detect_bad_rows(series)
            if bad_rows:
                suspicious_columns[column] = bad_rows
                suspicious_rows.update(bad_rows)

        dropped_row_indices = sorted(suspicious_rows)
        cleaned_df = df.drop(index=dropped_row_indices).reset_index(drop=True)
        warnings: list[str] = []
        if dropped_row_indices:
            warnings.append(
                f"Dropped {len(dropped_row_indices)} suspicious row(s) before profiling/training due to malformed values."
            )
        if suspicious_columns:
            warnings.append(
                "Malformed row handler triggered on columns: " + ", ".join(sorted(suspicious_columns.keys())[:8]) + "."
            )

        return DataQualityResult(
            cleaned_df=cleaned_df,
            dropped_row_indices=dropped_row_indices,
            warnings=warnings,
            suspicious_columns=suspicious_columns,
            summary={
                "rows_before": int(len(df)),
                "rows_after": int(len(cleaned_df)),
                "dropped_rows": int(len(dropped_row_indices)),
            },
        )

    def _detect_bad_rows(self, series: pd.Series) -> list[int]:
        non_null = series.dropna()
        if non_null.empty:
            return []

        # Mostly numeric columns: drop rows with non-numeric junk values.
        parsed_numeric = pd.to_numeric(non_null, errors="coerce")
        numeric_ratio = float(parsed_numeric.notna().mean())
        if is_numeric_dtype(series) or numeric_ratio >= 0.85:
            return [
                int(index)
                for index, value in non_null.items()
                if pd.isna(pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]) and self._looks_malformed(str(value))
            ]

        # Mostly simple-token text columns: reject composite tokens like "C4, 76".
        token_lengths = non_null.astype(str).map(lambda item: len(item.strip().split()))
        simple_text_ratio = float((token_lengths <= 2).mean())
        if simple_text_ratio >= 0.8:
            return [
                int(index)
                for index, value in non_null.astype(str).items()
                if self._looks_malformed(value)
            ]
        return []

    def _looks_malformed(self, value: str) -> bool:
        text = value.strip()
        if not text:
            return False
        if any(separator in text for separator in [",", ";", "|", "\t"]) and any(char.isdigit() for char in text):
            return True
        if len(text.split()) >= 3 and any(char.isdigit() for char in text):
            return True
        return False
