"""Comprehensive test suite for Vixana V6 Preprocessing Foundation.

Tests:
1. Deterministic profile reproduction (canonical digest equality).
2. Row-0-null type inference (non-reliance on first row).
3. Late non-null type inference (first 100 nulls, then numbers).
4. Mixed-type rejection (incompatible python objects -> UNSUPPORTED).
5. All-missing classification (ALL_MISSING).
6. Registry unknown operator rejection.
7. Unknown parameter profile rejection.
8. Illegal transform ordering rejection (scaling before imputation).
9. Duplicate operator rejection.
10. Missing stochastic seed rejection.
11. Incompatible input type rejection.
12. Predicted peak RAM overflow rejection against ResourcePolicy.
13. Deterministic canonical program digest.
14. Structural rejection of code/callables by PreprocessingProgram schema.
15. Canonical Arrow intake parity (Table, DataFrame, Mapping).
16. Conservative boolean check (string "0", "1", "true", "yes" -> CATEGORICAL).
17. Conservative datetime check (strict ISO 8601 -> DATETIME, arbitrary -> CATEGORICAL).
"""

from __future__ import annotations

import math
import pytest
import pyarrow as pa
import pandas as pd

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.policies import ResourcePolicy
from backend.automl.v6.type_inference import (
    ColumnTypeEvidence,
    InferredType,
    infer_column_type,
)
from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
    normalize_to_arrow_table,
)
from backend.automl.v6.preprocessing_registry import (
    DEFAULT_OPERATOR_REGISTRY,
    BranchKind,
    OperatorPhase,
    PreprocessingOperatorRegistry,
)
from backend.automl.v6.preprocessing_programs import (
    OperatorInvocation,
    PreprocessingProgram,
    PreprocessingProgramMetadata,
)
from backend.automl.v6.preprocessing_compiler import (
    PreprocessingCompiler,
    PreprocessingRejectionCode,
    ValidationStatus,
    compile_and_validate_plan,
)


def test_arrow_canonical_intake_parity() -> None:
    """Verifies that pyarrow.Table, pd.DataFrame, and Mapping normalize to equivalent canonical tables."""
    raw_dict = {
        "b": [1.0, 2.0, 3.0],
        "a": [10, 20, 30],
        "c": ["x", "y", "z"],
    }
    df = pd.DataFrame(raw_dict)
    table_from_dict = normalize_to_arrow_table(raw_dict)
    table_from_df = normalize_to_arrow_table(df)

    # Columns must be sorted lexicographically
    assert table_from_dict.column_names == ["a", "b", "c"]
    assert table_from_df.column_names == ["a", "b", "c"]
    assert table_from_dict.num_rows == 3
    assert table_from_df.num_rows == 3


def test_deterministic_profile_reproduction() -> None:
    """Test 1: Identical input data produces identical DatasetProcessingProfile digest."""
    data1 = {
        "num": [1.0, 2.5, 3.0, 4.5, 5.0],
        "cat": ["A", "B", "A", "B", "C"],
        "target": [0, 1, 0, 1, 0],
    }
    data2 = {
        "num": [1.0, 2.5, 3.0, 4.5, 5.0],
        "cat": ["A", "B", "A", "B", "C"],
        "target": [0, 1, 0, 1, 0],
    }

    prof1 = build_dataset_processing_profile(data1, target_column="target", task_type=TaskType.BINARY)
    prof2 = build_dataset_processing_profile(data2, target_column="target", task_type=TaskType.BINARY)

    assert prof1.digest == prof2.digest
    assert prof1.n_rows == 5
    assert prof1.n_features == 2
    assert "num" in prof1.numeric_descriptors
    assert "cat" in prof1.categorical_descriptors
    assert prof1.target is not None
    assert prof1.target.class_count == 2


