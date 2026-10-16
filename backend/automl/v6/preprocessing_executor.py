"""Deterministic fold-local execution engine and transformer runtime for Vixana V6.

Implements STEP_ID: V6-PREPROC-FOUNDATION-2.
Architectural Contract:
    Agents propose.
    Deterministic services validate.
    Deterministic services execute.
    Empirical OOF evidence decides.

Guarantees:
- Strict separation of FIT and TRANSFORM.
- Transformers fit ONLY on training folds; validation folds are transform-only.
- Structural decisions (drop constant, drop all-missing) derive from train fold only.
- Unknown categories in validation are handled deterministically without refitting.
- Typed MaterializedFeatureView carrying lineage, sparseness, dimensions, and digests.
- Sparse representations remain sparse until explicit, guarded densification.
- Memory and dimension limits are checked dynamically against ResourcePolicy.
- Locked refit semantics: refit ONLY on the full training partition (never validation/test).
- Frozen Preprocessing Recipe artifact serialization with provenance.
- Structural code safety: arbitrary code/callables cannot be executed.
"""

from __future__ import annotations

import collections
import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

import numpy as np
import pyarrow as pa
import scipy.sparse as sp

from .canonical import canonical_digest, to_primitive
from .dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
    normalize_to_arrow_table,
)
from .preprocessing_compiler import (
    PreprocessingCompiler,
    PreprocessingRejectionCode,
    _resolve_resource_limit_bytes,
    compile_and_validate_plan,
)
from .preprocessing_programs import (
    OperatorInvocation,
    PreprocessingProgram,
    PreprocessingProgramMetadata,
    PROGRAM_SCHEMA_VERSION,
    _validate_primitive_value,
)
from .preprocessing_registry import (
    DEFAULT_OPERATOR_REGISTRY,
    BranchKind,
    FitScope,
    OperatorPhase,
    PreprocessingOperatorDescriptor,
    PreprocessingOperatorRegistry,
    SparseBehavior,
)
from .type_inference import InferredType, infer_column_type

FROZEN_RECIPE_SCHEMA_VERSION = "vixana.v6.frozen-preprocessing-recipe/1.0"
MATERIALIZED_VIEW_SCHEMA_VERSION = "vixana.v6.materialized-feature-view/1.0"


# ============================================================================
# 1. Failure Model & Typed Exceptions
# ============================================================================

class PreprocessingExecutionError(Exception):
    """Base class for all preprocessing execution failures."""


class PreprocessingCompilationRejectionError(PreprocessingExecutionError):
    """Raised when an uncompiled or statically invalid program is passed for execution."""


class RuntimeRepresentationIncompatibilityError(PreprocessingExecutionError):
    """Raised when runtime data representation is incompatible with an operator."""


class MemoryBudgetExceededError(PreprocessingExecutionError):
    """Raised when actual or requested materialization memory exceeds ResourcePolicy."""


class TransformerFitError(PreprocessingExecutionError):
    """Raised when an operator transformer fails during fit on training data."""


class TransformerTransformError(PreprocessingExecutionError):
    """Raised when an operator transformer fails during transform."""


class TransformSchemaMismatchError(PreprocessingExecutionError):
    """Raised when transform input data schema does not match fitted expectations."""


class NonFiniteTransformedOutputError(PreprocessingExecutionError):
    """Raised when transformed feature output contains unexpected non-finite values (NaN/inf)."""


# ============================================================================
# 2. Feature Lineage & Materialized Feature View
# ============================================================================

@dataclass(frozen=True, slots=True)
class FeatureLineageEntry:
    output_feature_name: str
    source_column: str
    operator_chain: tuple[str, ...]
    branch: str
    output_dtype: str
    is_sparse: bool

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class MaterializedFeatureView:
    row_count: int
    feature_count: int
    is_sparse: bool
    dtype: str
    feature_names: tuple[str, ...]
    dense_matrix: np.ndarray | None
    sparse_matrix: sp.csr_matrix | None
    estimated_memory_bytes: int
    actual_memory_bytes: int
    feature_lineage: tuple[FeatureLineageEntry, ...]
    branch_provenance: dict[str, tuple[str, ...]]
    native_categorical_columns: tuple[str, ...]
    native_categorical_indices: tuple[int, ...]
    categorical_vocabularies: dict[str, tuple[str, ...]]
    program_digest: str
    pipeline_digest: str
    split_identity: str | None = None
    fold_identity: str | None = None
    schema_version: str = MATERIALIZED_VIEW_SCHEMA_VERSION

    @property
    def has_native_categoricals(self) -> bool:
        return len(self.native_categorical_columns) > 0

    def to_dense_matrix(self, max_allowed_bytes: int | None = None) -> np.ndarray:
        """Safely returns a 2D float64 numpy array, checking memory before densifying sparse data."""
        if self.dense_matrix is not None:
            return self.dense_matrix

        if self.sparse_matrix is not None:
            required_bytes = self.row_count * self.feature_count * 8
            if max_allowed_bytes is not None and required_bytes > max_allowed_bytes:
                raise MemoryBudgetExceededError(
                    f"Densification requires {required_bytes} bytes "
                    f"({required_bytes / (1024 * 1024):.2f} MiB), exceeding maximum allowed budget "
                    f"of {max_allowed_bytes} bytes ({max_allowed_bytes / (1024 * 1024):.2f} MiB)."
                )
            dense = self.sparse_matrix.toarray().astype(np.float64)
            return dense

        raise PreprocessingExecutionError("MaterializedFeatureView contains neither dense nor sparse data.")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "row_count": self.row_count,
            "feature_count": self.feature_count,
            "is_sparse": self.is_sparse,
            "dtype": self.dtype,
            "feature_names": list(self.feature_names),
            "estimated_memory_bytes": self.estimated_memory_bytes,
            "actual_memory_bytes": self.actual_memory_bytes,
            "feature_lineage": [e.to_dict() for e in self.feature_lineage],
            "branch_provenance": self.branch_provenance,
            "native_categorical_columns": list(self.native_categorical_columns),
            "native_categorical_indices": list(self.native_categorical_indices),
            "program_digest": self.program_digest,
            "pipeline_digest": self.pipeline_digest,
            "split_identity": self.split_identity,
            "fold_identity": self.fold_identity,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 3. Frozen Preprocessing Recipe Artifact
# ============================================================================

@dataclass(frozen=True, slots=True)
class FrozenPreprocessingRecipe:
    """Immutable, serializable artifact capturing a locked preprocessing configuration and its fitted lineage."""
    schema_version: str
    recipe_id: str
    source_profile_digest: str
    program_canonical_digest: str
    program: dict[str, Any]
    operator_sequence: tuple[str, ...]
    resolved_parameter_profiles: dict[str, dict[str, Any]]
    deterministic_seeds: dict[str, int]
    fitted_pipeline_digest: str
    feature_lineage_digest: str
    output_representation_contract: dict[str, Any]
    feature_names: tuple[str, ...]
    training_partition_digest: str
    provenance: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


