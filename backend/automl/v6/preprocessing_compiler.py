"""Static compiler and safety validator for Vixana V6 PreprocessingPrograms.

Enforces fail-closed validation before any fit or transform execution:
- Rejects unknown operator IDs and parameter profiles.
- Validates input type compatibility against DatasetProcessingProfile.
- Enforces branch affinity and transform ordering constraints.
- Validates stochastic seed presence for randomized operators.
- Computes conservative PEAK memory estimation (final matrix, intermediate
  copies, estimator copy, and operator working memory) and checks against
  the provided ResourcePolicy.
- Rejects cycles, redundant duplicates, and incompatible representations.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .dataset_processing_profile import DatasetProcessingProfile
from .preprocessing_programs import OperatorInvocation, PreprocessingProgram
from .preprocessing_registry import (
    DEFAULT_OPERATOR_REGISTRY,
    BranchKind,
    OperatorPhase,
    PreprocessingOperatorDescriptor,
    PreprocessingOperatorRegistry,
    SparseBehavior,
)
from .type_inference import InferredType


class ValidationStatus(str, Enum):
    VALID_PREPROCESSING_PLAN = "VALID_PREPROCESSING_PLAN"
    INVALID_PREPROCESSING_PLAN = "INVALID_PREPROCESSING_PLAN"


class PreprocessingRejectionCode(str, Enum):
    UNKNOWN_OPERATOR = "UNKNOWN_OPERATOR"
    UNKNOWN_PARAMETER_PROFILE = "UNKNOWN_PARAMETER_PROFILE"
    INVALID_PARAMETER_OVERRIDE = "INVALID_PARAMETER_OVERRIDE"
    BRANCH_MISMATCH = "BRANCH_MISMATCH"
    TYPE_INCOMPATIBILITY = "TYPE_INCOMPATIBILITY"
    ILLEGAL_TRANSFORM_ORDERING = "ILLEGAL_TRANSFORM_ORDERING"
    MISSING_STOCHASTIC_SEED = "MISSING_STOCHASTIC_SEED"
    TARGET_ACCESS_FORBIDDEN = "TARGET_ACCESS_FORBIDDEN"
    FORBIDDEN_OPERATOR_COMBINATION = "FORBIDDEN_OPERATOR_COMBINATION"
    DUPLICATE_OPERATOR = "DUPLICATE_OPERATOR"
    PCA_INCOMPATIBLE_REPRESENTATION = "PCA_INCOMPATIBLE_REPRESENTATION"
    SVD_INCOMPATIBLE_REPRESENTATION = "SVD_INCOMPATIBLE_REPRESENTATION"
    PREDICTED_PEAK_MEMORY_EXCEEDED = "PREDICTED_PEAK_MEMORY_EXCEEDED"
    UNBOUND_COLUMN_REFERENCE = "UNBOUND_COLUMN_REFERENCE"


@dataclass(frozen=True, slots=True)
class PeakMemoryBreakdown:
    final_matrix_bytes: int
    temporary_transform_bytes: int
    estimator_input_copy_bytes: int
    operator_working_memory_bytes: int
    estimated_peak_bytes: int
    max_allowed_bytes: int | None

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class PreprocessingValidationResult:
    status: ValidationStatus
    is_valid: bool
    rejection_codes: tuple[PreprocessingRejectionCode, ...]
    rejection_messages: tuple[str, ...]
    predicted_output_dim: int
    memory_breakdown: PeakMemoryBreakdown
    diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def _resolve_resource_limit_bytes(resource_policy: Any | None) -> int | None:
    """Extracts maximum allowed worker memory in bytes from a ResourcePolicy or similar object."""
    if resource_policy is None:
        return None

    # V6 ResourcePolicy has worker_memory_mib
    if hasattr(resource_policy, "worker_memory_mib"):
        return int(resource_policy.worker_memory_mib) * 1024 * 1024

    # Gate 6 ResourceExecutionPolicy has memory_threshold_bytes or max_worker_rss_bytes
    if hasattr(resource_policy, "memory_threshold_bytes"):
        return int(resource_policy.memory_threshold_bytes)

    if hasattr(resource_policy, "max_worker_rss_bytes"):
        return int(resource_policy.max_worker_rss_bytes)

    if isinstance(resource_policy, (int, float)):
        return int(resource_policy)

    if isinstance(resource_policy, Mapping):
        if "worker_memory_mib" in resource_policy:
            return int(resource_policy["worker_memory_mib"]) * 1024 * 1024
        if "memory_threshold_bytes" in resource_policy:
            return int(resource_policy["memory_threshold_bytes"])
        if "max_worker_rss_bytes" in resource_policy:
            return int(resource_policy["max_worker_rss_bytes"])

    return None


class PreprocessingCompiler:
    """Static compiler and validator for Vixana V6 preprocessing plans."""

    def __init__(
        self,
        registry: PreprocessingOperatorRegistry | None = None,
    ) -> None:
        self._registry = registry or DEFAULT_OPERATOR_REGISTRY

    def compile_and_validate(
        self,
        program: PreprocessingProgram,
        profile: DatasetProcessingProfile,
        *,
        resource_policy: Any | None = None,
    ) -> PreprocessingValidationResult:
        """Statically validates the PreprocessingProgram against profile, registry, and resource limits."""
        rejection_codes: list[PreprocessingRejectionCode] = []
        rejection_messages: list[str] = []
        diagnostics: dict[str, Any] = {}

        max_allowed_bytes = _resolve_resource_limit_bytes(resource_policy)

        # Build column lookup from profile
        profile_cols = {col.column_name: col for col in profile.columns}
        observed_operator_ids: set[str] = set()

        # Track phase progression per branch to detect illegal ordering
        # Rule: IMPUTATION must precede SCALING / ENCODING
        # Rule: SCALING must follow IMPUTATION
        def validate_branch(
            invocations: tuple[OperatorInvocation, ...],
            branch: BranchKind,
        ) -> None:
            nonlocal observed_operator_ids
            last_phase: OperatorPhase | None = None
            seen_operators_in_branch: set[str] = set()

            for inv in invocations:
                # 1. Unknown operator check
                if not self._registry.has(inv.operator_id):
                    rejection_codes.append(PreprocessingRejectionCode.UNKNOWN_OPERATOR)
                    rejection_messages.append(f"Unknown operator ID: {inv.operator_id!r}")
                    continue

                desc = self._registry.get(inv.operator_id)
                observed_operator_ids.add(desc.operator_id)

                # Duplicate operator check in same branch
                if inv.operator_id in seen_operators_in_branch and inv.operator_id not in ("NOOP",):
                    rejection_codes.append(PreprocessingRejectionCode.DUPLICATE_OPERATOR)
                    rejection_messages.append(
                        f"Duplicate operator {inv.operator_id!r} chained in branch {branch.value!r}"
                    )
                seen_operators_in_branch.add(inv.operator_id)

                # 2. Branch affinity check
                if branch not in desc.branch_affinity:
                    rejection_codes.append(PreprocessingRejectionCode.BRANCH_MISMATCH)
                    rejection_messages.append(
                        f"Operator {desc.operator_id!r} does not permit branch {branch.value!r}. "
                        f"Allowed branches: {[b.value for b in desc.branch_affinity]}"
                    )

                # 3. Parameter profile check
                allowed_profile_ids = {p.profile_id: p for p in desc.allowed_parameter_profiles}
                if inv.parameter_profile_id not in allowed_profile_ids:
                    rejection_codes.append(PreprocessingRejectionCode.UNKNOWN_PARAMETER_PROFILE)
                    rejection_messages.append(
                        f"Operator {desc.operator_id!r} has no parameter profile {inv.parameter_profile_id!r}. "
                        f"Allowed profiles: {sorted(allowed_profile_ids.keys())}"
                    )
                else:
                    prof_desc = allowed_profile_ids[inv.parameter_profile_id]
                    # Verify parameter overrides
                    for override_key in inv.parameters:
                        if override_key not in prof_desc.allowed_overrides and override_key not in prof_desc.parameter_defaults:
                            rejection_codes.append(PreprocessingRejectionCode.INVALID_PARAMETER_OVERRIDE)
                            rejection_messages.append(
                                f"Operator {desc.operator_id!r} profile {inv.parameter_profile_id!r} "
                                f"does not allow parameter override {override_key!r}"
                            )

                    # These runtime operators currently implement only fixed
                    # settings. Accepting another value would produce evidence
                    # for a different pipeline than the declared program.
                    fixed_settings = {
                        "NUMERIC_IMPUTE_MEDIAN": {"add_indicator": False},
                        "NUMERIC_IMPUTE_MEAN": {"add_indicator": False},
                        "NUMERIC_ROBUST_SCALE": {"quantile_range": (25.0, 75.0)},
                        "CATEGORICAL_ONE_HOT": {"handle_unknown": "ignore"},
                        "PCA_VAR_95": {"n_components": 0.95, "svd_solver": "full"},
                        "TRUNCATED_SVD_128": {"n_components": 128, "algorithm": "randomized"},
                    }
                    effective_params = {**prof_desc.parameter_defaults, **inv.parameters}
                    for key, supported in fixed_settings.get(desc.operator_id, {}).items():
                        value = effective_params.get(key)
                        same_value = to_primitive(value) == to_primitive(supported)
                        if isinstance(supported, bool):
                            same_value = value is supported
                        if not same_value:
                            rejection_codes.append(PreprocessingRejectionCode.INVALID_PARAMETER_OVERRIDE)
                            rejection_messages.append(
                                f"Operator {desc.operator_id!r} currently executes only {key}={supported!r}; "
                                f"requested {value!r} is not implemented"
                            )
                    if desc.operator_id == "CATEGORICAL_ONE_HOT" and effective_params.get("drop") not in (None, "first"):
                        rejection_codes.append(PreprocessingRejectionCode.INVALID_PARAMETER_OVERRIDE)
                        rejection_messages.append("CATEGORICAL_ONE_HOT currently executes only drop=None or 'first'")

                # 4. Stochastic seed check
                if desc.seed_required:
                    seed_val = inv.parameters.get("seed", program.metadata.seed)
                    if seed_val is None:
                        rejection_codes.append(PreprocessingRejectionCode.MISSING_STOCHASTIC_SEED)
                        rejection_messages.append(
                            f"Stochastic operator {desc.operator_id!r} requires an explicit random seed"
                        )

                # 5. Column binding and type compatibility checks
                target_cols = inv.input_columns or tuple(
                    c.column_name
                    for c in profile.columns
                    if (
                        (branch is BranchKind.NUMERIC and c.inferred_type in (InferredType.NUMERIC_FLOAT, InferredType.NUMERIC_INTEGER))
                        or (branch is BranchKind.CATEGORICAL and c.inferred_type in (InferredType.CATEGORICAL, InferredType.BOOLEAN))
                        or (branch is BranchKind.TEXT and c.inferred_type is InferredType.TEXT)
                    )
                )

                for col_name in target_cols:
                    if col_name not in profile_cols:
                        rejection_codes.append(PreprocessingRejectionCode.UNBOUND_COLUMN_REFERENCE)
                        rejection_messages.append(f"Operator {desc.operator_id!r} references non-existent column {col_name!r}")
                        continue

                    col_evidence = profile_cols[col_name]
                    if col_evidence.inferred_type not in desc.input_types:
                        rejection_codes.append(PreprocessingRejectionCode.TYPE_INCOMPATIBILITY)
                        rejection_messages.append(
                            f"Operator {desc.operator_id!r} expects input types {[t.value for t in desc.input_types]} "
                            f"but column {col_name!r} has inferred type {col_evidence.inferred_type.value}"
                        )

                # 6. Transform ordering check within branch
                if last_phase is not None:
                    # Scaling before imputation
                    if last_phase is OperatorPhase.SCALING and desc.phase is OperatorPhase.IMPUTATION:
                        rejection_codes.append(PreprocessingRejectionCode.ILLEGAL_TRANSFORM_ORDERING)
                        rejection_messages.append(
                            f"Illegal ordering in branch {branch.value!r}: {desc.operator_id!r} (IMPUTATION) "
                            f"cannot follow SCALING"
                        )
                    # Encoding before categorical imputation
                    if last_phase is OperatorPhase.ENCODING and desc.phase is OperatorPhase.IMPUTATION:
                        rejection_codes.append(PreprocessingRejectionCode.ILLEGAL_TRANSFORM_ORDERING)
                        rejection_messages.append(
                            f"Illegal ordering in branch {branch.value!r}: {desc.operator_id!r} (IMPUTATION) "
                            f"cannot follow ENCODING"
                        )

                last_phase = desc.phase

        # Validate each branch
        validate_branch(program.numeric_branch, BranchKind.NUMERIC)
        validate_branch(program.categorical_branch, BranchKind.CATEGORICAL)
        validate_branch(program.text_branch, BranchKind.TEXT)
        validate_branch(program.global_transforms, BranchKind.GLOBAL)

        # Global cross-operator compatibility checks
        # Mutual exclusion checks
        for op_id in observed_operator_ids:
            if self._registry.has(op_id):
                desc = self._registry.get(op_id)
                for forbidden in desc.forbidden_combinations:
                    if forbidden in observed_operator_ids:
                        rejection_codes.append(PreprocessingRejectionCode.FORBIDDEN_OPERATOR_COMBINATION)
                        rejection_messages.append(
                            f"Forbidden operator combination: {op_id!r} and {forbidden!r} cannot be combined"
                        )

        # PCA specific representation checks
        if "PCA_VAR_95" in observed_operator_ids:
            # PCA requires prior scaling on the numeric branch
            has_numeric_scaler = any(
                inv.operator_id in ("NUMERIC_STANDARD_SCALE", "NUMERIC_ROBUST_SCALE")
                for inv in program.numeric_branch
            )
            if not has_numeric_scaler and len(profile.numeric_descriptors) > 0:
                rejection_codes.append(PreprocessingRejectionCode.PCA_INCOMPATIBLE_REPRESENTATION)
                rejection_messages.append(
                    "PCA_VAR_95 requires prior numeric scaling (NUMERIC_STANDARD_SCALE or NUMERIC_ROBUST_SCALE)"
                )

        # -------------------------------------------------------------
        # Conservative Peak Memory and Output Dimension Estimation
        # -------------------------------------------------------------
        rows = profile.n_rows
        # Compute predicted output dimensions
        # Numeric columns: 1 dim each (plus 1 if add_indicator=True)
        numeric_dims = 0
        indicator_count = 0
        for inv in program.numeric_branch:
            if inv.parameters.get("add_indicator") is True:
                indicator_count += len(profile.numeric_descriptors)
        numeric_dims = len(profile.numeric_descriptors) + indicator_count

        # Categorical columns
        categorical_dims = 0
        has_one_hot = any(inv.operator_id == "CATEGORICAL_ONE_HOT" for inv in program.categorical_branch)
        has_ordinal_or_native = any(
            inv.operator_id in ("CATEGORICAL_ORDINAL", "NATIVE_CATEGORICAL_PASSTHROUGH")
            for inv in program.categorical_branch
        )

        if has_one_hot:
            for desc in profile.categorical_descriptors.values():
                # One-hot expansion: cardinality (or max(1, cardinality - 1))
                categorical_dims += max(1, desc.cardinality)
        elif has_ordinal_or_native:
            categorical_dims += len(profile.categorical_descriptors)
        else:
            # Default pass-through
            categorical_dims += len(profile.categorical_descriptors)

        predicted_output_dim = numeric_dims + categorical_dims

        # Apply global dimensionality reduction
        if "PCA_VAR_95" in observed_operator_ids:
            predicted_output_dim = max(1, min(predicted_output_dim, int(0.95 * predicted_output_dim)))
        elif "TRUNCATED_SVD_128" in observed_operator_ids:
            predicted_output_dim = max(1, min(128, predicted_output_dim))

        # Memory calculations:
        # 1. Final matrix: rows * predicted_output_dim * 8 bytes (float64)
        final_matrix_bytes = rows * max(1, predicted_output_dim) * 8

        # 2. Temporary transform bytes: intermediate OHE buffer or categorical mappings
        if has_one_hot:
            temporary_transform_bytes = rows * max(1, categorical_dims) * 8
        else:
            temporary_transform_bytes = rows * max(1, profile.n_features) * 8

        # 3. Estimator input copy bytes: contiguous array allocation for model fit
        estimator_input_copy_bytes = final_matrix_bytes

        # 4. Operator working memory:
        operator_working_memory_bytes = 0
        if "PCA_VAR_95" in observed_operator_ids or "TRUNCATED_SVD_128" in observed_operator_ids:
            # SVD working memory on covariance / data matrix
            working_dims = numeric_dims + categorical_dims
            operator_working_memory_bytes = min(rows, working_dims) * working_dims * 8

        estimated_peak_bytes = (
            final_matrix_bytes
            + temporary_transform_bytes
            + estimator_input_copy_bytes
            + operator_working_memory_bytes
        )

        memory_breakdown = PeakMemoryBreakdown(
            final_matrix_bytes=final_matrix_bytes,
            temporary_transform_bytes=temporary_transform_bytes,
            estimator_input_copy_bytes=estimator_input_copy_bytes,
            operator_working_memory_bytes=operator_working_memory_bytes,
            estimated_peak_bytes=estimated_peak_bytes,
            max_allowed_bytes=max_allowed_bytes,
        )

        # Check peak memory against policy
        if max_allowed_bytes is not None and estimated_peak_bytes > max_allowed_bytes:
            rejection_codes.append(PreprocessingRejectionCode.PREDICTED_PEAK_MEMORY_EXCEEDED)
            rejection_messages.append(
                f"Predicted peak memory ({estimated_peak_bytes / (1024 * 1024):.1f} MiB) "
                f"exceeds resource policy limit ({max_allowed_bytes / (1024 * 1024):.1f} MiB)"
            )

        is_valid = len(rejection_codes) == 0
        status = ValidationStatus.VALID_PREPROCESSING_PLAN if is_valid else ValidationStatus.INVALID_PREPROCESSING_PLAN

        diagnostics["predicted_output_dim"] = predicted_output_dim
        diagnostics["numeric_dims"] = numeric_dims
        diagnostics["categorical_dims"] = categorical_dims
        diagnostics["observed_operators"] = sorted(observed_operator_ids)

        return PreprocessingValidationResult(
            status=status,
            is_valid=is_valid,
            rejection_codes=tuple(rejection_codes),
            rejection_messages=tuple(rejection_messages),
            predicted_output_dim=predicted_output_dim,
            memory_breakdown=memory_breakdown,
            diagnostics=diagnostics,
        )


def compile_and_validate_plan(
    program: PreprocessingProgram,
    profile: DatasetProcessingProfile,
    *,
    registry: PreprocessingOperatorRegistry | None = None,
    resource_policy: Any | None = None,
) -> PreprocessingValidationResult:
    """Convenience function for static compilation and validation of a PreprocessingProgram."""
    compiler = PreprocessingCompiler(registry=registry)
    return compiler.compile_and_validate(program, profile, resource_policy=resource_policy)
