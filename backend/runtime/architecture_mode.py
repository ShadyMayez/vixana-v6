from __future__ import annotations

import logging
import os
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping

logger = logging.getLogger(__name__)


class ArchitectureMode(str, Enum):
    HYBRID_V3 = "hybrid_v3"
    LEGACY_LINEAR = "legacy_linear"
    BRAIN_V2_EXECUTOR = "brain_v2_executor"
    V4_PIPELINE = "v4_pipeline"
    V5_PIPELINE = "v5_pipeline"
    V6_PIPELINE = "v6_pipeline"


class UngovernedModeRefused(Exception):
    """Raised when a retired architecture mode is selected without an explicit opt-in."""

    def __init__(self, mode: str) -> None:
        super().__init__(
            f"Architecture mode {mode!r} is refused because VIXANA_ALLOW_UNGOVERNED is unset or disabled."
        )


class UnsupportedArchitectureModeRefused(Exception):
    """Raised when architecture dispatch cannot match a resolved mode."""

    def __init__(self, mode: str) -> None:
        super().__init__(f"Architecture mode {mode!r} is not supported by the dispatcher.")


def refuse_if_ungoverned(mode: str) -> None:
    """Require explicit, call-time opt-in before entering a retired architecture."""

    enabled = os.environ.get("VIXANA_ALLOW_UNGOVERNED", "").strip().lower()
    if enabled not in {"1", "true", "yes"}:
        raise UngovernedModeRefused(mode)


