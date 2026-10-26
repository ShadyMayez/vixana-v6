"""Real-fit child subprocess for Gate 6.

Owns deferred backend resolution, estimator construction, fitting, prediction,
serialization, reload verification probe, and milestone telemetry.
The parent coordinator remains strictly backend-runtime-free.
"""

from __future__ import annotations

import hashlib
import json
import os
import resource
import sys
import time
from contextlib import nullcontext
from pathlib import Path

from typing import Any, Callable

from .contracts import PredictionKind, TaskType
from .gate6_types import DatasetRole
from .gate6_worker import (
    ChildMilestoneTelemetry,
    RealWorkerFitRequest,
    RealWorkerFitResponse,
    ReloadVerificationRecord,
    WorkerInputBundle,
    WorkerPredictionPayload,
    align_probability_columns,
)


MAX_WORKER_REQUEST_BYTES = 1024 * 1024
MAX_REFERENCE_BUNDLE_BYTES = 32 * 1024 * 1024


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _peak_rss_bytes() -> int:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KiB; macOS reports bytes. Gate 6 targets Linux.
    return int(value * 1024)


def execute_real_worker(
    *,
    adapter_resolver: Callable[[str], type[Any]] | None = None,
    direct_test_mode: bool = False,
) -> int:
    child_start_monotonic = time.monotonic()
    provenance_state: dict[str, Any] | None = None
    def emit(resp: RealWorkerFitResponse) -> None:
        if provenance_state is not None and provenance_state["started"] and not provenance_state["finished"]:
            from .physical_fit_provenance import finish_physical_fit
            outcome = "COMPLETED" if resp.status == "COMPLETED" else "FAILED"
            finish_physical_fit(
                provenance_state, outcome,
                None if outcome == "COMPLETED" else (resp.reason_code or resp.status),
                Path(resp.artifact_path) if resp.artifact_path else None,
                Path(request.prediction_output_path) if resp.status == "COMPLETED" else None,
            )
        sys.stdout.write(json.dumps(resp.to_dict()))

    # Reject unauthorized test hook in child environment immediately
    if "_VIXANA_PRIVATE_RESOLVER_HOOK" in os.environ:
        sys.stderr.write("Unauthorized environment variable present: _VIXANA_PRIVATE_RESOLVER_HOOK\n")
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="UNAUTHORIZED_TEST_HOOK_ENV_DETECTED",
            fit_called=False,
            milestones=ChildMilestoneTelemetry(child_start_monotonic=child_start_monotonic),
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    request_validated_monotonic: float | None = None
    backend_import_complete_monotonic: float | None = None
    fit_start_monotonic: float | None = None
    fit_end_monotonic: float | None = None
    predict_end_monotonic: float | None = None
    serialize_end_monotonic: float | None = None
    reload_end_monotonic: float | None = None
    reload_predict_end_monotonic: float | None = None

    fit_called = False

    raw_stdin = sys.stdin.read(MAX_WORKER_REQUEST_BYTES + 1)
    if not raw_stdin.strip():
        return 1
    if len(raw_stdin.encode("utf-8")) > MAX_WORKER_REQUEST_BYTES:
        sys.stderr.write("Worker request exceeds structured input limit\n")
        return 2

    try:
        raw_request = json.loads(raw_stdin)
    except Exception as exc:
        sys.stderr.write(f"Malformed worker request JSON: {exc}\n")
        return 2

    if not isinstance(raw_request, dict):
        sys.stderr.write("Worker request must be a JSON object\n")
        return 2

    expected_nonce = os.environ.get("VIXANA_GATE6_LAUNCH_NONCE")
    request_nonce = raw_request.get("launch_nonce")
    if expected_nonce is not None or request_nonce is not None:
        if request_nonce != expected_nonce:
            sys.stderr.write(
                f"Nonce mismatch: expected {expected_nonce}, got {request_nonce}\n"
            )
            return 3

    # Schema & identity validation
    try:
        request = RealWorkerFitRequest.from_dict(raw_request)
    except Exception as exc:
        sys.stderr.write(f"Request schema validation failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(child_start_monotonic=child_start_monotonic)
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code=f"REQUEST_SCHEMA_FAILED:{type(exc).__name__}",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    request_validated_monotonic = time.monotonic()

    # Work dir and input bundle custody check
    work_dir = (
        Path(request.work_dir).resolve()
        if request.work_dir
        else Path(request.output_artifact_path).parent.resolve()
    )

    input_bundle_path = Path(request.input_bundle_path)
    try:
        resolved_bundle = input_bundle_path.resolve()
        inside_custody_bundle = (
            resolved_bundle.is_relative_to(work_dir)
            and resolved_bundle != work_dir
        )
    except Exception:
        inside_custody_bundle = False

    if (
        not inside_custody_bundle
        or os.path.islink(input_bundle_path)
        or not input_bundle_path.is_file()
    ):
        sys.stderr.write(f"Input bundle path outside custody: {input_bundle_path}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="INPUT_BUNDLE_PATH_OUTSIDE_CUSTODY",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # Input bundle digest verification before backend import
    if input_bundle_path.stat().st_size > MAX_REFERENCE_BUNDLE_BYTES:
        sys.stderr.write("Input bundle exceeds structured input limit\n")
        return 2
    bundle_bytes = input_bundle_path.read_bytes()
    bundle_digest = hashlib.sha256(bundle_bytes).hexdigest()
    if bundle_digest != request.input_bundle_digest:
        sys.stderr.write(
            f"Input bundle digest mismatch: expected {request.input_bundle_digest}, got {bundle_digest}\n"
        )
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="INPUT_BUNDLE_DIGEST_MISMATCH",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    ref_bundle: Any = None
    try:
        raw_bundle = json.loads(bundle_bytes.decode("utf-8"))
        schema_ver = raw_bundle.get("schema_version", "")
        if schema_ver in {
            "vixana.v6.worker-control-reference-bundle/1.0",
            "vixana.v6.worker-control-reference-bundle/2.0",
        }:
            from .worker_reconstruction import WorkerControlReferenceBundle
            ref_bundle = WorkerControlReferenceBundle.from_dict(raw_bundle)
            if (ref_bundle.outer_capability_path is not None
                    and ref_bundle.execution_commitment_id != request.execution_commitment_digest):
                raise ValueError("outer capability commitment differs from fit request")
            bundle = None
            eval_rids = ref_bundle.eval_row_ids
        elif schema_ver == "vixana.v6.worker-input-bundle/1.0":
            bundle = WorkerInputBundle.from_dict(raw_bundle)
            if bundle.dataset_role is DatasetRole.LOCKED_EVALUATION:
                sys.stderr.write("LOCKED_EVALUATION role forbidden in worker input bundle\n")
                telemetry = ChildMilestoneTelemetry(
                    child_start_monotonic=child_start_monotonic,
                    request_validated_monotonic=request_validated_monotonic,
                )
                resp = RealWorkerFitResponse(
                    status="INTEGRITY_FAILED",
                    reason_code="LOCKED_EVALUATION_FORBIDDEN",
                    fit_called=False,
                    milestones=telemetry,
                    peak_rss_bytes=_peak_rss_bytes(),
                )
                emit(resp)
                return 0
            eval_rids = bundle.eval_row_ids
        else:
            raise ValueError(f"unsupported input bundle schema: {schema_ver}")
    except Exception as exc:
        sys.stderr.write(f"Input bundle parsing failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code=f"INPUT_BUNDLE_MALFORMED:{type(exc).__name__}",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    eval_row_digest = (
        ref_bundle.evaluation_row_ids_digest
        if ref_bundle is not None and ref_bundle.split_manifest_path and not eval_rids
        else hashlib.sha256(json.dumps(list(eval_rids)).encode("utf-8")).hexdigest()
    )
    if eval_row_digest != request.evaluation_row_ids_digest:
        sys.stderr.write(
            f"Evaluation row IDs digest mismatch: expected {request.evaluation_row_ids_digest}, got {eval_row_digest}\n"
        )
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="EVALUATION_ROW_IDS_DIGEST_MISMATCH",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # Path confinement checks (must happen before backend import and fit boundary)
    artifact_path = Path(request.output_artifact_path)
    try:
        resolved_art = artifact_path.resolve()
        inside_custody_art = (
            resolved_art.is_relative_to(work_dir)
            and resolved_art != work_dir
        )
    except Exception:
        inside_custody_art = False

    if not inside_custody_art or os.path.islink(artifact_path):
        sys.stderr.write(f"Output artifact path outside custody: {artifact_path}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="ARTIFACT_PATH_OUTSIDE_CUSTODY",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    pred_path = Path(request.prediction_output_path)
    try:
        resolved_pred = pred_path.resolve()
        inside_custody_pred = (
            resolved_pred.is_relative_to(work_dir)
            and resolved_pred != work_dir
        )
    except Exception:
        inside_custody_pred = False

    if not inside_custody_pred or os.path.islink(pred_path):
        sys.stderr.write(f"Prediction output path outside custody: {pred_path}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="PREDICTION_PATH_OUTSIDE_CUSTODY",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # DEFERRED BACKEND IMPORT: only after request & input bundle validation
    if ref_bundle is not None and ref_bundle.search_scope_proof_path is None:
        ds_p = Path(ref_bundle.dataset_artifact_path)
        if not ds_p.is_file():
            sys.stderr.write(f"Dataset artifact path not found: {ref_bundle.dataset_artifact_path}\n")
            telemetry = ChildMilestoneTelemetry(
                child_start_monotonic=child_start_monotonic,
                request_validated_monotonic=request_validated_monotonic,
            )
            resp = RealWorkerFitResponse(
                status="INTEGRITY_FAILED",
                reason_code="DATASET_ARTIFACT_NOT_FOUND",
                fit_called=False,
                milestones=telemetry,
                peak_rss_bytes=_peak_rss_bytes(),
            )
            emit(resp)
            return 0
        ds_digest = _sha256_file(ds_p)
        if ds_digest != ref_bundle.dataset_artifact_digest:
            sys.stderr.write(
                f"Dataset digest mismatch: expected {ref_bundle.dataset_artifact_digest}, got {ds_digest}\n"
            )
            telemetry = ChildMilestoneTelemetry(
                child_start_monotonic=child_start_monotonic,
                request_validated_monotonic=request_validated_monotonic,
            )
            resp = RealWorkerFitResponse(
                status="INTEGRITY_FAILED",
                reason_code="DATASET_ARTIFACT_DIGEST_MISMATCH",
                fit_called=False,
                milestones=telemetry,
                peak_rss_bytes=_peak_rss_bytes(),
            )
            emit(resp)
            return 0
    if ref_bundle is not None:
        try:
            from .worker_reconstruction import reconstruct_worker_matrices
            bundle = reconstruct_worker_matrices(ref_bundle)
            reconstructed_eval_digest = hashlib.sha256(
                json.dumps(list(bundle.eval_row_ids)).encode("utf-8")
            ).hexdigest()
            if reconstructed_eval_digest != request.evaluation_row_ids_digest:
                raise ValueError("Reconstructed evaluation row IDs digest mismatch")
            eval_row_digest = reconstructed_eval_digest
        except Exception as exc:
            sys.stderr.write(f"Worker reconstruction failed: {exc}\n")
            telemetry = ChildMilestoneTelemetry(
                child_start_monotonic=child_start_monotonic,
                request_validated_monotonic=request_validated_monotonic,
            )
            resp = RealWorkerFitResponse(
                status="INTEGRITY_FAILED",
                reason_code=f"WORKER_RECONSTRUCTION_FAILED:{type(exc).__name__}",
                fit_called=False,
                milestones=telemetry,
                peak_rss_bytes=_peak_rss_bytes(),
            )
            emit(resp)
            return 0
    try:
        if adapter_resolver is not None:
            adapter_cls = adapter_resolver(request.learner_id)
        else:
            from .learner_adapters import resolve_learner_adapter

            adapter_cls = resolve_learner_adapter(request.learner_id)

        init_kwargs: dict[str, Any] = {
            "learner_id": request.learner_id,
            "configuration": request.estimator_configuration,
            "seed": request.seed,
            "thread_limit": request.thread_limit,
        }
        import inspect
        sig = inspect.signature(adapter_cls.__init__)
        if "task_type" in sig.parameters:
            init_kwargs["task_type"] = bundle.task_type
        adapter = adapter_cls(**init_kwargs)
    except Exception as exc:
        sys.stderr.write(f"Adapter resolution failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code=f"ADAPTER_RESOLUTION_FAILED:{type(exc).__name__}",
            fit_called=False,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    backend_import_complete_monotonic = time.monotonic()

    try:
        from .physical_fit_provenance import worker_fit_base, physical_fit_context
        fit_base = worker_fit_base(
            work_dir=work_dir, request=request, raw_bundle=raw_bundle,
            direct_test_mode=direct_test_mode,
        )
    except Exception as exc:
        sys.stderr.write(f"Physical fit provenance validation failed: {exc}\n")
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED", reason_code=f"FIT_PROVENANCE_FAILED:{type(exc).__name__}",
            fit_called=False,
            milestones=ChildMilestoneTelemetry(child_start_monotonic=child_start_monotonic),
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # FIT BOUNDARY: crossing here sets fit_called = True
    try:
        if ref_bundle is not None and ref_bundle.search_scope_proof_path is not None:
            from .sealed_artifact import write_sealed_artifact
            write_sealed_artifact(work_dir / "fit_started.json", {
                "schema_version": "vixana.v6.scoped-fit-milestone/1.0",
                "milestone": "FIT_STARTED",
                "attempt_id": request.attempt_id,
                "planned_fit_id": request.planned_fit_id,
                "execution_commitment_digest": request.execution_commitment_digest,
                "search_scope_proof_digest": ref_bundle.search_scope_proof_digest,
            })
        fit_called = True
        fit_start_monotonic = time.monotonic()
        with (physical_fit_context(fit_base, work_dir) if fit_base is not None else nullcontext()) as provenance_state:
            fitted = adapter.fit(bundle=bundle)
        fit_end_monotonic = time.monotonic()
        if ref_bundle is not None and ref_bundle.search_scope_proof_path is not None:
            write_sealed_artifact(work_dir / "fit_completed.json", {
                "schema_version": "vixana.v6.scoped-fit-milestone/1.0",
                "milestone": "FIT_COMPLETED",
                "attempt_id": request.attempt_id,
                "planned_fit_id": request.planned_fit_id,
                "execution_commitment_digest": request.execution_commitment_digest,
                "search_scope_proof_digest": ref_bundle.search_scope_proof_digest,
            })
    except Exception as exc:
        sys.stderr.write(f"Adapter fit failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=None,
        )
        resp = RealWorkerFitResponse(
            status="FIT_FAILED" if fit_called else "INTEGRITY_FAILED",
            reason_code=f"ESTIMATOR_FIT_FAILED:{type(exc).__name__}" if fit_called else f"FIT_BOUNDARY_MILESTONE_FAILED:{type(exc).__name__}",
            fit_called=fit_called,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # PREDICTION BOUNDARY
    try:
        predictions, class_order = adapter.predict(fitted, bundle.eval_features)
        predict_end_monotonic = time.monotonic()
    except Exception as exc:
        sys.stderr.write(f"Adapter predict failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=fit_end_monotonic,
            predict_end_monotonic=None,
        )
        resp = RealWorkerFitResponse(
            status="FIT_FAILED",
            reason_code=f"PREDICT_FAILED:{type(exc).__name__}",
            fit_called=True,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    try:
        if request.expected_prediction_kind is PredictionKind.PROBABILITY:
            predictions = align_probability_columns(
                predictions, tuple(class_order), tuple(request.expected_class_order),
            )
            class_order = tuple(request.expected_class_order)
        elif tuple(class_order) != tuple(request.expected_class_order):
            raise ValueError("scalar prediction class domain differs")
    except ValueError as exc:
        sys.stderr.write(f"Class order mismatch: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=fit_end_monotonic,
            predict_end_monotonic=predict_end_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="CLASS_ORDER_MISMATCH",
            fit_called=True,
            class_order=tuple(class_order),
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # ARTIFACT SERIALIZATION
    artifact_path = Path(request.output_artifact_path)
    try:
        resolved_art = artifact_path.resolve()
        inside_custody_art = (
            resolved_art.is_relative_to(work_dir)
            and resolved_art != work_dir
        )
    except Exception:
        inside_custody_art = False

    if not inside_custody_art or os.path.islink(artifact_path):
        sys.stderr.write(f"Output artifact path outside custody: {artifact_path}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=fit_end_monotonic,
            predict_end_monotonic=predict_end_monotonic,
        )
        resp = RealWorkerFitResponse(
            status="INTEGRITY_FAILED",
            reason_code="ARTIFACT_PATH_OUTSIDE_CUSTODY",
            fit_called=True,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    try:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        adapter.save(fitted, str(artifact_path))
        serialize_end_monotonic = time.monotonic()
        artifact_bytes = artifact_path.read_bytes()
        artifact_digest = hashlib.sha256(artifact_bytes).hexdigest()
    except Exception as exc:
        sys.stderr.write(f"Artifact save failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=fit_end_monotonic,
            predict_end_monotonic=predict_end_monotonic,
            serialize_end_monotonic=None,
        )
        resp = RealWorkerFitResponse(
            status="FIT_FAILED",
            reason_code=f"SERIALIZE_FAILED:{type(exc).__name__}",
            fit_called=True,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # CHILD-OWNED RELOAD VERIFICATION PROBE
    try:
        reloaded_estimator = adapter.load(str(artifact_path))
        reload_end_monotonic = time.monotonic()
    except Exception as exc:
        sys.stderr.write(f"Artifact reload failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=fit_end_monotonic,
            predict_end_monotonic=predict_end_monotonic,
            serialize_end_monotonic=serialize_end_monotonic,
            reload_end_monotonic=None,
        )
        reload_record = ReloadVerificationRecord(
            artifact_digest=artifact_digest,
            original_prediction_payload_digest="0" * 64,
            reload_prediction_digest="0" * 64,
            comparison_method_id="EXACT_BITWISE_EQUALITY_V1",
            comparison_passed=False,
            class_order=tuple(class_order),
            evaluation_row_ids_digest=eval_row_digest,
        )
        resp = RealWorkerFitResponse(
            status="RELOAD_VERIFICATION_FAILED",
            reason_code=f"RELOAD_DESERIALIZE_FAILED:{type(exc).__name__}",
            fit_called=True,
            artifact_path=str(artifact_path),
            artifact_digest=artifact_digest,
            artifact_bytes=len(artifact_bytes),
            class_order=tuple(class_order),
            reload_verification=reload_record,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    try:
        reload_predictions, reload_class_order = adapter.predict(
            reloaded_estimator, bundle.eval_features
        )
        if request.expected_prediction_kind is PredictionKind.PROBABILITY:
            reload_predictions = align_probability_columns(
                reload_predictions, tuple(reload_class_order), tuple(request.expected_class_order),
            )
            reload_class_order = tuple(request.expected_class_order)
        reload_predict_end_monotonic = time.monotonic()
    except Exception as exc:
        sys.stderr.write(f"Reload predict failed: {exc}\n")
        telemetry = ChildMilestoneTelemetry(
            child_start_monotonic=child_start_monotonic,
            request_validated_monotonic=request_validated_monotonic,
            backend_import_complete_monotonic=backend_import_complete_monotonic,
            fit_start_monotonic=fit_start_monotonic,
            fit_end_monotonic=fit_end_monotonic,
            predict_end_monotonic=predict_end_monotonic,
            serialize_end_monotonic=serialize_end_monotonic,
            reload_end_monotonic=reload_end_monotonic,
            reload_predict_end_monotonic=None,
        )
        reload_record = ReloadVerificationRecord(
            artifact_digest=artifact_digest,
            original_prediction_payload_digest="0" * 64,
            reload_prediction_digest="0" * 64,
            comparison_method_id="EXACT_BITWISE_EQUALITY_V1",
            comparison_passed=False,
            class_order=tuple(class_order),
            evaluation_row_ids_digest=eval_row_digest,
        )
        resp = RealWorkerFitResponse(
            status="RELOAD_VERIFICATION_FAILED",
            reason_code=f"RELOAD_PREDICT_FAILED:{type(exc).__name__}",
            fit_called=True,
            artifact_path=str(artifact_path),
            artifact_digest=artifact_digest,
            artifact_bytes=len(artifact_bytes),
            class_order=tuple(class_order),
            reload_verification=reload_record,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    telemetry = ChildMilestoneTelemetry(
        child_start_monotonic=child_start_monotonic,
        request_validated_monotonic=request_validated_monotonic,
        backend_import_complete_monotonic=backend_import_complete_monotonic,
        fit_start_monotonic=fit_start_monotonic,
        fit_end_monotonic=fit_end_monotonic,
        predict_end_monotonic=predict_end_monotonic,
        serialize_end_monotonic=serialize_end_monotonic,
        reload_end_monotonic=reload_end_monotonic,
        reload_predict_end_monotonic=reload_predict_end_monotonic,
    )

    # Class order check on reload
    if tuple(reload_class_order) != tuple(class_order):
        reload_record = ReloadVerificationRecord(
            artifact_digest=artifact_digest,
            original_prediction_payload_digest="0" * 64,
            reload_prediction_digest="0" * 64,
            comparison_method_id="EXACT_BITWISE_EQUALITY_V1",
            comparison_passed=False,
            class_order=tuple(reload_class_order),
            evaluation_row_ids_digest=eval_row_digest,
        )
        resp = RealWorkerFitResponse(
            status="RELOAD_VERIFICATION_FAILED",
            reason_code="RELOAD_CLASS_ORDER_MISMATCH",
            fit_called=True,
            artifact_path=str(artifact_path),
            artifact_digest=artifact_digest,
            artifact_bytes=len(artifact_bytes),
            class_order=tuple(class_order),
            reload_verification=reload_record,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # Bitwise exact prediction equality check
    exact_match = (
        len(predictions) == len(reload_predictions)
        and all(
            p_row == r_row
            for p_row, r_row in zip(predictions, reload_predictions, strict=True)
        )
    )

    if not exact_match:
        reload_record = ReloadVerificationRecord(
            artifact_digest=artifact_digest,
            original_prediction_payload_digest="0" * 64,
            reload_prediction_digest="0" * 64,
            comparison_method_id="EXACT_BITWISE_EQUALITY_V1",
            comparison_passed=False,
            class_order=tuple(class_order),
            evaluation_row_ids_digest=eval_row_digest,
        )
        resp = RealWorkerFitResponse(
            status="RELOAD_VERIFICATION_FAILED",
            reason_code="RELOAD_PREDICTION_MISMATCH",
            fit_called=True,
            artifact_path=str(artifact_path),
            artifact_digest=artifact_digest,
            artifact_bytes=len(artifact_bytes),
            class_order=tuple(class_order),
            reload_verification=reload_record,
            milestones=telemetry,
            peak_rss_bytes=_peak_rss_bytes(),
        )
        emit(resp)
        return 0

    # Write prediction payload to destination file beneath attempt root
    pred_path = Path(request.prediction_output_path)
    pred_payload = WorkerPredictionPayload(
        evaluation_row_ids=bundle.eval_row_ids,
        prediction_kind=request.expected_prediction_kind,
        values=predictions,
        class_order=tuple(class_order),
        task_manifest_digest=request.task_manifest_digest,
        split_manifest_digest=request.split_manifest_digest,
        execution_commitment_digest=request.execution_commitment_digest,
    )
    pred_digest = pred_payload.to_file(pred_path)

    reload_record = ReloadVerificationRecord(
        artifact_digest=artifact_digest,
        original_prediction_payload_digest=pred_digest,
        reload_prediction_digest=pred_digest,
        comparison_method_id="EXACT_BITWISE_EQUALITY_V1",
        comparison_passed=True,
        class_order=tuple(class_order),
        evaluation_row_ids_digest=eval_row_digest,
    )

    resp = RealWorkerFitResponse(
        status="COMPLETED",
        reason_code="REAL_FIT_SUCCESS",
        fit_called=True,
        artifact_path=str(artifact_path),
        artifact_digest=artifact_digest,
        artifact_bytes=len(artifact_bytes),
        prediction_output_path=str(pred_path),
        prediction_payload_digest=pred_digest,
        class_order=tuple(class_order),
        reload_verification=reload_record,
        milestones=telemetry,
        peak_rss_bytes=_peak_rss_bytes(),
    )
    emit(resp)
    return 0


def main() -> int:
    """Production real worker child entrypoint using fixed production registry."""
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1] != "--test-only-direct"):
        raise ValueError("unknown worker execution mode")
    return execute_real_worker(adapter_resolver=None, direct_test_mode=len(sys.argv) == 2)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - exercised through IPC
        sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        raise SystemExit(2)
