"""Non-confirmatory regressions for successor feature identities and prompts."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from backend.automl.v6.feature_identity import (
    FeatureIdentityMap,
    build_feature_identity_map,
)
from backend.automl.v6.feature_programs import parse_feature_program
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.materialization import DatasetExecutionMaterializationManifest
from backend.automl.v6.successor_context_projection import (
    FORENSIC_CONTINUITY_CLASSIFICATION,
    build_development_projection,
    build_initial_arm3_prompt,
)
from backend.automl.v6.tier_c_campaign import count_prompt_tokens


ROOT = Path(__file__).resolve().parents[2]
MATERIALIZATIONS = ROOT / "backend/outputs/successor_preparation/materializations"


def _mapping(task_id: int) -> tuple[DatasetExecutionMaterializationManifest, FeatureIdentityMap]:
    manifest = DatasetExecutionMaterializationManifest.load(MATERIALIZATIONS / f"task_{task_id}_manifest.json")
    mapping = build_feature_identity_map(
        task_id=task_id,
        scientific_source_digest=manifest.source_physical_dataset_sha256,
        task_manifest_digest=manifest.task_manifest_digest,
        raw_feature_names=manifest.exact_ordered_feature_names,
        storage_feature_names=manifest.clean_feature_names,
        target_name=manifest.target_column,
    )
    return manifest, mapping


def test_n58_feature_identities_have_no_ambiguous_display_or_storage_names() -> None:
    inventory = json.loads((ROOT / "backend/outputs/successor_preparation/n58_materialization_inventory_v1.json").read_text())
    assert len(inventory["roster_order"]) == 58
    for task_id in inventory["roster_order"]:
        manifest, mapping = _mapping(task_id)
        assert len(mapping.features) == manifest.column_count
        assert FeatureIdentityMap.from_dict(mapping.to_dict()).digest == mapping.digest
        assert len(mapping.display_to_execution) == len(mapping.features)
        assert len(mapping.execution_to_storage) == len(mapping.features)


def test_task359994_display_prompt_matches_forensic_measurement() -> None:
    manifest, mapping = _mapping(359994)
    assert tuple(f.source_feature_name for f in mapping.features[-2:]) == ("X", "Y")
    assert tuple(f.prompt_display_name for f in mapping.features[-2:]) == ("X", "Y")
    assert tuple(f.sanitized_storage_name for f in mapping.features[-2:]) == ("f__X_", "f__Y_")
    prompt = build_initial_arm3_prompt(
        identities=mapping, manifest=manifest, class_vocabulary=("No", "Yes")
    )
    assert "f__X_" not in prompt and "f__Y_" not in prompt
    assert len(prompt.encode("utf-8")) == 4403
    assert count_prompt_tokens(prompt) == 1189
    assert FORENSIC_CONTINUITY_CLASSIFICATION == "STRONG_FORENSIC_SUPPORT_NOT_CRYPTOGRAPHIC_PROOF"


def test_display_reference_is_canonicalized_before_program_parsing() -> None:
    _, mapping = _mapping(359994)
    raw = {
        "program_id": "candidate_one",
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["X", "Y"],
        "nodes": [{
            "node_id": "ratio",
            "operator_id": "SAFE_DIVIDE",
            "input_refs": ["column:X", "column:Y"],
            "output_type": "NUMERIC",
            "parameters": {},
        }],
        "output_node_id": "ratio",
        "rationale": "synthetic test",
        "parent_proposal_id": None,
    }
    parsed = parse_feature_program(mapping.resolve_program_payload(raw), origin=Origin.MODEL_AUTHORED)
    assert parsed.input_columns == ("feature_000007", "feature_000008")
    assert parsed.nodes[0].input_refs == ("column:feature_000007", "column:feature_000008")
    with pytest.raises(ValueError, match="unknown prompt display"):
        mapping.resolve_program_payload({**raw, "input_columns": ["f__X_", "Y"]})
    with pytest.raises(ValueError, match="unknown prompt display"):
        mapping.resolve_program_payload({**raw, "nodes": [{**raw["nodes"][0], "input_refs": ["column:f__X_", "column:Y"]}]})


def test_mapping_rejects_display_and_storage_collisions() -> None:
    _, mapping = _mapping(359994)
    repeated_display = replace(mapping.features[-1], source_feature_name="X", prompt_display_name="X")
    with pytest.raises(ValueError, match="prompt_display_name"):
        replace(mapping, features=(*mapping.features[:-1], repeated_display))
    repeated_storage = replace(mapping.features[-1], sanitized_storage_name="f__X_")
    with pytest.raises(ValueError, match="sanitized_storage_name"):
        replace(mapping, features=(*mapping.features[:-1], repeated_storage))


def test_successor_projection_has_new_identity_and_same_routing() -> None:
    projection = build_development_projection(ROOT)
    assert projection["schema_version"] == "vixana.v6.successor-context-projection/1.0"
    assert sum(t["routing"] == "MODEL_ADMISSIBLE" for t in projection["tasks"]) == 37
    assert sum(t["routing"] == "FALLBACK_MODEL_CONTEXT_BUDGET" for t in projection["tasks"]) == 21
    task = next(t for t in projection["tasks"] if t["task_id"] == 359994)
    assert task["prompt_payload_sha256"] == "da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135"