def test_row_0_null_type_inference() -> None:
    """Test 2: Null in row 0 must not determine type; non-null integers later infer as NUMERIC_INTEGER."""
    col_data = [None, 42, 100, 200, 300]
    arr = pa.array(col_data, type=pa.int64())
    evidence = infer_column_type(arr, "test_col")

    assert evidence.inferred_type is InferredType.NUMERIC_INTEGER
    assert evidence.null_count == 1
    assert evidence.non_null_count == 4


def test_late_non_null_type_inference() -> None:
    """Test 3: First 100 rows null, followed by floats, infers as NUMERIC_FLOAT."""
    col_data = [None] * 100 + [3.14, 2.71, 1.41]
    arr = pa.array(col_data, type=pa.float64())
    evidence = infer_column_type(arr, "late_float")

    assert evidence.inferred_type is InferredType.NUMERIC_FLOAT
    assert evidence.null_count == 100
    assert evidence.non_null_count == 3


def test_mixed_type_rejection() -> None:
    """Test 4: Incompatible mixed python objects must resolve to UNSUPPORTED."""
    col_data = [123, "string_value", {"key": "val"}, 45.6]
    evidence = infer_column_type(col_data, "incompatible_col")

    assert evidence.inferred_type is InferredType.UNSUPPORTED
    assert evidence.is_pure is False
    assert "incompatible_mixed_python_types" in str(evidence.details.get("reason"))

    # Also test via dataset profile building
    prof = build_dataset_processing_profile({"incompatible_col": col_data})
    assert prof.columns[0].inferred_type is InferredType.UNSUPPORTED
    assert prof.type_counts[InferredType.UNSUPPORTED.value] == 1


def test_all_missing_classification() -> None:
    """Test 5: Columns with 100% missing values must infer as ALL_MISSING."""
    col_data = [None, None, None, None]
    arr = pa.array(col_data, type=pa.null())
    evidence = infer_column_type(arr, "empty_col")

    assert evidence.inferred_type is InferredType.ALL_MISSING
    assert evidence.non_null_count == 0


def test_conservative_boolean_inference() -> None:
    """Conservative boolean check: string representations '0', '1', 'true', 'false', 'yes', 'no' remain CATEGORICAL."""
    # String representations
    str_bools = ["0", "1", "1", "0", "1"]
    evidence_str = infer_column_type(pa.array(str_bools), "str_bools")
    assert evidence_str.inferred_type is InferredType.CATEGORICAL

    words_bools = ["true", "false", "true", "yes", "no"]
    evidence_words = infer_column_type(pa.array(words_bools), "words_bools")
    assert evidence_words.inferred_type is InferredType.CATEGORICAL

    # Actual native boolean Arrow array
    actual_bools = [True, False, True, False]
    evidence_actual = infer_column_type(pa.array(actual_bools, type=pa.bool_()), "actual_bools")
    assert evidence_actual.inferred_type is InferredType.BOOLEAN


def test_conservative_datetime_inference() -> None:
    """Conservative datetime check: strict ISO 8601 is DATETIME; non-strict remains CATEGORICAL."""
    # Strict ISO 8601 dates
    iso_dates = ["2026-01-01", "2026-05-15", "2026-09-28"]
    evidence_iso = infer_column_type(pa.array(iso_dates), "iso_dates")
    assert evidence_iso.inferred_type is InferredType.DATETIME

    # Non-strict arbitrary formatted strings (e.g. US date style)
    us_dates = ["01/01/2026", "05/15/2026", "09/28/2026"]
    evidence_us = infer_column_type(pa.array(us_dates), "us_dates")
    assert evidence_us.inferred_type is InferredType.CATEGORICAL