# ============================================================================
# 4. Fitted Transformer Implementations (Pure Frozen States)
# ============================================================================

def _to_float_array(chunked_arr: pa.ChunkedArray | pa.Array) -> np.ndarray:
    """Extracts a pyarrow array as a float64 numpy array with NaN for nulls."""
    pylist = chunked_arr.to_pylist()
    arr = np.empty(len(pylist), dtype=np.float64)
    for i, v in enumerate(pylist):
        if v is None:
            arr[i] = np.nan
        elif isinstance(v, (int, float)):
            arr[i] = float(v)
        else:
            try:
                arr[i] = float(v)
            except (ValueError, TypeError):
                arr[i] = np.nan
    return arr


def _to_string_list(chunked_arr: pa.ChunkedArray | pa.Array) -> list[str | None]:
    """Extracts a pyarrow array as a list of optional strings."""
    pylist = chunked_arr.to_pylist()
    return [str(v) if v is not None else None for v in pylist]


def safe_fill_categorical_sentinel(series: Any, sentinel: str = "__MISSING__") -> Any:
    """Safely fills missing values in a categorical-like series using a deterministic sentinel.

    Runtime Invariant:
        For any categorical-like input column containing missing values, Vixana may safely
        represent missingness using the deterministic sentinel '__MISSING__' without mutating
        category semantics incorrectly or raising a TypeError.

    Guarantees:
        1. Invariance on Clean Data: If no missing values exist, returns the series unchanged,
           preserving existing category sets and values.
        2. Categorical Setitem Safety: If the series has pd.CategoricalDtype and contains missing values,
           ensures the sentinel is added to series.cat.categories before assignment or fillna.
        3. Dtype Preservation: Preserves categorical, string, and object dtypes without corrupting types.
        4. Zero Fold Leakage: Predefined constant sentinel does not inspect or learn from validation data.
        5. Zero Target Mutation: Operates exclusively on feature series; never alters targets.
    """
    try:
        import pandas as pd
        if not isinstance(series, pd.Series):
            return series
        if not series.isna().any():
            return series
        if isinstance(series.dtype, pd.CategoricalDtype):
            if sentinel not in series.cat.categories:
                series = series.cat.add_categories([sentinel])
            return series.fillna(sentinel)
        return series.fillna(sentinel)
    except ImportError:
        return series


def safe_fill_categorical_dataframe(
    df: Any,
    cat_cols: Sequence[str] | None = None,
    sentinel: str = "__MISSING__",
) -> Any:
    """Safely fills missing values with sentinel across specified or discovered categorical columns."""
    try:
        import pandas as pd
        if not isinstance(df, pd.DataFrame):
            return df
        if cat_cols is None:
            cat_cols = [
                c for c in df.columns
                if isinstance(df[c].dtype, pd.CategoricalDtype)
                or pd.api.types.is_object_dtype(df[c].dtype)
                or pd.api.types.is_string_dtype(df[c].dtype)
            ]
        out_df = df.copy()
        for c in cat_cols:
            if c in out_df.columns:
                out_df[c] = safe_fill_categorical_sentinel(out_df[c], sentinel=sentinel)
        return out_df
    except ImportError:
        return df



# ============================================================================
# 5. Fitted Pipeline (Transform-Only, Refit-Impossible)
# ============================================================================

