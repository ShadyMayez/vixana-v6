from __future__ import annotations

import pytest

from backend.automl.v6.gate5_artifacts import (
    ArtifactCompatibilityAdapter,
    IncompatibleArchitectureArtifact,
    require_artifact_compatibility,
)
from backend.automl.v6.gate5_types import ArchitectureArtifactIdentity


def _artifact(architecture="v6_pipeline", schema="vixana.v6.bundle/1.0"):
    return ArchitectureArtifactIdentity(
        architecture=architecture,
        artifact_type="model_bundle",
        artifact_schema_identity=schema,
        payload_digest="a" * 64,
        adapter_contract_version="1.0.0",
    )


def test_artifact_digest_binds_architecture_type_and_schema():
    base = _artifact()

    assert base.digest != _artifact(architecture="v5_pipeline").digest
    assert base.digest != _artifact(schema="vixana.v6.bundle/2.0").digest


def test_same_architecture_and_schema_loads_without_adapter():
    require_artifact_compatibility(
        _artifact(),
        expected_architecture="v6_pipeline",
        expected_type="model_bundle",
        expected_schema_identity="vixana.v6.bundle/1.0",
    )


def test_cross_version_load_fails_without_exact_adapter():
    with pytest.raises(IncompatibleArchitectureArtifact, match="explicit"):
        require_artifact_compatibility(
            _artifact(architecture="v5_pipeline", schema="vixana.v5.bundle/1.0"),
            expected_architecture="v6_pipeline",
            expected_type="model_bundle",
            expected_schema_identity="vixana.v6.bundle/1.0",
        )


def test_exact_compatibility_adapter_is_required():
    artifact = _artifact(architecture="v5_pipeline", schema="vixana.v5.bundle/1.0")
    adapter = ArtifactCompatibilityAdapter(
        adapter_id="v5-to-v6-bundle",
        source_architecture="v5_pipeline",
        source_schema_identity="vixana.v5.bundle/1.0",
        target_architecture="v6_pipeline",
        target_schema_identity="vixana.v6.bundle/1.0",
        contract_version="1.0.0",
    )

    require_artifact_compatibility(
        artifact,
        expected_architecture="v6_pipeline",
        expected_type="model_bundle",
        expected_schema_identity="vixana.v6.bundle/1.0",
        adapter=adapter,
    )