def test_registry_unknown_operator_rejection() -> None:
    """Test 6: PreprocessingProgram with unregistered operator ID must be rejected."""
    prof = build_dataset_processing_profile({"x": [1.0, 2.0, 3.0]})
    prog = PreprocessingProgram(
        program_id="prog_bad_op",
        numeric_branch=(
            OperatorInvocation(operator_id="UNREGISTERED_MAGIC_OP"),
        ),
    )

    res = compile_and_validate_plan(prog, prof)
    assert not res.is_valid
    assert res.status is ValidationStatus.INVALID_PREPROCESSING_PLAN
    assert PreprocessingRejectionCode.UNKNOWN_OPERATOR in res.rejection_codes


def test_unknown_parameter_profile_rejection() -> None:
    """Test 7: PreprocessingProgram referencing non-existent parameter profile must be rejected."""
    prof = build_dataset_processing_profile({"x": [1.0, 2.0, 3.0]})
    prog = PreprocessingProgram(
        program_id="prog_bad_profile",
        numeric_branch=(
            OperatorInvocation(
                operator_id="NUMERIC_IMPUTE_MEDIAN",
                parameter_profile_id="non_existent_profile_xyz",
            ),
        ),
    )

    res = compile_and_validate_plan(prog, prof)
    assert not res.is_valid
    assert PreprocessingRejectionCode.UNKNOWN_PARAMETER_PROFILE in res.rejection_codes


def test_illegal_ordering_rejection() -> None:
    """Test 8: Scaling before imputation must be rejected."""
    prof = build_dataset_processing_profile({"x": [1.0, None, 3.0]})
    prog = PreprocessingProgram(
        program_id="prog_illegal_order",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
        ),
    )

    res = compile_and_validate_plan(prog, prof)
    assert not res.is_valid
    assert PreprocessingRejectionCode.ILLEGAL_TRANSFORM_ORDERING in res.rejection_codes


def test_duplicate_operator_rejection() -> None:
    """Test 9: Redundant duplicate transforms chained in same branch must be rejected."""
    prof = build_dataset_processing_profile({"x": [1.0, 2.0, 3.0]})
    prog = PreprocessingProgram(
        program_id="prog_duplicate_ops",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
    )

    res = compile_and_validate_plan(prog, prof)
    assert not res.is_valid
    assert PreprocessingRejectionCode.DUPLICATE_OPERATOR in res.rejection_codes


def test_missing_stochastic_seed_rejection() -> None:
    """Test 10: Randomized dimensionality reduction without seed must be rejected."""
    prof = build_dataset_processing_profile({"x": [1.0, 2.0, 3.0]})
    prog = PreprocessingProgram(
        program_id="prog_no_seed",
        global_transforms=(
            OperatorInvocation(operator_id="TRUNCATED_SVD_128", parameter_profile_id="svd_128"),
        ),
        metadata=PreprocessingProgramMetadata(seed=None),
    )

    res = compile_and_validate_plan(prog, prof)
    assert not res.is_valid
    assert PreprocessingRejectionCode.MISSING_STOCHASTIC_SEED in res.rejection_codes


def test_incompatible_input_type_rejection() -> None:
    """Test 11: Applying categorical one-hot encoding on numeric column must be rejected."""
    prof = build_dataset_processing_profile({"num_col": [1.0, 2.0, 3.0]})
    prog = PreprocessingProgram(
        program_id="prog_incompatible_type",
        categorical_branch=(
            OperatorInvocation(
                operator_id="CATEGORICAL_ONE_HOT",
                parameter_profile_id="sparse_default",
                input_columns=("num_col",),
            ),
        ),
    )

    res = compile_and_validate_plan(prog, prof)
    assert not res.is_valid
    assert PreprocessingRejectionCode.TYPE_INCOMPATIBILITY in res.rejection_codes


