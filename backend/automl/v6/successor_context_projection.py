"""Development successor Arm3 prompt and precomputed context projection.

This module never sends a model request or opens protected evaluation rows.
Its output has a new identity and does not authenticate historical V4 prompts.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .agent_context import AgentColumnContext, AgentContextEnvelope, AgentPromptRenderer
from .canonical import canonical_digest
from .contracts import FeatureValueType, TaskType
from .feature_identity import FeatureIdentityMap, build_feature_identity_map
from .gate4_policies import AgentGenerationPolicy, FeatureGrammarPolicy
from .materialization import DatasetExecutionMaterializationManifest
from .tier_c_campaign import (
    PROMPT_CONTEXT_BUDGET_TOKENS,
    count_prompt_tokens,
    get_qwen_tokenizer_identity,
)


PROJECTION_SCHEMA = "vixana.v6.successor-context-projection/1.0"
PROMPT_BUILDER_SCHEMA = "vixana.v6.successor-arm3-prompt/1.0"
FORENSIC_CONTINUITY_CLASSIFICATION = "STRONG_FORENSIC_SUPPORT_NOT_CRYPTOGRAPHIC_PROOF"


def build_initial_arm3_prompt(
    *,
    identities: FeatureIdentityMap,
    manifest: DatasetExecutionMaterializationManifest,
    class_vocabulary: tuple[str, str],
) -> str:
    """Render the exact initial model-visible Arm3 payload using display names."""
    if tuple(f.sanitized_storage_name for f in identities.features) != manifest.clean_feature_names:
        raise ValueError("feature mapping differs from materialization storage columns")
    expected = build_feature_identity_map(
        task_id=identities.task_id,
        scientific_source_digest=manifest.source_physical_dataset_sha256,
        task_manifest_digest=manifest.task_manifest_digest,
        raw_feature_names=manifest.exact_ordered_feature_names,
        storage_feature_names=manifest.clean_feature_names,
        target_name=manifest.target_column,
    )
    if identities.digest != expected.digest:
        raise ValueError("feature mapping differs from source semantic names")
    display = [f.prompt_display_name for f in identities.features]
    numeric = [f.prompt_display_name for f, is_num in zip(identities.features, manifest.is_numeric_col) if is_num]
    envelope = AgentContextEnvelope(
        context_id=f"ctx_task{identities.task_id}",
        policy_digest=AgentGenerationPolicy().digest,
        feature_schema_digest=canonical_digest({"columns": list(manifest.clean_feature_names)}),
        task_type=TaskType.BINARY,
        metric_id="log_loss",
        target_name=manifest.target_column,
        class_names=class_vocabulary,
        columns=tuple(
            AgentColumnContext(
                column_id=name,
                value_type=FeatureValueType.NUMERIC if is_num else FeatureValueType.CATEGORICAL,
                description=f"Feature {name}",
                missing_fraction_bucket="ZERO",
                cardinality=10,
                numeric_quantiles=(0.0, 1.0),
                category_sketch=(),
                source_artifact_digest="0" * 64,
            )
            for name, is_num in zip(display, manifest.is_numeric_col)
        ),
        diagnostics=(),
        prior_feedback=(),
        raw_examples_included=False,
        trusted_instruction_template_version="vixana.gate4.prompt/1.0",
    )
    rendered = AgentPromptRenderer().render(envelope)
    return (
        rendered.prompt_text
        + "\nCRITICAL INSTRUCTION FOR NODES:\n"
        + "Propose 8 diverse valid feature programs using operators ADD, MULTIPLY, NORMALIZED_DIFFERENCE, SAFE_DIVIDE.\n"
        + "Every node MUST have non-empty input_refs referencing either columns or prior nodes.\n"
        + f"Available numeric columns: {numeric[:10]}."
    )


def build_development_projection(repo_root: Path) -> dict[str, Any]:
    """Rebuild an N58 projection from sealed development materialization metadata."""
    root = Path(repo_root).resolve()
    inventory_path = root / "backend/outputs/successor_preparation/n58_materialization_inventory_v1.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    if inventory["roster_task_count"] != 58 or len(inventory["tasks"]) != 58:
        raise ValueError("projection requires the exact N58 inventory")
    builder_files = (
        "backend/automl/v6/successor_context_projection.py",
        "backend/automl/v6/agent_context.py",
        "backend/automl/v6/feature_identity.py",
        "backend/automl/v6/tier_c_campaign.py",
    )
    builder_sources = {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in builder_files}
    tokenizer_digest = get_qwen_tokenizer_identity()
    grammar_identity = FeatureGrammarPolicy().digest
    tasks: list[dict[str, Any]] = []
    for item in inventory["tasks"]:
        task_id = int(item["task_id"])
        manifest_path = root / item["materialization_manifest_path"]
        manifest = DatasetExecutionMaterializationManifest.load(manifest_path)
        if manifest.digest() != item["materialization_manifest_canonical_digest"]:
            raise ValueError(f"task {task_id} materialization manifest digest mismatch")
        if manifest.source_physical_dataset_sha256 != item["scientific_source_artifact_sha256"]:
            raise ValueError(f"task {task_id} scientific source digest mismatch")
        task_files = tuple((root / "backend/outputs/custody").glob(f"batch_*/task_{task_id}/manifests/task_manifest.json"))
        if len(task_files) != 1:
            raise ValueError(f"task {task_id} requires exactly one task manifest")
        task_manifest = json.loads(task_files[0].read_text(encoding="utf-8"))
        if canonical_digest(task_manifest) != item["task_manifest_canonical_digest"]:
            raise ValueError(f"task {task_id} task manifest digest mismatch")
        identities = build_feature_identity_map(
            task_id=task_id,
            scientific_source_digest=manifest.source_physical_dataset_sha256,
            task_manifest_digest=manifest.task_manifest_digest,
            raw_feature_names=manifest.exact_ordered_feature_names,
            storage_feature_names=manifest.clean_feature_names,
            target_name=manifest.target_column,
        )
        prompt = build_initial_arm3_prompt(
            identities=identities,
            manifest=manifest,
            class_vocabulary=tuple(task_manifest["class_vocabulary"]),
        )
        payload = prompt.encode("utf-8")
        tokens = count_prompt_tokens(prompt)
        tasks.append({
            "task_id": task_id,
            "dataset_id": item["dataset_id"],
            "source_sha256": manifest.source_physical_dataset_sha256,
            "task_manifest_digest": item["task_manifest_canonical_digest"],
            "materialization_manifest_digest": manifest.digest(),
            "feature_identity_mapping_digest": identities.digest,
            "prompt_payload_sha256": hashlib.sha256(payload).hexdigest(),
            "prompt_utf8_bytes": len(payload),
            "prompt_tokens": tokens,
            "routing": "MODEL_ADMISSIBLE" if tokens <= PROMPT_CONTEXT_BUDGET_TOKENS else "FALLBACK_MODEL_CONTEXT_BUDGET",
        })
    if [t["task_id"] for t in tasks] != inventory["roster_order"]:
        raise ValueError("projection task order differs from N58 roster")
    payload: dict[str, Any] = {
        "schema_version": PROJECTION_SCHEMA,
        "scientific_mode": "NON_CONFIRMATORY_DEVELOPMENT",
        "roster_id": inventory["roster_id"],
        "roster_digest": inventory["roster_digest"],
        "task_count": len(tasks),
        "source_inventory_raw_sha256": hashlib.sha256(inventory_path.read_bytes()).hexdigest(),
        "feature_identity_schema": identities.schema_version,
        "prompt_builder_schema": PROMPT_BUILDER_SCHEMA,
        "prompt_builder_source_sha256": builder_sources,
        "tokenizer_identity": tokenizer_digest,
        "feature_program_grammar_identity": grammar_identity,
        "token_budget": PROMPT_CONTEXT_BUDGET_TOKENS,
        "routing_policy": "precomputed_before_execution; no_adaptive_rerouting; over_budget_zero_model_sends",
        "tasks": tasks,
    }
    return {**payload, "canonical_digest": canonical_digest(payload)}
