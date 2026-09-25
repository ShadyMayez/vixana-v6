"""Strict cross-version artifact admission for Gate 5."""

from __future__ import annotations

from dataclasses import dataclass

from .gate5_types import ArchitectureArtifactIdentity


class IncompatibleArchitectureArtifact(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ArtifactCompatibilityAdapter:
    adapter_id: str
    source_architecture: str
    source_schema_identity: str
    target_architecture: str
    target_schema_identity: str
    contract_version: str

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.adapter_id,
                self.source_architecture,
                self.source_schema_identity,
                self.target_architecture,
                self.target_schema_identity,
                self.contract_version,
            )
        ):
            raise ValueError("artifact compatibility adapter identity is incomplete")


def require_artifact_compatibility(
    artifact: ArchitectureArtifactIdentity,
    *,
    expected_architecture: str,
    expected_type: str,
    expected_schema_identity: str,
    adapter: ArtifactCompatibilityAdapter | None = None,
) -> None:
    if artifact.artifact_type != expected_type:
        raise IncompatibleArchitectureArtifact("artifact type differs from consumer")
    if (
        artifact.architecture == expected_architecture
        and artifact.artifact_schema_identity == expected_schema_identity
    ):
        return
    if adapter is None:
        raise IncompatibleArchitectureArtifact(
            "cross-version artifact loading requires an explicit compatibility adapter"
        )
    if (
        adapter.source_architecture != artifact.architecture
        or adapter.source_schema_identity != artifact.artifact_schema_identity
        or adapter.target_architecture != expected_architecture
        or adapter.target_schema_identity != expected_schema_identity
    ):
        raise IncompatibleArchitectureArtifact(
            "compatibility adapter does not match the exact artifact transition"
        )
