"""Development-only fixtures for the prospective successor preflight contract."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from backend.automl.v6.agent_transport import ModelRuntimeIdentity
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.feature_identity import FEATURE_IDENTITY_SCHEMA, build_feature_identity_map
from backend.automl.v6.gate4_policies import FeatureGrammarPolicy
from backend.automl.v6.gate6_resources import ResourceExecutionPolicy
from backend.automl.v6.materialization import DatasetExecutionMaterializationManifest, MATERIALIZER_IMPLEMENTATION_IDENTITY
from backend.automl.v6.materialization_parity import MaterializationParityAttestation
from backend.automl.v6.successor_context_projection import PROMPT_BUILDER_SCHEMA, PROJECTION_SCHEMA
from backend.automl.v6.successor_execution_contract import (
    DEVELOPMENT_FIXTURE, ROSTER_DIGEST, ROSTER_ID, SUCCESSOR_AUTHORITY_SCHEMA,
    SUCCESSOR_GRAMMAR_SCHEMA, SUCCESSOR_INVENTORY_SCHEMA,
    SUCCESSOR_OUTPUT_POLICY_SCHEMA, SUCCESSOR_SPEC_SCHEMA, SUCCESSOR_TOKENIZER_SCHEMA,
    parse_successor_spec, treatment_digest,
    SUCCESSOR_SPEC_SCHEMA_V3, SUCCESSOR_AUTHORITY_SCHEMA_V2,
)
from backend.automl.v6.successor_request_slots import build_request_slots
from backend.automl.v6.successor_isolation import SEARCH_ISOLATION_POLICY_SCHEMA, qualify_isolation_readiness
from backend.automl.v6.successor_runner import SuccessorRunner


SOURCE_ROOT = Path(__file__).resolve().parents[2]
PREPARATION = Path("backend/outputs/successor_preparation")


def _write(path: Path, payload: dict) -> tuple[str, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    return canonical_digest(payload), hashlib.sha256(path.read_bytes()).hexdigest()


def _reference(path: Path, root: Path, payload: dict, schema: str) -> dict:
    canonical, raw = _write(path, payload)
    return {
        "schema_version": schema,
        "path": str(path.relative_to(root)),
        "canonical_digest": canonical,
        "raw_sha256": raw,
    }


@pytest.fixture
def prepared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    if shutil.which("bwrap") is None:
        pytest.skip("bubblewrap unavailable on this host")
    root = tmp_path
    preparation = root / PREPARATION
    roster_src = SOURCE_ROOT / "backend/outputs/protocol/tier_c_binary_logloss_p2_roster_v1.json"
    roster_path = root / "backend/outputs/protocol/tier_c_binary_logloss_p2_roster_v1.json"
    roster_path.parent.mkdir(parents=True)
    shutil.copy2(roster_src, roster_path)
    roster = json.loads(roster_path.read_text())
    order = roster["ordered_task_ids"]
    assert len(order) == 58 and canonical_digest(roster) == ROSTER_DIGEST
    policy = replace(
        ResourceExecutionPolicy.default_policy(),
        max_input_materialization_bytes=1024 * 1024 * 1024,
        max_control_bundle_bytes=32 * 1024 * 1024,
        policy_version="2.0.0",
        schema_version="vixana.v6.resource-execution-policy/2.0",
    )
    runtime_digest = "a" * 64
    tokenizer_identity = "b" * 64
    source_paths = (
        "backend/automl/v6/successor_context_projection.py",
        "backend/automl/v6/agent_context.py",
        "backend/automl/v6/feature_identity.py",
        "backend/automl/v6/tier_c_campaign.py",
    )
    source_hashes = {rel: hashlib.sha256((SOURCE_ROOT / rel).read_bytes()).hexdigest() for rel in source_paths}
    materializer_hash = hashlib.sha256((SOURCE_ROOT / "backend/automl/v6/materialization.py").read_bytes()).hexdigest()
    isolation_hash = hashlib.sha256((SOURCE_ROOT / "backend/automl/v6/successor_isolation.py").read_bytes()).hexdigest()
    files = [
        {"path": path, "raw_sha256": value}
        for path, value in {
            **source_hashes,
            "backend/automl/v6/materialization.py": materializer_hash,
            "backend/automl/v6/successor_isolation.py": isolation_hash,
        }.items()
    ]
    monkeypatch.setattr(
        "backend.automl.v6.successor_runner.build_runtime_source_manifest",
        lambda _root: {"canonical_digest": runtime_digest, "files": files},
    )
    monkeypatch.setattr(
        "backend.automl.v6.successor_runner.get_qwen_tokenizer_identity",
        lambda: tokenizer_identity,
    )
    readiness_path = preparation / "isolation_readiness" / "synthetic.json"
    readiness = qualify_isolation_readiness(readiness_path)
    tasks: list[dict] = []
    projection_tasks: list[dict] = []
    for position, task_id in enumerate(order):
        custody = root / "backend/outputs/custody" / f"task_{task_id}"
        snapshot = {"schema_version": "development.snapshot/1.0", "task_id": task_id}
        task_manifest = {"schema_version": "development.task/1.0", "task_id": task_id}
        split = {"schema_version": "development.split/1.0", "task_id": task_id}
        snapshot_path = custody / "snapshot.json"
        task_manifest_path = custody / "task_manifest.json"
        split_path = custody / "split.json"
        snapshot_digest, _ = _write(snapshot_path, snapshot)
        task_digest, _ = _write(task_manifest_path, task_manifest)
        split_digest, _ = _write(split_path, split)
        source_path = custody / "source.arff"
        source_path.write_bytes(f"development only task {task_id}".encode())
        source_sha = hashlib.sha256(source_path.read_bytes()).hexdigest()
        arrow = preparation / "materializations" / f"task_{task_id}.arrow"
        arrow.parent.mkdir(parents=True, exist_ok=True)
        arrow.write_bytes(f"development arrow placeholder {task_id}".encode())
        arrow_sha = hashlib.sha256(arrow.read_bytes()).hexdigest()
        manifest = DatasetExecutionMaterializationManifest(
            schema_version="vixana.v6.dataset-execution-materialization/1.0",
            source_dataset_snapshot_manifest_digest=snapshot_digest,
            source_physical_dataset_sha256=source_sha,
            task_manifest_digest=task_digest,
            target_column="class",
            exact_ordered_feature_names=("X", "Y"),
            clean_feature_names=("f__X_", "f__Y_"),
            column_logical_types=("numeric", "numeric"),
            is_numeric_col=(True, True),
            categorical_encoding_semantics="development-only",
            missing_value_semantics="development-only",
            row_order="source-order",
            row_count=2,
            column_count=2,
            materializer_implementation_identity=MATERIALIZER_IMPLEMENTATION_IDENTITY,
            materializer_version="1.0.0",
            materializer_source_digest=materializer_hash,
            serialization_format="development-only",
            derived_artifact_path=str(arrow.resolve()),
            derived_artifact_digest=arrow_sha,
            creation_timestamp_utc="2026-09-24T00:00:00Z",
            parity_verification_result={"status": "DEVELOPMENT_TEST_FIXTURE"},
        )
        manifest_path = preparation / "materializations" / f"task_{task_id}_manifest.json"
        _write(manifest_path, manifest.to_dict())
        feature_map = build_feature_identity_map(
            task_id=task_id, scientific_source_digest=source_sha,
            task_manifest_digest=task_digest, raw_feature_names=manifest.exact_ordered_feature_names,
            storage_feature_names=manifest.clean_feature_names, target_name="class",
        )
        parity = MaterializationParityAttestation(
            task_id=task_id, dataset_snapshot_digest=snapshot_digest,
            source_arff_sha256=source_sha, materialization_manifest_digest=manifest.digest(),
            arrow_sha256=arrow_sha, split_manifest_digest=split_digest,
            reference_reconstruction_identity="development-test-reference",
            parity_checker_identity="development-test-checker", scope_digests={},
            parity_result="EXACT_EQUALITY",
        )
        parity_path = preparation / "parity_attestations" / f"task_{task_id}.json"
        parity_digest, _ = _write(parity_path, asdict(parity))
        tasks.append({
            "task_id": task_id, "dataset_id": task_id,
            "source_snapshot_path": str(snapshot_path.relative_to(root)),
            "source_snapshot_digest": snapshot_digest,
            "source_arff_path": str(source_path.relative_to(root)),
            "source_arff_sha256": source_sha,
            "task_manifest_path": str(task_manifest_path.relative_to(root)),
            "task_manifest_digest": task_digest,
            "split_manifest_path": str(split_path.relative_to(root)),
            "split_manifest_digest": split_digest,
            "feature_identity_mapping_digest": feature_map.digest,
            "materialization_manifest_path": str(manifest_path.relative_to(root)),
            "materialization_manifest_digest": manifest.digest(),
            "arrow_artifact_path": str(arrow.relative_to(root)),
            "arrow_artifact_sha256": arrow_sha,
            "parity_attestation_path": str(parity_path.relative_to(root)),
            "parity_attestation_digest": parity_digest,
            "row_count": 2, "feature_count": 2,
            "validation_result": "EXACT_EQUALITY",
        })
        tokens = 1189 if position < 37 else 7000
        projection_tasks.append({
            "task_id": task_id, "dataset_id": task_id,
            "source_sha256": source_sha,
            "task_manifest_digest": task_digest,
            "feature_identity_mapping_digest": feature_map.digest,
            "materialization_manifest_digest": manifest.digest(),
            "prompt_payload_sha256": hashlib.sha256(f"test prompt {task_id}".encode()).hexdigest(),
            "prompt_utf8_bytes": 100, "prompt_tokens": tokens,
            "routing": "MODEL_ADMISSIBLE" if position < 37 else "FALLBACK_MODEL_CONTEXT_BUDGET",
        })
    grammar_identity = FeatureGrammarPolicy().digest
    projection = {
        "schema_version": PROJECTION_SCHEMA,
        "artifact_classification": DEVELOPMENT_FIXTURE,
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST, "task_count": 58,
        "tokenizer_identity": tokenizer_identity,
        "prompt_builder_schema": PROMPT_BUILDER_SCHEMA,
        "prompt_builder_source_sha256": source_hashes,
        "feature_identity_schema": FEATURE_IDENTITY_SCHEMA,
        "feature_program_grammar_identity": grammar_identity,
        "token_budget": 6144, "tasks": projection_tasks,
    }
    projection_ref = _reference(preparation / "synthetic_projection.json", root, projection, PROJECTION_SCHEMA)
    inventory = {
        "schema_version": SUCCESSOR_INVENTORY_SCHEMA,
        "artifact_classification": DEVELOPMENT_FIXTURE,
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST,
        "roster_order": order, "roster_task_count": 58,
        "runtime_source_identity": runtime_digest,
        "runtime_identity_manifest_digest": runtime_digest,
        "materializer": {
            "identity": MATERIALIZER_IMPLEMENTATION_IDENTITY,
            "version": "1.0.0", "source_sha256": materializer_hash,
        },
        "feature_identity_schema": FEATURE_IDENTITY_SCHEMA,
        "context_projection_digest": projection_ref["canonical_digest"],
        "tasks": tasks,
    }
    inventory_ref = _reference(preparation / "synthetic_inventory_v2.json", root, inventory, SUCCESSOR_INVENTORY_SCHEMA)
    options = {
        "num_ctx": 8192, "num_predict": 2048, "seed": 7,
        "temperature": 0.0, "top_p": 1.0, "top_k": 1,
        "stream": False, "format_schema_digest": "f" * 64,
    }
    model = {
        "name": "synthetic_model", "digest": "d" * 64,
        "runtime_tokenizer_identity": "tok_synthetic_model_1234567890",
        "generation_options": options,
        "generation_config_digest": canonical_digest(options),
    }
    spec = {
        "schema_version": SUCCESSOR_SPEC_SCHEMA,
        "artifact_classification": DEVELOPMENT_FIXTURE,
        "experiment_id": "synthetic_pre3", "experiment_version": "1.0.0",
        "task_role": "DEVELOPMENT_TEST",
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST,
        "roster_count": 58, "roster_order": order,
        "runtime_source_identity": runtime_digest,
        "runtime_identity_manifest_digest": runtime_digest,
        "materialization_inventory": inventory_ref,
        "context_projection": projection_ref,
        "tokenizer": {"schema_version": SUCCESSOR_TOKENIZER_SCHEMA, "identity": tokenizer_identity},
        "prompt_builder": {
            "schema_version": PROMPT_BUILDER_SCHEMA,
            "identity": canonical_digest(source_hashes),
            "source_sha256s": source_hashes,
        },
        "feature_identity_schema": FEATURE_IDENTITY_SCHEMA,
        "feature_program_grammar": {
            "schema_version": SUCCESSOR_GRAMMAR_SCHEMA, "identity": grammar_identity,
        },
        "materializer": inventory["materializer"],
        "model": model,
        "treatment_identity_digest": "",
        "evaluated_program_k": 8,
        "fit_attempt_max_per_task": 3,
        "arm2_cap_policy_identity": "1" * 64,
        "arm3_budget": {
            "logical_request_max": 6, "physical_send_max": 6, "repair_request_max": 0,
        },
        "context_budget_tokens": 6144,
        "worker": {
            "watchdog_timeout_seconds": policy.per_attempt_wall_seconds,
            "memory_ceiling_bytes": policy.memory_threshold_bytes,
            "input_materialization_ceiling_bytes": policy.max_input_materialization_bytes,
            "control_bundle_ceiling_bytes": policy.max_control_bundle_bytes,
            "worker_residual_ceiling_bytes": policy.max_cache_bytes,
            "model_artifact_ceiling_bytes": policy.max_artifact_bytes,
            "resource_policy_digest": policy.digest,
            "thread_environment": [list(pair) for pair in policy.thread_environment],
        },
        "model_request_timeout_seconds": 300.0,
        "isolation": {
            "policy_schema": SEARCH_ISOLATION_POLICY_SCHEMA,
            "policy_source_sha256": isolation_hash, "primitive_type": "bubblewrap",
        },
        "statistics": {
            "metric_scorer_identity": "2" * 64,
            "effect_scale_identity": "3" * 64,
            "task_effect_builder_identity": "4" * 64,
            "evaluator_identity": "5" * 64,
            "aggregation_identity": "6" * 64,
            "missing_evidence_policy_identity": "7" * 64,
            "multiplicity_rule_identity": "8" * 64,
        },
        "output_namespace_policy": {
            "schema_version": SUCCESSOR_OUTPUT_POLICY_SCHEMA, "generation": 1,
        },
    }
    spec["treatment_identity_digest"] = treatment_digest(spec)
    spec_path = preparation / "specifications" / "synthetic.json"
    spec_digest, _ = _write(spec_path, spec)
    authorization = {
        "schema_version": SUCCESSOR_AUTHORITY_SCHEMA,
        "artifact_classification": DEVELOPMENT_FIXTURE,
        "authorization_id": "synthetic_authority",
        "experiment_id": spec["experiment_id"],
        "experiment_version": spec["experiment_version"],
        "experiment_specification_digest": spec_digest,
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST,
        "task_ids": order, "runtime_source_identity": runtime_digest,
        "treatment_identity_digest": spec["treatment_identity_digest"],
        "resource_policy_digest": policy.digest,
        "planned_fits": [
            {
                "schema_version": "vixana.v6.planned-fit/1.0",
                "planned_fit_id": f"fit_{task_id}", "task_id": task_id,
                "learner_id": "synthetic_logistic_regression",
                "adapter_contract_digest": "9" * 64,
                "task_manifest_digest": item["task_manifest_digest"],
                "split_manifest_digest": item["split_manifest_digest"],
                "estimator_configuration_digest": "c" * 64,
                "seed": 7, "retry_of_fit_id": None,
            }
            for task_id, item in zip(order, tasks)
        ],
        "logical_request_max": 6, "physical_send_max": 6, "repair_request_max": 0,
        "user_authorized": True,
    }
    authorization_path = preparation / "authorizations" / "synthetic.json"
    authorization_digest, _ = _write(authorization_path, authorization)
    runtime_model = ModelRuntimeIdentity(
        model_name=model["name"], model_digest=model["digest"],
        generation_config_digest=model["generation_config_digest"],
    ).resolve(
        tokenizer_identity=model["runtime_tokenizer_identity"], num_ctx=options["num_ctx"],
        seed=options["seed"], server_runtime_identity="synthetic_fake_endpoint",
        inference_backend="SYNTHETIC_TEST", device_offload_identity="CPU_TEST",
        concurrency_limit=1,
    )
    runner = SuccessorRunner(root, development_test_mode=True)
    kwargs = {
        "specification_path": spec_path,
        "expected_specification_digest": spec_digest,
        "authorization_path": authorization_path,
        "expected_authorization_digest": authorization_digest,
        "resource_policy": policy,
        "model_runtime_identity": runtime_model,
        "isolation_readiness_path": readiness_path,
        "expected_isolation_readiness_digest": readiness.digest,
    }
    return {
        "root": root, "runner": runner, "kwargs": kwargs,
        "spec": spec, "spec_path": spec_path,
        "authorization": authorization, "authorization_path": authorization_path,
        "inventory": inventory, "inventory_path": root / inventory_ref["path"],
        "projection": projection, "projection_path": root / projection_ref["path"],
        "readiness": readiness,
    }


def test_strict_development_preflight_is_side_effect_free(prepared: dict) -> None:
    approval = prepared["runner"].preflight(**prepared["kwargs"])
    assert approval.parity_attested_tasks == 58
    assert approval.authorization_digest == prepared["kwargs"]["expected_authorization_digest"]
    assert approval.output_namespace.name == "synthetic_pre3_g1"
    assert not prepared["runner"].output_root.exists()
    prepared["runner"].require_fresh_approval(approval, **prepared["kwargs"])


def _upgrade_to_v3(prepared: dict) -> dict:
    spec = copy.deepcopy(prepared["spec"])
    spec["schema_version"] = SUCCESSOR_SPEC_SCHEMA_V3
    spec["model_generation_semantics_identity"] = "1" * 64
    spec["ollama_runtime_bundle_identity"] = "2" * 64
    spec["model_metadata_identity"] = "3" * 64
    spec["server_version"] = "0.24.0"
    spec["model_runtime_readiness_policy"] = {
        "schema_version": "vixana.v6.ollama-runtime-readiness-policy/1.0",
        "attestor_sha256": "4" * 64, "max_age_seconds": 60,
    }
    spec["treatment_identity_digest"] = treatment_digest(spec)
    spec_digest, _ = _write(prepared["spec_path"], spec)
    authority = copy.deepcopy(prepared["authorization"])
    authority["schema_version"] = SUCCESSOR_AUTHORITY_SCHEMA_V2
    authority["experiment_specification_digest"] = spec_digest
    authority["treatment_identity_digest"] = spec["treatment_identity_digest"]
    admissible = [row["task_id"] for row in prepared["projection"]["tasks"]
                  if row["routing"] == "MODEL_ADMISSIBLE"]
    slots = build_request_slots(spec_digest, spec["experiment_id"], spec["roster_order"], admissible)
    authority["planned_logical_model_requests"] = slots["logical"]
    authority["planned_physical_model_sends"] = slots["physical"]
    authority["repair_request_slots"] = slots["repair"]
    auth_digest, _ = _write(prepared["authorization_path"], authority)
    return {"spec": spec, "authority": authority, "slots": slots,
            "kwargs": {**prepared["kwargs"], "expected_specification_digest": spec_digest,
                       "expected_authorization_digest": auth_digest}}


def test_v3_exact_slots_and_readiness_are_required(
    prepared: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    upgraded = _upgrade_to_v3(prepared)
    assert len(upgraded["slots"]["logical"]) == 222
    assert len(upgraded["slots"]["physical"]) == 222
    assert upgraded["slots"]["repair"] == []
    called = []
    monkeypatch.setattr(
        "backend.automl.v6.successor_runner.verify_model_runtime_readiness",
        lambda path, spec, **kwargs: called.append((path, spec["schema_version"])),
    )
    approval = prepared["runner"].preflight(**upgraded["kwargs"])
    assert approval.authorization_digest == upgraded["kwargs"]["expected_authorization_digest"]
    assert called and called[0][1] == SUCCESSOR_SPEC_SCHEMA_V3
    assert not prepared["runner"].output_root.exists()


def test_v3_sender_factory_rechecks_readiness_and_rejects_fallback_task(
    prepared: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    upgraded = _upgrade_to_v3(prepared)
    calls = []
    monkeypatch.setattr(
        "backend.automl.v6.successor_runner.verify_model_runtime_readiness",
        lambda *_args, **_kwargs: calls.append("checked"),
    )
    runner = prepared["runner"]
    approval = runner.preflight(**upgraded["kwargs"])
    approval.output_namespace.mkdir(parents=True)
    first_task = prepared["spec"]["roster_order"][0]
    sender = runner.model_sender_for_task(
        approval, task_id=first_task, preflight_inputs=upgraded["kwargs"],
        development_test_url="http://127.0.0.1:1/api/generate",
    )
    assert len(sender._logical_slots) == len(sender._physical_slots) == 6
    assert calls
    fallback_task = prepared["spec"]["roster_order"][37]
    with pytest.raises(ValueError, match="lacks exact model send authority"):
        runner.model_sender_for_task(
            approval, task_id=fallback_task, preflight_inputs=upgraded["kwargs"],
            development_test_url="http://127.0.0.1:1/api/generate",
        )


@pytest.mark.parametrize("field,change", [
    ("planned_logical_model_requests", "wrong_id"),
    ("planned_physical_model_sends", "wrong_id"),
    ("planned_logical_model_requests", "subset"),
    ("planned_physical_model_sends", "superset"),
    ("planned_logical_model_requests", "duplicate"),
    ("planned_physical_model_sends", "wrong_task"),
    ("planned_logical_model_requests", "wrong_arm"),
    ("planned_physical_model_sends", "wrong_ordinal"),
])
def test_v3_request_authority_rejects_nonexact_membership(
    prepared: dict, monkeypatch: pytest.MonkeyPatch, field: str, change: str,
) -> None:
    upgraded = _upgrade_to_v3(prepared)
    auth = upgraded["authority"]
    if change == "wrong_id":
        auth[field][0]["slot_id"] = "0" * 64
    elif change == "subset":
        auth[field].pop()
    elif change == "superset":
        auth[field].append(copy.deepcopy(auth[field][0]))
        auth[field][-1]["slot_id"] = "0" * 64
    elif change == "duplicate":
        auth[field][1] = copy.deepcopy(auth[field][0])
    elif change == "wrong_task":
        auth[field][0]["task_id"] = 29
    elif change == "wrong_arm":
        auth[field][0]["arm"] = "ARM2"
    elif change == "wrong_ordinal":
        auth[field][0]["ordinal"] = 7
    auth_digest, _ = _write(prepared["authorization_path"], auth)
    kwargs = {**upgraded["kwargs"], "expected_authorization_digest": auth_digest}
    monkeypatch.setattr(
        "backend.automl.v6.successor_runner.verify_model_runtime_readiness",
        lambda *_args, **_kwargs: pytest.fail("invalid authority reached runtime readiness"),
    )
    with pytest.raises(ValueError):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


def test_pre6_input_ceiling_rejects_before_run_or_authority(
    prepared: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    low_policy = replace(
        prepared["kwargs"]["resource_policy"], max_input_materialization_bytes=1,
    )
    spec = copy.deepcopy(prepared["spec"])
    spec["worker"]["input_materialization_ceiling_bytes"] = 1
    spec["worker"]["resource_policy_digest"] = low_policy.digest
    spec_digest, _ = _write(prepared["spec_path"], spec)
    authorization = copy.deepcopy(prepared["authorization"])
    authorization["experiment_specification_digest"] = spec_digest
    authorization["resource_policy_digest"] = low_policy.digest
    auth_digest, _ = _write(prepared["authorization_path"], authorization)
    kwargs = {
        **prepared["kwargs"],
        "resource_policy": low_policy,
        "expected_specification_digest": spec_digest,
        "expected_authorization_digest": auth_digest,
    }
    monkeypatch.setattr(
        prepared["runner"], "_file_sha256",
        lambda _path: pytest.fail("oversized Arrow was read before size preflight"),
    )
    with pytest.raises(ValueError, match="INPUT_MATERIALIZATION_SIZE_EXCEEDED"):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


def test_pre6_unsealed_sparse_oversize_fails_before_hash(
    prepared: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = prepared["inventory"]["tasks"][0]
    arrow = prepared["root"] / first["arrow_artifact_path"]
    with arrow.open("r+b") as stream:
        stream.truncate(2 * 1024 * 1024 * 1024)
    monkeypatch.setattr(
        prepared["runner"], "_file_sha256",
        lambda _path: pytest.fail("unsealed oversized file was read"),
    )
    with pytest.raises(ValueError, match="INPUT_MATERIALIZATION_SIZE_EXCEEDED"):
        prepared["runner"].preflight(**prepared["kwargs"])
    assert not prepared["runner"].output_root.exists()


def test_pre6_disk_space_preflight_is_side_effect_free(
    prepared: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "backend.automl.v6.successor_runner.shutil.disk_usage",
        lambda _path: type("Disk", (), {"free": 0})(),
    )
    with pytest.raises(ValueError, match="INSUFFICIENT_DISK_SPACE"):
        prepared["runner"].preflight(**prepared["kwargs"])
    assert not prepared["runner"].output_root.exists()


def test_old_seven_field_spec_is_rejected_before_side_effects(prepared: dict) -> None:
    spec = {
        "schema_version": "vixana.v6.successor-experiment-specification/1.0",
        "run_namespace_id": "synthetic_preflight_only",
        "scientific_mode": "NEW_SUCCESSOR_EXPERIMENT",
        "roster_digest": ROSTER_DIGEST,
        "context_projection_digest": "b" * 64,
        "runtime_source_identity": "a" * 64,
        "parity_attestations": {},
    }
    path = prepared["spec_path"]
    new_digest, _ = _write(path, spec)
    kwargs = {**prepared["kwargs"], "expected_specification_digest": new_digest}
    with pytest.raises(ValueError, match="mandatory fields"):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


def test_every_mandatory_spec_field_is_required(prepared: dict) -> None:
    spec = prepared["spec"]
    nested = {
        "materialization_inventory": ("schema_version", "path", "canonical_digest", "raw_sha256"),
        "context_projection": ("schema_version", "path", "canonical_digest", "raw_sha256"),
        "tokenizer": ("schema_version", "identity"),
        "prompt_builder": ("schema_version", "identity", "source_sha256s"),
        "feature_program_grammar": ("schema_version", "identity"),
        "materializer": ("identity", "version", "source_sha256"),
        "model": ("name", "digest", "runtime_tokenizer_identity", "generation_config_digest"),
        "model.generation_options": (
            "num_ctx", "num_predict", "seed", "temperature", "top_p", "top_k",
            "stream", "format_schema_digest",
        ),
        "arm3_budget": ("logical_request_max", "physical_send_max", "repair_request_max"),
        "worker": (
            "watchdog_timeout_seconds", "memory_ceiling_bytes",
            "resource_policy_digest", "thread_environment",
            "input_materialization_ceiling_bytes", "control_bundle_ceiling_bytes",
            "worker_residual_ceiling_bytes",
            "model_artifact_ceiling_bytes",
        ),
        "isolation": ("policy_schema", "policy_source_sha256", "primitive_type"),
        "statistics": tuple(spec["statistics"]),
        "output_namespace_policy": ("schema_version", "generation"),
    }
    paths = [(key,) for key in spec]
    paths.extend(
        tuple(section.split(".")) + (key,)
        for section, fields in nested.items() for key in fields
    )
    for path in paths:
        variant = copy.deepcopy(spec)
        target = variant
        for part in path[:-1]:
            target = target[part]
        del target[path[-1]]
        new_digest, _ = _write(prepared["spec_path"], variant)
        kwargs = {**prepared["kwargs"], "expected_specification_digest": new_digest}
        with pytest.raises(ValueError, match="mandatory fields"):
            prepared["runner"].preflight(**kwargs)
        assert not prepared["runner"].output_root.exists(), path
    _write(prepared["spec_path"], spec)


def test_unknown_frozen_fields_and_defaults_are_rejected(prepared: dict) -> None:
    spec = prepared["spec"]
    for section, name in (
        ((), "unexpected_treatment"),
        (("model", "generation_options"), "unexpected_option"),
        (("worker",), "unexpected_resource_option"),
    ):
        variant = copy.deepcopy(spec)
        target = variant
        for part in section:
            target = target[part]
        target[name] = 1
        with pytest.raises(ValueError, match="unknown"):
            parse_successor_spec(variant)
    for field, value in (
        ("evaluated_program_k", True),
        ("model_request_timeout_seconds", float("nan")),
        ("task_role", "V4"),
    ):
        variant = copy.deepcopy(spec)
        variant[field] = value
        with pytest.raises(ValueError):
            parse_successor_spec(variant)


def test_inventory_v1_and_development_fixture_cannot_enter_locked_role(prepared: dict) -> None:
    spec = copy.deepcopy(prepared["spec"])
    spec["materialization_inventory"]["schema_version"] = "vixana.v6.n58-materialization-inventory/1.0"
    with pytest.raises(ValueError, match="schema"):
        parse_successor_spec(spec)
    spec = copy.deepcopy(prepared["spec"])
    spec["task_role"] = "LOCKED_EVALUATION"
    spec["artifact_classification"] = "FROZEN_SCIENTIFIC_SPEC"
    digest, _ = _write(prepared["spec_path"], spec)
    kwargs = {**prepared["kwargs"], "expected_specification_digest": digest}
    with pytest.raises(ValueError, match="locked evaluation requires successor specification v3"):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


def test_authority_and_isolation_are_separate_required_inputs(prepared: dict) -> None:
    kwargs = dict(prepared["kwargs"])
    kwargs["authorization_path"] = None
    with pytest.raises(ValueError, match="authorization"):
        prepared["runner"].preflight(**kwargs)
    kwargs = dict(prepared["kwargs"])
    kwargs["expected_isolation_readiness_digest"] = "0" * 64
    with pytest.raises(ValueError, match="digest"):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


@pytest.mark.parametrize("case", [
    "wrong_roster_digest", "n57_inventory", "wrong_task_order",
    "inventory_v1", "inventory_wrong_raw", "inventory_wrong_canonical",
    "inventory_wrong_runtime", "inventory_wrong_feature_mapping",
    "missing_parity", "wrong_parity_task", "corrupt_arrow", "corrupt_source",
    "projection_wrong_roster", "projection_wrong_tokenizer",
    "projection_wrong_builder", "projection_wrong_budget",
    "projection_missing_routing", "model_digest_mismatch",
    "model_runtime_tokenizer_mismatch",
    "model_option_mismatch", "runtime_identity_mismatch",
    "resource_policy_mismatch", "isolation_policy_mismatch",
    "authority_wrong_spec", "authority_excess_fit",
    "authority_excess_request", "authority_wrong_runtime",
    "authority_task_outside_roster", "authority_wrong_task_manifest",
    "authority_wrong_split", "stale_isolation_readiness",
])
def test_cross_artifact_wrong_bindings_fail_before_side_effects(prepared: dict, case: str) -> None:
    root = prepared["root"]
    spec = copy.deepcopy(prepared["spec"])
    inventory = copy.deepcopy(prepared["inventory"])
    projection = copy.deepcopy(prepared["projection"])
    authority = copy.deepcopy(prepared["authorization"])
    kwargs = dict(prepared["kwargs"])
    first = inventory["tasks"][0]
    if case == "wrong_roster_digest":
        inventory["roster_digest"] = "0" * 64
    elif case == "n57_inventory":
        inventory["tasks"].pop()
    elif case == "wrong_task_order":
        inventory["roster_order"][:2] = reversed(inventory["roster_order"][:2])
    elif case == "inventory_v1":
        inventory["schema_version"] = "vixana.v6.n58-materialization-inventory/1.0"
    elif case == "inventory_wrong_runtime":
        inventory["runtime_source_identity"] = "0" * 64
    elif case == "inventory_wrong_feature_mapping":
        first["feature_identity_mapping_digest"] = "0" * 64
    elif case == "missing_parity":
        (root / first["parity_attestation_path"]).unlink()
    elif case == "wrong_parity_task":
        parity_path = root / first["parity_attestation_path"]
        parity = json.loads(parity_path.read_text())
        parity["task_id"] = 999999
        first["parity_attestation_digest"], _ = _write(parity_path, parity)
    elif case == "corrupt_arrow":
        (root / first["arrow_artifact_path"]).write_bytes(b"corrupted development arrow")
    elif case == "corrupt_source":
        (root / first["source_arff_path"]).write_bytes(b"corrupted development source")
    elif case == "projection_wrong_roster":
        projection["roster_digest"] = "0" * 64
    elif case == "projection_wrong_tokenizer":
        projection["tokenizer_identity"] = "0" * 64
    elif case == "projection_wrong_builder":
        key = next(iter(projection["prompt_builder_source_sha256"]))
        projection["prompt_builder_source_sha256"][key] = "0" * 64
    elif case == "projection_wrong_budget":
        projection["token_budget"] = 6143
    elif case == "projection_missing_routing":
        del projection["tasks"][0]["routing"]
    elif case == "model_digest_mismatch":
        spec["model"]["digest"] = "0" * 64
        spec["treatment_identity_digest"] = treatment_digest(spec)
    elif case == "model_runtime_tokenizer_mismatch":
        spec["model"]["runtime_tokenizer_identity"] = "tok_other_model_1234567890"
        spec["treatment_identity_digest"] = treatment_digest(spec)
    elif case == "model_option_mismatch":
        spec["model"]["generation_options"]["top_k"] = 2
        spec["model"]["generation_config_digest"] = canonical_digest(spec["model"]["generation_options"])
        spec["treatment_identity_digest"] = treatment_digest(spec)
    elif case == "runtime_identity_mismatch":
        spec["runtime_source_identity"] = spec["runtime_identity_manifest_digest"] = "0" * 64
    elif case == "resource_policy_mismatch":
        spec["worker"]["resource_policy_digest"] = "0" * 64
    elif case == "isolation_policy_mismatch":
        spec["isolation"]["policy_source_sha256"] = "0" * 64
    elif case == "authority_wrong_spec":
        authority["experiment_specification_digest"] = "0" * 64
    elif case == "authority_excess_fit":
        authority["planned_fits"].extend([
            {**authority["planned_fits"][0], "planned_fit_id": f"extra_{index}"}
            for index in range(3)
        ])
    elif case == "authority_excess_request":
        authority["logical_request_max"] = 7
    elif case == "authority_wrong_runtime":
        authority["runtime_source_identity"] = "0" * 64
    elif case == "authority_task_outside_roster":
        authority["task_ids"][-1] = 999999
    elif case == "authority_wrong_task_manifest":
        authority["planned_fits"][0]["task_manifest_digest"] = "0" * 64
    elif case == "authority_wrong_split":
        authority["planned_fits"][0]["split_manifest_digest"] = "0" * 64
    elif case == "stale_isolation_readiness":
        kwargs["expected_isolation_readiness_digest"] = "0" * 64

    projection_ref = _reference(
        prepared["projection_path"], root, projection, PROJECTION_SCHEMA,
    )
    inventory["context_projection_digest"] = projection_ref["canonical_digest"]
    inventory_ref = _reference(
        prepared["inventory_path"], root, inventory, SUCCESSOR_INVENTORY_SCHEMA,
    )
    spec["context_projection"] = projection_ref
    spec["materialization_inventory"] = inventory_ref
    if case == "inventory_wrong_raw":
        spec["materialization_inventory"]["raw_sha256"] = "0" * 64
    if case == "inventory_wrong_canonical":
        spec["materialization_inventory"]["canonical_digest"] = "0" * 64
    spec_digest, _ = _write(prepared["spec_path"], spec)
    kwargs["expected_specification_digest"] = spec_digest
    authority["experiment_specification_digest"] = (
        "0" * 64 if case == "authority_wrong_spec" else spec_digest
    )
    authority["runtime_source_identity"] = (
        "0" * 64 if case == "authority_wrong_runtime" else spec["runtime_source_identity"]
    )
    authority["treatment_identity_digest"] = spec["treatment_identity_digest"]
    authority["resource_policy_digest"] = spec["worker"]["resource_policy_digest"]
    authority_digest, _ = _write(prepared["authorization_path"], authority)
    kwargs["expected_authorization_digest"] = authority_digest
    with pytest.raises((ValueError, FileNotFoundError)):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


def test_timeouts_are_distinct_and_runtime_approval_is_bound(prepared: dict) -> None:
    spec = copy.deepcopy(prepared["spec"])
    original_worker = spec["worker"]["watchdog_timeout_seconds"]
    spec["model_request_timeout_seconds"] = 120.0
    assert spec["worker"]["watchdog_timeout_seconds"] == original_worker
    parse_successor_spec(spec)
    approval = prepared["runner"].preflight(**prepared["kwargs"])
    stale = copy.deepcopy(approval)
    from dataclasses import replace
    stale = replace(stale, isolation_readiness_digest="0" * 64)
    with pytest.raises(ValueError, match="stale"):
        prepared["runner"].require_fresh_approval(stale, **prepared["kwargs"])


def test_unsafe_artifact_paths_and_duplicate_json_keys_fail(prepared: dict) -> None:
    spec = copy.deepcopy(prepared["spec"])
    spec["materialization_inventory"]["path"] = "../inventory.json"
    digest, _ = _write(prepared["spec_path"], spec)
    kwargs = {**prepared["kwargs"], "expected_specification_digest": digest}
    with pytest.raises(ValueError, match="traversal"):
        prepared["runner"].preflight(**kwargs)
    spec = prepared["spec"]
    raw = json.dumps(spec)
    duplicate = raw[:-1] + ',"experiment_id":"another_experiment"}'
    prepared["spec_path"].write_text(duplicate)
    kwargs["expected_specification_digest"] = hashlib.sha256(duplicate.encode()).hexdigest()
    with pytest.raises(ValueError, match="duplicate JSON key"):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


def test_relabelled_development_artifacts_cannot_enter_locked_evaluation(prepared: dict) -> None:
    root = prepared["root"]
    spec = copy.deepcopy(prepared["spec"])
    projection = copy.deepcopy(prepared["projection"])
    inventory = copy.deepcopy(prepared["inventory"])
    authority = copy.deepcopy(prepared["authorization"])
    spec["task_role"] = "LOCKED_EVALUATION"
    spec["artifact_classification"] = "FROZEN_SCIENTIFIC_SPEC"
    projection["artifact_classification"] = "FINAL_SUCCESSOR_CONTEXT"
    projection_ref = _reference(prepared["projection_path"], root, projection, PROJECTION_SCHEMA)
    inventory["artifact_classification"] = "FINAL_SUCCESSOR_MATERIALIZATION"
    inventory["context_projection_digest"] = projection_ref["canonical_digest"]
    inventory_ref = _reference(prepared["inventory_path"], root, inventory, SUCCESSOR_INVENTORY_SCHEMA)
    spec["context_projection"] = projection_ref
    spec["materialization_inventory"] = inventory_ref
    spec_digest, _ = _write(prepared["spec_path"], spec)
    authority["artifact_classification"] = "PROSPECTIVE_SUCCESSOR_AUTHORITY"
    authority["experiment_specification_digest"] = spec_digest
    authority_digest, _ = _write(prepared["authorization_path"], authority)
    kwargs = {
        **prepared["kwargs"],
        "expected_specification_digest": spec_digest,
        "expected_authorization_digest": authority_digest,
    }
    runner = SuccessorRunner(root)
    with pytest.raises(ValueError, match="locked evaluation requires successor specification v3"):
        runner.preflight(**kwargs)
    assert not runner.output_root.exists()


def test_symlink_and_oversized_spec_are_refused(prepared: dict) -> None:
    root = prepared["root"]
    spec = copy.deepcopy(prepared["spec"])
    inventory_path = prepared["inventory_path"]
    alias = inventory_path.parent / "alias_inventory.json"
    alias.symlink_to(inventory_path)
    spec["materialization_inventory"]["path"] = str(alias.relative_to(root))
    spec_digest, _ = _write(prepared["spec_path"], spec)
    kwargs = {**prepared["kwargs"], "expected_specification_digest": spec_digest}
    with pytest.raises(ValueError, match="symlink"):
        prepared["runner"].preflight(**kwargs)
    prepared["spec_path"].write_bytes(b" " * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="size limit"):
        prepared["runner"].preflight(**kwargs)
    prepared["spec_path"].write_text("[" * 2000 + "0" + "]" * 2000)
    with pytest.raises(ValueError, match="complexity limit|must be an object"):
        prepared["runner"].preflight(**kwargs)
    assert not prepared["runner"].output_root.exists()


@pytest.fixture
def qualification_prepared(prepared: dict, monkeypatch: pytest.MonkeyPatch) -> dict:
    from backend.automl.v6.successor_qualification import QUALIFICATION_POLICY_IDENTITY

    root = prepared["root"]
    inventory = copy.deepcopy(prepared["inventory"])
    projection = copy.deepcopy(prepared["projection"])
    for task in inventory["tasks"]:
        manifest_path = root / task["materialization_manifest_path"]
        manifest = json.loads(manifest_path.read_text())
        manifest["parity_verification_result"] = {"status": "QUALIFICATION_TEST_FIXTURE"}
        task["materialization_manifest_digest"], _ = _write(manifest_path, manifest)
        parity_path = root / task["parity_attestation_path"]
        parity = json.loads(parity_path.read_text())
        parity["materialization_manifest_digest"] = task["materialization_manifest_digest"]
        parity["parity_checker_identity"] = "qualification-test-checker"
        task["parity_attestation_digest"], _ = _write(parity_path, parity)
    for task, projected in zip(inventory["tasks"], projection["tasks"]):
        projected["materialization_manifest_digest"] = task["materialization_manifest_digest"]
    projection["artifact_classification"] = "FINAL_SUCCESSOR_CONTEXT"
    projection_ref = _reference(prepared["projection_path"], root, projection, PROJECTION_SCHEMA)
    inventory["artifact_classification"] = "FINAL_SUCCESSOR_MATERIALIZATION"
    inventory["context_projection_digest"] = projection_ref["canonical_digest"]
    inventory_ref = _reference(prepared["inventory_path"], root, inventory, SUCCESSOR_INVENTORY_SCHEMA)
    spec = prepared["spec"]
    request = {
        "schema_version": "vixana.v6.pre-registration-qualification-request/1.0",
        "qualification_id": "qualification_fixture_1",
        "provenance": "QUALIFICATION_TEST_FIXTURE",
        "purpose": "READ_ONLY_VALIDATION",
        "roster_id": ROSTER_ID, "roster_digest": ROSTER_DIGEST,
        "roster_count": 58, "roster_order": inventory["roster_order"],
        "runtime_source_identity": spec["runtime_source_identity"],
        "runtime_identity_manifest_digest": spec["runtime_identity_manifest_digest"],
        "materialization_inventory": inventory_ref,
        "context_projection": projection_ref,
        "feature_identity_schema": FEATURE_IDENTITY_SCHEMA,
        "tokenizer_identity": spec["tokenizer"]["identity"],
        "prompt_builder": spec["prompt_builder"],
        "feature_program_grammar_identity": spec["feature_program_grammar"]["identity"],
        "materializer": spec["materializer"],
        "parity_attestation_inventory_digest": canonical_digest([
            {"task_id": task["task_id"], "digest": task["parity_attestation_digest"]}
            for task in inventory["tasks"]
        ]),
        "isolation_policy": spec["isolation"],
        "qualification_policy_identity": QUALIFICATION_POLICY_IDENTITY,
    }
    request_path = root / PREPARATION / "qualification_requests" / "synthetic.json"
    request_digest, _ = _write(request_path, request)
    monkeypatch.setattr(
        "backend.automl.v6.successor_qualification.build_runtime_source_manifest",
        lambda _root: {"canonical_digest": spec["runtime_source_identity"], "files": [
            {"path": path, "raw_sha256": value}
            for path, value in {
                **spec["prompt_builder"]["source_sha256s"],
                "backend/automl/v6/materialization.py": spec["materializer"]["source_sha256"],
                "backend/automl/v6/successor_isolation.py": spec["isolation"]["policy_source_sha256"],
            }.items()
        ]},
    )
    monkeypatch.setattr(
        "backend.automl.v6.successor_qualification.get_qwen_tokenizer_identity",
        lambda: spec["tokenizer"]["identity"],
    )
    return {**prepared, "request": request, "request_path": request_path,
            "request_digest": request_digest, "inventory": inventory,
            "projection": projection}


def _qualify(prepared: dict):
    from backend.automl.v6.successor_qualification import qualify_final_preparation_artifacts
    return qualify_final_preparation_artifacts(
        prepared["root"], prepared["request_path"], prepared["request_digest"],
        qualification_test_mode=True,
    )


def test_pre_registration_accepts_complete_final_like_fixture_without_scientific_state(qualification_prepared: dict) -> None:
    from backend.automl.v6.successor_qualification import PreRegistrationQualificationResult
    result = _qualify(qualification_prepared)
    assert isinstance(result, PreRegistrationQualificationResult)
    assert result.parity_attested_tasks == 58
    assert result.provenance == "QUALIFICATION_TEST_FIXTURE"
    assert not qualification_prepared["runner"].output_root.exists()
    assert not (qualification_prepared["root"] / PREPARATION / "qualification_results").exists()
    with pytest.raises((TypeError, AttributeError, ValueError)):
        qualification_prepared["runner"].require_fresh_approval(result, **qualification_prepared["kwargs"])


def _upgrade_qualification_to_v2(prepared: dict) -> dict:
    from backend.automl.v6.successor_qualification import QUALIFICATION_REQUEST_SCHEMA_V2
    from backend.automl.v6.successor_qualification_v2 import (
        STABLE_MODEL_SOURCE_SCHEMA, final_successor_resource_binding,
        model_readiness_policy_binding,
    )
    from backend.automl.v6.successor_model_identity import build_generation_semantics_identity

    request = copy.deepcopy(prepared["request"])
    attestor = "4" * 64
    options = {"seed": 7, "num_ctx": 8192, "temperature": 0.0,
               "top_p": 1.0, "top_k": 1, "num_predict": 2048}
    source = {
        "schema_version": STABLE_MODEL_SOURCE_SCHEMA,
        "model_name": "synthetic_model", "model_digest": "d" * 64,
        "server_version": "0.24.0", "ollama_runtime_bundle_identity": "2" * 64,
        "model_metadata_identity": "3" * 64,
        "tokenizer_identity": request["tokenizer_identity"],
        "format_schema_digest": "f" * 64,
        "explicit_options": options,
        "expected_environment": {"OLLAMA_*": {}},
        "external_attestor_identity": attestor,
    }
    source["model_generation_semantics_identity"] = build_generation_semantics_identity(
        model_name=source["model_name"], model_digest=source["model_digest"],
        model_metadata_digest=source["model_metadata_identity"],
        runtime_bundle_digest=source["ollama_runtime_bundle_identity"],
        server_version=source["server_version"], tokenizer_identity=source["tokenizer_identity"],
        format_schema_digest=source["format_schema_digest"], options=options,
        expected_environment=source["expected_environment"],
    )["canonical_digest"]
    source_path = prepared["root"] / PREPARATION / "synthetic_stable_model_identity.json"
    source_ref = _reference(source_path, prepared["root"], source, STABLE_MODEL_SOURCE_SCHEMA)
    request.update({
        "schema_version": QUALIFICATION_REQUEST_SCHEMA_V2,
        "runtime_source_file_count": 6,
        "successor_execution_spec_schema": SUCCESSOR_SPEC_SCHEMA_V3,
        "workload_authorization_schema": SUCCESSOR_AUTHORITY_SCHEMA_V2,
        "ollama_runtime_bundle_identity": source["ollama_runtime_bundle_identity"],
        "model_metadata_identity": source["model_metadata_identity"],
        "model_generation_semantics_identity": source["model_generation_semantics_identity"],
        "external_attestor_identity": attestor,
        "model_runtime_readiness_policy_identity": model_readiness_policy_binding(attestor)["canonical_digest"],
        "resource_policy_identity": final_successor_resource_binding()["canonical_digest"],
        "stable_model_identity_source": source_ref,
    })
    request_digest, _ = _write(prepared["request_path"], request)
    return {**prepared, "request": request, "request_digest": request_digest,
            "stable_source": source, "stable_source_path": source_path}


def test_pre_registration_v2_verifies_stable_bindings_and_returns_v2_result(qualification_prepared: dict) -> None:
    from backend.automl.v6.successor_qualification import PreRegistrationQualificationResultV2

    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    result = _qualify(prepared)
    assert isinstance(result, PreRegistrationQualificationResultV2)
    assert result.schema_version == "vixana.v6.pre-registration-qualification-result/2.0"
    assert result.ollama_runtime_bundle_identity == prepared["request"]["ollama_runtime_bundle_identity"]
    assert result.model_generation_semantics_identity == prepared["request"]["model_generation_semantics_identity"]
    assert result.parity_attested_tasks == 58
    assert not prepared["runner"].output_root.exists()


@pytest.mark.parametrize("field", [
    "runtime_source_file_count", "ollama_runtime_bundle_identity", "model_metadata_identity",
    "model_generation_semantics_identity", "external_attestor_identity",
    "model_runtime_readiness_policy_identity", "resource_policy_identity",
])
def test_pre_registration_v2_rejects_changed_identity(qualification_prepared: dict, field: str) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    request = copy.deepcopy(prepared["request"])
    request[field] = 7 if field == "runtime_source_file_count" else "0" * 64
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    with pytest.raises(ValueError):
        _qualify(prepared)


@pytest.mark.parametrize("field", [
    "successor_execution_spec_schema", "workload_authorization_schema",
    "runtime_source_identity", "roster_digest", "parity_attestation_inventory_digest",
])
def test_pre_registration_v2_rejects_changed_graph_or_contract(
    qualification_prepared: dict, field: str,
) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    request = copy.deepcopy(prepared["request"])
    request[field] = "0" * 64
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    with pytest.raises(ValueError):
        _qualify(prepared)


def test_pre_registration_v2_rejects_changed_stable_source(qualification_prepared: dict) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    source = copy.deepcopy(prepared["stable_source"])
    source["model_metadata_identity"] = "0" * 64
    _write(prepared["stable_source_path"], source)
    with pytest.raises(ValueError):
        _qualify(prepared)


@pytest.mark.parametrize("reference,member", [
    ("stable_model_identity_source", "canonical_digest"),
    ("materialization_inventory", "canonical_digest"),
    ("context_projection", "raw_sha256"),
])
def test_pre_registration_v2_rejects_changed_reference(
    qualification_prepared: dict, reference: str, member: str,
) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    request = copy.deepcopy(prepared["request"])
    request[reference][member] = "0" * 64
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    with pytest.raises(ValueError):
        _qualify(prepared)


def test_pre_registration_v2_rejects_changed_split_binding(qualification_prepared: dict) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    inventory = copy.deepcopy(prepared["inventory"])
    inventory["tasks"][0]["split_manifest_digest"] = "0" * 64
    request = copy.deepcopy(prepared["request"])
    request["materialization_inventory"] = _reference(
        prepared["inventory_path"], prepared["root"], inventory, SUCCESSOR_INVENTORY_SCHEMA,
    )
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    with pytest.raises(ValueError):
        _qualify(prepared)


def test_pre_registration_v2_rejects_duplicate_json_key_and_nonfinite(
    qualification_prepared: dict,
) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    raw = json.dumps(prepared["request"])
    prepared["request_path"].write_text(raw[:-1] + ',"qualification_id":"again"}')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _qualify(prepared)
    prepared["request_path"].write_text(raw[:-1] + ',"nonfinite":NaN}')
    with pytest.raises(ValueError, match="non-finite|nonfinite|JSON"):
        _qualify(prepared)


def test_pre_registration_v2_checks_production_parser_capability(
    qualification_prepared: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared = _upgrade_qualification_to_v2(qualification_prepared)
    monkeypatch.setattr(
        "backend.automl.v6.successor_qualification_v2.parse_successor_spec",
        lambda value: value,
    )
    with pytest.raises(ValueError, match="does not require"):
        _qualify(prepared)


@pytest.mark.parametrize("mutation", [
    "development_projection", "development_inventory", "wrong_inventory_digest",
    "wrong_context_digest", "wrong_runtime", "wrong_roster", "missing_parity",
    "relabel_fixture", "symlink_inventory", "missing_inventory_digest",
    "wrong_policy", "wrong_isolation", "wrong_prompt", "wrong_tokenizer",
    "unknown_scientific_field", "wrong_parity_inventory_digest", "path_traversal",
])
def test_pre_registration_rejects_broken_graph(qualification_prepared: dict, mutation: str) -> None:
    prepared = qualification_prepared
    request = copy.deepcopy(prepared["request"])
    root = prepared["root"]
    if mutation == "development_projection":
        projection = copy.deepcopy(prepared["projection"])
        projection["artifact_classification"] = DEVELOPMENT_FIXTURE
        request["context_projection"] = _reference(prepared["projection_path"], root, projection, PROJECTION_SCHEMA)
    elif mutation == "development_inventory":
        inventory = copy.deepcopy(prepared["inventory"])
        inventory["artifact_classification"] = DEVELOPMENT_FIXTURE
        request["materialization_inventory"] = _reference(prepared["inventory_path"], root, inventory, SUCCESSOR_INVENTORY_SCHEMA)
    elif mutation == "wrong_inventory_digest":
        request["materialization_inventory"]["canonical_digest"] = "0" * 64
    elif mutation == "wrong_context_digest":
        request["context_projection"]["raw_sha256"] = "0" * 64
    elif mutation == "wrong_runtime":
        request["runtime_source_identity"] = "0" * 64
    elif mutation == "wrong_roster":
        request["roster_digest"] = "0" * 64
    elif mutation == "missing_parity":
        request.pop("parity_attestation_inventory_digest")
    elif mutation == "relabel_fixture":
        request["provenance"] = "REAL_FINAL_PREPARATION"
    elif mutation == "symlink_inventory":
        alias = prepared["inventory_path"].parent / "alias.json"
        alias.symlink_to(prepared["inventory_path"])
        request["materialization_inventory"]["path"] = str(alias.relative_to(root))
    elif mutation == "missing_inventory_digest":
        request["materialization_inventory"].pop("canonical_digest")
    elif mutation == "wrong_policy":
        request["qualification_policy_identity"] = "0" * 64
    elif mutation == "wrong_isolation":
        request["isolation_policy"]["policy_source_sha256"] = "0" * 64
    elif mutation == "wrong_prompt":
        request["prompt_builder"]["identity"] = "0" * 64
    elif mutation == "wrong_tokenizer":
        request["tokenizer_identity"] = "0" * 64
    elif mutation == "unknown_scientific_field":
        request["alpha"] = 0.05
    elif mutation == "wrong_parity_inventory_digest":
        request["parity_attestation_inventory_digest"] = "0" * 64
    elif mutation == "path_traversal":
        request["context_projection"]["path"] = "../projection.json"
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    with pytest.raises((ValueError, FileNotFoundError)):
        _qualify(prepared)
    assert not prepared["runner"].output_root.exists()


def test_pre_registration_request_rejects_duplicate_key_and_oversize(qualification_prepared: dict) -> None:
    prepared = qualification_prepared
    raw = json.dumps(prepared["request"])
    prepared["request_path"].write_text(raw[:-1] + ',"qualification_id":"again"}')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        _qualify(prepared)
    prepared["request_path"].write_bytes(b" " * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match="size limit"):
        _qualify(prepared)


def test_pre_registration_request_symlink_is_rejected(qualification_prepared: dict) -> None:
    prepared = qualification_prepared
    alias = prepared["request_path"].with_name("alias.json")
    alias.symlink_to(prepared["request_path"])
    prepared["request_path"] = alias
    with pytest.raises(ValueError, match="symlink"):
        _qualify(prepared)


def test_development_spec_cannot_consume_final_like_qualification_fixture(qualification_prepared: dict) -> None:
    prepared = qualification_prepared
    spec = copy.deepcopy(prepared["spec"])
    spec["materialization_inventory"] = _reference(
        prepared["inventory_path"], prepared["root"], prepared["inventory"], SUCCESSOR_INVENTORY_SCHEMA,
    )
    spec["context_projection"] = _reference(
        prepared["projection_path"], prepared["root"], prepared["projection"], PROJECTION_SCHEMA,
    )
    spec_digest, _ = _write(prepared["spec_path"], spec)
    authority = copy.deepcopy(prepared["authorization"])
    authority["experiment_specification_digest"] = spec_digest
    authority_digest, _ = _write(prepared["authorization_path"], authority)
    with pytest.raises(ValueError, match="classification mismatch"):
        prepared["runner"].preflight(**{
            **prepared["kwargs"],
            "expected_specification_digest": spec_digest,
            "expected_authorization_digest": authority_digest,
        })
    assert not prepared["runner"].output_root.exists()


def test_qualification_fixture_cannot_be_used_as_scientific_approval(qualification_prepared: dict) -> None:
    from backend.automl.v6.gate6_authority import ExecutionCommitment, WorkloadAuthorization
    from backend.automl.v6.successor_runner import SuccessorPreflightApproval
    result = _qualify(qualification_prepared)
    assert not isinstance(result, (SuccessorPreflightApproval, ExecutionCommitment, WorkloadAuthorization))
    assert not hasattr(result, "output_namespace")
    assert not hasattr(result, "planned_fits")
    assert not hasattr(result, "authorization_digest")
    with pytest.raises(TypeError, match="scientific preflight approval required"):
        qualification_prepared["runner"].require_fresh_approval(result, **qualification_prepared["kwargs"])
    with pytest.raises((TypeError, KeyError, ValueError, AttributeError)):
        ExecutionCommitment.from_dict(asdict(result))
    from backend.automl.v6.authorization import ExecutionGuard, WorkloadKind
    with pytest.raises((TypeError, AttributeError)):
        ExecutionGuard().require(WorkloadKind.REAL_FIT, result, run_id="run_v6_qualification_test")
    from backend.automl.v6.gate6_authority import Gate6ExecutionAuthority
    authority = Gate6ExecutionAuthority()
    with pytest.raises((TypeError, AttributeError)):
        authority.register_execution_commitment(
            specification=None, authorization=None, commitment=result,
            base_authorization=None, policy=None, run_id="run_v6_qualification_test",
            task_id=29, task_manifest_digest="a" * 64,
        )
    assert authority.get_commitments() == ()
    from backend.automl.v6.agent_transport import (
        AgentCallRequest, AgentRole, ExecutionMode, ModelIdentity, OllamaAgentTransport,
    )
    client_creations = []
    request = AgentCallRequest(
        request_id="qualification_cannot_send", run_id="run_v6_qualification_test",
        role=AgentRole.FEATURE_PROPOSER, execution_mode=ExecutionMode.LIVE,
        context_digest="a" * 64, feature_schema_digest="b" * 64,
        prompt_template_version="test/1.0", prompt_digest="c" * 64,
        grammar_version="test/1.0", response_schema_version="test/1.0",
        parser_version="test/1.0", generation_policy_digest="d" * 64,
        model=ModelIdentity("test_model", "e" * 64, "f" * 64),
        logical_call_id="test_call", retry_index=0,
    )
    transport = OllamaAgentTransport(client_factory=lambda: client_creations.append("created"))
    with pytest.raises((TypeError, AttributeError)):
        transport.send(request, authorization=result)
    assert client_creations == []
    assert not qualification_prepared["runner"].output_root.exists()


def test_qualification_domain_is_not_a_scientific_task_role(qualification_prepared: dict) -> None:
    spec = copy.deepcopy(qualification_prepared["spec"])
    spec["task_role"] = "PRE_REGISTRATION_QUALIFICATION"
    with pytest.raises(ValueError, match="task_role"):
        parse_successor_spec(spec)


@pytest.mark.parametrize("fixture_status", ["QUALIFICATION_TEST_FIXTURE", "DEVELOPMENT_TEST_FIXTURE"])
def test_qualification_fixture_inner_marker_cannot_enter_scientific_preflight(
    qualification_prepared: dict, fixture_status: str,
) -> None:
    prepared = qualification_prepared
    runner = prepared["runner"]
    first_manifest = prepared["root"] / prepared["inventory"]["tasks"][0]["materialization_manifest_path"]
    manifest_payload = json.loads(first_manifest.read_text())
    manifest_payload["parity_verification_result"]["status"] = fixture_status
    _write(first_manifest, manifest_payload)
    request = prepared["request"]
    order, _ = runner._verify_roster(request)
    validation_fields = {
        "task_role": "LOCKED_EVALUATION",
        "roster_order": order,
        "runtime_source_identity": request["runtime_source_identity"],
        "runtime_identity_manifest_digest": request["runtime_identity_manifest_digest"],
        "materializer": request["materializer"],
        "feature_identity_schema": request["feature_identity_schema"],
        "context_projection": request["context_projection"],
        "tokenizer": {"identity": request["tokenizer_identity"]},
        "prompt_builder": request["prompt_builder"],
        "feature_program_grammar": {"identity": request["feature_program_grammar_identity"]},
        "context_budget_tokens": 6144,
    }
    projected = runner._verify_projection(validation_fields, prepared["projection"], order)
    fixture_entries = {
        task["task_id"]: {
            "openml_dataset_id": task["dataset_id"],
            "snapshot_manifest_digest": task["source_snapshot_digest"],
            "snapshot_manifest_path": task["source_snapshot_path"],
            "physical_dataset_content_digest": task["source_arff_sha256"],
            "physical_dataset_artifact": task["source_arff_path"],
            "task_manifest_digest": task["task_manifest_digest"],
            "task_manifest_path": task["task_manifest_path"],
            "development_nested_split_manifest_digest": task["split_manifest_digest"],
            "development_nested_split_manifest_path": task["split_manifest_path"],
        }
        for task in prepared["inventory"]["tasks"]
    }
    with pytest.raises(ValueError, match="test fixture cannot enter scientific preflight"):
        runner._verify_inventory(validation_fields, prepared["inventory"], projected, order, fixture_entries)


def test_fixture_relabel_to_real_mode_rejects_frozen_source(qualification_prepared: dict) -> None:
    prepared = qualification_prepared
    request = copy.deepcopy(prepared["request"])
    request["provenance"] = "REAL_FINAL_PREPARATION"
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    from backend.automl.v6.successor_qualification import qualify_final_preparation_artifacts
    with pytest.raises(ValueError, match="frozen roster source identity"):
        qualify_final_preparation_artifacts(
            prepared["root"], prepared["request_path"], prepared["request_digest"],
        )
    assert not prepared["runner"].output_root.exists()


def test_qualification_rejects_inner_provenance_stripping_and_parity_mutation(qualification_prepared: dict) -> None:
    prepared = qualification_prepared
    task = prepared["inventory"]["tasks"][0]
    manifest_path = prepared["root"] / task["materialization_manifest_path"]
    manifest = json.loads(manifest_path.read_text())
    manifest["parity_verification_result"] = {"status": "EXACT_EQUALITY"}
    task["materialization_manifest_digest"], _ = _write(manifest_path, manifest)
    parity_path = prepared["root"] / task["parity_attestation_path"]
    parity = json.loads(parity_path.read_text())
    parity["materialization_manifest_digest"] = task["materialization_manifest_digest"]
    parity["parity_checker_identity"] = "independent-checker"
    task["parity_attestation_digest"], _ = _write(parity_path, parity)
    projection = copy.deepcopy(prepared["projection"])
    projection["tasks"][0]["materialization_manifest_digest"] = task["materialization_manifest_digest"]
    request = copy.deepcopy(prepared["request"])
    request["context_projection"] = _reference(prepared["projection_path"], prepared["root"], projection, PROJECTION_SCHEMA)
    prepared["inventory"]["context_projection_digest"] = request["context_projection"]["canonical_digest"]
    request["materialization_inventory"] = _reference(prepared["inventory_path"], prepared["root"], prepared["inventory"], SUCCESSOR_INVENTORY_SCHEMA)
    request["parity_attestation_inventory_digest"] = canonical_digest([
        {"task_id": item["task_id"], "digest": item["parity_attestation_digest"]}
        for item in prepared["inventory"]["tasks"]
    ])
    prepared["request_digest"], _ = _write(prepared["request_path"], request)
    with pytest.raises(ValueError, match="qualification fixture provenance absent"):
        _qualify(prepared)
    assert not prepared["runner"].output_root.exists()