@dataclass(frozen=True)
class ArchitectureModeResolution:
    architecture_mode: str
    architecture_version: str = "v5_pipeline"
    hybrid_v3_active: bool = False
    legacy_linear_active: bool = False
    brain_v2_executor_active: bool = False
    v4_pipeline_active: bool = False
    v5_pipeline_active: bool = True
    v6_pipeline_active: bool = False
    resolution_source: str = "fallback"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve_architecture_mode(
    explicit_mode: str | None = None,
    *,
    request_values: Mapping[str, Any] | None = None,
    config: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> ArchitectureModeResolution:
    """Resolve the architecture mode in request > env > config > default order."""

    warnings: list[str] = []
    env_values = env or os.environ
    config_values = dict(config or {})
    request_mode = _first_request_mode(request_values)
    candidates: list[tuple[str, Any]] = [
        ("explicit_request", explicit_mode),
        ("request", request_mode),
        ("environment", env_values.get("VIXANA_ARCHITECTURE_MODE")),
        ("config", _config_default(config_values)),
        ("fallback", ArchitectureMode.V5_PIPELINE.value),
    ]
    for source, raw_mode in candidates:
        if raw_mode is None or str(raw_mode).strip() == "":
            continue
        normalized = _normalize_mode(raw_mode)
        if normalized is not None:
            return _build_resolution(normalized, source, warnings)
        if source in {"explicit_request", "request"}:
            raise UnsupportedArchitectureModeRefused(str(raw_mode))
        warnings.append(f"Ignored invalid architecture mode from {source}: {raw_mode!r}")
    return _build_resolution(ArchitectureMode.V5_PIPELINE, "fallback", warnings)


def is_hybrid_v3(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> bool:
    return _mode_value(value) == ArchitectureMode.HYBRID_V3.value


def is_legacy_linear(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> bool:
    return _mode_value(value) == ArchitectureMode.LEGACY_LINEAR.value


def is_brain_v2_executor(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> bool:
    return _mode_value(value) == ArchitectureMode.BRAIN_V2_EXECUTOR.value


def is_v4_pipeline(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> bool:
    return _mode_value(value) == ArchitectureMode.V4_PIPELINE.value


def is_v5_pipeline(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> bool:
    return _mode_value(value) == ArchitectureMode.V5_PIPELINE.value


def is_v6_pipeline(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> bool:
    return _mode_value(value) == ArchitectureMode.V6_PIPELINE.value


def _build_resolution(mode: ArchitectureMode, source: str, warnings: list[str]) -> ArchitectureModeResolution:
    if mode is ArchitectureMode.V4_PIPELINE:
        logger.warning("[ArchitectureMode] Executing run with legacy V4 Classical Pipeline (resolution source: %s).", source)
    return ArchitectureModeResolution(
        architecture_mode=mode.value,
        architecture_version=(
            "v6.0.0" if mode is ArchitectureMode.V6_PIPELINE
            else "v5_pipeline" if mode is ArchitectureMode.V5_PIPELINE
            else "v4_pipeline" if mode is ArchitectureMode.V4_PIPELINE
            else "hybrid_v3"
        ),
        hybrid_v3_active=mode is ArchitectureMode.HYBRID_V3,
        legacy_linear_active=mode is ArchitectureMode.LEGACY_LINEAR,
        brain_v2_executor_active=mode is ArchitectureMode.BRAIN_V2_EXECUTOR,
        v4_pipeline_active=mode is ArchitectureMode.V4_PIPELINE,
        v5_pipeline_active=mode is ArchitectureMode.V5_PIPELINE,
        v6_pipeline_active=mode is ArchitectureMode.V6_PIPELINE,
        resolution_source=source,
        warnings=list(warnings),
    )


def _first_request_mode(request_values: Mapping[str, Any] | None) -> str | None:
    if not request_values:
        return None
    for key in ("architecture_mode", "architectureMode", "vixana_architecture_mode"):
        value = request_values.get(key)
        if value is not None and str(value).strip():
            return str(value)
    return None


def _config_default(config: Mapping[str, Any]) -> str | None:
    architecture = config.get("architecture")
    if isinstance(architecture, Mapping):
        value = architecture.get("default_mode") or architecture.get("mode")
        if value:
            return str(value)
    value = config.get("architecture_mode") or config.get("default_architecture_mode")
    return str(value) if value else None


def _normalize_mode(value: Any) -> ArchitectureMode | None:
    raw = str(value).strip().lower().replace("-", "_")
    aliases = {
        "hybrid": ArchitectureMode.HYBRID_V3,
        "hybrid_v3": ArchitectureMode.HYBRID_V3,
        "v3": ArchitectureMode.HYBRID_V3,
        "legacy": ArchitectureMode.LEGACY_LINEAR,
        "legacy_linear": ArchitectureMode.LEGACY_LINEAR,
        "linear": ArchitectureMode.LEGACY_LINEAR,
        "v1": ArchitectureMode.LEGACY_LINEAR,
        "brain_v2": ArchitectureMode.BRAIN_V2_EXECUTOR,
        "brain_v2_executor": ArchitectureMode.BRAIN_V2_EXECUTOR,
        "executor": ArchitectureMode.BRAIN_V2_EXECUTOR,
        "v2": ArchitectureMode.BRAIN_V2_EXECUTOR,
        "v4": ArchitectureMode.V4_PIPELINE,
        "v4_pipeline": ArchitectureMode.V4_PIPELINE,
        "pipeline_v4": ArchitectureMode.V4_PIPELINE,
        "v5": ArchitectureMode.V5_PIPELINE,
        "v5_pipeline": ArchitectureMode.V5_PIPELINE,
        "pipeline_v5": ArchitectureMode.V5_PIPELINE,
        "v6": ArchitectureMode.V6_PIPELINE,
        "v6_pipeline": ArchitectureMode.V6_PIPELINE,
        "pipeline_v6": ArchitectureMode.V6_PIPELINE,
    }
    return aliases.get(raw)


def _mode_value(value: ArchitectureModeResolution | ArchitectureMode | str | None) -> str:
    if isinstance(value, ArchitectureModeResolution):
        return value.architecture_mode
    if isinstance(value, ArchitectureMode):
        return value.value
    return str(value or "").strip().lower().replace("-", "_")
