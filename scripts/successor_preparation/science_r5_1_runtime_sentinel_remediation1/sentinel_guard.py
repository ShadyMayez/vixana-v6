"""Runtime Sentinel Guard for Science R5.1 Tabular Preprocessing.

STEP_ID: VIXANA_V6_SCIENCE_R5_1_RUNTIME_SENTINEL_REMEDIATION1
Enforces pre-fit categorical validation across train and validation tables, detecting
and rejecting reserved tokens ('__MISSING__', '', 'nan') that cause categorical conflation
in PreprocessingExecutor, while enabling safe bounded execution for clean data.
"""

from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path
from typing import Any, Mapping

import pyarrow as pa

AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

from backend.automl.v6.dataset_processing_profile import DatasetProcessingProfile
from backend.automl.v6.preprocessing_executor import PreprocessingExecutor
from backend.automl.v6.preprocessing_programs import PreprocessingProgram

from .contracts import (
    MAX_PERMITTED_COLS,
    MAX_PERMITTED_ROWS,
    RESERVED_SENTINEL_TOKENS,
    GuardRejectionCode,
    GuardStatus,
    GuardedExecutionResult,
    GuardValidationResult,
    RuntimeSentinelGuardError,
)


class RuntimeSentinelGuard:
    """Pre-fit validation guard and isolated execution harness for PreprocessingExecutor."""

    def __init__(
        self,
        max_rows: int = MAX_PERMITTED_ROWS,
        max_cols: int = MAX_PERMITTED_COLS,
    ):
        self._max_rows = max_rows
        self._max_cols = max_cols

    @staticmethod
    def _compute_table_fingerprint(table: pa.Table) -> str:
        """Computes a deterministic hash fingerprint of table structure and values."""
        hasher = hashlib.sha256()
        hasher.update(str(table.schema).encode("utf-8"))
        for col in table.columns:
            for chunk in col.chunks:
                for buf in chunk.buffers():
                    if buf is not None:
                        hasher.update(buf.to_pybytes())
        return hasher.hexdigest()

    def validate_tabular_inputs(
        self,
        train_table: pa.Table,
        val_table: pa.Table | None = None,
        profile: DatasetProcessingProfile | None = None,
    ) -> GuardValidationResult:
        """Validates tabular inputs for resource bounds, schema integrity, and reserved sentinels."""
        if not isinstance(train_table, pa.Table):
            return GuardValidationResult(
                is_valid=False,
                status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                rejection_code=GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH,
                error_message=f"train_table must be a pyarrow.Table, got {type(train_table).__name__}",
            )

        # 1. Resource limits check
        if train_table.num_rows > self._max_rows or train_table.num_columns > self._max_cols:
            return GuardValidationResult(
                is_valid=False,
                status=GuardStatus.REJECTED_RESOURCE_LIMIT,
                rejection_code=GuardRejectionCode.RESOURCE_LIMIT_EXCEEDED,
                error_message=(
                    f"Train table bounds ({train_table.num_rows} rows, {train_table.num_columns} cols) "
                    f"exceed permitted limits ({self._max_rows} rows, {self._max_cols} cols)."
                ),
            )

        if val_table is not None:
            if not isinstance(val_table, pa.Table):
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                    rejection_code=GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH,
                    error_message=f"val_table must be a pyarrow.Table, got {type(val_table).__name__}",
                )
            if val_table.num_rows > self._max_rows or val_table.num_columns > self._max_cols:
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_RESOURCE_LIMIT,
                    rejection_code=GuardRejectionCode.RESOURCE_LIMIT_EXCEEDED,
                    error_message=(
                        f"Validation table bounds ({val_table.num_rows} rows, {val_table.num_columns} cols) "
                        f"exceed permitted limits ({self._max_rows} rows, {self._max_cols} cols)."
                    ),
                )

        # 2. Check for duplicate column names (guard bypass attempt)
        if len(train_table.column_names) != len(set(train_table.column_names)):
            return GuardValidationResult(
                is_valid=False,
                status=GuardStatus.REJECTED_GUARD_BYPASS,
                rejection_code=GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                error_message="Duplicate column names detected in training table.",
            )

        if val_table is not None:
            if len(val_table.column_names) != len(set(val_table.column_names)):
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_GUARD_BYPASS,
                    rejection_code=GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                    error_message="Duplicate column names detected in validation table.",
                )
            if train_table.column_names != val_table.column_names:
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                    rejection_code=GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH,
                    error_message=(
                        f"Column names mismatch between train and validation: "
                        f"{train_table.column_names} vs {val_table.column_names}."
                    ),
                )
            for name in train_table.column_names:
                t_type = train_table.schema.field(name).type
                v_type = val_table.schema.field(name).type
                if t_type != v_type:
                    return GuardValidationResult(
                        is_valid=False,
                        status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                        rejection_code=GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH,
                        error_message=(
                            f"Column {name!r} type mismatch between train and validation: "
                            f"{t_type} vs {v_type}."
                        ),
                    )

        # 3. Profile cross-check (if profile provided)
        if profile is not None:
            if train_table.num_rows != profile.n_rows:
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                    rejection_code=GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH,
                    error_message=(
                        f"Row count mismatch between table ({train_table.num_rows}) "
                        f"and profile ({profile.n_rows})."
                    ),
                )
            prof_col_names = [c.column_name for c in profile.columns]
            if set(train_table.column_names) != set(prof_col_names):
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                    rejection_code=GuardRejectionCode.DATA_PROFILE_SCHEMA_MISMATCH,
                    error_message=(
                        f"Columns mismatch between train table {train_table.column_names} "
                        f"and profile {prof_col_names}."
                    ),
                )

        # 4. Check for nested/unsupported types
        for name in train_table.column_names:
            col_type = train_table.schema.field(name).type
            if pa.types.is_nested(col_type) or pa.types.is_union(col_type):
                return GuardValidationResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_SCHEMA_MISMATCH,
                    rejection_code=GuardRejectionCode.UNSUPPORTED_CATEGORICAL_TYPE,
                    error_message=f"Unsupported nested column type {col_type} in column {name!r}.",
                )

        # 5. Scan train and validation tables for reserved categorical sentinels
        tables_to_scan = [("train", train_table)]
        if val_table is not None:
            tables_to_scan.append(("validation", val_table))

        for table_label, tbl in tables_to_scan:
            for col_name in tbl.column_names:
                chunked = tbl.column(col_name)
                # Scan values across chunks
                pylist = chunked.to_pylist()
                for row_idx, val in enumerate(pylist):
                    if val is None:
                        # True null is acceptable missingness, provided no literal sentinel collides
                        continue
                    if isinstance(val, str):
                        if val == "__MISSING__":
                            return GuardValidationResult(
                                is_valid=False,
                                status=GuardStatus.REJECTED_UNSAFE_SENTINEL,
                                rejection_code=GuardRejectionCode.UNSAFE_LITERAL_SENTINEL_DETECTED,
                                error_message=(
                                    f"Literal '__MISSING__' category detected in column {col_name!r} "
                                    f"(row {row_idx}) of {table_label} table. "
                                    "PreprocessingExecutor unconditionally reserves '__MISSING__' for "
                                    "missing value imputation, causing semantic collision between "
                                    "observed categories and unobserved nulls."
                                ),
                                details={"column": col_name, "row": row_idx, "table": table_label},
                            )
                        if val == "":
                            return GuardValidationResult(
                                is_valid=False,
                                status=GuardStatus.REJECTED_EMPTY_STRING,
                                rejection_code=GuardRejectionCode.UNSAFE_EMPTY_STRING_DETECTED,
                                error_message=(
                                    f"Empty string category '' detected in column {col_name!r} "
                                    f"(row {row_idx}) of {table_label} table. "
                                    "PreprocessingExecutor unconditionally overwrites '' with '__MISSING__', "
                                    "destroying legitimate empty string categorical semantics."
                                ),
                                details={"column": col_name, "row": row_idx, "table": table_label},
                            )
                        if val.lower() == "nan":
                            return GuardValidationResult(
                                is_valid=False,
                                status=GuardStatus.REJECTED_NAN_STRING,
                                rejection_code=GuardRejectionCode.UNSAFE_NAN_STRING_DETECTED,
                                error_message=(
                                    f"Literal NaN string {val!r} detected in column {col_name!r} "
                                    f"(row {row_idx}) of {table_label} table. "
                                    "PreprocessingExecutor unconditionally converts 'nan' to '__MISSING__', "
                                    "conflating string categories with nulls."
                                ),
                                details={"column": col_name, "row": row_idx, "table": table_label},
                            )

        return GuardValidationResult(
            is_valid=True,
            status=GuardStatus.PERMITTED_SAFE_SUBSET,
            rejection_code=None,
            error_message=None,
            details={"rows": train_table.num_rows, "cols": train_table.num_columns},
        )

    def fit_and_transform_guarded(
        self,
        program: PreprocessingProgram,
        train_table: pa.Table,
        val_table: pa.Table | None = None,
        profile: DatasetProcessingProfile | None = None,
        raise_on_error: bool = False,
    ) -> GuardedExecutionResult:
        """Validates inputs through guard, then fits and transforms using PreprocessingExecutor."""
        val_res = self.validate_tabular_inputs(train_table, val_table, profile)
        if not val_res.is_valid:
            if raise_on_error:
                assert val_res.rejection_code is not None
                raise RuntimeSentinelGuardError(
                    val_res.error_message or "Guard validation failed",
                    rejection_code=val_res.rejection_code,
                    details=val_res.details,
                )
            return GuardedExecutionResult(
                is_valid=False,
                status=val_res.status,
                rejection_code=val_res.rejection_code,
                error_message=val_res.error_message,
                details=val_res.details,
            )

        # Defensive immutable copies to prevent caller mutation or executor side effects
        fp_train_before = self._compute_table_fingerprint(train_table)
        fp_val_before = self._compute_table_fingerprint(val_table) if val_table is not None else None

        train_copy = pa.Table.from_batches(train_table.to_batches())
        val_copy = pa.Table.from_batches(val_table.to_batches()) if val_table is not None else None

        # Execute authentic PreprocessingExecutor strictly on training copy
        fitted_executor = PreprocessingExecutor.fit(program, train_copy)
        train_tx = fitted_executor.transform(train_copy)
        val_tx = fitted_executor.transform(val_copy) if val_copy is not None else None

        # Verify caller's original tables were untouched
        fp_train_after = self._compute_table_fingerprint(train_table)
        if fp_train_before != fp_train_after:
            return GuardedExecutionResult(
                is_valid=False,
                status=GuardStatus.REJECTED_GUARD_BYPASS,
                rejection_code=GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                error_message="Original train_table was mutated during preprocessing execution.",
            )
        if val_table is not None:
            fp_val_after = self._compute_table_fingerprint(val_table)
            if fp_val_before != fp_val_after:
                return GuardedExecutionResult(
                    is_valid=False,
                    status=GuardStatus.REJECTED_GUARD_BYPASS,
                    rejection_code=GuardRejectionCode.GUARD_BYPASS_ATTEMPT_DETECTED,
                    error_message="Original val_table was mutated during preprocessing execution.",
                )

        return GuardedExecutionResult(
            is_valid=True,
            status=GuardStatus.PERMITTED_SAFE_SUBSET,
            rejection_code=None,
            error_message=None,
            train_transformed=train_tx,
            val_transformed=val_tx,
            fitted_executor=fitted_executor,
            details={
                "train_rows": train_tx.row_count,
                "train_features": len(train_tx.feature_names),
                "val_rows": val_tx.row_count if val_tx is not None else 0,
            },
        )