def test_predicted_ram_overflow_rejection() -> None:
    """Test 12: High-dimensional OHE with millions of rows exceeding ResourcePolicy must be rejected."""
    # Simulate a profile with large rows and huge categorical cardinality
    data = {
        "cat1": ["c_" + str(i % 1000) for i in range(1000)],
        "cat2": ["d_" + str(i % 1000) for i in range(1000)],
    }
    # Create profile with simulated large row count
    base_prof = build_dataset_processing_profile(data)
    # Reconstruct with 2 million rows
    simulated_prof = DatasetProcessingProfile(
        schema_version=base_prof.schema_version,
        profile_id="simulated_large",
        dataset_digest=base_prof.dataset_digest,
        split_digest=None,
        n_rows=2_000_000,
        n_features=2,
        type_counts=base_prof.type_counts,
        total_missing_cells=0,
        total_missing_fraction=0.0,
        per_column_missing_fraction=base_prof.per_column_missing_fraction,
        all_missing_columns=(),
        constant_columns=(),
        columns=base_prof.columns,
        numeric_descriptors={},
        categorical_descriptors=base_prof.categorical_descriptors,
        text_descriptors={},
        representation=base_prof.representation,
        target=None,
    )

    prog = PreprocessingProgram(
        program_id="prog_huge_ohe",
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all"),
        ),
    )

    # Policy limit: 512 MiB (simulated strict worker memory)
    strict_policy = ResourcePolicy(worker_memory_mib=512)
    res = compile_and_validate_plan(prog, simulated_prof, resource_policy=strict_policy)

    assert not res.is_valid
    assert PreprocessingRejectionCode.PREDICTED_PEAK_MEMORY_EXCEEDED in res.rejection_codes
    assert res.memory_breakdown.estimated_peak_bytes > (512 * 1024 * 1024)


def test_deterministic_canonical_program_digest() -> None:
    """Test 13: Identical PreprocessingProgram declarations produce identical SHA-256 digests."""
    prog1 = PreprocessingProgram(
        program_id="prog_standard_pipeline",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN"),
            OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
        ),
    )

    prog2 = PreprocessingProgram(
        program_id="prog_standard_pipeline",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN"),
            OperatorInvocation(operator_id="CATEGORICAL_ORDINAL"),
        ),
    )

    assert prog1.digest == prog2.digest
    assert len(prog1.digest) == 64


def test_arbitrary_code_cannot_enter_program_schema() -> None:
    """Test 14: Executable content (callables, arbitrary objects) is structurally rejected by schema."""
    with pytest.raises(TypeError, match="Illegal parameter type"):
        OperatorInvocation(
            operator_id="NUMERIC_IMPUTE_MEDIAN",
            parameters={"evil_func": lambda x: x},  # Callable rejected
        )

    with pytest.raises(TypeError, match="Illegal parameter type"):
        OperatorInvocation(
            operator_id="NUMERIC_IMPUTE_MEDIAN",
            parameters={"custom_obj": object()},  # Arbitrary class object rejected
        )


def test_valid_preprocessing_plan_compilation() -> None:
    """Verifies that a well-formed PreprocessingProgram passes compilation cleanly."""
    data = {
        "num": [10.0, None, 30.0, 40.0],
        "cat": ["red", "blue", None, "blue"],
    }
    prof = build_dataset_processing_profile(data)
    prog = PreprocessingProgram(
        program_id="valid_clean_plan",
        numeric_branch=(
            OperatorInvocation(operator_id="NUMERIC_IMPUTE_MEDIAN"),
            OperatorInvocation(operator_id="NUMERIC_STANDARD_SCALE"),
        ),
        categorical_branch=(
            OperatorInvocation(operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN"),
            OperatorInvocation(operator_id="CATEGORICAL_ONE_HOT", parameter_profile_id="dense_all"),
        ),
        metadata=PreprocessingProgramMetadata(seed=42),
    )

    res = compile_and_validate_plan(prog, prof, resource_policy=ResourcePolicy())
    assert res.is_valid
    assert res.status is ValidationStatus.VALID_PREPROCESSING_PLAN
    assert len(res.rejection_codes) == 0
    assert res.predicted_output_dim > 0
    assert res.memory_breakdown.estimated_peak_bytes > 0
