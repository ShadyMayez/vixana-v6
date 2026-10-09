"""Deterministic, robust column type inference for Vixana V6.

Replaces row-0 inspection with sufficient column-level evidence.
All inference operates on Apache Arrow canonical representation.
Enforces conservative type rules:
- Null row 0 does not determine type.
- String representations ("0", "1", "true", "yes") do NOT become BOOLEAN.
- Numeric-looking strings do NOT silently become NUMERIC.
- String datetime recognition requires strict ISO 8601 formatting.
- Incompatible mixed values resolve explicitly to UNSUPPORTED.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Sequence

import pyarrow as pa
import pyarrow.compute as pc

from .canonical import canonical_digest, to_primitive


class InferredType(str, Enum):
    NUMERIC_FLOAT = "NUMERIC_FLOAT"
    NUMERIC_INTEGER = "NUMERIC_INTEGER"
    BOOLEAN = "BOOLEAN"
    CATEGORICAL = "CATEGORICAL"
    DATETIME = "DATETIME"
    TEXT = "TEXT"
    ALL_MISSING = "ALL_MISSING"
    UNSUPPORTED = "UNSUPPORTED"


# Strict ISO 8601 date / datetime patterns:
# e.g. YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS / YYYY-MM-DD HH:MM:SS with optional fraction and timezone
_ISO8601_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO8601_DATETIME_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$"
)


@dataclass(frozen=True, slots=True)
class ColumnTypeEvidence:
    column_name: str
    inferred_type: InferredType
    native_arrow_type: str
    total_count: int
    null_count: int
    non_null_count: int
    distinct_count: int
    is_pure: bool
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def _classify_string_column(
    chunked: pa.ChunkedArray,
    non_null_count: int,
    column_name: str,
) -> tuple[InferredType, dict[str, Any]]:
    """Conservatively classifies string columns into DATETIME, TEXT, or CATEGORICAL."""
    # Check for strict ISO-8601 datetime match
    # Sample up to 1000 non-null values for pattern scanning
    # In V6, all sampled strings must strictly conform to avoid false datetime inference
    sample_size = min(non_null_count, 1000)
    
    # Flatten non-nulls for scanning
    valid_mask = pc.is_valid(chunked)
    valid_values = chunked.filter(valid_mask)
    if sample_size < len(valid_values):
        sampled = valid_values.slice(0, sample_size)
    else:
        sampled = valid_values

    py_strings = [v.as_py() for v in sampled if isinstance(v.as_py(), str)]
    if not py_strings:
        return InferredType.CATEGORICAL, {"reason": "empty_string_sample"}

    # Strict ISO 8601 check
    all_iso = True
    for s in py_strings:
        s_clean = s.strip()
        if not (_ISO8601_DATE_PATTERN.fullmatch(s_clean) or _ISO8601_DATETIME_PATTERN.fullmatch(s_clean)):
            all_iso = False
            break

    if all_iso and len(py_strings) > 0:
        # Verify valid calendar parsing via Arrow compute
        try:
            parsed = pc.strptime(sampled, format="%Y-%m-%d", unit="s", error_is_null=True)
            if pc.count(parsed).as_py() == len(sampled):
                return InferredType.DATETIME, {"format": "ISO8601_DATE"}
        except Exception:
            pass
        try:
            parsed = pc.strptime(sampled, format="%Y-%m-%d %H:%M:%S", unit="s", error_is_null=True)
            if pc.count(parsed).as_py() == len(sampled):
                return InferredType.DATETIME, {"format": "ISO8601_DATETIME_SPACE"}
        except Exception:
            pass
        try:
            parsed = pc.strptime(sampled, format="%Y-%m-%dT%H:%M:%S", unit="s", error_is_null=True)
            if pc.count(parsed).as_py() == len(sampled):
                return InferredType.DATETIME, {"format": "ISO8601_DATETIME_T"}
        except Exception:
            pass

    # Distinguish TEXT vs CATEGORICAL based on token count and string length
    lengths = [len(s) for s in py_strings]
    avg_length = sum(lengths) / len(lengths)
    max_length = max(lengths)
    word_counts = [len(s.split()) for s in py_strings]
    avg_words = sum(word_counts) / len(word_counts)

    # Heuristic for TEXT: long passages or high average words
    if avg_words > 6.0 or max_length > 120 or avg_length > 60.0:
        return InferredType.TEXT, {
            "avg_length": avg_length,
            "max_length": max_length,
            "avg_words": avg_words,
        }

    return InferredType.CATEGORICAL, {
        "avg_length": avg_length,
        "max_length": max_length,
        "avg_words": avg_words,
    }


def _classify_python_object_column(
    chunked: pa.ChunkedArray,
    column_name: str,
    total_count: int,
    null_count: int,
) -> tuple[InferredType, bool, dict[str, Any]]:
    """Analyzes a Python object column by scanning all non-null values."""
    non_null_count = total_count - null_count
    valid_mask = pc.is_valid(chunked)
    valid_values = chunked.filter(valid_mask)
    
    # Collect distinct types
    types_found: set[type] = set()
    py_values = [v.as_py() for v in valid_values]
    for v in py_values:
        types_found.add(type(v))

    if not types_found:
        return InferredType.ALL_MISSING, True, {}

    # Strict pure boolean check
    if types_found == {bool}:
        return InferredType.BOOLEAN, True, {}

    # Strict integer check
    if types_found == {int}:
        return InferredType.NUMERIC_INTEGER, True, {}

    # Numeric float or mixed int/float
    if types_found in ({float}, {int, float}):
        return InferredType.NUMERIC_FLOAT, (types_found == {float}), {}

    # Strings
    if types_found == {str}:
        # Re-wrap as Arrow string array to classify conservatively
        arr = pa.array(py_values, type=pa.string())
        inferred, details = _classify_string_column(pa.chunked_array([arr]), non_null_count, column_name)
        return inferred, True, details

    # Temporal python types
    import datetime
    if types_found.issubset({datetime.date, datetime.datetime}):
        return InferredType.DATETIME, True, {}

    # Incompatible mixed types: e.g. int and str, or dict/list and numbers
    return InferredType.UNSUPPORTED, False, {
        "observed_types": sorted(t.__name__ for t in types_found),
        "reason": "incompatible_mixed_python_types",
    }


def infer_column_type(
    column: pa.ChunkedArray | pa.Array | Sequence[Any],
    column_name: str,
    field_metadata: Mapping[bytes | str, bytes | str] | None = None,
) -> ColumnTypeEvidence:
    """Deterministically infers the type of a column from an Arrow array or Python sequence."""
    # Check field metadata if provided from Arrow schema
    if field_metadata:
        inferred_meta = field_metadata.get(b"vixana.inferred_type") or field_metadata.get("vixana.inferred_type")
        if inferred_meta in (b"UNSUPPORTED", "UNSUPPORTED"):
            reason = field_metadata.get(b"vixana.unsupported_reason") or field_metadata.get("vixana.unsupported_reason", b"incompatible_types")
            if isinstance(reason, bytes):
                reason = reason.decode("utf-8")
            total = len(column)
            return ColumnTypeEvidence(
                column_name=column_name,
                inferred_type=InferredType.UNSUPPORTED,
                native_arrow_type="unsupported",
                total_count=total,
                null_count=0,
                non_null_count=total,
                distinct_count=total,
                is_pure=False,
                details={"reason": reason},
            )

    # Handle Python sequences directly
    if not isinstance(column, (pa.ChunkedArray, pa.Array)):
        seq = list(column)
        total_count = len(seq)
        non_null_vals = [v for v in seq if v is not None and not (isinstance(v, float) and math.isnan(v))]
        null_count = total_count - len(non_null_vals)

        if total_count == 0 or len(non_null_vals) == 0:
            return ColumnTypeEvidence(
                column_name=column_name,
                inferred_type=InferredType.ALL_MISSING,
                native_arrow_type="null",
                total_count=total_count,
                null_count=null_count,
                non_null_count=0,
                distinct_count=0,
                is_pure=True,
                details={"reason": "all_values_null"},
            )

        types_found = {type(v) for v in non_null_vals}
        # Incompatible mixed types: e.g. int and str, or dict and number
        incompatible = (
            (str in types_found and (int in types_found or float in types_found))
            or any(t not in (int, float, str, bool, type(None)) for t in types_found)
        )
        if incompatible:
            return ColumnTypeEvidence(
                column_name=column_name,
                inferred_type=InferredType.UNSUPPORTED,
                native_arrow_type="object",
                total_count=total_count,
                null_count=null_count,
                non_null_count=len(non_null_vals),
                distinct_count=len(set(str(v) for v in non_null_vals)),
                is_pure=False,
                details={
                    "observed_types": sorted(t.__name__ for t in types_found),
                    "reason": "incompatible_mixed_python_types",
                },
            )
        try:
            column = pa.array(seq)
        except Exception as exc:
            return ColumnTypeEvidence(
                column_name=column_name,
                inferred_type=InferredType.UNSUPPORTED,
                native_arrow_type="object",
                total_count=total_count,
                null_count=null_count,
                non_null_count=len(non_null_vals),
                distinct_count=len(set(str(v) for v in non_null_vals)),
                is_pure=False,
                details={"reason": f"arrow_conversion_failed:{type(exc).__name__}"},
            )

    if isinstance(column, pa.Array):
        chunked = pa.chunked_array([column])
    else:
        chunked = column

    total_count = len(chunked)
    null_count = chunked.null_count
    non_null_count = total_count - null_count

    # 1. 100% missing check
    if total_count == 0 or non_null_count == 0:
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.ALL_MISSING,
            native_arrow_type=str(chunked.type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=0,
            distinct_count=0,
            is_pure=True,
            details={"reason": "all_values_null"},
        )

    native_type = chunked.type

    # Distinct non-null count
    try:
        distinct_count = len(pc.unique(chunked.drop_null()))
    except Exception:
        distinct_count = non_null_count

    # 2. Native Boolean check (strict, no coercion of "0"/"1" or "true"/"false")
    if pa.types.is_boolean(native_type):
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.BOOLEAN,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=non_null_count,
            distinct_count=distinct_count,
            is_pure=True,
            details={},
        )

    # 3. Native Temporal check (timestamp, date32, date64, time32, time64, duration)
    if pa.types.is_temporal(native_type):
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.DATETIME,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=non_null_count,
            distinct_count=distinct_count,
            is_pure=True,
            details={"unit": getattr(native_type, "unit", None)},
        )

    # 4. Native Integer check
    if pa.types.is_integer(native_type):
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.NUMERIC_INTEGER,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=non_null_count,
            distinct_count=distinct_count,
            is_pure=True,
            details={},
        )

    # 5. Native Floating-Point check
    if pa.types.is_floating(native_type):
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.NUMERIC_FLOAT,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=non_null_count,
            distinct_count=distinct_count,
            is_pure=True,
            details={},
        )

    # 6. Dictionary/Categorical Arrow type
    if pa.types.is_dictionary(native_type):
        val_type = native_type.value_type
        if pa.types.is_string(val_type) or pa.types.is_large_string(val_type):
            inferred, details = _classify_string_column(
                pc.take(native_type.dictionary, chunked.indices),
                non_null_count,
                column_name,
            )
            return ColumnTypeEvidence(
                column_name=column_name,
                inferred_type=inferred,
                native_arrow_type=str(native_type),
                total_count=total_count,
                null_count=null_count,
                non_null_count=non_null_count,
                distinct_count=distinct_count,
                is_pure=True,
                details=details,
            )
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.CATEGORICAL,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=non_null_count,
            distinct_count=distinct_count,
            is_pure=True,
            details={"dictionary_type": str(val_type)},
        )

    # 7. Native String / LargeString / StringView
    if (
        pa.types.is_string(native_type)
        or pa.types.is_large_string(native_type)
        or getattr(pa.types, "is_string_view", lambda t: False)(native_type)
    ):
        inferred, details = _classify_string_column(chunked, non_null_count, column_name)
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=inferred,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=non_null_count,
            distinct_count=distinct_count,
            is_pure=True,
            details=details,
        )

    # 8. Python Object or Null Arrow Type
    if pa.types.is_null(native_type):
        return ColumnTypeEvidence(
            column_name=column_name,
            inferred_type=InferredType.ALL_MISSING,
            native_arrow_type=str(native_type),
            total_count=total_count,
            null_count=null_count,
            non_null_count=0,
            distinct_count=0,
            is_pure=True,
            details={},
        )

    # For general Extension or Object types
    inferred, is_pure, details = _classify_python_object_column(
        chunked, column_name, total_count, null_count
    )
    return ColumnTypeEvidence(
        column_name=column_name,
        inferred_type=inferred,
        native_arrow_type=str(native_type),
        total_count=total_count,
        null_count=null_count,
        non_null_count=non_null_count,
        distinct_count=distinct_count,
        is_pure=is_pure,
        details=details,
    )
