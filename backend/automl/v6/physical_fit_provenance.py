"""Durable, non-authorizing evidence for physical V6 learner fits.

The Gate6 authority ledger remains the sole source of execution authority.
These records describe physical execution and cannot authorize a workload.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import Mock

from .canonical import canonical_digest
from .gate6_authority import AttemptOutcome, FitAttemptReceipt, Gate6Receipt, Gate6ReceiptKind
from .manifest import write_json_exclusive
from .sealed_artifact import require_no_symlink_components


SCHEMA = "vixana.v6.test-only-physical-fit-provenance/1.0"
GATE6_SCHEMA = "vixana.v6.gate6-physical-fit-provenance/1.0"
INTENT_SCHEMA = "vixana.v6.test-only-physical-fit-intent/1.0"
PROOF_SCHEMA = "vixana.v6.gate6-physical-fit-proof/1.0"
_ACTIVE: ContextVar[dict[str, Any] | None] = ContextVar("v6_physical_fit", default=None)
_LEGACY_FIELDS = frozenset({
    "schema_version", "provenance_class", "phase", "fit_identity", "nonce",
    "test_run_id", "test_identity", "purpose", "worker_execution_mode",
    "worker_source_sha256", "request_identity", "input_identity", "learner_identity",
    "model_configuration_identity", "work_dir_identity", "worker_pid",
    "worker_start_token", "fit_start_timestamp_ns", "terminal_outcome",
    "fit_finish_timestamp_ns", "model_artifact_sha256", "prediction_artifact_sha256",
    "failure_classification", "nonconfirmatory", "scientific_authority",
    "scientific_evidence", "dataset_role", "gate6_started_receipt_digest",
    "model_artifact_path", "prediction_artifact_path",
    "terminal_reporter",
})
_FIELDS = _LEGACY_FIELDS | {"execution_root_id"}


def _worker_source_sha(mode: str) -> str:
    source = "learner_adapters.py" if mode == "DIRECT_ADAPTER" else "gate6_real_worker_child.py"
    return hashlib.sha256((Path(__file__).parent / source).read_bytes()).hexdigest()


def _start_token() -> int:
    raw = Path("/proc/self/stat").read_text(encoding="utf-8")
    return int(raw[raw.rfind(")") + 2:].split()[19])


def _safe_work_dir(path: Path) -> Path:
    path = path.absolute()
    if not path.is_dir() or path.is_symlink():
        raise ValueError("provenance work directory must be an existing real directory")
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError("symlink provenance directory forbidden")
    return path


def _record_path(work_dir: Path, phase: str, schema: str, fit_identity: str | None = None) -> Path:
    prefix = "test_only" if schema == SCHEMA else "gate6_physical"
    if schema == GATE6_SCHEMA:
        if not fit_identity or "/" in fit_identity or ".." in fit_identity:
            raise ValueError("Gate6 physical fit identity required for custody path")
        work_dir = work_dir / "gate6_physical_provenance" / fit_identity
    return work_dir / f"{prefix}_fit_{phase.lower()}.json"


def gate6_proof_path(work_dir: Path, nonce: str) -> Path:
    if not nonce or "/" in nonce or ".." in nonce:
        raise ValueError("unsafe Gate6 launch nonce")
    return work_dir / "gate6_fit_start_proofs" / f"{nonce}.json"


def _sha_if_file(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_test_only_fit_record(raw: dict[str, Any], *, detached: bool = False) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) not in (_LEGACY_FIELDS, _FIELDS):
        raise ValueError("physical fit provenance has missing or unknown fields")
    if "execution_root_id" in raw and raw["execution_root_id"] is not None:
        if not isinstance(raw["execution_root_id"], str) or not raw["execution_root_id"]:
            raise ValueError("invalid execution_root_id in physical fit record")
    if raw["schema_version"] not in {SCHEMA, GATE6_SCHEMA}:
        raise ValueError("unknown physical fit provenance schema")
    expected_class = "TEST_ONLY_DIRECT_FIT" if raw["schema_version"] == SCHEMA else "GATE6_AUTHORIZED_FIT"
    if raw["provenance_class"] != expected_class:
        raise ValueError("physical fit provenance class mismatch")
    if raw["phase"] not in {"STARTED", "FINISHED"}:
        raise ValueError("unknown fit phase")
    if raw["dataset_role"] != "DEVELOPMENT_TEST" and expected_class == "TEST_ONLY_DIRECT_FIT":
        raise ValueError("test-only fit requires DEVELOPMENT_TEST")
    if (raw["nonconfirmatory"], raw["scientific_authority"], raw["scientific_evidence"]) != (True, False, False) and expected_class == "TEST_ONLY_DIRECT_FIT":
        raise ValueError("test-only provenance cannot authorize science")
    for field in ("fit_identity", "nonce", "request_identity", "input_identity", "learner_identity", "model_configuration_identity", "work_dir_identity", "worker_source_sha256"):
        if not isinstance(raw[field], str) or not raw[field]:
            raise ValueError(f"missing {field}")
    for field in ("test_run_id", "test_identity", "purpose", "worker_execution_mode"):
        if not isinstance(raw[field], str) or not raw[field]:
            raise ValueError(f"missing {field}")
    if expected_class == "TEST_ONLY_DIRECT_FIT" and raw["gate6_started_receipt_digest"] is not None:
        raise ValueError("test-only fit cannot carry a Gate6 receipt")
    if expected_class == "GATE6_AUTHORIZED_FIT" and (not isinstance(raw["gate6_started_receipt_digest"], str) or len(raw["gate6_started_receipt_digest"]) != 64):
        raise ValueError("Gate6 physical fit requires a started receipt digest")
    if type(raw["worker_pid"]) is not int or raw["worker_pid"] <= 0 or type(raw["worker_start_token"]) is not int or raw["worker_start_token"] <= 0:
        raise ValueError("invalid physical worker identity")
    if raw["phase"] == "STARTED" and any(raw[field] is not None for field in ("terminal_outcome", "fit_finish_timestamp_ns", "failure_classification", "model_artifact_sha256", "prediction_artifact_sha256", "terminal_reporter")):
        raise ValueError("STARTED record contains a terminal value")
    if raw["phase"] == "FINISHED" and (raw["terminal_outcome"] not in {"COMPLETED", "FAILED", "FAULT_INJECTED_TERMINAL"} or not isinstance(raw["fit_finish_timestamp_ns"], int)):
        raise ValueError("FINISHED record lacks terminal outcome")
    if raw["phase"] == "FINISHED":
        if raw["terminal_reporter"] not in {"WORKER", "TEST_PARENT"}:
            raise ValueError("unknown terminal reporter")
        if raw["terminal_outcome"] != "COMPLETED" and not raw["failure_classification"]:
            raise ValueError("failed fit requires a failure classification")
        if raw["terminal_reporter"] == "TEST_PARENT" and raw["terminal_outcome"] != "FAULT_INJECTED_TERMINAL":
            raise ValueError("test parent cannot assert fit success")
    for name in ("model_artifact", "prediction_artifact"):
        artifact_path = raw[f"{name}_path"]
        artifact_sha = raw[f"{name}_sha256"]
        if (artifact_path is None) != (artifact_sha is None):
            raise ValueError("artifact path and digest must occur together")
        if artifact_path is not None:
            p = Path(artifact_path)
            work = Path(raw["work_dir_identity"])
            if (not p.is_absolute() or ".." in p.parts or not work.is_absolute() or ".." in work.parts
                    or not p.is_relative_to(work)
                    or (not detached and (p.is_symlink() or not p.resolve().is_relative_to(work.resolve())))):
                raise ValueError("artifact path escapes fit custody")
            if len(artifact_sha) != 64 or any(c not in "0123456789abcdef" for c in artifact_sha):
                raise ValueError("invalid artifact SHA")
    return raw


def _base(*, work_dir: Path, schema: str, fit_identity: str, nonce: str, test_run_id: str,
          test_identity: str, purpose: str, worker_execution_mode: str,
          request_identity: str, input_identity: str, learner_identity: str,
          model_configuration_identity: str, dataset_role: str,
          gate6_started_receipt_digest: str | None = None) -> dict[str, Any]:
    work_dir = _safe_work_dir(work_dir)
    if schema == SCHEMA and dataset_role != "DEVELOPMENT_TEST":
        raise PermissionError("TEST_ONLY_REQUIRES_DEVELOPMENT_TEST")
    return {
        "schema_version": schema,
        "provenance_class": "TEST_ONLY_DIRECT_FIT" if schema == SCHEMA else "GATE6_AUTHORIZED_FIT",
        "phase": "STARTED", "fit_identity": fit_identity, "nonce": nonce,
        "test_run_id": test_run_id, "test_identity": test_identity, "purpose": purpose,
        "worker_execution_mode": worker_execution_mode,
        "worker_source_sha256": _worker_source_sha(worker_execution_mode),
        "request_identity": request_identity,
        "input_identity": input_identity, "learner_identity": learner_identity,
        "model_configuration_identity": model_configuration_identity,
        "work_dir_identity": str(work_dir), "worker_pid": os.getpid(),
        "worker_start_token": _start_token(), "fit_start_timestamp_ns": None,
        "terminal_outcome": None, "fit_finish_timestamp_ns": None,
        "model_artifact_sha256": None, "prediction_artifact_sha256": None,
        "failure_classification": None, "nonconfirmatory": True if schema == SCHEMA else None,
        "scientific_authority": False, "scientific_evidence": False,
        "dataset_role": dataset_role, "gate6_started_receipt_digest": gate6_started_receipt_digest,
        "model_artifact_path": None, "prediction_artifact_path": None,
        "terminal_reporter": None, "execution_root_id": None,
    }


@contextmanager
def physical_fit_context(base: dict[str, Any], work_dir: Path) -> Iterator[dict[str, Any]]:
    if _ACTIVE.get() is not None:
        raise PermissionError("NESTED_PHYSICAL_FIT_PROVENANCE_FORBIDDEN")
    work_dir = _safe_work_dir(work_dir)
    if base["work_dir_identity"] != str(work_dir):
        raise ValueError("provenance work directory mismatch")
    state = {"base": base, "work_dir": work_dir, "started": False, "finished": False,
             "model_path": None, "prediction_path": None, "outcome": None}
    token = _ACTIVE.set(state)
    try:
        yield state
    except BaseException:
        if state["started"] and not state["finished"]:
            finish_physical_fit(state, "FAILED", "EXCEPTION")
        raise
    finally:
        _ACTIVE.reset(token)


def guarded_backend_fit(estimator: Any, X: Any, y: Any) -> Any:
    # Patched estimator objects in unit tests do not execute a physical backend fit.
    if isinstance(estimator, Mock):
        fit_mock = estimator.fit
        if (getattr(estimator, "_mock_wraps", None) is not None
                or not isinstance(fit_mock, Mock)
                or getattr(fit_mock, "_mock_wraps", None) is not None
                or fit_mock.side_effect is not None):
            raise PermissionError("MOCK_BACKEND_MAY_EXECUTE_REAL_FIT")
        return fit_mock(X, y)
    state = _ACTIVE.get()
    if state is None:
        raise PermissionError("PHYSICAL_FIT_PROVENANCE_REQUIRED")
    if state["started"]:
        raise PermissionError("DUPLICATE_PHYSICAL_FIT_STARTED")

    # PRE17: Choke point unified execution-root custody check
    from .physical_fit_execution_root_registry import verify_execution_root_custody
    work_dir = state["work_dir"]
    root_info = verify_execution_root_custody(work_dir)
    root_id = root_info["root_id"]
    if root_id == "REPOSITORY":
        raise PermissionError("GENERIC_REPOSITORY_ROOT_FORBIDDEN: real fit requires unique registered root_id")

    base = dict(state["base"])
    base["execution_root_id"] = root_id
    base["fit_start_timestamp_ns"] = time.time_ns()
    parse_test_only_fit_record(base)
    write_json_exclusive(_record_path(state["work_dir"], "STARTED", base["schema_version"], base["fit_identity"]), base)
    state["base"] = base
    state["started"] = True
    return estimator.fit(X, y)


def finish_physical_fit(state: dict[str, Any], outcome: str, failure: str | None = None,
                        model_path: Path | None = None, prediction_path: Path | None = None) -> None:
    if not state["started"] or state["finished"]:
        raise ValueError("FINISHED without STARTED or duplicate FINISHED")
    base = dict(state["base"])
    base.update(phase="FINISHED", terminal_outcome=outcome,
                fit_finish_timestamp_ns=time.time_ns(), failure_classification=failure,
                model_artifact_sha256=_sha_if_file(model_path),
                prediction_artifact_sha256=_sha_if_file(prediction_path),
                model_artifact_path=str(model_path.absolute()) if model_path is not None and model_path.is_file() else None,
                prediction_artifact_path=str(prediction_path.absolute()) if prediction_path is not None and prediction_path.is_file() else None,
                terminal_reporter="WORKER")
    if "execution_root_id" in state["base"]:
        base["execution_root_id"] = state["base"]["execution_root_id"]
    parse_test_only_fit_record(base)
    write_json_exclusive(_record_path(state["work_dir"], "FINISHED", base["schema_version"], base["fit_identity"]), base)
    state["base"] = base
    state["finished"] = True


def terminalize_direct_child_crash(*, work_dir: Path, child_pid: int,
                                   child_returncode: int) -> dict[str, Any]:
    """A test parent may close a started direct fit after the child has exited.

    This records a fault terminal, never a successful completion.
    """
    work_dir = _safe_work_dir(work_dir)
    path = _record_path(work_dir, "STARTED", SCHEMA)
    if path.is_symlink() or not path.is_file():
        raise ValueError("no direct child physical start to terminalize")
    started = parse_test_only_fit_record(json.loads(path.read_text()))
    if started["phase"] != "STARTED" or started["worker_pid"] != child_pid or child_returncode == 0:
        raise ValueError("direct crash identity or exit code mismatch")
    try:
        os.kill(child_pid, 0)
    except ProcessLookupError:
        pass
    else:
        raise ValueError("child remains live; cannot terminalize")
    finished = dict(started)
    finished.update(phase="FINISHED", terminal_outcome="FAULT_INJECTED_TERMINAL",
                    fit_finish_timestamp_ns=time.time_ns(),
                    failure_classification=f"PARENT_VERIFIED_CHILD_EXIT:{child_returncode}",
                    terminal_reporter="TEST_PARENT")
    parse_test_only_fit_record(finished)
    write_json_exclusive(_record_path(work_dir, "FINISHED", SCHEMA), finished)
    return finished


@contextmanager
def test_only_adapter_fit(*, work_dir: Path, test_run_id: str, test_identity: str,
                          purpose: str, learner_identity: str, model_configuration_identity: str,
                          input_identity: str, nonce: str, dataset_role: str) -> Iterator[None]:
    base = _base(work_dir=work_dir, schema=SCHEMA, fit_identity=uuid.uuid4().hex,
                 nonce=nonce, test_run_id=test_run_id, test_identity=test_identity,
                 purpose=purpose, worker_execution_mode="DIRECT_ADAPTER",
                 request_identity=input_identity, input_identity=input_identity,
                 learner_identity=learner_identity,
                 model_configuration_identity=model_configuration_identity,
                 dataset_role=dataset_role)
    with physical_fit_context(base, work_dir) as state:
        yield
        if state["started"]:
            finish_physical_fit(state, "COMPLETED")


def create_test_only_intent(*, work_dir: Path, request: Any, test_run_id: str,
                            test_identity: str, purpose: str) -> Path:
    """A direct test parent creates this before launching the real child."""
    work_dir = _safe_work_dir(work_dir)
    if Path(request.work_dir).absolute() != work_dir or not request.launch_nonce:
        raise ValueError("direct test intent must bind the child request and work directory")
    if not test_identity.startswith("tests/v6/") and test_identity != "tests/v6/qualify_large_data.py":
        raise ValueError("direct test identity must identify V6 test tooling")
    payload = {"schema_version": INTENT_SCHEMA, "provenance_class": "TEST_ONLY_DIRECT_FIT",
               "test_run_id": test_run_id, "test_identity": test_identity, "purpose": purpose,
               "fit_identity": uuid.uuid4().hex, "nonce": request.launch_nonce,
               "request_identity": request.digest, "input_identity": request.input_bundle_digest,
               "learner_identity": request.learner_id,
               "model_configuration_identity": request.estimator_configuration_digest,
               "work_dir_identity": str(work_dir), "dataset_role": "DEVELOPMENT_TEST",
               "nonconfirmatory": True, "scientific_authority": False,
               "scientific_evidence": False}
    path = work_dir / "test_only_fit_intent.json"
    write_json_exclusive(path, payload)
    return path


def worker_fit_base(*, work_dir: Path, request: Any, raw_bundle: dict[str, Any],
                    direct_test_mode: bool) -> dict[str, Any] | None:
    """Validate a parent intent or Gate6 start witness before a physical fit."""
    work_dir = _safe_work_dir(work_dir)
    role = raw_bundle.get("dataset_role")
    if direct_test_mode:
        if gate6_proof_path(work_dir, request.launch_nonce).exists():
            raise PermissionError("TEST_ONLY_CANNOT_REPLACE_GATE6_PROVENANCE")
        path = work_dir / "test_only_fit_intent.json"
        if path.is_symlink() or not path.is_file():
            raise PermissionError("TEST_ONLY_INTENT_REQUIRED")
        intent = json.loads(path.read_text())
        keys = {"schema_version", "provenance_class", "test_run_id", "test_identity",
                "purpose", "fit_identity", "nonce", "request_identity", "input_identity",
                "learner_identity", "model_configuration_identity", "work_dir_identity",
                "dataset_role", "nonconfirmatory", "scientific_authority", "scientific_evidence"}
        if set(intent) != keys or intent["schema_version"] != INTENT_SCHEMA or intent["provenance_class"] != "TEST_ONLY_DIRECT_FIT":
            raise PermissionError("TEST_ONLY_INTENT_INVALID")
        if not isinstance(intent["test_identity"], str) or not intent["test_identity"].startswith("tests/v6/"):
            raise PermissionError("TEST_ONLY_TEST_IDENTITY_INVALID")
        for key, expected in (("nonce", request.launch_nonce), ("request_identity", request.digest),
                              ("input_identity", request.input_bundle_digest),
                              ("learner_identity", request.learner_id),
                              ("model_configuration_identity", request.estimator_configuration_digest),
                              ("work_dir_identity", str(work_dir)), ("dataset_role", "DEVELOPMENT_TEST"),
                              ("nonconfirmatory", True), ("scientific_authority", False),
                              ("scientific_evidence", False)):
            if intent[key] != expected:
                raise PermissionError(f"TEST_ONLY_INTENT_{key.upper()}_MISMATCH")
        if role == "LOCKED_EVALUATION" or raw_bundle.get("evaluation_scope") in {"LOCKED_EVALUATION", "CONFIRMATORY"}:
            raise PermissionError("TEST_ONLY_LOCKED_EVALUATION_FORBIDDEN")
        # A reference bundle is permitted only for local synthetic test fixtures.
        if raw_bundle.get("schema_version", "").endswith("reference-bundle/2.0") and raw_bundle.get("outer_capability_path"):
            if not intent["test_identity"].startswith("tests/v6/test_s24c_pre1_outer_isolation.py::"):
                raise PermissionError("TEST_ONLY_OUTER_CAPABILITY_FORBIDDEN")
            if not work_dir.parent.name.startswith("test_real_successor_child_fits"):
                raise PermissionError("TEST_ONLY_OUTER_FIXTURE_REQUIRED")
            for key in ("outer_capability_path", "dataset_artifact_path", "treatment_freeze_path"):
                value = raw_bundle.get(key)
                if not isinstance(value, str) or not Path(value).resolve().is_relative_to(work_dir.parent):
                    raise PermissionError("TEST_ONLY_OUTER_FIXTURE_PATH_MISMATCH")
        return _base(work_dir=work_dir, schema=SCHEMA, fit_identity=intent["fit_identity"],
                     nonce=intent["nonce"], test_run_id=intent["test_run_id"],
                     test_identity=intent["test_identity"], purpose=intent["purpose"],
                     worker_execution_mode="DIRECT_CHILD", request_identity=request.digest,
                     input_identity=request.input_bundle_digest, learner_identity=request.learner_id,
                     model_configuration_identity=request.estimator_configuration_digest,
                     dataset_role="DEVELOPMENT_TEST")
    proof_path = gate6_proof_path(work_dir, request.launch_nonce)
    direct_intent_path = work_dir / "test_only_fit_intent.json"
    if direct_intent_path.is_file() and not direct_intent_path.is_symlink():
        direct_intent = json.loads(direct_intent_path.read_text())
        if direct_intent.get("request_identity") == request.digest:
            raise PermissionError("GATE6_FIT_CANNOT_BE_TEST_ONLY")
    if not proof_path.is_file() or proof_path.is_symlink():
        return None  # guarded_backend_fit will reject any real estimator.
    proof = json.loads(proof_path.read_text())
    keys = {"schema_version", "provenance_class", "fit_identity", "nonce", "request_identity",
            "input_identity", "learner_identity", "model_configuration_identity", "work_dir_identity",
            "gate6_started_receipt_digest", "planned_fit_id", "attempt_id", "commitment_digest",
            "purpose"}
    if set(proof) != keys or proof["schema_version"] != PROOF_SCHEMA or proof["provenance_class"] != "GATE6_AUTHORIZED_FIT":
        raise PermissionError("GATE6_FIT_PROOF_INVALID")
    for key, expected in (("nonce", request.launch_nonce), ("request_identity", request.digest),
                          ("input_identity", request.input_bundle_digest), ("learner_identity", request.learner_id),
                          ("model_configuration_identity", request.estimator_configuration_digest),
                          ("work_dir_identity", str(work_dir)), ("planned_fit_id", request.planned_fit_id),
                          ("attempt_id", request.attempt_id), ("commitment_digest", request.execution_commitment_digest)):
        if proof[key] != expected:
            raise PermissionError(f"GATE6_FIT_PROOF_{key.upper()}_MISMATCH")
    return _base(work_dir=work_dir, schema=GATE6_SCHEMA, fit_identity=proof["fit_identity"],
                 nonce=proof["nonce"], test_run_id="GATE6_MANAGED", test_identity="GATE6_MANAGED",
                 purpose=proof["purpose"], worker_execution_mode="GATE6_REAL_CHILD",
                 request_identity=request.digest, input_identity=request.input_bundle_digest,
                 learner_identity=request.learner_id,
                 model_configuration_identity=request.estimator_configuration_digest,
                 dataset_role=str(role or "DEVELOPMENT"),
                 gate6_started_receipt_digest=proof["gate6_started_receipt_digest"])


def _unique_json_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate provenance JSON key: {key}")
        value[key] = item
    return value


def _read_gate6_census_receipt(path: Path, expected_kind: Gate6ReceiptKind) -> dict[str, Any]:
    """Read an actual Gate6 receipt wrapper and validate its payload identity."""
    require_no_symlink_components(path)
    item = json.loads(path.read_bytes(), object_pairs_hook=_unique_json_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"nonfinite {value}")))
    expected = {"sequence", "kind", "payload_digest", "previous_receipt_digest",
                "schema_version", "receipt_digest", "payload"}
    if type(item) is not dict or set(item) != expected:
        raise ValueError("Gate6 receipt wrapper fields mismatch")
    receipt = Gate6Receipt.from_dict(item)
    if receipt.kind is not expected_kind or item["kind"] != expected_kind.value:
        raise ValueError("Gate6 receipt kind mismatch")
    payload = FitAttemptReceipt.from_dict(item["payload"])
    if canonical_digest(payload) != receipt.payload_digest:
        raise ValueError("Gate6 attempt payload mismatch")
    if (expected_kind is Gate6ReceiptKind.FIT_ATTEMPT_STARTED and payload.outcome is not AttemptOutcome.STARTED
            or expected_kind is Gate6ReceiptKind.FIT_ATTEMPT_FINISHED and payload.outcome is AttemptOutcome.STARTED):
        raise ValueError("Gate6 attempt phase/outcome mismatch")
    return item["payload"]


@dataclass(frozen=True)
class ManagedFitReconciliation:
    physical_outcome: str | None
    gate6_outcome: str | None
    classification: str
    integrity_defect: bool


def reconcile_managed_fit_outcome(
    start: dict[str, Any], finish: dict[str, Any] | None,
    proof: dict[str, Any] | None, started: dict[str, Any] | None,
    terminal: dict[str, Any] | None,
) -> ManagedFitReconciliation:
    """Keep physical observation separate from authoritative managed acceptance."""
    physical = finish["terminal_outcome"] if finish is not None else None
    gate6 = terminal.get("outcome") if terminal is not None else None
    if proof is None or started is None or terminal is None:
        return ManagedFitReconciliation(physical, gate6, "UNRESOLVED", False)
    try:
        required_proof = {"schema_version", "provenance_class", "fit_identity", "nonce",
                          "request_identity", "input_identity", "learner_identity",
                          "model_configuration_identity", "work_dir_identity",
                          "gate6_started_receipt_digest", "planned_fit_id", "attempt_id",
                          "commitment_digest", "purpose"}
        if set(proof) != required_proof or proof["schema_version"] != PROOF_SCHEMA or proof["provenance_class"] != "GATE6_AUTHORIZED_FIT":
            raise ValueError("managed proof fields/class")
        for key in ("fit_identity", "nonce", "request_identity", "input_identity",
                    "learner_identity", "model_configuration_identity", "work_dir_identity", "purpose"):
            if proof[key] != start[key]:
                raise ValueError(f"managed proof {key} mismatch")
        if (proof["gate6_started_receipt_digest"] != start["gate6_started_receipt_digest"]
                or canonical_digest(started) != proof["gate6_started_receipt_digest"]
                or started["outcome"] != AttemptOutcome.STARTED.value
                or terminal["previous_receipt_digest"] != proof["gate6_started_receipt_digest"]):
            raise ValueError("managed receipt/proof digest mismatch")
        for key in ("attempt_id", "planned_fit_id", "commitment_digest"):
            if proof[key] != started[key] or started[key] != terminal[key]:
                raise ValueError(f"managed {key} mismatch")
        for key in ("sequence", "worker_identity", "launch_intent_digest", "launch_nonce",
                    "process_created", "physical_identity"):
            if started.get(key) != terminal.get(key):
                raise ValueError(f"managed terminal {key} mismatch")
        identity = started.get("physical_identity")
        # Bubblewrap's --unshare-all launches the isolated SEARCH child as PID 2
        # inside its PID namespace; Gate6 records the same process's host PID.
        expected_worker_pid = (2 if started.get("worker_identity") ==
                               "gate6_real_worker_child_isolated_search/1.0"
                               else identity.get("worker_pid") if type(identity) is dict else None)
        if (type(identity) is not dict or not started.get("process_created")
                or expected_worker_pid != start["worker_pid"]
                or identity.get("worker_start_token") != start["worker_start_token"]
                or identity.get("launch_nonce") != start["nonce"]
                or started.get("launch_nonce") != start["nonce"]):
            raise ValueError("managed physical worker identity mismatch")
        if finish is not None:
            if any(start[key] != finish[key] for key in _FIELDS - {
                "phase", "terminal_outcome", "fit_finish_timestamp_ns", "model_artifact_sha256",
                "prediction_artifact_sha256", "model_artifact_path", "prediction_artifact_path",
                "failure_classification", "terminal_reporter",
            }):
                raise ValueError("managed physical phase mismatch")
            if finish["terminal_reporter"] != "WORKER":
                raise ValueError("managed terminal reporter mismatch")
    except (KeyError, TypeError, ValueError):
        return ManagedFitReconciliation(physical, gate6, "UNRESOLVED", True)
    if gate6 == AttemptOutcome.STARTED.value or gate6 is None:
        return ManagedFitReconciliation(physical, gate6, "UNRESOLVED", False)
    if gate6 == AttemptOutcome.WORKER_LAUNCH_FAILED.value or gate6 not in {item.value for item in AttemptOutcome}:
        return ManagedFitReconciliation(physical, gate6, "UNRESOLVED", True)
    if finish is None:
        if gate6 == AttemptOutcome.COMPLETED.value:
            return ManagedFitReconciliation(None, gate6, "UNRESOLVED", True)
        return ManagedFitReconciliation(None, gate6, "FAULT_INJECTED_TERMINAL", False)
    if physical == "FAULT_INJECTED_TERMINAL":
        return ManagedFitReconciliation(physical, gate6, "UNRESOLVED", True)
    if gate6 == AttemptOutcome.COMPLETED.value:
        if physical == "COMPLETED":
            return ManagedFitReconciliation(physical, gate6, "COMPLETED", False)
        return ManagedFitReconciliation(physical, gate6, "FAILED", True)
    return ManagedFitReconciliation(physical, gate6, "FAILED", physical != "FAILED")


def census_physical_fits(roots: tuple[Path, ...], *, original_root: Path | None = None) -> dict[str, Any]:
    """Scan live roots, or a verified snapshot retaining original absolute paths.

    A detached caller must first verify the complete snapshot manifest. Only file
    reads are mapped; original custody identities remain unmodified data.
    """
    if original_root is not None:
        if len(roots) != 1 or not original_root.is_absolute() or ".." in original_root.parts:
            raise ValueError("detached census requires one absolute original root")
        snapshot_root = roots[0].resolve(strict=True)
        original_root = original_root.absolute()

    def evidence_path(original: Path) -> Path:
        if original_root is None:
            return original
        if not original.is_absolute() or ".." in original.parts or not original.is_relative_to(original_root):
            raise ValueError("original evidence path escapes source root")
        mapped = snapshot_root / original.relative_to(original_root)
        require_no_symlink_components(mapped)
        if not mapped.resolve(strict=True).is_relative_to(snapshot_root):
            raise ValueError("snapshot evidence path escapes tree")
        return mapped

    def custody_path(path: Path, record: dict[str, Any], phase: str) -> None:
        claimed = Path(record["work_dir_identity"])
        if original_root is None:
            _safe_work_dir(claimed)
            actual = path.absolute()
        else:
            if not claimed.is_absolute() or ".." in claimed.parts or not claimed.is_relative_to(original_root):
                raise ValueError("original work directory escapes source root")
            actual = original_root / path.relative_to(snapshot_root)
        if actual != _record_path(claimed, phase, record["schema_version"], record["fit_identity"]):
            raise ValueError(f"physical {phase} outside claimed custody path")

    records: dict[str, dict[str, dict[str, Any]]] = {}
    duplicates = 0
    duplicated_physical: set[str] = set()
    seen_physical_start: set[str] = set()
    seen_physical_finish: set[str] = set()
    unprovenanced = 0
    by_purpose: dict[str, int] = {}
    started_ledger: dict[str, dict[str, Any]] = {}
    started_attempt_digests: dict[str, str] = {}
    finished_ledger: dict[str, dict[str, Any]] = {}
    duplicated_started: set[str] = set()
    duplicated_terminal: set[str] = set()
    for root in roots:
        for path in root.rglob("*fit_attempt_started.json"):
            try:
                item = _read_gate6_census_receipt(path, Gate6ReceiptKind.FIT_ATTEMPT_STARTED)
                digest = canonical_digest(item)
                if digest in started_ledger:
                    duplicates += 1
                    duplicated_started.add(digest)
                prior_digest = started_attempt_digests.get(item["attempt_id"])
                if prior_digest is not None and prior_digest != digest:
                    duplicates += 1
                    duplicated_started.update((prior_digest, digest))
                started_attempt_digests[item["attempt_id"]] = digest
                started_ledger[digest] = item
            except Exception:
                unprovenanced += 1
        for path in root.rglob("*fit_attempt_finished.json"):
            try:
                item = _read_gate6_census_receipt(path, Gate6ReceiptKind.FIT_ATTEMPT_FINISHED)
                if item["attempt_id"] in finished_ledger:
                    duplicates += 1
                    duplicated_terminal.add(item["attempt_id"])
                finished_ledger[item["attempt_id"]] = item
            except Exception:
                unprovenanced += 1
    for root in roots:
        for path in root.rglob("*_fit_started.json"):
            if path.name not in {"test_only_fit_started.json", "gate6_physical_fit_started.json"}:
                continue
            try:
                require_no_symlink_components(path)
                record = parse_test_only_fit_record(json.loads(path.read_bytes(), object_pairs_hook=_unique_json_pairs),
                                                    detached=original_root is not None)
                identity = record["fit_identity"]
                if identity in seen_physical_start:
                    duplicates += 1
                    duplicated_physical.add(identity)
                seen_physical_start.add(identity)
                custody_path(path, record, "STARTED")
            except Exception:
                unprovenanced += 1
                continue
            records.setdefault(identity, {})["STARTED"] = record
        for path in root.rglob("*_fit_finished.json"):
            if path.name not in {"test_only_fit_finished.json", "gate6_physical_fit_finished.json"}:
                continue
            try:
                require_no_symlink_components(path)
                record = parse_test_only_fit_record(json.loads(path.read_bytes(), object_pairs_hook=_unique_json_pairs),
                                                    detached=original_root is not None)
                identity = record["fit_identity"]
                if identity in seen_physical_finish:
                    duplicates += 1
                    duplicated_physical.add(identity)
                seen_physical_finish.add(identity)
                custody_path(path, record, "FINISHED")
            except Exception:
                unprovenanced += 1
                continue
            records.setdefault(identity, {})["FINISHED"] = record
    unresolved = completed = failed = fault = gate6 = test_only = 0
    recognized_artifacts: set[Path] = set()
    physical_managed_starts = {
        phases["STARTED"]["gate6_started_receipt_digest"]
        for phases in records.values()
        if "STARTED" in phases and phases["STARTED"]["provenance_class"] == "GATE6_AUTHORIZED_FIT"
    }
    for terminal in finished_ledger.values():
        if terminal["outcome"] != AttemptOutcome.COMPLETED.value:
            continue
        digest = terminal["previous_receipt_digest"]
        started = started_ledger.get(digest)
        if (started is None or started["attempt_id"] != terminal["attempt_id"]
                or (started["process_created"] and digest not in physical_managed_starts)):
            unprovenanced += 1
    for identity, phases in records.items():
        if identity in duplicated_physical:
            unresolved += 1
            continue
        start, finish = phases.get("STARTED"), phases.get("FINISHED")
        if start is None:
            unresolved += 1
            continue
        by_purpose[start["purpose"]] = by_purpose.get(start["purpose"], 0) + 1
        if start["provenance_class"] == "GATE6_AUTHORIZED_FIT":
            gate6 += 1
            proof_path = evidence_path(gate6_proof_path(Path(start["work_dir_identity"]), start["nonce"]))
            try:
                require_no_symlink_components(proof_path)
                proof = json.loads(proof_path.read_bytes(), object_pairs_hook=_unique_json_pairs)
                digest = proof.get("gate6_started_receipt_digest")
                started = started_ledger.get(digest) if digest not in duplicated_started else None
                terminal = (finished_ledger.get(started["attempt_id"])
                            if started is not None and started["attempt_id"] not in duplicated_terminal else None)
            except Exception:
                proof = started = terminal = None
            result = reconcile_managed_fit_outcome(start, finish, proof, started, terminal)
            if result.integrity_defect:
                unprovenanced += 1
        else:
            test_only += 1
            if finish is None:
                unresolved += 1
                continue
            if any(start[k] != finish[k] for k in _FIELDS - {"phase", "terminal_outcome", "fit_finish_timestamp_ns", "model_artifact_sha256", "prediction_artifact_sha256", "model_artifact_path", "prediction_artifact_path", "failure_classification", "terminal_reporter"}):
                unprovenanced += 1
                unresolved += 1
                continue
            result = ManagedFitReconciliation(finish["terminal_outcome"], None, finish["terminal_outcome"], False)
        if result.classification == "UNRESOLVED":
            unresolved += 1
        elif result.classification == "COMPLETED":
            completed += 1
        elif result.classification == "FAULT_INJECTED_TERMINAL":
            fault += 1
        else:
            failed += 1
        if finish is not None:
            for name in ("model_artifact", "prediction_artifact"):
                artifact = Path(finish[f"{name}_path"]) if finish[f"{name}_path"] else None
                if artifact is not None and _sha_if_file(evidence_path(artifact)) != finish[f"{name}_sha256"]:
                    unprovenanced += 1
                if artifact is not None:
                    recognized_artifacts.add(evidence_path(artifact).resolve())
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and (path.suffix in {".joblib", ".cbm", ".pkl"} or path.name in {"predictions.json", "pred.json"}):
                if path.resolve() not in recognized_artifacts:
                    unprovenanced += 1
    return {"total_real_physical_fits": len(records), "gate6_managed_fits": gate6,
            "test_only_direct_fits": test_only, "by_purpose": by_purpose,
            "completed": completed, "failed": failed, "fault_injected_terminal": fault,
            "unresolved": unresolved, "duplicates": duplicates, "unprovenanced": unprovenanced}
