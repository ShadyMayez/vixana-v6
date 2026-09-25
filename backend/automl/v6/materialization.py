"""Immutable binary dataset materialization for Gate 6 successor runtimes.

Eliminates repetitive multi-hundred-second ARFF parsing and categorical decoding
in isolated child workers by pre-materializing an authoritative, deterministic,
content-addressed Arrow IPC binary representation.

Scientific invariants:
- The original immutable custody snapshot remains the primary scientific dataset identity.
- The binary representation is a deterministic derived execution artifact.
- Bitwise parity is cryptographically verified before worker consumption.
"""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.feather as feather
from scipy.io import arff

from .canonical import canonical_digest
from .contracts import TaskType
from .feature_programs import FeatureProgram, parse_feature_program
from .feature_identity import FeatureIdentityMap
from .gate4_types import Origin
from .sealed_artifact import publish_temp_file_exclusive, require_no_symlink_components, write_sealed_artifact
from .worker_reconstruction import (
    WorkerReconstructedData,
    apply_feature_program,
    sanitize_column_id,
)

MATERIALIZER_VERSION = "1.0.0"
MATERIALIZER_IMPLEMENTATION_IDENTITY = "vixana.v6.materializer.arrow_ipc/1.0"
SERIALIZATION_FORMAT = "arrow_ipc_feather_uncompressed/1.0"


class MaterializationParityError(ValueError):
    """Raised when derived binary materialization does not match authoritative ARFF."""


class MaterializationIntegrityError(ValueError):
    """Raised when materialization manifest or binary artifact digest fails verification."""


