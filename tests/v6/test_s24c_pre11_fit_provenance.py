"""PRE11 physical-fit provenance, without scientific authority."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_authority import (
    AttemptOutcome, FitAttemptReceipt, Gate6Receipt, Gate6ReceiptKind,
    LinuxPhysicalWorkerIdentity,
)
from backend.automl.v6.learner_adapters import LogisticRegressionLearnerAdapter
from backend.automl.v6.physical_fit_provenance import (
    census_physical_fits,
    parse_test_only_fit_record,
    test_only_adapter_fit as direct_fit_context,
    create_test_only_intent,
    worker_fit_base,
    terminalize_direct_child_crash,
    gate6_proof_path,
    GATE6_SCHEMA,
)


@pytest.fixture(autouse=True)
def cleanup_pre11_scratch(tmp_path: Path):
    yield
    import shutil
    shutil.rmtree(tmp_path, ignore_errors=True)


X = [[0.0, 1.0], [1.0, 0.0], [0.1, 0.9], [0.9, 0.1]]
Y = [0, 1, 0, 1]


def test_real_backend_refuses_missing_provenance_before_fit(monkeypatch: pytest.MonkeyPatch) -> None:
    from sklearn.linear_model import LogisticRegression

    called = 0
    original = LogisticRegression.fit

    def spy(self, x, y, *args, **kwargs):
        nonlocal called
        called += 1
        return original(self, x, y, *args, **kwargs)

    monkeypatch.setattr(LogisticRegression, "fit", spy)
    adapter = LogisticRegressionLearnerAdapter()
    with pytest.raises(PermissionError, match="PHYSICAL_FIT_PROVENANCE_REQUIRED"):
        adapter.fit(X=X, y=Y)
    assert called == 0


def test_mock_wrapper_cannot_hide_real_backend_fit() -> None:
    from unittest.mock import Mock
    from sklearn.linear_model import LogisticRegression
    from backend.automl.v6.physical_fit_provenance import guarded_backend_fit
    real = LogisticRegression()
    wrapped = Mock(wraps=real)
    with pytest.raises(PermissionError, match="MOCK_BACKEND_MAY_EXECUTE_REAL_FIT"):
        guarded_backend_fit(wrapped, X, Y)
    assert not hasattr(real, "coef_")


def test_direct_adapter_fit_has_durable_test_only_start_and_finish(tmp_path: Path) -> None:
    adapter = LogisticRegressionLearnerAdapter()
    work_dir = tmp_path / "direct"
    work_dir.mkdir()
    with direct_fit_context(
        work_dir=work_dir,
        test_run_id="pre11_direct_adapter_test",
        test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::test_direct_adapter_fit_has_durable_test_only_start_and_finish",
        purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST",
        learner_identity=adapter.learner_id,
        model_configuration_identity=adapter.configuration_digest,
        input_identity=canonical_digest({"X": X, "y": Y}),
        nonce="pre11_direct_adapter_nonce",
        dataset_role="DEVELOPMENT_TEST",
    ):
        fitted = adapter.fit(X=X, y=Y)
    assert fitted is not None
    started = parse_test_only_fit_record(json.loads((work_dir / "test_only_fit_started.json").read_text()))
    finished = parse_test_only_fit_record(json.loads((work_dir / "test_only_fit_finished.json").read_text()))
    assert started["phase"] == "STARTED"
    assert finished["phase"] == "FINISHED"
    assert started["fit_identity"] == finished["fit_identity"]
    assert finished["terminal_outcome"] == "COMPLETED"
    census = census_physical_fits((tmp_path,))
    assert census["total_real_physical_fits"] == 1
    assert census["test_only_direct_fits"] == 1
    assert census["unprovenanced"] == census["duplicates"] == census["unresolved"] == 0


def test_test_only_record_rejects_unknown_field(tmp_path: Path) -> None:
    try:
        adapter = LogisticRegressionLearnerAdapter()
        work_dir = tmp_path / "direct"
        work_dir.mkdir()
        with direct_fit_context(
            work_dir=work_dir, test_run_id="pre11_record_test",
            test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::test_test_only_record_rejects_unknown_field",
            purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
            model_configuration_identity=adapter.configuration_digest,
            input_identity=canonical_digest({"X": X, "y": Y}), nonce="pre11_record_nonce",
            dataset_role="DEVELOPMENT_TEST",
        ):
            adapter.fit(X=X, y=Y)
        record = json.loads((work_dir / "test_only_fit_started.json").read_text())
        record["extra"] = "smuggled"
        with pytest.raises(ValueError):
            parse_test_only_fit_record(record)
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.mark.parametrize("field,value", [
    ("schema_version", "vixana.v6.unknown/1.0"),
    ("provenance_class", "GATE6_AUTHORIZED_FIT"),
    ("dataset_role", "LOCKED_EVALUATION"),
    ("worker_pid", -1),
    ("worker_start_token", 0),
    ("nonconfirmatory", False),
    ("scientific_authority", True),
    ("scientific_evidence", True),
])
def test_record_negative_matrix(tmp_path: Path, field: str, value: object) -> None:
    try:
        adapter = LogisticRegressionLearnerAdapter()
        work = tmp_path / "fit"
        work.mkdir()
        with direct_fit_context(
            work_dir=work, test_run_id="pre11_negative", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::negative",
            purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
            model_configuration_identity=adapter.configuration_digest,
            input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
        ):
            adapter.fit(X=X, y=Y)
        raw = json.loads((work / "test_only_fit_started.json").read_text())
        raw[field] = value
        with pytest.raises(ValueError):
            parse_test_only_fit_record(raw)
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_census_detects_missing_duplicate_and_orphan_artifact(tmp_path: Path) -> None:
    try:
        adapter = LogisticRegressionLearnerAdapter()
        work = tmp_path / "fit"
        work.mkdir()
        with direct_fit_context(
            work_dir=work, test_run_id="pre11_census", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::census",
            purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
            model_configuration_identity=adapter.configuration_digest,
            input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
        ):
            adapter.fit(X=X, y=Y)
        assert census_physical_fits((tmp_path,))["unresolved"] == 0
        (work / "test_only_fit_finished.json").unlink()
        assert census_physical_fits((tmp_path,))["unresolved"] == 1
        (work / "orphan.joblib").write_bytes(b"unrecorded model")
        assert census_physical_fits((tmp_path,))["unprovenanced"] == 1
        duplicate = tmp_path / "duplicate"
        duplicate.mkdir()
        (duplicate / "test_only_fit_started.json").write_bytes((work / "test_only_fit_started.json").read_bytes())
        assert census_physical_fits((tmp_path,))["duplicates"] == 1
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_test_only_intent_rejects_locked_and_tampered_request(tmp_path: Path) -> None:
    from types import SimpleNamespace
    work = tmp_path / "fit"
    work.mkdir()
    request = SimpleNamespace(
        work_dir=str(work), launch_nonce="nonce", digest="request-digest",
        input_bundle_digest="input-digest", learner_id="logistic_regression",
        estimator_configuration_digest="config-digest",
    )
    create_test_only_intent(work_dir=work, request=request, test_run_id="run",
                            test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::test",
                            purpose="DIRECT_TEST")
    bundle = {"schema_version": "vixana.v6.worker-input-bundle/1.0", "dataset_role": "DEVELOPMENT_TEST"}
    assert worker_fit_base(work_dir=work, request=request, raw_bundle=bundle, direct_test_mode=True)
    proof = gate6_proof_path(work, request.launch_nonce)
    proof.parent.mkdir()
    proof.write_text("{}")
    with pytest.raises(PermissionError, match="CANNOT_REPLACE_GATE6"):
        worker_fit_base(work_dir=work, request=request, raw_bundle=bundle, direct_test_mode=True)
    proof.unlink()
    with pytest.raises(PermissionError, match="CANNOT_BE_TEST_ONLY"):
        worker_fit_base(work_dir=work, request=request, raw_bundle=bundle, direct_test_mode=False)
    with pytest.raises(PermissionError, match="LOCKED_EVALUATION"):
        worker_fit_base(work_dir=work, request=request,
                        raw_bundle={**bundle, "dataset_role": "LOCKED_EVALUATION"}, direct_test_mode=True)
    request.digest = "tampered"
    with pytest.raises(PermissionError, match="REQUEST_IDENTITY"):
        worker_fit_base(work_dir=work, request=request, raw_bundle=bundle, direct_test_mode=True)


def test_test_only_intent_refuses_symlink_work_directory(tmp_path: Path) -> None:
    from types import SimpleNamespace
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    request = SimpleNamespace(work_dir=str(link), launch_nonce="n", digest="d",
                              input_bundle_digest="i", learner_id="l",
                              estimator_configuration_digest="c")
    with pytest.raises(ValueError, match="real directory"):
        create_test_only_intent(work_dir=link, request=request, test_run_id="r",
                                test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::test",
                                purpose="DIRECT_TEST")


def test_parent_crash_terminalization_cannot_claim_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = LogisticRegressionLearnerAdapter()
    work = tmp_path / "fit"
    work.mkdir()
    with direct_fit_context(
        work_dir=work, test_run_id="pre11_crash", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::crash",
        purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
        model_configuration_identity=adapter.configuration_digest,
        input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
    ):
        adapter.fit(X=X, y=Y)
    (work / "test_only_fit_finished.json").unlink()
    started = json.loads((work / "test_only_fit_started.json").read_text())
    def dead(_pid: int, _signal: int) -> None:
        raise ProcessLookupError()
    monkeypatch.setattr("backend.automl.v6.physical_fit_provenance.os.kill", dead)
    finished = terminalize_direct_child_crash(
        work_dir=work, child_pid=started["worker_pid"], child_returncode=-9)
    assert finished["terminal_outcome"] == "FAULT_INJECTED_TERMINAL"
    assert finished["terminal_reporter"] == "TEST_PARENT"
    assert census_physical_fits((tmp_path,))["fault_injected_terminal"] == 1
    with pytest.raises(FileExistsError):
        terminalize_direct_child_crash(work_dir=work, child_pid=started["worker_pid"], child_returncode=-9)


@pytest.mark.parametrize("field,bad_value", [
    ("worker_pid", 999999),
    ("worker_start_token", 999999),
    ("nonce", "wrong-nonce"),
    ("request_identity", "wrong-request"),
    ("input_identity", "wrong-input"),
    ("fit_identity", "wrong-fit"),
])
def test_census_rejects_mismatched_finish(tmp_path: Path, field: str, bad_value: object) -> None:
    try:
        adapter = LogisticRegressionLearnerAdapter()
        work = tmp_path / "fit"
        work.mkdir()
        with direct_fit_context(
            work_dir=work, test_run_id="pre11_mismatch", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::mismatch",
            purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
            model_configuration_identity=adapter.configuration_digest,
            input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
        ):
            adapter.fit(X=X, y=Y)
        path = work / "test_only_fit_finished.json"
        record = json.loads(path.read_text())
        record[field] = bad_value
        path.write_text(json.dumps(record))
        census = census_physical_fits((tmp_path,))
        assert census["unprovenanced"] + census["unresolved"] > 0
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_census_rejects_wrong_model_and_prediction_sha(tmp_path: Path) -> None:
    try:
        adapter = LogisticRegressionLearnerAdapter()
        work = tmp_path / "fit"
        work.mkdir()
        model = work / "model.joblib"
        prediction = work / "predictions.json"
        with direct_fit_context(
            work_dir=work, test_run_id="pre11_hash", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::hash",
            purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
            model_configuration_identity=adapter.configuration_digest,
            input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
        ):
            fitted = adapter.fit(X=X, y=Y)
            adapter.save(fitted, str(model))
            prediction.write_text('{"values":[0,1]}')
        path = work / "test_only_fit_finished.json"
        record = json.loads(path.read_text())
        import hashlib
        record["model_artifact_path"] = str(model)
        record["model_artifact_sha256"] = hashlib.sha256(model.read_bytes()).hexdigest()
        record["prediction_artifact_path"] = str(prediction)
        record["prediction_artifact_sha256"] = hashlib.sha256(prediction.read_bytes()).hexdigest()
        path.write_text(json.dumps(record))
        assert census_physical_fits((tmp_path,))["unprovenanced"] == 0
        model.write_bytes(b"tampered")
        prediction.write_bytes(b"tampered")
        assert census_physical_fits((tmp_path,))["unprovenanced"] >= 2
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def test_mixed_census_gate6_completion_and_fault_terminal(tmp_path: Path) -> None:
    adapter = LogisticRegressionLearnerAdapter()
    direct = tmp_path / "direct"
    direct.mkdir()
    with direct_fit_context(
        work_dir=direct, test_run_id="pre11_mixed", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::mixed",
        purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
        model_configuration_identity=adapter.configuration_digest,
        input_identity="input", nonce="direct-nonce", dataset_role="DEVELOPMENT_TEST",
    ):
        adapter.fit(X=X, y=Y)
    seed = json.loads((direct / "test_only_fit_started.json").read_text())
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for name, fault in (("managed_completed", False), ("managed_fault", True)):
        work = tmp_path / name
        work.mkdir()
        start = {**seed, "schema_version": GATE6_SCHEMA,
                 "provenance_class": "GATE6_AUTHORIZED_FIT", "fit_identity": name,
                 "nonce": f"nonce-{name}", "work_dir_identity": str(work),
                 "purpose": "GATE6_MANAGED", "dataset_role": "DEVELOPMENT",
                 "worker_execution_mode": "GATE6_REAL_CHILD", "worker_pid": 2}
        physical_identity = LinuxPhysicalWorkerIdentity(
            worker_pid=seed["worker_pid"], worker_pgid=seed["worker_pid"],
            worker_start_token=start["worker_start_token"], boot_id="test-boot",
            launch_nonce=start["nonce"])
        started = FitAttemptReceipt(
            attempt_id=name, commitment_digest="1" * 64, planned_fit_id=name,
            sequence=0 if not fault else 1, outcome=AttemptOutcome.STARTED,
            worker_identity="gate6_real_worker_child_isolated_search/1.0",
            evidence_digest="2" * 64,
            previous_receipt_digest=None, launch_intent_digest="3" * 64,
            launch_nonce=start["nonce"], physical_identity=physical_identity)
        started_digest = started.digest
        start["gate6_started_receipt_digest"] = started_digest
        proof = {"schema_version": "vixana.v6.gate6-physical-fit-proof/1.0",
                 "provenance_class": "GATE6_AUTHORIZED_FIT", "fit_identity": name,
                 "nonce": start["nonce"], "request_identity": start["request_identity"],
                 "input_identity": start["input_identity"],
                 "learner_identity": start["learner_identity"],
                 "model_configuration_identity": start["model_configuration_identity"],
                 "work_dir_identity": start["work_dir_identity"],
                 "gate6_started_receipt_digest": started_digest,
                 "planned_fit_id": name, "attempt_id": name,
                 "commitment_digest": started.commitment_digest,
                 "purpose": start["purpose"]}
        proof_path = gate6_proof_path(work, start["nonce"])
        proof_path.parent.mkdir()
        proof_path.write_text(json.dumps(proof))
        (ledger / f"{name}_fit_attempt_started.json").write_text(json.dumps(
            Gate6Receipt(sequence=0 if not fault else 2,
                         kind=Gate6ReceiptKind.FIT_ATTEMPT_STARTED,
                         payload_digest=started_digest,
                         previous_receipt_digest=None).to_dict(started)))
        terminal = FitAttemptReceipt(
            attempt_id=name, commitment_digest=started.commitment_digest,
            planned_fit_id=name, sequence=started.sequence,
            outcome=AttemptOutcome.INTEGRITY_FAILED if fault else AttemptOutcome.COMPLETED,
            worker_identity=started.worker_identity, evidence_digest="4" * 64,
            previous_receipt_digest=started_digest,
            launch_intent_digest=started.launch_intent_digest,
            launch_nonce=started.launch_nonce, physical_identity=physical_identity)
        (ledger / f"{name}_fit_attempt_finished.json").write_text(json.dumps(
            Gate6Receipt(sequence=1 if not fault else 3,
                         kind=Gate6ReceiptKind.FIT_ATTEMPT_FINISHED,
                         payload_digest=terminal.digest,
                         previous_receipt_digest=None).to_dict(terminal)))
        evidence_dir = work / "gate6_physical_provenance" / name
        evidence_dir.mkdir(parents=True)
        (evidence_dir / "gate6_physical_fit_started.json").write_text(json.dumps(start))
        if not fault:
            finish = {**start, "phase": "FINISHED", "terminal_outcome": "COMPLETED",
                      "fit_finish_timestamp_ns": start["fit_start_timestamp_ns"] + 1,
                      "terminal_reporter": "WORKER"}
            (evidence_dir / "gate6_physical_fit_finished.json").write_text(json.dumps(finish))
    census = census_physical_fits((tmp_path,))
    assert census["total_real_physical_fits"] == 3
    assert census["gate6_managed_fits"] == 2
    assert census["test_only_direct_fits"] == 1
    assert census["completed"] == 2
    assert census["fault_injected_terminal"] == 1
    assert census["unresolved"] == census["duplicates"] == census["unprovenanced"] == 0


def test_finish_without_start_and_duplicate_finish_fail_closed(tmp_path: Path) -> None:
    from backend.automl.v6.physical_fit_provenance import finish_physical_fit
    state = {"started": False, "finished": False}
    with pytest.raises(ValueError, match="FINISHED without STARTED"):
        finish_physical_fit(state, "COMPLETED")
    state["started"] = True
    state["finished"] = True
    with pytest.raises(ValueError, match="duplicate FINISHED"):
        finish_physical_fit(state, "COMPLETED")


def test_artifact_path_traversal_rejected(tmp_path: Path) -> None:
    adapter = LogisticRegressionLearnerAdapter()
    work = tmp_path / "fit"
    work.mkdir()
    with direct_fit_context(
        work_dir=work, test_run_id="pre11_path", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::path",
        purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
        model_configuration_identity=adapter.configuration_digest,
        input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
    ):
        adapter.fit(X=X, y=Y)
    record = json.loads((work / "test_only_fit_finished.json").read_text())
    record["model_artifact_path"] = str(work / ".." / "outside.joblib")
    record["model_artifact_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="escapes fit custody"):
        parse_test_only_fit_record(record)


def test_one_fit_in_both_classes_is_duplicate(tmp_path: Path) -> None:
    try:
        adapter = LogisticRegressionLearnerAdapter()
        direct = tmp_path / "direct"
        direct.mkdir()
        with direct_fit_context(
            work_dir=direct, test_run_id="pre11_dual", test_identity="tests/v6/test_s24c_pre11_fit_provenance.py::dual",
            purpose="DIRECT_ADAPTER_REAL_BACKEND_TEST", learner_identity=adapter.learner_id,
            model_configuration_identity=adapter.configuration_digest,
            input_identity="input", nonce="nonce", dataset_role="DEVELOPMENT_TEST",
        ):
            adapter.fit(X=X, y=Y)
        started = json.loads((direct / "test_only_fit_started.json").read_text())
        other = tmp_path / "managed"
        evidence = other / "gate6_physical_provenance" / started["fit_identity"]
        evidence.mkdir(parents=True)
        started.update(schema_version=GATE6_SCHEMA, provenance_class="GATE6_AUTHORIZED_FIT",
                       work_dir_identity=str(other), dataset_role="DEVELOPMENT",
                       gate6_started_receipt_digest="0" * 64)
        (evidence / "gate6_physical_fit_started.json").write_text(json.dumps(started))
        census = census_physical_fits((tmp_path,))
        assert census["duplicates"] == 1
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)