def _learned_state_identity(value: Any) -> Any:
    """Closed deterministic identity for learned transformer state, never repr/pickle."""
    if isinstance(value, np.ndarray):
        if value.dtype.kind not in "biuf" or not np.isfinite(value).all():
            raise ValueError("Unsupported or nonfinite learned-state array")
        return {"dtype": value.dtype.str, "shape": list(value.shape),
                "sha256": hashlib.sha256(value.tobytes(order="C")).hexdigest()}
    if isinstance(value, np.generic):
        return _learned_state_identity(value.item())
    if isinstance(value, Mapping):
        if not all(isinstance(k, str) for k in value):
            raise ValueError("Learned-state keys must be strings")
        return {k: _learned_state_identity(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_learned_state_identity(v) for v in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("Nonfinite learned state")
        return value
    from sklearn.decomposition import PCA, TruncatedSVD
    if type(value) in (PCA, TruncatedSVD):
        return {"type": type(value).__name__, "state": _learned_state_identity(vars(value))}
    raise ValueError("Unsupported learned-state object")


class FittedPreprocessingPipeline:
    """Immutable, fitted preprocessing pipeline for a specific fold or refit context.
    
    CRITICAL CONTRACT:
    This class exposes ONLY `transform()`. It contains no `fit()` or `fit_transform()`
    methods, making accidental refitting at transform time physically impossible.
    """

    def __init__(
        self,
        *,
        pipeline_id: str,
        program: PreprocessingProgram,
        input_columns: tuple[str, ...],
        dropped_columns: frozenset[str],
        numeric_columns: tuple[str, ...],
        categorical_columns: tuple[str, ...],
        text_columns: tuple[str, ...],
        fitted_numeric_transformers: tuple[dict[str, Any], ...],
        fitted_categorical_transformers: tuple[dict[str, Any], ...],
        fitted_global_transformers: tuple[dict[str, Any], ...],
        output_feature_names: tuple[str, ...],
        feature_lineage: tuple[FeatureLineageEntry, ...],
        branch_provenance: dict[str, tuple[str, ...]],
        native_categorical_columns: tuple[str, ...],
        native_categorical_indices: tuple[int, ...],
        categorical_vocabularies: dict[str, tuple[str, ...]],
        is_sparse_output: bool,
        training_partition_digest: str,
        seed: int | None,
        max_allowed_memory_bytes: int | None = None,
    ) -> None:
        self.pipeline_id = pipeline_id
        self.program = program
        self.input_columns = input_columns
        self.dropped_columns = dropped_columns
        self.numeric_columns = numeric_columns
        self.categorical_columns = categorical_columns
        self.text_columns = text_columns
        self.fitted_numeric_transformers = fitted_numeric_transformers
        self.fitted_categorical_transformers = fitted_categorical_transformers
        self.fitted_global_transformers = fitted_global_transformers
        self.output_feature_names = output_feature_names
        self.feature_lineage = feature_lineage
        self.branch_provenance = branch_provenance
        self.native_categorical_columns = native_categorical_columns
        self.native_categorical_indices = native_categorical_indices
        self.categorical_vocabularies = categorical_vocabularies
        self.is_sparse_output = is_sparse_output
        self.training_partition_digest = training_partition_digest
        self.seed = seed
        self.max_allowed_memory_bytes = max_allowed_memory_bytes

        # Compute deterministic pipeline digest
        self._digest = canonical_digest({
            "pipeline_id": self.pipeline_id,
            "program_digest": self.program.digest,
            "input_columns": list(self.input_columns),
            "dropped_columns": sorted(self.dropped_columns),
            "numeric_columns": list(self.numeric_columns),
            "categorical_columns": list(self.categorical_columns),
            "output_feature_names": list(self.output_feature_names),
            "training_partition_digest": self.training_partition_digest,
            "seed": self.seed,
        })

    @property
    def digest(self) -> str:
        return self._digest

    @property
    def state_digest(self) -> str:
        return canonical_digest({
            "schema": "vixana.v6.learned-preprocessing-state/1.0",
            "pipeline_digest": self.digest,
            "numeric": _learned_state_identity(self.fitted_numeric_transformers),
            "categorical": _learned_state_identity(self.fitted_categorical_transformers),
            "global": _learned_state_identity(self.fitted_global_transformers),
            "vocabularies": _learned_state_identity(self.categorical_vocabularies),
            "native_indices": list(self.native_categorical_indices),
            "sparse": self.is_sparse_output,
        })

    def transform(
        self,
        data: pa.Table | Any,
        *,
        split_identity: str | None = None,
        fold_identity: str | None = None,
    ) -> MaterializedFeatureView:
        """Transforms input table using strictly frozen training statistics."""
        table = normalize_to_arrow_table(data)
        actual_cols = set(table.column_names)

        # 1. Schema Validation: All non-dropped input columns must be present
        required_cols = set(self.input_columns) - self.dropped_columns
        missing_inputs = required_cols - actual_cols
        if missing_inputs:
            raise TransformSchemaMismatchError(
                f"Transform input data is missing required columns: {sorted(missing_inputs)}"
            )

        n_rows = table.num_rows
        if n_rows == 0:
            return MaterializedFeatureView(
                row_count=0,
                feature_count=len(self.output_feature_names),
                is_sparse=self.is_sparse_output,
                dtype="float64",
                feature_names=self.output_feature_names,
                dense_matrix=None if self.is_sparse_output else np.empty((0, len(self.output_feature_names)), dtype=np.float64),
                sparse_matrix=sp.csr_matrix((0, len(self.output_feature_names))) if self.is_sparse_output else None,
                estimated_memory_bytes=0,
                actual_memory_bytes=0,
                feature_lineage=self.feature_lineage,
                branch_provenance=self.branch_provenance,
                native_categorical_columns=self.native_categorical_columns,
                native_categorical_indices=self.native_categorical_indices,
                categorical_vocabularies=self.categorical_vocabularies,
                program_digest=self.program.digest,
                pipeline_digest=self.digest,
                split_identity=split_identity,
                fold_identity=fold_identity,
            )

        # 2. Process Numeric Branch
        numeric_arrays: dict[str, np.ndarray] = {}
        for col in self.numeric_columns:
            if col not in self.dropped_columns and col in table.column_names:
                numeric_arrays[col] = _to_float_array(table.column(col))

        for transformer in self.fitted_numeric_transformers:
            op_id = transformer["op_id"]
            if op_id == "NUMERIC_IMPUTE_MEDIAN":
                indicator_cols = transformer.get("indicator_cols", ())
                for c in indicator_cols:
                    if c in numeric_arrays:
                        numeric_arrays[f"{c}_is_missing"] = np.isnan(numeric_arrays[c]).astype(np.float64)
                medians = transformer["medians"]
                for col, arr in list(numeric_arrays.items()):
                    if col in medians:
                        med = medians[col]
                        mask = np.isnan(arr)
                        arr[mask] = med
            elif op_id == "NUMERIC_IMPUTE_MEAN":
                indicator_cols = transformer.get("indicator_cols", ())
                for c in indicator_cols:
                    if c in numeric_arrays:
                        numeric_arrays[f"{c}_is_missing"] = np.isnan(numeric_arrays[c]).astype(np.float64)
                means = transformer["means"]
                for col, arr in list(numeric_arrays.items()):
                    if col in means:
                        mean_val = means[col]
                        mask = np.isnan(arr)
                        arr[mask] = mean_val
            elif op_id == "NUMERIC_STANDARD_SCALE":
                means = transformer["means"]
                stds = transformer["stds"]
                with_mean = transformer["with_mean"]
                with_std = transformer["with_std"]
                for col, arr in numeric_arrays.items():
                    if col in means and col in stds:
                        if with_mean:
                            arr -= means[col]
                        if with_std:
                            arr /= stds[col]
            elif op_id == "NUMERIC_ROBUST_SCALE":
                centers = transformer["centers"]
                scales = transformer["scales"]
                for col, arr in numeric_arrays.items():
                    if col in centers and col in scales:
                        arr -= centers[col]
                        arr /= scales[col]

        # 3. Process Categorical Branch
        cat_lists: dict[str, list[str | None]] = {}
        for col in self.categorical_columns:
            if col not in self.dropped_columns and col in table.column_names:
                cat_lists[col] = _to_string_list(table.column(col))

        cat_sparse_parts: list[sp.spmatrix] = []
        cat_dense_parts: list[np.ndarray] = []

        for transformer in self.fitted_categorical_transformers:
            op_id = transformer["op_id"]
            if op_id == "CATEGORICAL_IMPUTE_MISSING_TOKEN":
                effective_tokens = transformer.get("effective_tokens", {})
                for col in transformer["columns"]:
                    token = effective_tokens.get(col, transformer["token"])
                    vals = cat_lists[col]
                    cat_lists[col] = [v if v is not None and v != "nan" and v != "" else token for v in vals]
            elif op_id == "CATEGORICAL_ORDINAL":
                mappings = transformer["mappings"]
                unknown_val = transformer["unknown_value"]
                min_freqs = transformer.get("min_frequencies", {})
                reserved_rare_tokens = transformer.get("reserved_rare_tokens", {})
                for col in sorted(mappings):
                    mapping = mappings[col]
                    vals = cat_lists[col]
                    col_min_freq = min_freqs.get(col, 1)
                    rare_token = reserved_rare_tokens.get(col, transformer.get("rare_token", "__RARE__"))
                    col_encoded = []
                    for v in vals:
                        if v is None:
                            col_encoded.append(unknown_val)
                        else:
                            sv = str(v)
                            if sv in mapping:
                                col_encoded.append(mapping[sv])
                            elif col_min_freq > 1 and rare_token in mapping:
                                col_encoded.append(mapping[rare_token])
                            else:
                                col_encoded.append(unknown_val)
                    cat_dense_parts.append(np.array(col_encoded, dtype=np.float64)[:, np.newaxis])
            elif op_id == "NATIVE_CATEGORICAL_PASSTHROUGH":
                mappings = transformer["mappings"]
                for col in sorted(mappings):
                    mapping = mappings[col]
                    vals = cat_lists[col]
                    col_encoded = np.array([mapping.get(str(v), -1.0) if v is not None else -1.0 for v in vals], dtype=np.float64)
                    cat_dense_parts.append(col_encoded[:, np.newaxis])
            elif op_id == "CATEGORICAL_ONE_HOT":
                vocabularies = transformer["vocabularies"]
                is_sparse = transformer["is_sparse"]
                min_freq = transformer.get("min_frequency", 1)
                reserved_rare_tokens = transformer.get("reserved_rare_tokens", {})
                for col in sorted(vocabularies):
                    vocab = vocabularies[col]
                    vals = cat_lists[col]
                    v_len = len(vocab)
                    if v_len == 0:
                        continue
                    cat_to_col_idx = {cat: i for i, cat in enumerate(vocab)}
                    rare_token = reserved_rare_tokens.get(col, transformer.get("rare_token", "__RARE__"))

                    if is_sparse:
                        row_indices = []
                        col_indices = []
                        for r_idx, v in enumerate(vals):
                            if v is not None:
                                sv = str(v)
                                if sv in cat_to_col_idx:
                                    row_indices.append(r_idx)
                                    col_indices.append(cat_to_col_idx[sv])
                                elif min_freq > 1 and rare_token in cat_to_col_idx:
                                    row_indices.append(r_idx)
                                    col_indices.append(cat_to_col_idx[rare_token])
                        col_mat = sp.csr_matrix(
                            (np.ones(len(row_indices), dtype=np.float64), (row_indices, col_indices)),
                            shape=(n_rows, v_len),
                        )
                        cat_sparse_parts.append(col_mat)
                    else:
                        col_mat = np.zeros((n_rows, v_len), dtype=np.float64)
                        for r_idx, v in enumerate(vals):
                            if v is not None:
                                sv = str(v)
                                if sv in cat_to_col_idx:
                                    col_mat[r_idx, cat_to_col_idx[sv]] = 1.0
                                elif min_freq > 1 and rare_token in cat_to_col_idx:
                                    col_mat[r_idx, cat_to_col_idx[rare_token]] = 1.0
                        cat_dense_parts.append(col_mat)

        # 4. Combine Numeric and Categorical Blocks
        # Numeric block
        active_num_cols = [c for c in sorted(numeric_arrays.keys())]
        if active_num_cols:
            num_matrix = np.column_stack([numeric_arrays[c] for c in active_num_cols])
        else:
            num_matrix = np.empty((n_rows, 0), dtype=np.float64)

        # Categorical block
        has_sparse = len(cat_sparse_parts) > 0
        if has_sparse:
            cat_blocks = []
            if cat_dense_parts:
                dense_cat = np.column_stack(cat_dense_parts)
                cat_blocks.append(sp.csr_matrix(dense_cat))
            cat_blocks.extend(cat_sparse_parts)
            cat_matrix = sp.hstack(cat_blocks, format="csr")
        elif cat_dense_parts:
            cat_matrix = np.column_stack(cat_dense_parts)
        else:
            cat_matrix = None

        # Full Combined representation
        if has_sparse or self.is_sparse_output:
            full_blocks = []
            if num_matrix.shape[1] > 0:
                full_blocks.append(sp.csr_matrix(num_matrix))
            if cat_matrix is not None:
                full_blocks.append(cat_matrix if sp.issparse(cat_matrix) else sp.csr_matrix(cat_matrix))
            combined_matrix = sp.hstack(full_blocks, format="csr") if full_blocks else sp.csr_matrix((n_rows, 0))
            is_sparse_res = True
        else:
            dense_blocks = []
            if num_matrix.shape[1] > 0:
                dense_blocks.append(num_matrix)
            if cat_matrix is not None:
                dense_blocks.append(cat_matrix)
            combined_matrix = np.column_stack(dense_blocks) if dense_blocks else np.empty((n_rows, 0), dtype=np.float64)
            is_sparse_res = False

        # 5. Global Transforms (PCA / SVD)
        if self.fitted_global_transformers:
            from sklearn.decomposition import PCA, TruncatedSVD
        for transformer in self.fitted_global_transformers:
            op_id = transformer["op_id"]
            if op_id == "PCA_VAR_95":
                pca: PCA = transformer["model"]
                if is_sparse_res:
                    required_bytes = combined_matrix.shape[0] * combined_matrix.shape[1] * 8
                    if self.max_allowed_memory_bytes is not None and required_bytes > self.max_allowed_memory_bytes:
                        raise MemoryBudgetExceededError("PCA densification exceeds the memory budget")
                    combined_matrix = combined_matrix.toarray()
                    is_sparse_res = False
                try:
                    combined_matrix = pca.transform(combined_matrix)
                except Exception as e:
                    raise TransformerTransformError(f"PCA transform failed: {e}") from e
            elif op_id == "TRUNCATED_SVD_128":
                svd: TruncatedSVD = transformer["model"]
                try:
                    combined_matrix = svd.transform(combined_matrix)
                    is_sparse_res = False  # SVD output is dense
                except Exception as e:
                    raise TransformerTransformError(f"Truncated SVD transform failed: {e}") from e

        # 6. Finite Validation
        values = combined_matrix.data if is_sparse_res else combined_matrix
        if not np.all(np.isfinite(values)):
            raise NonFiniteTransformedOutputError("Transformed matrix contains non-finite values (NaN or Inf).")

        # 7. Memory & Resource Verification
        if is_sparse_res:
            sparse_mat = combined_matrix.tocsr()
            dense_mat = None
            actual_bytes = sparse_mat.data.nbytes + sparse_mat.indices.nbytes + sparse_mat.indptr.nbytes
            feature_cnt = sparse_mat.shape[1]
        else:
            dense_mat = combined_matrix
            sparse_mat = None
            actual_bytes = dense_mat.nbytes
            feature_cnt = dense_mat.shape[1]

        if self.max_allowed_memory_bytes is not None and actual_bytes > self.max_allowed_memory_bytes:
            raise MemoryBudgetExceededError(
                f"Transformed matrix actual memory ({actual_bytes} bytes) exceeds budget of "
                f"{self.max_allowed_memory_bytes} bytes."
            )

        return MaterializedFeatureView(
            row_count=n_rows,
            feature_count=feature_cnt,
            is_sparse=is_sparse_res,
            dtype="float64",
            feature_names=self.output_feature_names,
            dense_matrix=dense_mat,
            sparse_matrix=sparse_mat,
            estimated_memory_bytes=n_rows * feature_cnt * 8,
            actual_memory_bytes=actual_bytes,
            feature_lineage=self.feature_lineage,
            branch_provenance=self.branch_provenance,
            native_categorical_columns=self.native_categorical_columns,
            native_categorical_indices=self.native_categorical_indices,
            categorical_vocabularies=self.categorical_vocabularies,
            program_digest=self.program.digest,
            pipeline_digest=self.digest,
            split_identity=split_identity,
            fold_identity=fold_identity,
        )

    def to_frozen_recipe(
        self,
        source_profile_digest: str = "",
        provenance: dict[str, Any] | None = None,
    ) -> FrozenPreprocessingRecipe:
        """Serializes this fitted pipeline into an immutable, inspectable FrozenPreprocessingRecipe."""
        op_seq = []
        for inv in self.program.numeric_branch:
            op_seq.append(f"numeric:{inv.operator_id}")
        for inv in self.program.categorical_branch:
            op_seq.append(f"categorical:{inv.operator_id}")
        for inv in self.program.global_transforms:
            op_seq.append(f"global:{inv.operator_id}")

        resolved_params: dict[str, dict[str, Any]] = {}
        for branch_name, branch_ops in self.program.branches.items():
            for inv in branch_ops:
                resolved_params[f"{branch_name}:{inv.operator_id}"] = inv.parameters
        for inv in self.program.global_transforms:
            resolved_params[f"global:{inv.operator_id}"] = inv.parameters

        lineage_digest = canonical_digest([e.to_dict() for e in self.feature_lineage])
        recipe_id = f"recipe_{self.pipeline_id}"

        return FrozenPreprocessingRecipe(
            schema_version=FROZEN_RECIPE_SCHEMA_VERSION,
            recipe_id=recipe_id,
            source_profile_digest=source_profile_digest,
            program_canonical_digest=self.program.digest,
            program=self.program.to_dict(),
            operator_sequence=tuple(op_seq),
            resolved_parameter_profiles=resolved_params,
            deterministic_seeds={"global": self.seed if self.seed is not None else 0},
            fitted_pipeline_digest=self.digest,
            feature_lineage_digest=lineage_digest,
            output_representation_contract={
                "is_sparse": self.is_sparse_output,
                "feature_count": len(self.output_feature_names),
                "has_native_categoricals": len(self.native_categorical_columns) > 0,
            },
            feature_names=self.output_feature_names,
            training_partition_digest=self.training_partition_digest,
            provenance=provenance or {},
        )


# ============================================================================
# 6. Preprocessing Executor (Fit Service)
# ============================================================================

class PreprocessingExecutor:
    """Deterministic, fold-local preprocessing execution service for Vixana V6."""

    @classmethod
    def fit(
        cls,
        program: PreprocessingProgram,
        train_data: pa.Table | Any,
        *,
        resource_policy: Any | None = None,
        seed: int | None = None,
        training_partition_digest: str | None = None,
        split_identity: str | None = None,
        fold_identity: str | None = None,
    ) -> FittedPreprocessingPipeline:
        """Fits all learned transformers strictly on training data fold.
        
        Guarantees that validation or test rows never participate in:
        imputation statistics, scaling parameters, vocabulary creation,
        structural drop decisions, or PCA/SVD component learning.
        """
        from .stage2_fit_accounting import require_active_fit_authority
        require_active_fit_authority()
        train_table = normalize_to_arrow_table(train_data)
        profile = build_dataset_processing_profile(train_table)

        # 1. Compile & Statically Validate Plan
        validation_result = compile_and_validate_plan(
            program,
            profile,
            resource_policy=resource_policy,
        )
        if not validation_result.is_valid:
            raise PreprocessingCompilationRejectionError(
                f"Static validation rejected PreprocessingProgram {program.program_id!r}: "
                f"{'; '.join(validation_result.rejection_messages)}"
            )

        max_allowed_bytes = _resolve_resource_limit_bytes(resource_policy)
        raw_columns = tuple(train_table.column_names)

        # 2. Type Inference per column
        # Preserve unsupported-type metadata from canonical normalization and
        # reuse the profile's evidence instead of inferring a second time.
        col_types = {column.column_name: column.inferred_type for column in profile.columns}

        # Check for unsupported types in requested branches
        for col, t in col_types.items():
            if t == InferredType.UNSUPPORTED:
                # If an unsupported column is referenced by any branch, fail closed
                raise RuntimeRepresentationIncompatibilityError(
                    f"Column {col!r} inferred as UNSUPPORTED (mixed types or unparseable object) "
                    f"cannot be processed by PreprocessingProgram."
                )

        # Partition columns by inferred types
        numeric_cols = tuple(
            c for c in raw_columns if col_types[c] in (InferredType.NUMERIC_FLOAT, InferredType.NUMERIC_INTEGER)
        )
        categorical_cols = tuple(
            c for c in raw_columns if col_types[c] in (InferredType.CATEGORICAL, InferredType.BOOLEAN)
        )
        text_cols = tuple(c for c in raw_columns if col_types[c] == InferredType.TEXT)
        all_missing_cols = tuple(c for c in raw_columns if col_types[c] == InferredType.ALL_MISSING)

        dropped_cols: set[str] = set()
        fitted_numeric_transformers: list[dict[str, Any]] = []
        fitted_cat_transformers: list[dict[str, Any]] = []
        fitted_global_transformers: list[dict[str, Any]] = []

        lineage_map: dict[str, FeatureLineageEntry] = {}
        for c in raw_columns:
            b_kind = "numeric" if c in numeric_cols else "categorical" if c in categorical_cols else "text"
            lineage_map[c] = FeatureLineageEntry(
                output_feature_name=c,
                source_column=c,
                operator_chain=(),
                branch=b_kind,
                output_dtype="float64",
                is_sparse=False,
            )

        # 3. Structural Operators (Derived from train_table ONLY)
        for inv in program.invocations:
            from .stage2_fit_accounting import before_fit_operation
            if inv.operator_id in {"STRUCTURAL_DROP_ALL_MISSING", "STRUCTURAL_DROP_CONSTANT"}:
                before_fit_operation("preprocessing_state_stage", inv.operator_id)
            columns = inv.input_columns or raw_columns
            if inv.operator_id == "STRUCTURAL_DROP_ALL_MISSING":
                for col in columns:
                    if col in all_missing_cols or train_table.column(col).null_count == train_table.num_rows:
                        dropped_cols.add(col)
            elif inv.operator_id == "STRUCTURAL_DROP_CONSTANT":
                for col in columns:
                    if col not in dropped_cols:
                        pylist = train_table.column(col).to_pylist()
                        non_nulls = {v for v in pylist if v is not None and not (isinstance(v, float) and math.isnan(v))}
                        if len(non_nulls) <= 1:
                            dropped_cols.add(col)

        # Check for degenerate dataset where 100% of features were dropped
        remaining_raw = [c for c in raw_columns if c not in dropped_cols]
        if not remaining_raw:
            raise RuntimeRepresentationIncompatibilityError(
                "All dataset columns were dropped by structural operators (zero features remaining)."
            )

        # 4. Fit Numeric Branch
        # Extract train numeric arrays
        active_numeric_cols = [c for c in numeric_cols if c not in dropped_cols]
        num_train_arrays: dict[str, np.ndarray] = {
            c: _to_float_array(train_table.column(c)) for c in active_numeric_cols
        }

        for inv in program.numeric_branch:
            op_id = inv.operator_id
            from .stage2_fit_accounting import before_fit_operation
            if op_id not in {"STRUCTURAL_DROP_ALL_MISSING", "STRUCTURAL_DROP_CONSTANT"}:
                before_fit_operation("preprocessing_state_stage", op_id)
            bound_arrays = {
                c: arr for c, arr in num_train_arrays.items()
                if not inv.input_columns or c in inv.input_columns
            }
            if op_id == "NUMERIC_IMPUTE_MEDIAN":
                add_indicator = inv.parameters.get("add_indicator", inv.parameter_profile_id == "with_indicator")
                indicator_cols = []
                if add_indicator:
                    for c, arr in bound_arrays.items():
                        if np.isnan(arr).any():
                            indicator_cols.append(c)

                medians = {}
                for c, arr in bound_arrays.items():
                    # Generate indicator feature if requested
                    if c in indicator_cols:
                        ind_name = f"{c}_is_missing"
                        ind_arr = np.isnan(arr).astype(np.float64)
                        num_train_arrays[ind_name] = ind_arr
                        if ind_name not in active_numeric_cols:
                            active_numeric_cols.append(ind_name)
                        curr_col = lineage_map[c]
                        lineage_map[ind_name] = FeatureLineageEntry(
                            output_feature_name=ind_name,
                            source_column=c,
                            operator_chain=curr_col.operator_chain + ("NUMERIC_IMPUTE_MEDIAN_INDICATOR",),
                            branch="numeric",
                            output_dtype="float64",
                            is_sparse=False,
                        )

                    finite_vals = arr[np.isfinite(arr)]
                    med = float(np.median(finite_vals)) if len(finite_vals) > 0 else 0.0
                    medians[c] = med
                    arr[np.isnan(arr)] = med
                    curr = lineage_map[c]
                    lineage_map[c] = FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("NUMERIC_IMPUTE_MEDIAN",),
                        branch="numeric",
                        output_dtype="float64",
                        is_sparse=False,
                    )
                fitted_numeric_transformers.append({
                    "op_id": op_id,
                    "medians": medians,
                    "indicator_cols": tuple(indicator_cols),
                })
            elif op_id == "NUMERIC_IMPUTE_MEAN":
                add_indicator = inv.parameters.get("add_indicator", inv.parameter_profile_id == "with_indicator")
                indicator_cols = []
                if add_indicator:
                    for c, arr in bound_arrays.items():
                        if np.isnan(arr).any():
                            indicator_cols.append(c)

                means = {}
                for c, arr in bound_arrays.items():
                    # Generate indicator feature if requested
                    if c in indicator_cols:
                        ind_name = f"{c}_is_missing"
                        ind_arr = np.isnan(arr).astype(np.float64)
                        num_train_arrays[ind_name] = ind_arr
                        if ind_name not in active_numeric_cols:
                            active_numeric_cols.append(ind_name)
                        curr_col = lineage_map[c]
                        lineage_map[ind_name] = FeatureLineageEntry(
                            output_feature_name=ind_name,
                            source_column=c,
                            operator_chain=curr_col.operator_chain + ("NUMERIC_IMPUTE_MEAN_INDICATOR",),
                            branch="numeric",
                            output_dtype="float64",
                            is_sparse=False,
                        )

                    finite_vals = arr[np.isfinite(arr)]
                    m = float(np.mean(finite_vals)) if len(finite_vals) > 0 else 0.0
                    means[c] = m
                    arr[np.isnan(arr)] = m
                    curr = lineage_map[c]
                    lineage_map[c] = FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("NUMERIC_IMPUTE_MEAN",),
                        branch="numeric",
                        output_dtype="float64",
                        is_sparse=False,
                    )
                fitted_numeric_transformers.append({
                    "op_id": op_id,
                    "means": means,
                    "indicator_cols": tuple(indicator_cols),
                })
            elif op_id == "NUMERIC_STANDARD_SCALE":
                with_mean = inv.parameters.get("with_mean", inv.parameter_profile_id != "no_mean")
                with_std = inv.parameters.get("with_std", True)
                means = {}
                stds = {}
                for c, arr in bound_arrays.items():
                    finite_vals = arr[np.isfinite(arr)]
                    m = float(np.mean(finite_vals)) if len(finite_vals) > 0 else 0.0
                    s = float(np.std(finite_vals)) if len(finite_vals) > 0 else 1.0
                    if s == 0.0 or not math.isfinite(s):
                        s = 1.0
                    means[c] = m
                    stds[c] = s
                    if with_mean:
                        arr -= m
                    if with_std:
                        arr /= s
                    curr = lineage_map[c]
                    lineage_map[c] = FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("NUMERIC_STANDARD_SCALE",),
                        branch="numeric",
                        output_dtype="float64",
                        is_sparse=False,
                    )
                fitted_numeric_transformers.append({
                    "op_id": op_id,
                    "means": means,
                    "stds": stds,
                    "with_mean": with_mean,
                    "with_std": with_std,
                })
            elif op_id == "NUMERIC_ROBUST_SCALE":
                centers = {}
                scales = {}
                for c, arr in bound_arrays.items():
                    finite_vals = arr[np.isfinite(arr)]
                    if len(finite_vals) > 0:
                        q25 = float(np.percentile(finite_vals, 25))
                        q50 = float(np.percentile(finite_vals, 50))
                        q75 = float(np.percentile(finite_vals, 75))
                        iqr = q75 - q25
                    else:
                        q50 = 0.0
                        iqr = 1.0
                    if iqr == 0.0 or not math.isfinite(iqr):
                        iqr = 1.0
                    centers[c] = q50
                    scales[c] = iqr
                    arr -= q50
                    arr /= iqr
                    curr = lineage_map[c]
                    lineage_map[c] = FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("NUMERIC_ROBUST_SCALE",),
                        branch="numeric",
                        output_dtype="float64",
                        is_sparse=False,
                    )
                fitted_numeric_transformers.append({
                    "op_id": op_id,
                    "centers": centers,
                    "scales": scales,
                })

        # 5. Fit Categorical Branch
        active_cat_cols = [c for c in categorical_cols if c not in dropped_cols]
        cat_train_lists: dict[str, list[str | None]] = {
            c: _to_string_list(train_table.column(c)) for c in active_cat_cols
        }

        output_feature_lineage_list: list[FeatureLineageEntry] = [
            lineage_map[c] for c in sorted(active_numeric_cols)
        ]
        native_cat_cols: list[str] = []
        native_cat_indices: list[int] = []
        cat_vocabularies: dict[str, tuple[str, ...]] = {}
        is_sparse_pipeline = False

        for inv in program.categorical_branch:
            op_id = inv.operator_id
            from .stage2_fit_accounting import before_fit_operation
            if op_id not in {"STRUCTURAL_DROP_ALL_MISSING", "STRUCTURAL_DROP_CONSTANT"}:
                before_fit_operation("preprocessing_state_stage", op_id)
            bound_cat_cols = [c for c in active_cat_cols if not inv.input_columns or c in inv.input_columns]
            if op_id == "CATEGORICAL_IMPUTE_MISSING_TOKEN":
                token = str(inv.parameters.get("token", "__MISSING__"))
                effective_tokens = {}
                for c in bound_cat_cols:
                    non_nulls = {str(v) for v in cat_train_lists[c] if v is not None and str(v) not in ("nan", "")}
                    eff_token = token
                    col_idx = 0
                    while eff_token in non_nulls:
                        col_idx += 1
                        eff_token = f"__MISSING_RESERVED_{col_idx}__"
                    effective_tokens[c] = eff_token
                    cat_train_lists[c] = [v if v is not None and v != "nan" and v != "" else eff_token for v in cat_train_lists[c]]
                    curr = lineage_map[c]
                    lineage_map[c] = FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("CATEGORICAL_IMPUTE_MISSING_TOKEN",),
                        branch="categorical",
                        output_dtype="string",
                        is_sparse=False,
                    )
                fitted_cat_transformers.append({
                    "op_id": op_id,
                    "token": token,
                    "effective_tokens": effective_tokens,
                    "columns": tuple(bound_cat_cols),
                })
            elif op_id == "CATEGORICAL_ORDINAL":
                unknown_val = float(inv.parameters.get("unknown_value", -1.0))
                min_freq = int(inv.parameters.get("min_frequency", 1))
                rare_token = str(inv.parameters.get("rare_token", "__RARE__"))
                mappings = {}
                min_frequencies = {}
                reserved_rare_tokens = {}
                for c in sorted(bound_cat_cols):
                    pylist = cat_train_lists[c]
                    counts = collections.Counter(str(v) for v in pylist if v is not None)
                    eff_rare_token = rare_token
                    col_idx = 0
                    while eff_rare_token in counts:
                        col_idx += 1
                        eff_rare_token = f"__RARE_RESERVED_{col_idx}__"
                    reserved_rare_tokens[c] = eff_rare_token

                    frequent_cats = sorted([cat for cat, cnt in counts.items() if cnt >= min_freq and cat != eff_rare_token])
                    mapping = {cat: float(idx) for idx, cat in enumerate(frequent_cats)}
                    if min_freq > 1:
                        mapping[eff_rare_token] = float(len(frequent_cats))
                    mappings[c] = mapping
                    min_frequencies[c] = min_freq
                    curr = lineage_map[c]
                    output_feature_lineage_list.append(FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("CATEGORICAL_ORDINAL",),
                        branch="categorical",
                        output_dtype="float64",
                        is_sparse=False,
                    ))
                fitted_cat_transformers.append({
                    "op_id": op_id,
                    "mappings": mappings,
                    "unknown_value": unknown_val,
                    "min_frequencies": min_frequencies,
                    "rare_token": rare_token,
                    "reserved_rare_tokens": reserved_rare_tokens,
                })
            elif op_id == "NATIVE_CATEGORICAL_PASSTHROUGH":
                mappings = {}
                for c in sorted(bound_cat_cols):
                    unique_cats = sorted({str(v) for v in cat_train_lists[c] if v is not None})
                    mapping = {cat: float(idx) for idx, cat in enumerate(unique_cats)}
                    mappings[c] = mapping
                    cat_vocabularies[c] = tuple(unique_cats)
                    native_cat_cols.append(c)
                    curr = lineage_map[c]
                    idx_pos = len(output_feature_lineage_list)
                    native_cat_indices.append(idx_pos)
                    output_feature_lineage_list.append(FeatureLineageEntry(
                        output_feature_name=c,
                        source_column=c,
                        operator_chain=curr.operator_chain + ("NATIVE_CATEGORICAL_PASSTHROUGH",),
                        branch="categorical",
                        output_dtype="categorical_code",
                        is_sparse=False,
                    ))
                fitted_cat_transformers.append({
                    "op_id": op_id,
                    "mappings": mappings,
                })
            elif op_id == "CATEGORICAL_ONE_HOT":
                is_sparse = (inv.parameter_profile_id != "dense_all")
                drop_mode = inv.parameters.get("drop", "first" if inv.parameter_profile_id != "dense_all" else None)
                min_freq = int(inv.parameters.get("min_frequency", 1))
                rare_token = str(inv.parameters.get("rare_token", "__RARE__"))
                if is_sparse:
                    is_sparse_pipeline = True
                vocabularies = {}
                frequent_cat_sets = {}
                reserved_rare_tokens = {}
                for c in sorted(bound_cat_cols):
                    pylist = cat_train_lists[c]
                    counts = collections.Counter(str(v) for v in pylist if v is not None)
                    eff_rare_token = rare_token
                    col_idx = 0
                    while eff_rare_token in counts:
                        col_idx += 1
                        eff_rare_token = f"__RARE_RESERVED_{col_idx}__"
                    reserved_rare_tokens[c] = eff_rare_token

                    frequent_cats = sorted([cat for cat, cnt in counts.items() if cnt >= min_freq and cat != eff_rare_token])
                    vocab = list(frequent_cats)
                    if min_freq > 1:
                        vocab.append(eff_rare_token)
                    frequent_cat_sets[c] = set(frequent_cats)

                    if drop_mode == "first" and len(vocab) > 1:
                        vocab = vocab[1:]
                    vocabularies[c] = tuple(vocab)
                    curr = lineage_map[c]
                    for cat_level in vocab:
                        out_name = f"{c}_{cat_level}"
                        output_feature_lineage_list.append(FeatureLineageEntry(
                            output_feature_name=out_name,
                            source_column=c,
                            operator_chain=curr.operator_chain + ("CATEGORICAL_ONE_HOT",),
                            branch="categorical",
                            output_dtype="float64",
                            is_sparse=is_sparse,
                        ))
                fitted_cat_transformers.append({
                    "op_id": op_id,
                    "vocabularies": vocabularies,
                    "frequent_cat_sets": {k: tuple(v) for k, v in frequent_cat_sets.items()},
                    "is_sparse": is_sparse,
                    "min_frequency": min_freq,
                    "rare_token": rare_token,
                    "reserved_rare_tokens": reserved_rare_tokens,
                })

        # 6. Fit Global Transforms (PCA / SVD)
        if program.global_transforms:
            # Reuse the frozen branch runtime so fit and transform see the exact
            # same column order, categorical encoding, and sparse representation.
            branch_pipeline = FittedPreprocessingPipeline(
                pipeline_id="branch_fit", program=program, input_columns=raw_columns,
                dropped_columns=frozenset(dropped_cols), numeric_columns=numeric_cols,
                categorical_columns=categorical_cols, text_columns=text_cols,
                fitted_numeric_transformers=tuple(fitted_numeric_transformers),
                fitted_categorical_transformers=tuple(fitted_cat_transformers),
                fitted_global_transformers=(),
                output_feature_names=tuple(e.output_feature_name for e in output_feature_lineage_list),
                feature_lineage=tuple(output_feature_lineage_list), branch_provenance={},
                native_categorical_columns=tuple(native_cat_cols),
                native_categorical_indices=tuple(native_cat_indices),
                categorical_vocabularies=cat_vocabularies, is_sparse_output=is_sparse_pipeline,
                training_partition_digest=training_partition_digest or profile.digest,
                seed=seed, max_allowed_memory_bytes=max_allowed_bytes,
            )
            branch_view = branch_pipeline.transform(train_table)
            train_matrix = branch_view.sparse_matrix if branch_view.is_sparse else branch_view.dense_matrix

            # Check if any global operator is SVD on raw text
            for inv in program.global_transforms:
                op_id = inv.operator_id
                from .stage2_fit_accounting import before_fit_operation
                before_fit_operation("preprocessing_state_stage", op_id)
                if op_id == "TRUNCATED_SVD_128":
                    # Check if input was text
                    if text_cols:
                        raise RuntimeRepresentationIncompatibilityError(
                            "TRUNCATED_SVD_128 cannot execute directly on raw text columns without "
                            "an upstream text vectorizer."
                        )
                    if train_matrix.shape[1] == 0:
                        raise RuntimeRepresentationIncompatibilityError(
                            "TRUNCATED_SVD_128 requires 2D numeric/sparse input features, but 0 features exist."
                        )
                    n_comps = min(128, max(1, train_matrix.shape[1] - 1))
                    svd_seed = seed if seed is not None else inv.parameters.get("seed", program.metadata.seed)
                    seed = svd_seed
                    from sklearn.decomposition import TruncatedSVD
                    svd = TruncatedSVD(n_components=n_comps, random_state=svd_seed)
                    try:
                        before_fit_operation("sklearn_preprocessor_fit", op_id)
                        svd.fit(train_matrix)
                        n_comps = svd.components_.shape[0]
                    except Exception as e:
                        raise TransformerFitError(f"Truncated SVD fit failed: {e}") from e
                    fitted_global_transformers.append({
                        "op_id": op_id,
                        "model": svd,
                    })
                    # Update lineages
                    output_feature_lineage_list = [
                        FeatureLineageEntry(
                            output_feature_name=f"svd_{i}",
                            source_column="composite",
                            operator_chain=("TRUNCATED_SVD_128",),
                            branch="global",
                            output_dtype="float64",
                            is_sparse=False,
                        )
                        for i in range(n_comps)
                    ]
                elif op_id == "PCA_VAR_95":
                    if train_matrix.shape[1] == 0:
                        raise RuntimeRepresentationIncompatibilityError(
                            "PCA_VAR_95 requires numeric input features, but 0 features exist."
                        )
                    pca_seed = seed if seed is not None else inv.parameters.get("seed", program.metadata.seed)
                    seed = pca_seed
                    from sklearn.decomposition import PCA
                    pca = PCA(n_components=0.95, svd_solver="full", random_state=pca_seed)
                    try:
                        before_fit_operation("sklearn_preprocessor_fit", op_id)
                        pca.fit(branch_view.to_dense_matrix(max_allowed_bytes=max_allowed_bytes))
                    except Exception as e:
                        raise TransformerFitError(f"PCA fit failed: {e}") from e
                    fitted_global_transformers.append({
                        "op_id": op_id,
                        "model": pca,
                    })
                    n_pca_comps = pca.n_components_
                    output_feature_lineage_list = [
                        FeatureLineageEntry(
                            output_feature_name=f"pca_{i}",
                            source_column="composite",
                            operator_chain=("PCA_VAR_95",),
                            branch="global",
                            output_dtype="float64",
                            is_sparse=False,
                        )
                        for i in range(n_pca_comps)
                    ]

            if fitted_global_transformers:
                is_sparse_pipeline = False
                native_cat_cols = []
                native_cat_indices = []
                cat_vocabularies = {}

        out_feature_names = tuple(e.output_feature_name for e in output_feature_lineage_list)
        branch_prov = {
            "numeric": tuple(c for c in active_numeric_cols),
            "categorical": tuple(c for c in active_cat_cols),
            "text": (),
            "dropped": tuple(sorted(dropped_cols)),
        }

        pipeline_id = f"pipeline_{program.program_id}_{canonical_digest(out_feature_names)[:12]}"
        train_digest = training_partition_digest or profile.digest

        pipeline = FittedPreprocessingPipeline(
            pipeline_id=pipeline_id,
            program=program,
            input_columns=raw_columns,
            dropped_columns=frozenset(dropped_cols),
            numeric_columns=numeric_cols,
            categorical_columns=categorical_cols,
            text_columns=text_cols,
            fitted_numeric_transformers=tuple(fitted_numeric_transformers),
            fitted_categorical_transformers=tuple(fitted_cat_transformers),
            fitted_global_transformers=tuple(fitted_global_transformers),
            output_feature_names=out_feature_names,
            feature_lineage=tuple(output_feature_lineage_list),
            branch_provenance=branch_prov,
            native_categorical_columns=tuple(native_cat_cols),
            native_categorical_indices=tuple(native_cat_indices),
            categorical_vocabularies=cat_vocabularies,
            is_sparse_output=is_sparse_pipeline,
            training_partition_digest=train_digest,
            seed=seed,
            max_allowed_memory_bytes=max_allowed_bytes,
        )

        return pipeline

    @classmethod
    def refit_locked_recipe(
        cls,
        recipe: FrozenPreprocessingRecipe,
        full_train_partition: pa.Table | Any,
        *,
        resource_policy: Any | None = None,
        seed_context: int | None = None,
        training_partition_digest: str | None = None,
    ) -> FittedPreprocessingPipeline:
        """Refits a locked recipe ONLY on the full development training partition.
        
        CRITICAL SCIENTIFIC INTEGRITY INVARIANT:
        The full_train_partition MUST NOT contain validation, test, or holdout rows.
        Evaluation / protected data is strictly prohibited from participating in
        preprocessing refit.
        """
        raw_prog = recipe.program
        program = PreprocessingProgram(
            program_id=raw_prog["program_id"],
            numeric_branch=tuple(OperatorInvocation(**op) for op in raw_prog.get("numeric_branch", ())),
            categorical_branch=tuple(OperatorInvocation(**op) for op in raw_prog.get("categorical_branch", ())),
            text_branch=tuple(OperatorInvocation(**op) for op in raw_prog.get("text_branch", ())),
            global_transforms=tuple(OperatorInvocation(**op) for op in raw_prog.get("global_transforms", ())),
            metadata=PreprocessingProgramMetadata(**raw_prog.get("metadata", {})),
            schema_version=raw_prog.get("schema_version", PROGRAM_SCHEMA_VERSION),
        )
        return cls.fit(
            program,
            full_train_partition,
            resource_policy=resource_policy,
            seed=seed_context if seed_context is not None else recipe.deterministic_seeds.get("global", 42),
            training_partition_digest=training_partition_digest or recipe.training_partition_digest,
        )


# ============================================================================
# 7. Default Canonical Preprocessing Programs
# ============================================================================

def create_default_preprocessing_program(
    profile: DatasetProcessingProfile,
    program_id: str = "canonical_default_preproc",
    *,
    use_one_hot: bool = False,
) -> PreprocessingProgram:
    """Builds a deterministic, statically verifiable baseline PreprocessingProgram tailored to a profile."""
    num_ops = [
        OperatorInvocation(operator_id="STRUCTURAL_DROP_ALL_MISSING"),
        OperatorInvocation(operator_id="STRUCTURAL_DROP_CONSTANT"),
        OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
    ]
    if use_one_hot:
        cat_ops = [
            OperatorInvocation(operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN"),
            OperatorInvocation(operator_id="CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all", parameters={"handle_unknown": "ignore", "drop": None}),
        ]
    else:
        cat_ops = [
            OperatorInvocation(operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN"),
            OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
        ]

    return PreprocessingProgram(
        program_id=program_id,
        numeric_branch=tuple(num_ops),
        categorical_branch=tuple(cat_ops),
    )