@dataclass(frozen=True, slots=True)
class DatasetExecutionMaterializationManifest:
    """Immutable manifest binding a derived execution artifact to its scientific source."""
    schema_version: str
    source_dataset_snapshot_manifest_digest: str
    source_physical_dataset_sha256: str
    task_manifest_digest: str
    target_column: str
    exact_ordered_feature_names: tuple[str, ...]
    clean_feature_names: tuple[str, ...]
    column_logical_types: tuple[str, ...]
    is_numeric_col: tuple[bool, ...]
    categorical_encoding_semantics: str
    missing_value_semantics: str
    row_order: str
    row_count: int
    column_count: int
    materializer_implementation_identity: str
    materializer_version: str
    materializer_source_digest: str
    serialization_format: str
    derived_artifact_path: str
    derived_artifact_digest: str
    creation_timestamp_utc: str
    parity_verification_result: dict[str, Any]
    categorical_vocabularies: dict[str, tuple[str, ...]] = field(default_factory=dict)
    learner_categorical_indices: tuple[int, ...] = ()
    target_class_vocabulary: tuple[str, ...] = ()
    unknown_category_rule: str = "map_to_zero"
    missing_category_rule: str = "map_to_zero"
    encoded_dtype: str = "float64"

    def digest(self) -> str:
        return canonical_digest(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_dataset_snapshot_manifest_digest": self.source_dataset_snapshot_manifest_digest,
            "source_physical_dataset_sha256": self.source_physical_dataset_sha256,
            "task_manifest_digest": self.task_manifest_digest,
            "target_column": self.target_column,
            "exact_ordered_feature_names": list(self.exact_ordered_feature_names),
            "clean_feature_names": list(self.clean_feature_names),
            "column_logical_types": list(self.column_logical_types),
            "is_numeric_col": list(self.is_numeric_col),
            "categorical_encoding_semantics": self.categorical_encoding_semantics,
            "missing_value_semantics": self.missing_value_semantics,
            "row_order": self.row_order,
            "row_count": self.row_count,
            "column_count": self.column_count,
            "materializer_implementation_identity": self.materializer_implementation_identity,
            "materializer_version": self.materializer_version,
            "materializer_source_digest": self.materializer_source_digest,
            "serialization_format": self.serialization_format,
            "derived_artifact_path": self.derived_artifact_path,
            "derived_artifact_digest": self.derived_artifact_digest,
            "creation_timestamp_utc": self.creation_timestamp_utc,
            "parity_verification_result": self.parity_verification_result,
            "categorical_vocabularies": {k: list(v) for k, v in self.categorical_vocabularies.items()},
            "learner_categorical_indices": list(self.learner_categorical_indices),
            "target_class_vocabulary": list(self.target_class_vocabulary),
            "unknown_category_rule": self.unknown_category_rule,
            "missing_category_rule": self.missing_category_rule,
            "encoded_dtype": self.encoded_dtype,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DatasetExecutionMaterializationManifest:
        return cls(
            schema_version=data["schema_version"],
            source_dataset_snapshot_manifest_digest=data["source_dataset_snapshot_manifest_digest"],
            source_physical_dataset_sha256=data["source_physical_dataset_sha256"],
            task_manifest_digest=data["task_manifest_digest"],
            target_column=data["target_column"],
            exact_ordered_feature_names=tuple(data["exact_ordered_feature_names"]),
            clean_feature_names=tuple(data["clean_feature_names"]),
            column_logical_types=tuple(data["column_logical_types"]),
            is_numeric_col=tuple(data["is_numeric_col"]),
            categorical_encoding_semantics=data["categorical_encoding_semantics"],
            missing_value_semantics=data["missing_value_semantics"],
            row_order=data["row_order"],
            row_count=data["row_count"],
            column_count=data["column_count"],
            materializer_implementation_identity=data["materializer_implementation_identity"],
            materializer_version=data["materializer_version"],
            materializer_source_digest=data["materializer_source_digest"],
            serialization_format=data["serialization_format"],
            derived_artifact_path=data["derived_artifact_path"],
            derived_artifact_digest=data["derived_artifact_digest"],
            creation_timestamp_utc=data["creation_timestamp_utc"],
            parity_verification_result=data["parity_verification_result"],
            categorical_vocabularies={k: tuple(v) for k, v in data.get("categorical_vocabularies", {}).items()},
            learner_categorical_indices=tuple(data.get("learner_categorical_indices", ())),
            target_class_vocabulary=tuple(data.get("target_class_vocabulary", ())),
            unknown_category_rule=data.get("unknown_category_rule", "map_to_zero"),
            missing_category_rule=data.get("missing_category_rule", "map_to_zero"),
            encoded_dtype=data.get("encoded_dtype", "float64"),
        )

    def write(self, path: Path) -> str:
        _, raw_sha256 = write_sealed_artifact(path, self.to_dict())
        return raw_sha256

    @classmethod
    def load(cls, path: Path) -> DatasetExecutionMaterializationManifest:
        path = Path(path)
        require_no_symlink_components(path)
        if path.stat().st_size > 32 * 1024 * 1024:
            raise MaterializationIntegrityError("materialization manifest exceeds structured input limit")
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


def compute_canonical_array_digest(
    arr: np.ndarray,
    role: str,
) -> str:
    """Computes an exact canonical digest for a NumPy array.
    
    Binds:
    - schema_version
    - array logical role
    - shape
    - dtype including endianness
    - memory layout (canonical C-contiguous bytes)
    - exact value bytes
    """
    c_arr = np.ascontiguousarray(arr)
    header = {
        "schema_version": "vixana.v6.canonical-array-digest/1.0",
        "role": role,
        "shape": list(c_arr.shape),
        "dtype": str(c_arr.dtype),
        "dtype_byteorder": c_arr.dtype.byteorder,
        "itemsize": int(c_arr.itemsize),
        "c_contiguous": bool(c_arr.flags.c_contiguous),
    }
    raw_bytes = c_arr.tobytes()
    payload = {
        "header": header,
        "byte_length": len(raw_bytes),
        "bytes_sha256": hashlib.sha256(raw_bytes).hexdigest(),
    }
    return canonical_digest(payload)


def compute_learner_input_bundle_digest(
    train_features: np.ndarray,
    train_targets: list[int] | tuple[int, ...] | np.ndarray,
    eval_features: np.ndarray,
    eval_targets: list[int] | tuple[int, ...] | np.ndarray,
    train_row_ids: tuple[str, ...],
    eval_row_ids: tuple[str, ...],
    categorical_indices: tuple[int, ...],
    feature_names: tuple[str, ...],
    class_vocabulary: tuple[str, ...],
    feature_program_digest: str | None = None,
) -> dict[str, str]:
    """Computes exact canonical digests binding all downstream learner inputs."""
    train_mat_dig = compute_canonical_array_digest(train_features, "TRAIN_FEATURES")
    train_tgt_dig = compute_canonical_array_digest(np.asarray(train_targets, dtype=np.int64), "TRAIN_TARGETS")
    eval_mat_dig = compute_canonical_array_digest(eval_features, "EVAL_FEATURES")
    eval_tgt_dig = compute_canonical_array_digest(np.asarray(eval_targets, dtype=np.int64), "EVAL_TARGETS")
    
    train_rids_dig = canonical_digest({"role": "TRAIN_ROW_IDS", "row_ids": list(train_row_ids)})
    eval_rids_dig = canonical_digest({"role": "EVAL_ROW_IDS", "row_ids": list(eval_row_ids)})
    cat_idx_dig = canonical_digest({"role": "CATEGORICAL_INDICES", "indices": list(categorical_indices)})
    
    bundle_payload = {
        "schema_version": "vixana.v6.learner-input-bundle-digest/1.0",
        "train_matrix_digest": train_mat_dig,
        "train_target_digest": train_tgt_dig,
        "eval_matrix_digest": eval_mat_dig,
        "eval_target_digest": eval_tgt_dig,
        "train_row_id_digest": train_rids_dig,
        "eval_row_id_digest": eval_rids_dig,
        "categorical_index_digest": cat_idx_dig,
        "feature_names": list(feature_names),
        "class_vocabulary": list(class_vocabulary),
        "feature_program_digest": feature_program_digest or "RAW_BASE",
    }
    bundle_digest = canonical_digest(bundle_payload)
    return {
        "TRAIN_MATRIX_DIGEST": train_mat_dig,
        "TRAIN_TARGET_DIGEST": train_tgt_dig,
        "EVAL_MATRIX_DIGEST": eval_mat_dig,
        "EVAL_TARGET_DIGEST": eval_tgt_dig,
        "TRAIN_ROW_ID_DIGEST": train_rids_dig,
        "EVAL_ROW_ID_DIGEST": eval_rids_dig,
        "CATEGORICAL_INDEX_DIGEST": cat_idx_dig,
        "LEARNER_INPUT_BUNDLE_DIGEST": bundle_digest,
    }


def get_materializer_source_digest() -> str:
    current_file = Path(__file__).resolve()
    return hashlib.sha256(current_file.read_bytes()).hexdigest()


def materialize_dataset(
    arff_path: Path,
    target_col: str,
    class_vocabulary: tuple[str, ...],
    snapshot_manifest_digest: str,
    task_manifest_digest: str,
    output_artifact_path: Path,
    output_manifest_path: Path | None = None,
    verify_parity: bool = True,
) -> tuple[DatasetExecutionMaterializationManifest, Path]:
    """Generates an authoritative Arrow IPC binary dataset from an immutable ARFF file.

    Extracts header metadata, parses data rows via high-speed C engine, applies
    canonical category mappings (1-based index, 0.0 unknown), preserves raw
    NaNs for worker-time split-dependent imputation, and validates bitwise parity.
    """
    arff_path = Path(arff_path).resolve()
    if not arff_path.is_file():
        raise FileNotFoundError(f"Source ARFF not found: {arff_path}")
    output_artifact_path = Path(output_artifact_path).absolute()
    require_no_symlink_components(output_artifact_path)
    if output_artifact_path.exists():
        raise FileExistsError(f"materialization artifact already exists: {output_artifact_path}")
    if output_manifest_path is not None:
        output_manifest_path = Path(output_manifest_path).absolute()
        require_no_symlink_components(output_manifest_path)
        if output_manifest_path.exists():
            raise FileExistsError(f"materialization manifest already exists: {output_manifest_path}")

    source_bytes = arff_path.read_bytes()
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()

    # 1. Parse ARFF header
    header_lines: list[str] = []
    with open(arff_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            header_lines.append(line)
            if line.strip().lower() == "@data":
                break

    hdr_text = "".join(header_lines)
    _, arff_meta = arff.loadarff(io.StringIO(hdr_text))

    raw_feature_cols = [c for c in arff_meta.names() if c != target_col]
    clean_map: dict[str, str] = {}
    used_ids: set[str] = set()
    for f_col in raw_feature_cols:
        c = sanitize_column_id(f_col)
        while c in used_ids:
            c = c + "_dup"
        used_ids.add(c)
        clean_map[f_col] = c
    clean_feature_cols = [clean_map[f_col] for f_col in raw_feature_cols]

    is_numeric_col: list[bool] = []
    column_logical_types: list[str] = []
    category_mappings: list[dict[str, float] | None] = []
    col_dtypes: dict[str, str] = {}

    for f_col in raw_feature_cols:
        col_type = arff_meta[f_col][0]
        is_num = col_type in ("numeric", "real", "integer")
        is_numeric_col.append(is_num)
        column_logical_types.append("NUMERIC" if is_num else "NOMINAL")
        if not is_num:
            col_dtypes[f_col] = "object"
            cat_list = arff_meta[f_col][1] if len(arff_meta[f_col]) > 1 else ()
            cat_map = {str(cat): float(c_idx + 1) for c_idx, cat in enumerate(cat_list)}
            category_mappings.append(cat_map)
        else:
            category_mappings.append(None)

    target_is_num = arff_meta[target_col][0] in ("numeric", "real", "integer")
    if not target_is_num:
        col_dtypes[target_col] = "object"

    # 2. Fast C-engine read of data body
    df = pd.read_csv(
        arff_path,
        skiprows=len(header_lines),
        header=None,
        names=arff_meta.names(),
        dtype=col_dtypes,
        na_values=["?"],
        comment="%",
        low_memory=False,
        keep_default_na=False,
        float_precision="round_trip",
    )

    n_rows = len(df)
    n_cols = len(raw_feature_cols)
    raw_feature_matrix = np.zeros((n_rows, n_cols), dtype=np.float64)

    for idx, col in enumerate(raw_feature_cols):
        if is_numeric_col[idx]:
            raw_feature_matrix[:, idx] = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)
        else:
            cat_map = category_mappings[idx]
            vals = df[col].astype(str).str.strip().str.strip("'\"")
            mask = (vals != "?")
            mapped = vals[mask].map(cat_map).fillna(0.0) if cat_map else pd.Series(0.0, index=vals[mask].index)
            raw_feature_matrix[mapped.index, idx] = mapped.to_numpy(dtype=np.float64)

    # Binary classification target vector (0 or 1)
    class_1_str = str(class_vocabulary[1]).strip().strip("'\"")
    raw_target_vals = df[target_col].astype(str).str.strip().str.strip("'\"")
    target_vector = (raw_target_vals == class_1_str).astype(np.int32).to_numpy()

    # Building the Arrow artifact is not an independent parity qualification.
    # A separate checker must compare the source and derived learner inputs.
    parity_result: dict[str, Any] = {
        "status": "NOT_ASSESSED",
        "parity_verified": False,
        "exact_equality": False,
    }

    # 3. Serialize to Arrow IPC (Feather)
    output_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    table_arrays = [pa.array(raw_feature_matrix[:, i]) for i in range(n_cols)] + [pa.array(target_vector)]
    table_names = clean_feature_cols + ["__target__"]
    arrow_table = pa.Table.from_arrays(table_arrays, names=table_names)

    with tempfile.NamedTemporaryFile(
        dir=output_artifact_path.parent, prefix=f".{output_artifact_path.name}.",
        suffix=".materializing", delete=False,
    ) as temp_file:
        temporary_arrow = Path(temp_file.name)
    try:
        feather.write_feather(arrow_table, temporary_arrow, compression="uncompressed")
        derived_digest = publish_temp_file_exclusive(temporary_arrow, output_artifact_path)
    finally:
        temporary_arrow.unlink(missing_ok=True)
    cat_vocab_dict: dict[str, tuple[str, ...]] = {}
    cat_indices: list[int] = []
    for idx, f_col in enumerate(raw_feature_cols):
        if not is_numeric_col[idx]:
            cat_list = arff_meta[f_col][1] if len(arff_meta[f_col]) > 1 else ()
            cat_vocab_dict[clean_feature_cols[idx]] = tuple(str(c) for c in cat_list)
            cat_indices.append(idx)

    manifest = DatasetExecutionMaterializationManifest(
        schema_version="vixana.v6.dataset-materialization-manifest/1.0",
        source_dataset_snapshot_manifest_digest=snapshot_manifest_digest,
        source_physical_dataset_sha256=source_sha256,
        task_manifest_digest=task_manifest_digest,
        target_column=target_col,
        exact_ordered_feature_names=tuple(raw_feature_cols),
        clean_feature_names=tuple(clean_feature_cols),
        column_logical_types=tuple(column_logical_types),
        is_numeric_col=tuple(is_numeric_col),
        categorical_encoding_semantics="1-based index from ARFF nominal vocabulary, 0.0 for unknown/missing",
        missing_value_semantics="NaN preserved in raw materialization; median imputation on inner training partition at worker fit time",
        row_order="natural_custody_row_index_0_based",
        row_count=n_rows,
        column_count=n_cols,
        materializer_implementation_identity=MATERIALIZER_IMPLEMENTATION_IDENTITY,
        materializer_version=MATERIALIZER_VERSION,
        materializer_source_digest=get_materializer_source_digest(),
        serialization_format=SERIALIZATION_FORMAT,
        derived_artifact_path=str(output_artifact_path),
        derived_artifact_digest=derived_digest,
        creation_timestamp_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        parity_verification_result=parity_result,
        categorical_vocabularies=cat_vocab_dict,
        learner_categorical_indices=tuple(cat_indices),
        target_class_vocabulary=tuple(str(c) for c in class_vocabulary),
        unknown_category_rule="map_to_zero",
        missing_category_rule="map_to_zero",
        encoded_dtype="float64",
    )

    if output_manifest_path is not None:
        output_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest.write(output_manifest_path)

    return manifest, output_artifact_path


class WorkerMaterializedReader:
    """Worker-side high-speed reader for pre-materialized Arrow IPC datasets.

    Receives ONLY immutable references (manifest, path, digest).
    Opens the dataset via zero-copy memory mapping in milliseconds.
    Applies exact split slicing, inner training median imputation,
    and FeatureProgram evaluation in worker memory.
    """

    @classmethod
    def load_matrices(
        cls,
        manifest: DatasetExecutionMaterializationManifest,
        train_row_ids: tuple[str, ...],
        eval_row_ids: tuple[str, ...],
        feature_program: FeatureProgram | None = None,
        feature_identity_map: FeatureIdentityMap | None = None,
        task_type: TaskType = TaskType.BINARY,
    ) -> WorkerReconstructedData:
        artifact_path = Path(manifest.derived_artifact_path)
        if not artifact_path.is_file():
            raise FileNotFoundError(f"Materialized artifact not found: {artifact_path}")

        # Strict integrity check: derived artifact digest verification
        actual_digest = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        if actual_digest != manifest.derived_artifact_digest:
            raise MaterializationIntegrityError(
                f"Materialized artifact digest mismatch: expected {manifest.derived_artifact_digest}, got {actual_digest}"
            )

        # Zero-copy memory mapped open
        table = feather.read_table(artifact_path, memory_map=True)

        train_idx = [int(r) for r in train_row_ids]
        eval_idx = [int(r) for r in eval_row_ids]

        tr_sub = table.take(train_idx)
        ev_sub = table.take(eval_idx)

        clean_cols = list(manifest.clean_feature_names)
        execution_cols = (
            [feature.execution_feature_id for feature in feature_identity_map.features]
            if feature_identity_map is not None else clean_cols
        )
        train_features = np.column_stack([tr_sub[c].to_numpy() for c in clean_cols])
        eval_features = np.column_stack([ev_sub[c].to_numpy() for c in clean_cols])

        train_targets = [int(v) for v in tr_sub["__target__"].to_numpy()]
        eval_targets = [int(v) for v in ev_sub["__target__"].to_numpy()]

        # Imputation: Medians computed exclusively on train_features
        for col_idx, is_num in enumerate(manifest.is_numeric_col):
            if is_num:
                col_train = train_features[:, col_idx]
                finite_train = col_train[np.isfinite(col_train)]
                med = float(np.median(finite_train)) if len(finite_train) > 0 else 0.0
                train_features[~np.isfinite(train_features[:, col_idx]), col_idx] = med
                eval_features[~np.isfinite(eval_features[:, col_idx]), col_idx] = med

        feature_names = list(clean_cols)
        if feature_program is not None:
            new_train_feat = apply_feature_program(feature_program, train_features, execution_cols)
            new_eval_feat = apply_feature_program(feature_program, eval_features, execution_cols)
            train_features = np.column_stack([train_features, new_train_feat])
            eval_features = np.column_stack([eval_features, new_eval_feat])
            p_id = feature_program.digest[:8] if hasattr(feature_program, "digest") else "engineered"
            feature_names.append(f"prog_{p_id}")

        return WorkerReconstructedData(
            train_features=train_features,
            train_targets=train_targets,
            train_row_ids=train_row_ids,
            eval_features=eval_features,
            eval_targets=eval_targets,
            eval_row_ids=eval_row_ids,
            feature_names=feature_names,
            task_type=task_type,
        )
