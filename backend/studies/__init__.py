"""Typed study manifests and explicit source validation."""

from .study_spec import (
    DuplicateStudyId,
    IncompleteStudySpec,
    SourceValidationError,
    StudyIdMismatch,
    StudySpec,
    StudySpecError,
    UnknownNormalization,
    UnknownStudy,
    UnknownTaskType,
    apply_target_normalization,
    available_studies,
    load_study_spec,
    validate_study_source,
)

__all__ = (
    "DuplicateStudyId",
    "IncompleteStudySpec",
    "SourceValidationError",
    "StudyIdMismatch",
    "StudySpec",
    "StudySpecError",
    "UnknownNormalization",
    "UnknownStudy",
    "UnknownTaskType",
    "apply_target_normalization",
    "available_studies",
    "load_study_spec",
    "validate_study_source",
)
