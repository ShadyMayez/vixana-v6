"""Typed, declarative PreprocessingProgram representation for Vixana V6.

Strictly structured to ensure executable content is impossible by schema construction:
- No callable/lambda objects.
- No raw string code or AST nodes.
- References registered operator IDs and parameter profiles only.
- Parameter values are restricted to bounded primitive types.
- Provides canonical SHA-256 identity computation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .preprocessing_registry import BranchKind


PROGRAM_SCHEMA_VERSION = "vixana.v6.preprocessing-program/1.0"
_VALID_IDENTIFIER = re.compile(r"^[a-zA-Z0-9_\-\.]{1,128}$")

_ALLOWED_PARAM_TYPES = (int, float, str, bool, tuple, list, type(None))


def _validate_primitive_value(val: Any) -> None:
    """Enforces that parameter values are strictly bounded primitives."""
    if not isinstance(val, _ALLOWED_PARAM_TYPES):
        raise TypeError(
            f"Illegal parameter type: {type(val).__name__}. Only bounded primitives "
            f"(int, float, str, bool, tuple/list of primitives) are permitted in PreprocessingProgram."
        )
    if isinstance(val, (tuple, list)):
        for item in val:
            if not isinstance(item, (int, float, str, bool)):
                raise TypeError(f"Nested collection element must be primitive, got {type(item).__name__}")


@dataclass(frozen=True, slots=True)
class OperatorInvocation:
    operator_id: str
    parameter_profile_id: str = "default"
    parameters: dict[str, Any] = field(default_factory=dict)
    input_columns: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not _VALID_IDENTIFIER.match(self.operator_id):
            raise ValueError(f"Invalid operator_id format: {self.operator_id!r}")
        if not _VALID_IDENTIFIER.match(self.parameter_profile_id):
            raise ValueError(f"Invalid parameter_profile_id format: {self.parameter_profile_id!r}")
        # Enforce structural type safety on parameter values
        for key, val in self.parameters.items():
            if not _VALID_IDENTIFIER.match(str(key)):
                raise ValueError(f"Invalid parameter key format: {key!r}")
            _validate_primitive_value(val)
        for col in self.input_columns:
            if not str(col).strip():
                raise ValueError("input_column identity must be non-empty string")

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class BranchProgram:
    branch: BranchKind
    operators: tuple[OperatorInvocation, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class PreprocessingProgramMetadata:
    program_version: str = "1.0.0"
    profile_digest: str = ""
    description: str = ""
    seed: int | None = None
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


@dataclass(frozen=True, slots=True)
class PreprocessingProgram:
    program_id: str
    numeric_branch: tuple[OperatorInvocation, ...] = ()
    categorical_branch: tuple[OperatorInvocation, ...] = ()
    text_branch: tuple[OperatorInvocation, ...] = ()
    global_transforms: tuple[OperatorInvocation, ...] = ()
    metadata: PreprocessingProgramMetadata = field(default_factory=PreprocessingProgramMetadata)
    schema_version: str = PROGRAM_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not _VALID_IDENTIFIER.match(self.program_id):
            raise ValueError(f"Invalid program_id format: {self.program_id!r}")

    @property
    def branches(self) -> dict[str, tuple[OperatorInvocation, ...]]:
        return {
            BranchKind.NUMERIC.value: self.numeric_branch,
            BranchKind.CATEGORICAL.value: self.categorical_branch,
            BranchKind.TEXT.value: self.text_branch,
        }

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def canonical_digest(self) -> str:
        return self.digest

    @property
    def invocations(self) -> tuple[OperatorInvocation, ...]:
        return self.numeric_branch + self.categorical_branch + self.text_branch + self.global_transforms
