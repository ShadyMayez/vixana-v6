"""Deterministic, machine-readable DatasetProcessingProfile for Vixana V6.

Intakes tabular data through an Apache Arrow canonical representation.
Computes exhaustive distributional statistics, cardinality, missingness,
representation estimates, and target metadata.
Exposes a deterministic canonical digest for tamper-evident provenance.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from .canonical import canonical_digest, to_primitive
from .contracts import TaskSpec, TaskType
from .type_inference import ColumnTypeEvidence, InferredType, infer_column_type


PROFILE_SCHEMA_VERSION = "vixana.v6.dataset-processing-profile/1.0"


def normalize_to_arrow_table(
    data: pa.Table | Any,
) -> pa.Table:
    """Deterministically normalizes any supported tabular input into a canonical pyarrow.Table."""
    if isinstance(data, pa.Table):
        # Sort columns lexicographically to guarantee canonical ordering
        sorted_names = sorted(data.column_names)
        if data.column_names == sorted_names:
            return data
        return data.select(sorted_names)

    # Extract dictionary of columns from pandas DataFrame or Mapping
    raw_dict: dict[str, Sequence[Any]] = {}
    try:
        import pandas as pd
        if isinstance(data, pd.DataFrame):
            raw_dict = {}
            for c in data.columns:
                s = data[c]
                if isinstance(s.dtype, pd.CategoricalDtype):
                    # Deterministic categorical conversion: use string representations and None for NA
                    # to prevent float NaN from being mixed with strings and causing ArrowTypeError.
                    raw_dict[str(c)] = [str(v) if pd.notna(v) else None for v in s]
                else:
                    raw_dict[str(c)] = s.tolist()
    except ImportError:
        pass

    if not raw_dict and isinstance(data, Mapping):
        raw_dict = {str(k): list(data[k]) for k in data.keys()}

    if raw_dict:
        sorted_names = sorted(raw_dict.keys())
        arrays: list[pa.Array] = []
        fields: list[pa.Field] = []
        for name in sorted_names:
            col_vals = raw_dict[name]
            try:
                arr = pa.array(col_vals)
                f = pa.field(name, arr.type)
            except Exception as exc:
                # Column contains incompatible mixed types (e.g. str and dict and float)
                str_vals = [str(v) if v is not None else None for v in col_vals]
                arr = pa.array(str_vals, type=pa.string())
                f = pa.field(
                    name,
                    pa.string(),
                    metadata={
                        b"vixana.inferred_type": b"UNSUPPORTED",
                        b"vixana.unsupported_reason": f"incompatible_mixed_types:{type(exc).__name__}".encode("utf-8"),
                    },
                )
            arrays.append(arr)
            fields.append(f)
        return pa.Table.from_arrays(arrays, schema=pa.schema(fields))

    raise TypeError(f"Unsupported tabular data input type: {type(data).__name__}")


@dataclass(frozen=True, slots=True)
class NumericColumnDescriptor:
    column_name: str
    inferred_type: InferredType
    finite_count: int
    null_count: int
    missing_fraction: float
    min_value: float | None
    max_value: float | None
    mean_value: float | None
    median_value: float | None
    std_value: float | None
    iqr_value: float | None
    q25_value: float | None
    q75_value: float | None
    skewness: float | None
    unique_count: int
    unique_ratio: float
    is_constant: bool


@dataclass(frozen=True, slots=True)
class CategoryFrequency:
    value: str
    count: int
    fraction: float


@dataclass(frozen=True, slots=True)
class CategoricalColumnDescriptor:
    column_name: str
    inferred_type: InferredType
    total_count: int
    null_count: int
    missing_fraction: float
    cardinality: int
    rare_level_fraction: float
    top_frequencies: tuple[CategoryFrequency, ...]
    is_constant: bool


@dataclass(frozen=True, slots=True)
class TextColumnDescriptor:
    column_name: str
    total_count: int
    null_count: int
    missing_fraction: float
    cardinality: int
    avg_char_length: float
    avg_word_count: float


@dataclass(frozen=True, slots=True)
class TargetDescriptor:
    target_column: str
    task_type: TaskType
    class_count: int | None
    class_frequencies: tuple[CategoryFrequency, ...] | None
    imbalance_ratio: float | None
    regression_stats: NumericColumnDescriptor | None


@dataclass(frozen=True, slots=True)
class DatasetRepresentationEstimate:
    raw_rows: int
    raw_features: int
    estimated_dense_dimensions: int
    estimated_sparse_dimensions: int
    estimated_dense_memory_bytes: int
    estimated_sparse_memory_bytes: int


@dataclass(frozen=True, slots=True)
class DatasetProcessingProfile:
    schema_version: str
    profile_id: str
    dataset_digest: str
    split_digest: str | None
    n_rows: int
    n_features: int
    type_counts: dict[str, int]
    total_missing_cells: int
    total_missing_fraction: float
    per_column_missing_fraction: dict[str, float]
    all_missing_columns: tuple[str, ...]
    constant_columns: tuple[str, ...]
    columns: tuple[ColumnTypeEvidence, ...]
    numeric_descriptors: dict[str, NumericColumnDescriptor]
    categorical_descriptors: dict[str, CategoricalColumnDescriptor]
    text_descriptors: dict[str, TextColumnDescriptor]
    representation: DatasetRepresentationEstimate
    target: TargetDescriptor | None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def _compute_numeric_descriptor(
    chunked: pa.ChunkedArray,
    col_name: str,
    inferred_type: InferredType,
    total_rows: int,
) -> NumericColumnDescriptor:
    null_count = chunked.null_count
    valid = chunked.drop_null()
    valid_count = len(valid)
    missing_fraction = float(null_count / total_rows) if total_rows > 0 else 0.0

    if valid_count == 0:
        return NumericColumnDescriptor(
            column_name=col_name,
            inferred_type=inferred_type,
            finite_count=0,
            null_count=null_count,
            missing_fraction=missing_fraction,
            min_value=None,
            max_value=None,
            mean_value=None,
            median_value=None,
            std_value=None,
            iqr_value=None,
            q25_value=None,
            q75_value=None,
            skewness=None,
            unique_count=0,
            unique_ratio=0.0,
            is_constant=True,
        )

    # Cast to float64 for standard statistical calculations
    try:
        f_arr = pc.cast(valid, pa.float64())
        np_vals = f_arr.to_numpy(zero_copy_only=False)
        # Filter non-finite (inf, -inf, nan)
        finite_mask = np.isfinite(np_vals)
        finite_vals = np_vals[finite_mask]
    except Exception:
        finite_vals = np.array([float(v.as_py()) for v in valid if v.as_py() is not None and math.isfinite(float(v.as_py()))])

    finite_count = len(finite_vals)
    if finite_count == 0:
        return NumericColumnDescriptor(
            column_name=col_name,
            inferred_type=inferred_type,
            finite_count=0,
            null_count=null_count,
            missing_fraction=missing_fraction,
            min_value=None,
            max_value=None,
            mean_value=None,
            median_value=None,
            std_value=None,
            iqr_value=None,
            q25_value=None,
            q75_value=None,
            skewness=None,
            unique_count=0,
            unique_ratio=0.0,
            is_constant=True,
        )

    min_val = float(np.min(finite_vals))
    max_val = float(np.max(finite_vals))
    mean_val = float(np.mean(finite_vals))
    std_val = float(np.std(finite_vals, ddof=1)) if finite_count > 1 else 0.0
    q25 = float(np.percentile(finite_vals, 25))
    median_val = float(np.median(finite_vals))
    q75 = float(np.percentile(finite_vals, 75))
    iqr_val = float(q75 - q25)

    # Sample skewness calculation
    if finite_count > 2 and std_val > 1e-12:
        diffs = (finite_vals - mean_val) / std_val
        skew_val = float(np.mean(diffs**3))
    else:
        skew_val = 0.0

    unique_count = len(np.unique(finite_vals))
    unique_ratio = float(unique_count / finite_count) if finite_count > 0 else 0.0
    is_constant = bool(unique_count <= 1)

    return NumericColumnDescriptor(
        column_name=col_name,
        inferred_type=inferred_type,
        finite_count=finite_count,
        null_count=null_count,
        missing_fraction=missing_fraction,
        min_value=min_val,
        max_value=max_val,
        mean_value=mean_val,
        median_value=median_val,
        std_value=std_val,
        iqr_value=iqr_val,
        q25_value=q25,
        q75_value=q75,
        skewness=skew_val,
        unique_count=unique_count,
        unique_ratio=unique_ratio,
        is_constant=is_constant,
    )


def _compute_categorical_descriptor(
    chunked: pa.ChunkedArray,
    col_name: str,
    inferred_type: InferredType,
    total_rows: int,
) -> CategoricalColumnDescriptor:
    null_count = chunked.null_count
    valid = chunked.drop_null()
    valid_count = len(valid)
    missing_fraction = float(null_count / total_rows) if total_rows > 0 else 0.0

    if valid_count == 0:
        return CategoricalColumnDescriptor(
            column_name=col_name,
            inferred_type=inferred_type,
            total_count=total_rows,
            null_count=null_count,
            missing_fraction=missing_fraction,
            cardinality=0,
            rare_level_fraction=0.0,
            top_frequencies=(),
            is_constant=True,
        )

    # Compute value frequencies via Arrow compute
    vc = pc.value_counts(valid)
    cardinality = len(vc)

    # Extract counts and values
    items: list[tuple[str, int]] = []
    rare_count = 0
    rare_threshold = max(1, int(0.01 * valid_count))  # < 1% or count < 1

    for row in vc.to_pylist():
        val_str = str(row["values"])
        cnt = int(row["counts"])
        items.append((val_str, cnt))
        if cnt < 5 or cnt <= rare_threshold:
            rare_count += cnt

    # Sort descending by count, then ascending by value string for determinism
    items.sort(key=lambda pair: (-pair[1], pair[0]))
    top_items = items[:20]
    top_freqs = tuple(
        CategoryFrequency(
            value=val,
            count=cnt,
            fraction=float(cnt / valid_count),
        )
        for val, cnt in top_items
    )

    rare_level_fraction = float(rare_count / valid_count) if valid_count > 0 else 0.0
    is_constant = bool(cardinality <= 1)

    return CategoricalColumnDescriptor(
        column_name=col_name,
        inferred_type=inferred_type,
        total_count=total_rows,
        null_count=null_count,
        missing_fraction=missing_fraction,
        cardinality=cardinality,
        rare_level_fraction=rare_level_fraction,
        top_frequencies=top_freqs,
        is_constant=is_constant,
    )


def _compute_text_descriptor(
    chunked: pa.ChunkedArray,
    col_name: str,
    total_rows: int,
) -> TextColumnDescriptor:
    null_count = chunked.null_count
    valid = chunked.drop_null()
    valid_count = len(valid)
    missing_fraction = float(null_count / total_rows) if total_rows > 0 else 0.0

    if valid_count == 0:
        return TextColumnDescriptor(
            column_name=col_name,
            total_count=total_rows,
            null_count=null_count,
            missing_fraction=missing_fraction,
            cardinality=0,
            avg_char_length=0.0,
            avg_word_count=0.0,
        )

    py_strings = [str(v.as_py()) for v in valid]
    cardinality = len(set(py_strings))
    lengths = [len(s) for s in py_strings]
    avg_char = sum(lengths) / valid_count
    words = [len(s.split()) for s in py_strings]
    avg_words = sum(words) / valid_count

    return TextColumnDescriptor(
        column_name=col_name,
        total_count=total_rows,
        null_count=null_count,
        missing_fraction=missing_fraction,
        cardinality=cardinality,
        avg_char_length=float(avg_char),
        avg_word_count=float(avg_words),
    )


def _compute_target_descriptor(
    table: pa.Table,
    target_column: str,
    task_type: TaskType | None,
    total_rows: int,
) -> TargetDescriptor:
    chunked = table[target_column]
    null_count = chunked.null_count
    valid = chunked.drop_null()
    valid_count = len(valid)

    if task_type is TaskType.REGRESSION:
        desc = _compute_numeric_descriptor(
            chunked, target_column, InferredType.NUMERIC_FLOAT, total_rows
        )
        return TargetDescriptor(
            target_column=target_column,
            task_type=TaskType.REGRESSION,
            class_count=None,
            class_frequencies=None,
            imbalance_ratio=None,
            regression_stats=desc,
        )

    # Classification: binary or multiclass
    vc = pc.value_counts(valid)
    items: list[tuple[str, int]] = [
        (str(row["values"]), int(row["counts"])) for row in vc.to_pylist()
    ]
    items.sort(key=lambda pair: (-pair[1], pair[0]))
    class_count = len(items)

    class_freqs = tuple(
        CategoryFrequency(
            value=val,
            count=cnt,
            fraction=float(cnt / valid_count) if valid_count > 0 else 0.0,
        )
        for val, cnt in items
    )

    imbalance_ratio = 1.0
    if class_count >= 2 and items[-1][1] > 0:
        imbalance_ratio = float(items[0][1] / items[-1][1])

    inferred_task = task_type
    if inferred_task is None:
        inferred_task = TaskType.BINARY if class_count == 2 else TaskType.MULTICLASS

    return TargetDescriptor(
        target_column=target_column,
        task_type=inferred_task,
        class_count=class_count,
        class_frequencies=class_freqs,
        imbalance_ratio=imbalance_ratio,
        regression_stats=None,
    )


def build_dataset_processing_profile(
    data: pa.Table | Any,
    *,
    target_column: str | None = None,
    task_type: TaskType | None = None,
    dataset_digest: str | None = None,
    split_digest: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> DatasetProcessingProfile:
    """Builds a deterministic, exhaustive DatasetProcessingProfile from tabular input."""
    table = normalize_to_arrow_table(data)
    n_rows = table.num_rows
    col_names = table.column_names

    # Compute dataset digest if not supplied
    if dataset_digest is None:
        # Canonical hash of schema + sample values
        col_digests = []
        for name in col_names:
            col_chunked = table[name]
            col_digests.append(f"{name}:{col_chunked.type}:{col_chunked.null_count}")
        dataset_digest = canonical_digest(col_digests)

    columns_evidence: list[ColumnTypeEvidence] = []
    numeric_descriptors: dict[str, NumericColumnDescriptor] = {}
    categorical_descriptors: dict[str, CategoricalColumnDescriptor] = {}
    text_descriptors: dict[str, TextColumnDescriptor] = {}

    type_counts = {t.value: 0 for t in InferredType}
    per_col_missing: dict[str, float] = {}
    all_missing_cols: list[str] = []
    constant_cols: list[str] = []
    total_missing_cells = 0

    feature_col_names = [c for c in col_names if c != target_column]

    for col_name in feature_col_names:
        chunked = table[col_name]
        f_meta = table.schema.field(col_name).metadata
        evidence = infer_column_type(chunked, col_name, field_metadata=f_meta)
        columns_evidence.append(evidence)

        type_counts[evidence.inferred_type.value] += 1
        total_missing_cells += evidence.null_count
        missing_frac = float(evidence.null_count / n_rows) if n_rows > 0 else 0.0
        per_col_missing[col_name] = missing_frac

        if evidence.inferred_type is InferredType.ALL_MISSING:
            all_missing_cols.append(col_name)
            constant_cols.append(col_name)
        elif evidence.inferred_type in (InferredType.NUMERIC_FLOAT, InferredType.NUMERIC_INTEGER):
            desc = _compute_numeric_descriptor(chunked, col_name, evidence.inferred_type, n_rows)
            numeric_descriptors[col_name] = desc
            if desc.is_constant:
                constant_cols.append(col_name)
        elif evidence.inferred_type in (InferredType.CATEGORICAL, InferredType.BOOLEAN, InferredType.DATETIME):
            cat_desc = _compute_categorical_descriptor(chunked, col_name, evidence.inferred_type, n_rows)
            categorical_descriptors[col_name] = cat_desc
            if cat_desc.is_constant:
                constant_cols.append(col_name)
        elif evidence.inferred_type is InferredType.TEXT:
            txt_desc = _compute_text_descriptor(chunked, col_name, n_rows)
            text_descriptors[col_name] = txt_desc

    total_cells = n_rows * len(feature_col_names) if feature_col_names else 1
    total_missing_fraction = float(total_missing_cells / total_cells)

    # Representation and Dimension Estimation
    # Numeric features contribute 1 dimension each
    # Categoricals in One-Hot expand by cardinality (excluding missing token or dropped first)
    num_dim = sum(1 for c in columns_evidence if c.inferred_type in (InferredType.NUMERIC_FLOAT, InferredType.NUMERIC_INTEGER, InferredType.BOOLEAN))
    ohe_cat_dim = sum(
        desc.cardinality
        for desc in categorical_descriptors.values()
    )
    estimated_dense_dims = num_dim + ohe_cat_dim
    # Sparse dimensions count total non-zero entries estimate
    estimated_sparse_dims = estimated_dense_dims

    # Memory calculations: 8 bytes per float64
    estimated_dense_memory = n_rows * max(1, estimated_dense_dims) * 8
    # Sparse memory (CSR matrix: data 8B + indices 4B + indptr 8B): ~16 bytes per active cell
    # In OHE, each categorical row has 1 active entry per categorical column
    active_cells_per_row = num_dim + len(categorical_descriptors)
    estimated_sparse_memory = n_rows * active_cells_per_row * 16

    rep_estimate = DatasetRepresentationEstimate(
        raw_rows=n_rows,
        raw_features=len(feature_col_names),
        estimated_dense_dimensions=estimated_dense_dims,
        estimated_sparse_dimensions=estimated_sparse_dims,
        estimated_dense_memory_bytes=estimated_dense_memory,
        estimated_sparse_memory_bytes=estimated_sparse_memory,
    )

    # Target processing
    target_desc: TargetDescriptor | None = None
    if target_column is not None and target_column in col_names:
        target_desc = _compute_target_descriptor(table, target_column, task_type, n_rows)

    profile_id = f"proc_prof_{canonical_digest({'dataset_digest': dataset_digest, 'rows': n_rows, 'cols': len(feature_col_names)})[:24]}"

    return DatasetProcessingProfile(
        schema_version=PROFILE_SCHEMA_VERSION,
        profile_id=profile_id,
        dataset_digest=dataset_digest,
        split_digest=split_digest,
        n_rows=n_rows,
        n_features=len(feature_col_names),
        type_counts=type_counts,
        total_missing_cells=total_missing_cells,
        total_missing_fraction=total_missing_fraction,
        per_column_missing_fraction=per_col_missing,
        all_missing_columns=tuple(sorted(all_missing_cols)),
        constant_columns=tuple(sorted(constant_cols)),
        columns=tuple(columns_evidence),
        numeric_descriptors=numeric_descriptors,
        categorical_descriptors=categorical_descriptors,
        text_descriptors=text_descriptors,
        representation=rep_estimate,
        target=target_desc,
        metadata=dict(metadata or {}),
    )
