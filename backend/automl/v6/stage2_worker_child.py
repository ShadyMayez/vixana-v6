"""Dormant all-fit Stage 2 child.  No physical step is currently allowlisted.

The complete deterministic plan is authenticated before any learned operation.
Preprocessing, fitted feature operators and estimator fitting all occur inside
the same supervisor-launched child/cgroup.  Completion binds learned state and
prediction bytes after execution rather than guessing state before dispatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any


def _sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
        return digest.hexdigest()


def verify_stage2_no_fit_request(req: dict[str, Any]) -> Any:
    """Test-only worker-boundary parsing, with no token or physical capability."""
    from .canonical import canonical_digest
    from .stage2_execution_contract import Stage2ExecutionPlan, Stage2PlanError
    if (req.get("schema_version") != "vixana.v6.stage2-worker-request/1"
            or "authorization_token" in req
            or req.get("non_fitting_sentinel") or req.get("dry_run")):
        raise Stage2PlanError("No-fit request may carry only an unpermitted deterministic plan")
    digest = req.get("worker_request_digest")
    if not isinstance(digest, str) or digest != canonical_digest({
        k: v for k, v in req.items() if k != "worker_request_digest"
    }):
        raise Stage2PlanError("No-fit worker request digest mismatch")
    plan = Stage2ExecutionPlan.from_dict(req["stage2_plan"])
    if (req.get("stage2_plan_digest") != plan.digest
            or req.get("candidate_digest") != plan.candidate_digest
            or req.get("fold_idx") != plan.fold_idx
            or req.get("environment_digest") != plan.environment_digest):
        raise Stage2PlanError("No-fit worker request plan binding mismatch")
    return plan


def verify_stage2_worker_request(req: dict[str, Any]) -> Any:
    """Fail closed before importing fitting backends or touching learned state."""
    from .canonical import canonical_digest
    from .stage2_execution_contract import (
        STAGE2_SCOPE, STAGE2_STEP_ID, Stage2ExecutionPlan, Stage2PlanError,
        runtime_environment_digest, validate_frozen_native_qualification_plan,
    )
    from .trial_authority import (
        AUTHORIZED_SCOPES, AUTHORIZED_STEP_IDS, AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT,
        TRIAL_AUTHORITY_SCHEMA_VERSION, TrialExecutionToken,
    )
    from .bounded_improvement_controller import SupervisorLaunchGrant

    if req.get("schema_version") != "vixana.v6.stage2-worker-request/1":
        raise Stage2PlanError("Unknown Stage 2 worker request version")
    if req.get("non_fitting_sentinel") or req.get("dry_run"):
        raise Stage2PlanError("Stage 2 child is reserved for physical trials; use the no-launch test supervisor")
    digest = req.get("worker_request_digest")
    if not isinstance(digest, str) or digest != canonical_digest({
        k: v for k, v in req.items() if k not in ("worker_request_digest", "authorization_token")
    }):
        raise Stage2PlanError("Worker request digest mismatch")
    plan = Stage2ExecutionPlan.from_dict(req["stage2_plan"])
    if (req.get("stage2_plan_digest") != plan.digest
            or req.get("candidate_digest") != plan.candidate_digest
            or req.get("fold_idx") != plan.fold_idx
            or req.get("environment_digest") != plan.environment_digest):
        raise Stage2PlanError("Worker request and Stage 2 plan are not identical")
    if plan.step_id != STAGE2_STEP_ID or plan.scope != STAGE2_SCOPE:
        raise Stage2PlanError("Wrong Stage 2 step or scope")
    validate_frozen_native_qualification_plan(plan)

    # The current engineering candidate must refuse here.  Even a structurally
    # valid request may never perform learned preprocessing without the future
    # separately reviewed source and owner's numeric authorization.
    if (STAGE2_STEP_ID not in AUTHORIZED_STEP_IDS_FOR_PHYSICAL_FIT
            or STAGE2_STEP_ID not in AUTHORIZED_STEP_IDS
            or STAGE2_SCOPE not in AUTHORIZED_SCOPES):
        raise PermissionError("Stage 2 physical-fit scope is inactive")
    if runtime_environment_digest(plan.source_manifest_sha256, Path(req["dependency_lock_path"])) != plan.environment_digest:
        raise PermissionError("Stage 2 interpreter or dependency identity mismatch")

    auth = req.get("authorization_token")
    if not isinstance(auth, dict) or auth.get("worker_request_digest") != digest:
        raise PermissionError("Missing or mismatched genuine trial token")
    try:
        token = TrialExecutionToken(**auth)
        if (not token.signature or token.schema_version != TRIAL_AUTHORITY_SCHEMA_VERSION
                or token.step_id != STAGE2_STEP_ID or token.scope != STAGE2_SCOPE
                or token.fixture_id != plan.fixture_id
                or token.content_commitment != plan.content_commitment
                or token.split_digest != plan.split_digest
                or token.candidate_digest != plan.candidate_digest
                or token.fold_idx != plan.fold_idx
                or token.environment_digest != plan.environment_digest
                or token.authorized_learner_id != plan.candidate["learner_id"]
                or token.max_worker_memory_bytes != plan.memory_max_bytes
                or token.aggregate_memory_ceiling_bytes != plan.aggregate_ceiling_bytes
                or token.deadline_seconds != plan.deadline_seconds
                or token.max_fits != 1):
            raise ValueError("Token identity or resource mismatch")
        import time
        if not (math.isfinite(token.issued_at) and math.isfinite(token.expires_at)
                and token.issued_at <= time.time() < token.expires_at):
            raise ValueError("Token validity interval mismatch")
    except Exception as exc:
        raise PermissionError("Stage 2 token authentication failed") from exc

    raw_grant = os.environ.get("VIXANA_SUPERVISOR_LAUNCH_GRANT")
    handle = os.environ.get("VIXANA_SUPERVISOR_LAUNCH_HANDLE")
    if not raw_grant or not handle:
        raise PermissionError("Missing trusted supervisor launch context")
    try:
        grant = SupervisorLaunchGrant(**json.loads(raw_grant))
        if (grant.token_id != token.token_id
                or grant.worker_request_digest != digest
                or grant.candidate_digest != plan.candidate_digest
                or grant.fold_idx != plan.fold_idx):
            raise ValueError("Launch grant mismatch")
    except Exception as exc:
        raise PermissionError("Stage 2 supervisor launch grant invalid") from exc

    source_root = Path(req["source_root"]).resolve()
    if source_root != Path(__file__).resolve().parents[3]:
        raise PermissionError("Child imported source from an unexpected root")
    manifest_path = Path(req["source_manifest_path"])
    if manifest_path.is_symlink() or not manifest_path.is_file() or _sha256_file(manifest_path) != plan.source_manifest_sha256:
        raise PermissionError("Stage 2 source manifest identity mismatch")
    manifest = json.loads(manifest_path.read_text())
    if not isinstance(manifest, dict) or len(manifest) < 576:
        raise PermissionError("Incomplete Stage 2 source manifest")
    for rel, expected_sha in manifest.items():
        path = Path(rel)
        candidate = source_root / path
        if path.is_absolute() or ".." in path.parts or candidate.is_symlink() or not candidate.is_file():
            raise PermissionError("Unsafe source-manifest entry")
        if _sha256_file(candidate) != expected_sha:
            raise PermissionError(f"Stage 2 source drift: {rel}")
    from .stage2_supervisor_gate import (
        STAGE2_PUBLIC_KEY_HEX, request_prefit_attestation,
    )
    socket_path = os.environ.get("VIXANA_STAGE2_PREFIT_GATE_SOCKET")
    if not STAGE2_PUBLIC_KEY_HEX or not socket_path:
        raise PermissionError("Stage 2 supervisor pre-fit gate is inactive")
    request_prefit_attestation(
        socket_path=socket_path, request_digest=digest,
        token_id=token.token_id, grant_digest=canonical_digest(grant.to_dict()),
        public_key_hex=STAGE2_PUBLIC_KEY_HEX, unit_name=grant.unit_name,
    )
    return plan


def execute_stage2_worker_request(req: dict[str, Any]) -> dict[str, Any]:
    """Physical code path, unreachable while the Stage 2 allowlist is empty."""
    plan = verify_stage2_worker_request(req)
    from .stage2_execution_contract import (
        STAGE2_COMPLETION_SCHEMA, validate_stage2_plan, verify_stage2_completion,
        learned_state_evidence_bytes,
    )
    from .stage2_fit_accounting import (
        FitOperationAccountant, active_fit_accounting, before_fit_operation,
    )
    from .trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY
    from .data_transformation_pipeline import DataTransformationPipeline
    from .lineage import RowSetIdentity
    from .prediction_contracts import align_encoded_probabilities, encode_targets, prediction_vectors
    from .modeling_worker_child import _build_estimator
    import joblib
    import numpy as np

    program, view, candidate = validate_stage2_plan(plan)
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(plan.fixture_id)
    index = {row_id: i for i, row_id in enumerate(fixture.row_ids)}
    columns = [col for col in fixture.dataset_records if col != fixture.target_column]
    train_data = {col: [fixture.dataset_records[col][index[row]] for row in plan.train_row_ids] for col in columns}
    val_data = {col: [fixture.dataset_records[col][index[row]] for row in plan.val_row_ids] for col in columns}
    train_targets = [fixture.dataset_records[fixture.target_column][index[row]] for row in plan.train_row_ids]
    accountant = FitOperationAccountant(plan.planned_fit_operations)
    with active_fit_accounting(accountant):
        pipeline = DataTransformationPipeline(
            pipeline_id=f"dtp_{candidate.candidate_id}", feature_view_spec=view,
            preprocessing_program=program, declared_complexity=candidate.declared_complexity,
        )
        fitted = pipeline.fit(
            train_data=train_data, seed=candidate.seed + plan.fold_idx,
            training_partition_digest=plan.fold_digest, train_row_ids=plan.train_row_ids,
            search_membership=RowSetIdentity.from_rows((*plan.train_row_ids, *plan.val_row_ids)),
            excluded_rows=RowSetIdentity.from_rows(plan.val_row_ids),
        )
        train_view = fitted.transform(train_data, row_ids=plan.train_row_ids)
        val_view = fitted.transform(val_data, row_ids=plan.val_row_ids)
        if train_view.feature_names != val_view.feature_names or train_view.row_ids != plan.train_row_ids or val_view.row_ids != plan.val_row_ids:
            raise ValueError("Train/validation transformed representation mismatch")
        train_x = train_view.to_dense_matrix(max_allowed_bytes=plan.memory_max_bytes)
        val_x = val_view.to_dense_matrix(max_allowed_bytes=plan.memory_max_bytes)
        if not np.isfinite(train_x).all() or not np.isfinite(val_x).all():
            raise ValueError("Non-finite transformed data")
        train_y = encode_targets(train_targets, plan.class_order)
        estimator = _build_estimator(
            learner_id=candidate.learner_id, task_type=candidate.task_type.value,
            hyperparameters=candidate.hyperparameters, seed=candidate.seed + plan.fold_idx,
            thread_limit=plan.thread_limit,
            native_categorical_indices=list(train_view.native_categorical_indices),
        )
        before_fit_operation("estimator_fit", candidate.candidate_digest)
        estimator.fit(train_x, train_y)
        raw_probability = estimator.predict_proba(val_x)
        aligned = align_encoded_probabilities(raw_probability, estimator.classes_, plan.class_order)
        y_pred, y_proba = prediction_vectors(aligned, plan.class_order)

    if accountant.observed != plan.planned_fit_operations:
        raise ValueError("Executed primitive fit-operation vector differs from committed plan")
    output_path = Path(req["output_artifact_path"])
    prediction_path = Path(req["prediction_artifact_path"])
    state_path = Path(req["learned_state_artifact_path"])
    if (output_path.exists() or output_path.is_symlink()
            or prediction_path.exists() or prediction_path.is_symlink()
            or state_path.exists() or state_path.is_symlink()):
        raise FileExistsError("Stage 2 output artifacts must be new")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prediction_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(estimator, output_path)
    reloaded = joblib.load(output_path)
    if not np.allclose(aligned, align_encoded_probabilities(reloaded.predict_proba(val_x), reloaded.classes_, plan.class_order), rtol=1e-12, atol=1e-12):
        raise ValueError("Serialized model reload prediction mismatch")
    pred_payload = {
        "schema_version": "vixana.v6.stage2-scored-predictions/1",
        "plan_digest": plan.digest, "val_row_ids": list(plan.val_row_ids),
        "class_order": list(plan.class_order), "y_pred": list(y_pred),
        "y_proba": [[float(p) for p in row] for row in y_proba],
        "fitted_state_digest": fitted.state_digest,
    }
    pred_bytes = json.dumps(pred_payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    fd = os.open(prediction_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(pred_bytes); stream.flush(); os.fsync(stream.fileno())
    state_bytes = learned_state_evidence_bytes(fitted)
    fd = os.open(state_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(state_bytes); stream.flush(); os.fsync(stream.fileno())
    completion = {
        "schema_version": STAGE2_COMPLETION_SCHEMA, "execution_kind": "PHYSICAL_FIT",
        "plan_digest": plan.digest, "fitted_state_digest": fitted.state_digest,
        "prediction_sha256": hashlib.sha256(pred_bytes).hexdigest(),
        "learned_state_sha256": hashlib.sha256(state_bytes).hexdigest(),
        "model_sha256": _sha256_file(output_path),
        "fit_operations": dict(accountant.observed),
        "fit_accounting_events": accountant.receipt()["events"],
    }
    verify_stage2_completion(plan, completion, pred_bytes, state_bytes)
    return {
        "schema_version": "vixana.v6.stage2-worker-response/1", "status": "SUCCESS",
        "outcome": "SUCCESS", "model_constructed": True, "model_fitted": True,
        "candidate_digest": plan.candidate_digest, "fold_idx": plan.fold_idx,
        "predictions": [[float(p) for p in row] for row in y_proba],
        "class_labels": list(plan.class_order),
        "prediction_artifact_path": str(prediction_path),
        "prediction_artifact_hash": completion["prediction_sha256"],
        "artifact_path": str(output_path), "artifact_sha256": completion["model_sha256"],
        "stage2_completion": completion,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request-path", type=Path, required=True)
    parser.add_argument("--response-path", type=Path, required=True)
    args = parser.parse_args()
    try:
        request = json.loads(args.request_path.read_text())
        response = execute_stage2_worker_request(request)
        fd = os.open(args.response_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(response, stream, sort_keys=True, allow_nan=False)
            stream.flush(); os.fsync(stream.fileno())
        return 0
    except Exception as exc:
        sys.stderr.write(f"Stage 2 worker refused: {type(exc).__name__}: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
