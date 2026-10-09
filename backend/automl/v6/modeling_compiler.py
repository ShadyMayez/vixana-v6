"""Static safety validator and compatibility compiler for Vixana V6 Modeling Programs."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .contracts import TaskSpec, TaskType
from .modeling_programs import (
    HyperparameterValidationError,
    ModelingProgram,
)
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityDescriptor,
    LearnerCapabilityRegistry,
)
from .preprocessing_compiler import _resolve_resource_limit_bytes


COMPILER_SCHEMA_VERSION = "vixana.v6.modeling-compiler/1.0"


class ModelingCompilationStatus(str, Enum):
    VALID = "VALID"
    REJECTED = "REJECTED"


class ModelingCompilationRejectionReason(str, Enum):
    UNKNOWN_LEARNER = "UNKNOWN_LEARNER"
    LEARNER_UNAVAILABLE = "LEARNER_UNAVAILABLE"
    LEARNER_STUB = "LEARNER_STUB"
    UNSUPPORTED_TASK = "UNSUPPORTED_TASK"
    TARGET_TASK_MISMATCH = "TARGET_TASK_MISMATCH"
    PREPROCESSING_DIGEST_MISMATCH = "PREPROCESSING_DIGEST_MISMATCH"
    SPARSE_INCOMPATIBLE = "SPARSE_INCOMPATIBLE"
    DENSE_INCOMPATIBLE = "DENSE_INCOMPATIBLE"
    NATIVE_CATEGORICAL_INCOMPATIBLE = "NATIVE_CATEGORICAL_INCOMPATIBLE"
    PROBABILITY_UNSUPPORTED = "PROBABILITY_UNSUPPORTED"
    UNKNOWN_HYPERPARAMETER = "UNKNOWN_HYPERPARAMETER"
    INVALID_HYPERPARAMETER_TYPE = "INVALID_HYPERPARAMETER_TYPE"
    HYPERPARAMETER_OUT_OF_BOUNDS = "HYPERPARAMETER_OUT_OF_BOUNDS"
    HYPERPARAMETER_NON_FINITE = "HYPERPARAMETER_NON_FINITE"
    MISSING_DETERMINISTIC_SEED = "MISSING_DETERMINISTIC_SEED"
    FEATURE_DIMENSIONALITY_ZERO = "FEATURE_DIMENSIONALITY_ZERO"
    MEMORY_BUDGET_EXCEEDED = "MEMORY_BUDGET_EXCEEDED"
    THREAD_POLICY_UNSUPPORTED = "THREAD_POLICY_UNSUPPORTED"
    INVALID_PARAMETER_COMBINATION = "INVALID_PARAMETER_COMBINATION"
    SCHEMA_VIOLATION = "SCHEMA_VIOLATION"


@dataclass(frozen=True, slots=True)
class ModelingCompilationIssue:
    """Individual issue recorded during modeling program compilation."""

    code: ModelingCompilationRejectionReason
    message: str
    parameter_name: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "message": self.message,
            "parameter_name": self.parameter_name,
            "details": self.details,
        }


@dataclass(frozen=True, slots=True)
class ModelingCompilationResult:
    """Complete outcome of static modeling program compilation and capability verification."""

    program_digest: str
    status: ModelingCompilationStatus
    admitted: bool
    rejection_codes: tuple[ModelingCompilationRejectionReason, ...]
    rejection_reasons: tuple[str, ...]
    issues: tuple[ModelingCompilationIssue, ...]
    estimated_peak_memory_bytes: int
    diagnostics: dict[str, Any] = field(default_factory=dict)
    schema_version: str = COMPILER_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "program_digest": self.program_digest,
            "status": self.status.value,
            "admitted": self.admitted,
            "rejection_codes": [c.value for c in self.rejection_codes],
            "rejection_reasons": list(self.rejection_reasons),
            "issues": [i.to_dict() for i in self.issues],
            "estimated_peak_memory_bytes": self.estimated_peak_memory_bytes,
            "diagnostics": self.diagnostics,
            "schema_version": self.schema_version,
        }

    @property
    def digest(self) -> str:
        """Deterministic digest of compilation result, strictly omitting execution timestamps."""
        d = {
            "program_digest": self.program_digest,
            "status": self.status.value,
            "admitted": self.admitted,
            "rejection_codes": [c.value for c in self.rejection_codes],
            "rejection_reasons": list(self.rejection_reasons),
            "estimated_peak_memory_bytes": self.estimated_peak_memory_bytes,
            "schema_version": self.schema_version,
        }
        return canonical_digest(d)


class ModelingCompatibilityCompiler:
    """Fail-closed static compiler validating ModelingPrograms against feature views, learners, and resources."""

    def __init__(
        self,
        registry: LearnerCapabilityRegistry | None = None,
    ) -> None:
        self._registry = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY

    def compile_and_validate(
        self,
        program: ModelingProgram,
        feature_view: Any,
        task_spec: TaskSpec,
        resource_policy: Any | None = None,
        expected_preprocessing_digest: str | None = None,
    ) -> ModelingCompilationResult:
        """Statically verifies a ModelingProgram against capabilities and resource limits."""
        issues: list[ModelingCompilationIssue] = []

        # 1. Preprocessing Digest Binding Verification
        if expected_preprocessing_digest is not None:
            if program.preprocessing_program_digest != expected_preprocessing_digest:
                issues.append(
                    ModelingCompilationIssue(
                        code=ModelingCompilationRejectionReason.PREPROCESSING_DIGEST_MISMATCH,
                        message=(
                            f"Program bound preprocessing digest {program.preprocessing_program_digest!r} "
                            f"does not match expected survivor digest {expected_preprocessing_digest!r}"
                        ),
                        details={
                            "program_digest": program.preprocessing_program_digest,
                            "expected_digest": expected_preprocessing_digest,
                        },
                    )
                )

        view_program_digest = getattr(feature_view, "program_digest", None)
        if view_program_digest is not None and view_program_digest != program.preprocessing_program_digest:
            issues.append(
                ModelingCompilationIssue(
                    code=ModelingCompilationRejectionReason.PREPROCESSING_DIGEST_MISMATCH,
                    message=(
                        f"Program bound preprocessing digest {program.preprocessing_program_digest!r} "
                        f"does not match MaterializedFeatureView source digest {view_program_digest!r}"
                    ),
                    details={
                        "program_digest": program.preprocessing_program_digest,
                        "view_digest": view_program_digest,
                    },
                )
            )

        # 2. Learner Existence & Availability
        learner_desc: LearnerCapabilityDescriptor | None = None
        try:
            learner_desc = self._registry.get(program.learner_id)
        except KeyError:
            issues.append(
                ModelingCompilationIssue(
                    code=ModelingCompilationRejectionReason.UNKNOWN_LEARNER,
                    message=f"Unknown learner_id: {program.learner_id!r}",
                    details={"learner_id": program.learner_id},
                )
            )

        if learner_desc is not None:
            if learner_desc.availability_status == LearnerAvailabilityStatus.STUB:
                issues.append(
                    ModelingCompilationIssue(
                        code=ModelingCompilationRejectionReason.LEARNER_STUB,
                        message=(
                            f"Learner {program.learner_id!r} is registered as a STUB and has no "
                            f"production adapter in V6"
                        ),
                        details={"learner_id": program.learner_id},
                    )
                )
            elif learner_desc.availability_status in (
                LearnerAvailabilityStatus.UNAVAILABLE,
                LearnerAvailabilityStatus.OPTIONAL_DEPENDENCY,
            ):
                issues.append(
                    ModelingCompilationIssue(
                        code=ModelingCompilationRejectionReason.LEARNER_UNAVAILABLE,
                        message=(
                            f"Learner {program.learner_id!r} is unavailable in current runtime: "
                            f"{learner_desc.availability_status.value}"
                        ),
                        details={"learner_id": program.learner_id},
                    )
                )

        # 3. Task & Target Compatibility
        if learner_desc is not None:
            if not learner_desc.is_compatible_task(task_spec.task_type):
                issues.append(
                    ModelingCompilationIssue(
                        code=ModelingCompilationRejectionReason.UNSUPPORTED_TASK,
                        message=(
                            f"Learner {program.learner_id!r} does not support task type "
                            f"{task_spec.task_type.value}. Supported: "
                            f"{[t.value for t in learner_desc.supported_task_types]}"
                        ),
                        details={"task_type": task_spec.task_type.value},
                    )
                )

        if program.task_type != task_spec.task_type:
            issues.append(
                ModelingCompilationIssue(
                    code=ModelingCompilationRejectionReason.TARGET_TASK_MISMATCH,
                    message=(
                        f"ModelingProgram declares task {program.task_type.value}, but TaskSpec "
                        f"requires {task_spec.task_type.value}"
                    ),
                    details={
                        "program_task_type": program.task_type.value,
                        "task_spec_task_type": task_spec.task_type.value,
                    },
                )
            )

        # 4. Feature View Dimensionality & Representation Compatibility (if feature_view is available)
        feature_count = getattr(feature_view, "feature_count", 0) if feature_view is not None else 0
        is_sparse = bool(getattr(feature_view, "is_sparse", False)) if feature_view is not None else False
        native_cat_indices = getattr(feature_view, "native_categorical_indices", ()) if feature_view is not None else ()

        if feature_view is not None:
            if feature_count <= 0:
                issues.append(
                    ModelingCompilationIssue(
                        code=ModelingCompilationRejectionReason.FEATURE_DIMENSIONALITY_ZERO,
                        message=f"MaterializedFeatureView contains zero features (feature_count={feature_count})",
                        details={"feature_count": feature_count},
                    )
                )

            is_sparse = bool(getattr(feature_view, "is_sparse", False))
            if learner_desc is not None:
                if is_sparse and not learner_desc.supports_sparse:
                    issues.append(
                        ModelingCompilationIssue(
                            code=ModelingCompilationRejectionReason.SPARSE_INCOMPATIBLE,
                            message=(
                                f"MaterializedFeatureView is sparse, but learner {program.learner_id!r} "
                                f"does not support sparse matrices"
                            ),
                            details={"learner_id": program.learner_id},
                        )
                    )
                if not is_sparse and not learner_desc.supports_dense:
                    issues.append(
                        ModelingCompilationIssue(
                            code=ModelingCompilationRejectionReason.DENSE_INCOMPATIBLE,
                            message=(
                                f"MaterializedFeatureView is dense, but learner {program.learner_id!r} "
                                f"does not support dense matrices"
                            ),
                            details={"learner_id": program.learner_id},
                        )
                    )

            native_cat_indices = getattr(feature_view, "native_categorical_indices", ())
            if native_cat_indices and len(native_cat_indices) > 0 and learner_desc is not None:
                if not learner_desc.supports_native_categorical:
                    issues.append(
                        ModelingCompilationIssue(
                            code=ModelingCompilationRejectionReason.NATIVE_CATEGORICAL_INCOMPATIBLE,
                            message=(
                                f"MaterializedFeatureView exposes native categoricals ({len(native_cat_indices)} columns), "
                                f"but learner {program.learner_id!r} does not support native categorical features"
                            ),
                            details={
                                "learner_id": program.learner_id,
                                "native_categorical_indices": list(native_cat_indices),
                            },
                        )
                    )

        # 5. Probability Requirement Verification
        prob_sensitive_metrics = {"roc_auc", "log_loss", "brier_score"}
        if task_spec.metric.metric_id in prob_sensitive_metrics and learner_desc is not None:
            if not learner_desc.probability_support:
                issues.append(
                    ModelingCompilationIssue(
                        code=ModelingCompilationRejectionReason.PROBABILITY_UNSUPPORTED,
                        message=(
                            f"Metric {task_spec.metric.metric_id!r} requires probability predictions, "
                            f"but learner {program.learner_id!r} does not support probability estimation"
                        ),
                        details={"metric_id": task_spec.metric.metric_id},
                    )
                )

        # 6. Hyperparameter Schema & Boundary Verification
        if learner_desc is not None:
            try:
                hp_space = self._registry.get_hyperparameter_space(program.learner_id)
                for param_name, param_val in program.hyperparameters.items():
                    param_desc = hp_space.get_parameter(param_name)
                    if param_desc is None:
                        issues.append(
                            ModelingCompilationIssue(
                                code=ModelingCompilationRejectionReason.UNKNOWN_HYPERPARAMETER,
                                message=(
                                    f"Unknown hyperparameter {param_name!r} for learner {program.learner_id!r}. "
                                    f"Declared parameters: {hp_space.parameter_names}"
                                ),
                                parameter_name=param_name,
                                details={"param_name": param_name},
                            )
                        )
                    else:
                        try:
                            param_desc.validate(param_val)
                        except HyperparameterValidationError as exc:
                            msg = str(exc)
                            if "NaN or Inf" in msg:
                                code = ModelingCompilationRejectionReason.HYPERPARAMETER_NON_FINITE
                            elif "expected" in msg:
                                code = ModelingCompilationRejectionReason.INVALID_HYPERPARAMETER_TYPE
                            elif "out of bounds" in msg or "not in allowed" in msg:
                                code = ModelingCompilationRejectionReason.HYPERPARAMETER_OUT_OF_BOUNDS
                            else:
                                code = ModelingCompilationRejectionReason.HYPERPARAMETER_OUT_OF_BOUNDS

                            issues.append(
                                ModelingCompilationIssue(
                                    code=code,
                                    message=msg,
                                    parameter_name=param_name,
                                    details={"param_name": param_name, "value": param_val},
                                )
                            )
            except KeyError:
                pass

        # 7. Deterministic Seed Verification
        if program.seed is None or program.seed < 0:
            issues.append(
                ModelingCompilationIssue(
                    code=ModelingCompilationRejectionReason.MISSING_DETERMINISTIC_SEED,
                    message=f"ModelingProgram must declare non-negative deterministic seed, got: {program.seed}",
                    details={"seed": program.seed},
                )
            )

        # 8. Resource & Memory Admission
        multiplier = learner_desc.resource_profile.memory_multiplier if learner_desc else 3.0
        raw_mem = getattr(feature_view, "actual_memory_bytes", None) or getattr(feature_view, "estimated_memory_bytes", None)
        if raw_mem is None or raw_mem <= 0:
            row_count = getattr(feature_view, "row_count", 100)
            feat_cnt = getattr(feature_view, "feature_count", 10)
            raw_mem = row_count * max(1, feat_cnt) * 8

        estimated_peak = int(raw_mem * multiplier)
        limit = _resolve_resource_limit_bytes(resource_policy)
        if limit is not None and estimated_peak > limit:
            issues.append(
                ModelingCompilationIssue(
                    code=ModelingCompilationRejectionReason.MEMORY_BUDGET_EXCEEDED,
                    message=(
                        f"Estimated peak learner memory ({estimated_peak} bytes) exceeds "
                        f"resource policy limit ({limit} bytes)"
                    ),
                    details={"estimated_peak_bytes": estimated_peak, "limit_bytes": limit},
                )
            )

        # Compile final outcome
        is_admitted = len(issues) == 0
        status = ModelingCompilationStatus.VALID if is_admitted else ModelingCompilationStatus.REJECTED
        rejection_codes = tuple(i.code for i in issues)
        rejection_reasons = tuple(i.message for i in issues)

        return ModelingCompilationResult(
            program_digest=program.canonical_digest,
            status=status,
            admitted=is_admitted,
            rejection_codes=rejection_codes,
            rejection_reasons=rejection_reasons,
            issues=tuple(issues),
            estimated_peak_memory_bytes=estimated_peak,
            diagnostics={
                "learner_id": program.learner_id,
                "feature_count": feature_count,
                "is_sparse": is_sparse,
                "has_native_categoricals": bool(native_cat_indices),
                "issue_count": len(issues),
            },
        )
