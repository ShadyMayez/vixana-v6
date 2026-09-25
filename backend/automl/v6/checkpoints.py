"""Append-only checkpoint evidence for the isolated V6 coordinator."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from .canonical import canonical_digest, to_primitive
from .contracts import AgentAvailability, CompletionState, EvaluationScope
from .manifest import write_json_exclusive


CHECKPOINT_SCHEMA_VERSION = "vixana.v6.checkpoint/1.0"


class CoordinatorStage(str, Enum):
    INTAKE = "INTAKE"
    MANIFEST_COMMITTED = "MANIFEST_COMMITTED"
    SCRIPTED_SEARCH_COMPLETE = "SCRIPTED_SEARCH_COMPLETE"
    CHECKPOINT_EXPORTED = "CHECKPOINT_EXPORTED"
    PREREGISTERED = "PREREGISTERED"
    PROMOTION_CONSUMED = "PROMOTION_CONSUMED"
    REFIT_LOCKED = "REFIT_LOCKED"
    ARTIFACT_FROZEN = "ARTIFACT_FROZEN"
    TERMINAL_CONSUMED = "TERMINAL_CONSUMED"
    FINALIZED = "FINALIZED"
    FAILED = "FAILED"


@dataclass(frozen=True, slots=True)
class RunCheckpoint:
    run_id: str
    sequence: int
    stage: CoordinatorStage
    completion_state: CompletionState
    evidence_scope: EvaluationScope
    agent_availability: AgentAvailability
    manifest_digest: str
    learner_ids: tuple[str, ...] = ()
    omitted_work: tuple[str, ...] = ()
    schema_version: str = CHECKPOINT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("checkpoint sequence must be non-negative")
        if len(self.manifest_digest) != 64:
            raise ValueError("checkpoint requires a manifest SHA-256 identity")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["checkpoint_digest"] = self.digest
        return payload


class CheckpointStore:
    def __init__(self, run_directory: Path) -> None:
        self._directory = run_directory / "checkpoints"

    def append(self, checkpoint: RunCheckpoint) -> Path:
        filename = f"{checkpoint.sequence:04d}_{checkpoint.stage.value.lower()}.json"
        path = self._directory / filename
        write_json_exclusive(path, checkpoint.to_dict())
        return path
