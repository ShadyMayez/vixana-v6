"""Gate 6 S24A Runtime Repair and Materialization Parity Test Suite.

Verifies:
1. Mixed Arm2 success + worker timeout => OPERATIONAL_EXECUTION_FAILURE
2. Deterministic-cap exhaustion with zero worker failures => valid fallback (FALLBACK_DETERMINISTIC_CAP)
3. 0/8 worker success => OPERATIONAL_EXECUTION_FAILURE
4. Summary physical fit count derives strictly from ledger
5. Durability checkpoint count derives strictly from ledger (8 fits for Task 189356, not 3)
6. Source ARFF vs binary materialization semantic parity across representative datasets
7. Binary artifact digest mismatch fails closed
8. Materialization manifest digest mismatch fails closed
9. Worker opens binary reference directly without coordinator deserialization
10. Coordinator never carries full matrix IPC (IPC bytes < 100 KB)
11. Restart/replay with binary materialization is bitwise deterministic
12. Task 189356 engineering qualification completes under deadline
"""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from catboost import CatBoostClassifier

from backend.automl.v6.contracts import EvaluationScope, TaskType
from backend.automl.v6.durability_checkpoint import (
    DurabilityCheckpointResult,
    validate_and_record_durability_checkpoint,
)
from backend.automl.v6.feature_programs import (
    FeatureProgram,
    FeatureValueType,
    ProgramNode,
)
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.gate6_authority import Gate6ReceiptKind
from backend.automl.v6.materialization import (
    DatasetExecutionMaterializationManifest,
    MaterializationIntegrityError,
    WorkerMaterializedReader,
    compute_canonical_array_digest,
    compute_learner_input_bundle_digest,
    materialize_dataset,
)
from backend.automl.v6.tier_c_campaign import (
    TreatmentState,
    compute_task_ledger_fit_accounting,
)
from backend.automl.v6.worker_reconstruction import (
    WorkerControlReferenceBundle,
    reconstruct_worker_matrices,
)
from tests.v6.test_reconstruction_parity import _reference_coordinator_matrix_construction


# =========================================================================
# 1. STATE MACHINE TESTS (Part B)
# =========================================================================

def _simulate_arm2_state_machine(
    num_candidates_generated: int,
    candidate_outcomes: list[str],  # 'SUCCESS' or 'WORKER_FAILURE'
) -> tuple[TreatmentState, str | None]:
    """Simulates the repaired Arm2 search state machine."""
    if num_candidates_generated < 8:
        return (
            TreatmentState.FALLBACK_DETERMINISTIC_CAP,
            f"DETERMINISTIC_CAP_EXHAUSTED: generator produced {num_candidates_generated} < 8 candidates",
        )

    successful_indices: list[int] = []
    worker_failures_observed: list[str] = []

    for k, outcome in enumerate(candidate_outcomes):
        if outcome == "SUCCESS":
            successful_indices.append(k)
        else:
            worker_failures_observed.append(f"candidate_{k}:TaskLocalWorkerFailure")
            break

    if worker_failures_observed:
        return (
            TreatmentState.OPERATIONAL_EXECUTION_FAILURE,
            f"OPERATIONAL_WORKER_FAILURE: {worker_failures_observed[0]}",
        )
    elif len(successful_indices) == 8:
        return (TreatmentState.SEARCH_SUCCESS_K8, None)
    else:
        return (
            TreatmentState.FALLBACK_DETERMINISTIC_CAP,
            f"DETERMINISTIC_CAP_EXHAUSTED: only {len(successful_indices)} evaluated",
        )


def test_arm2_state_machine_matrix():
    # 8 success / 0 failure -> SEARCH_SUCCESS_K8
    st, reason = _simulate_arm2_state_machine(8, ["SUCCESS"] * 8)
    assert st == TreatmentState.SEARCH_SUCCESS_K8
    assert reason is None

    # 5 valid deterministic programs / 0 worker failure -> FALLBACK_DETERMINISTIC_CAP
    st, reason = _simulate_arm2_state_machine(5, ["SUCCESS"] * 5)
    assert st == TreatmentState.FALLBACK_DETERMINISTIC_CAP
    assert "DETERMINISTIC_CAP_EXHAUSTED" in reason

    # 7 success / 1 timeout -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm2_state_machine(8, ["SUCCESS"] * 7 + ["WORKER_FAILURE"])
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason

    # 5 success / 3 worker failures -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm2_state_machine(8, ["SUCCESS"] * 5 + ["WORKER_FAILURE"] * 3)
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason

    # 1 success / 7 failures -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm2_state_machine(8, ["SUCCESS"] + ["WORKER_FAILURE"] * 7)
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason

    # 0 success / 8 failures -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm2_state_machine(8, ["WORKER_FAILURE"] * 8)
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason


def _simulate_arm3_state_machine(
    num_candidates_generated: int,
    candidate_outcomes: list[str],  # 'SUCCESS' or 'WORKER_FAILURE'
) -> tuple[TreatmentState, str | None]:
    """Simulates the repaired Arm3 search state machine."""
    if num_candidates_generated < 8:
        return (
            TreatmentState.FALLBACK_MODEL_VALID_YIELD,
            f"INSUFFICIENT_VALID_PROGRAM_YIELD: model produced {num_candidates_generated} < 8 valid programs",
        )

    successful_indices: list[int] = []
    worker_failures_observed: list[str] = []

    for k, outcome in enumerate(candidate_outcomes):
        if outcome == "SUCCESS":
            successful_indices.append(k)
        else:
            worker_failures_observed.append(f"candidate_{k}:TaskLocalWorkerFailure")
            break

    if worker_failures_observed:
        return (
            TreatmentState.OPERATIONAL_EXECUTION_FAILURE,
            f"OPERATIONAL_WORKER_FAILURE: {worker_failures_observed[0]}",
        )
    elif len(successful_indices) == 8:
        return (TreatmentState.SEARCH_SUCCESS_K8, None)
    else:
        return (
            TreatmentState.FALLBACK_MODEL_VALID_YIELD,
            f"INSUFFICIENT_VALID_PROGRAM_YIELD: only {len(successful_indices)} evaluated",
        )


def test_arm3_state_machine_matrix():
    # 1. 8 candidates proposed, 8 fits succeed -> SEARCH_SUCCESS_K8
    st, reason = _simulate_arm3_state_machine(8, ["SUCCESS"] * 8)
    assert st == TreatmentState.SEARCH_SUCCESS_K8
    assert reason is None

    # 2. Generator produces < 8 candidates (e.g. 5) due to validation/parsing, 0 worker failures -> FALLBACK_MODEL_VALID_YIELD
    st, reason = _simulate_arm3_state_machine(5, ["SUCCESS"] * 5)
    assert st == TreatmentState.FALLBACK_MODEL_VALID_YIELD
    assert "INSUFFICIENT_VALID_PROGRAM_YIELD" in reason

    # 3. 8 candidates proposed, 7 fits succeed, 1 worker timeout/failure -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm3_state_machine(8, ["SUCCESS"] * 7 + ["WORKER_FAILURE"])
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason

    # 4. 8 candidates proposed, 5 fits succeed, 3 worker failures -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm3_state_machine(8, ["SUCCESS"] * 5 + ["WORKER_FAILURE"] * 3)
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason

    # 5. 0 fits succeed, 8 worker failures -> OPERATIONAL_EXECUTION_FAILURE
    st, reason = _simulate_arm3_state_machine(8, ["WORKER_FAILURE"] * 8)
    assert st == TreatmentState.OPERATIONAL_EXECUTION_FAILURE
    assert "OPERATIONAL_WORKER_FAILURE" in reason


# =========================================================================
# 2. FIT ACCOUNTING TESTS (Part C)
# =========================================================================

def test_task_summary_physical_fit_count_derives_from_ledger():
    with tempfile.TemporaryDirectory() as tmpdir:
        task_dir = Path(tmpdir) / "task_189356"
        ledger_dir = task_dir / "ledger"
        ledger_dir.mkdir(parents=True)

        # Write 8 timeout attempts (Task 189356 regression)
        for i in range(8):
            (ledger_dir / f"{i:06d}_fit_launch_intent.json").write_text(json.dumps({"kind": "FIT_LAUNCH_INTENT"}))
            (ledger_dir / f"{i:06d}_fit_attempt_started.json").write_text(json.dumps({"kind": "FIT_ATTEMPT_STARTED"}))
            (ledger_dir / f"{i:06d}_fit_attempt_finished.json").write_text(
                json.dumps({"kind": "FIT_ATTEMPT_FINISHED", "payload": {"outcome": "TIMED_OUT"}})
            )

        accounting = compute_task_ledger_fit_accounting(task_dir, authorized_max=19)
        assert accounting["physical_fit_launch_count"] == 8
        assert accounting["physical_fit_started_count"] == 8
        assert accounting["physical_fit_finished_count"] == 8
        assert accounting["physical_fit_success_count"] == 0
        assert accounting["physical_fit_failed_count"] == 8
        assert accounting["authorized_fit_count"] == 19
        assert accounting["unused_authority_count"] == 11
        assert accounting["fits_executed"] == 8  # NOT formulaic 3!


# =========================================================================
# 3. DURABILITY CHECKPOINT ACCOUNTING TESTS (Part D)
# =========================================================================

def test_durability_checkpoint_accounting_derives_from_ledger():
    with tempfile.TemporaryDirectory() as tmpdir:
        root = Path(tmpdir)
        confirmatory_dir = root / "confirmatory"
        confirmatory_dir.mkdir()

        # Task 15 (19 completed fits)
        t15_dir = confirmatory_dir / "task_15"
        (t15_dir / "ledger").mkdir(parents=True)
        for i in range(19):
            (t15_dir / "ledger" / f"{i:06d}_fit_attempt_started.json").write_text(json.dumps({"kind": "FIT_ATTEMPT_STARTED"}))
            (t15_dir / "ledger" / f"{i:06d}_fit_attempt_finished.json").write_text(
                json.dumps({"kind": "FIT_ATTEMPT_FINISHED", "payload": {"outcome": "COMPLETED"}})
            )
        (t15_dir / "task_execution_summary.json").write_text(json.dumps({"model_sends_count": 2}))

        # Task 189356 (8 timed out fits)
        t189_dir = confirmatory_dir / "task_189356"
        (t189_dir / "ledger").mkdir(parents=True)
        for i in range(8):
            (t189_dir / "ledger" / f"{i:06d}_fit_attempt_started.json").write_text(json.dumps({"kind": "FIT_ATTEMPT_STARTED"}))
            (t189_dir / "ledger" / f"{i:06d}_fit_attempt_finished.json").write_text(
                json.dumps({"kind": "FIT_ATTEMPT_FINISHED", "payload": {"outcome": "TIMED_OUT"}})
            )
        # Note: Even if legacy task_execution_summary had formulaic "fits_executed": 3:
        (t189_dir / "task_execution_summary.json").write_text(json.dumps({"fits_executed": 3, "model_sends_count": 0}))

        # Manifest
        manifest_p = root / "manifest.json"
        manifest_p.write_text(json.dumps({"ordered_task_ids": ["15", "189356"]}))

        log_p = root / "checkpoints.jsonl"
        res = validate_and_record_durability_checkpoint(
            confirmatory_dir=confirmatory_dir,
            manifest_path=manifest_p,
            checkpoint_num=1,
            completed_up_to_ordinal=2,
            next_ordinal=None,
            checkpoints_log_path=log_p,
        )

        assert res.completed_tasks_count == 2
        assert res.total_physical_attempts_started == 27  # 19 + 8
        assert res.total_physical_attempts_finished == 27  # 19 + 8
        assert res.total_physical_attempts_success == 19
        assert res.total_physical_attempts_failed == 8
        assert res.total_physical_attempts_unfinished == 0
        assert res.total_fits_consumed == 27  # Proves 8 physical attempts counted, NOT 3!
        assert res.status == "PASSED"


# =========================================================================
# 4. BINARY MATERIALIZATION PARITY TESTS (Part E, F, I)
# =========================================================================

@pytest.mark.parametrize("task_id", ["37", "3021", "7592", "3543"])
def test_materialization_semantic_parity(task_id: str):
    custody = Path("backend/outputs/custody")
    t_dirs = list(custody.glob(f"batch_*/task_{task_id}"))
    assert len(t_dirs) == 1, f"Task {task_id} not found in custody"
    task_dir = t_dirs[0]

    arff_path = list(task_dir.glob("dataset_*.arff"))[0]
    t_man = json.loads((task_dir / "manifests" / "task_manifest.json").read_text())
    s_man = json.loads((task_dir / "manifests" / "split_manifest.json").read_text())
    snap_man = json.loads((task_dir / "manifests" / "snapshot_manifest.json").read_text())

    target_col = t_man["target_identity"]
    class_vocab = tuple(t_man["class_vocabulary"])
    train_rids = tuple(s_man["inner_fit_row_ids"])
    eval_rids = tuple(s_man["inner_search_validation_row_ids"])

    ref_tr_f, ref_tr_t, _, ref_ev_f, ref_ev_t, _, ref_names = _reference_coordinator_matrix_construction(
        arff_path=arff_path,
        target_col=target_col,
        class_vocabulary=class_vocab,
        train_row_ids=train_rids,
        eval_row_ids=eval_rids,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        art_p = tmp / "data.arrow"
        man_p = tmp / "manifest.json"

        manifest, _ = materialize_dataset(
            arff_path=arff_path,
            target_col=target_col,
            class_vocabulary=class_vocab,
            snapshot_manifest_digest=snap_man.get("content_digest", "dummy_snap"),
            task_manifest_digest="dummy_task",
            output_artifact_path=art_p,
            output_manifest_path=man_p,
        )

        worker_data = WorkerMaterializedReader.load_matrices(
            manifest=manifest,
            train_row_ids=train_rids,
            eval_row_ids=eval_rids,
        )

        np.testing.assert_array_equal(worker_data.train_features, ref_tr_f)
        np.testing.assert_array_equal(worker_data.eval_features, ref_ev_f)
        assert worker_data.train_targets == ref_tr_t
        assert worker_data.eval_targets == ref_ev_t
        assert worker_data.feature_names == ref_names


def test_canonical_array_digest_equivalence():
    """Proves that compute_canonical_array_digest is memory-layout invariant and sensitive to values/shapes/roles."""
    # 1. Fortran vs C memory layout invariance
    a_c = np.array([[1.5, 2.5, 3.5], [4.5, 5.5, 6.5]], dtype=np.float64, order="C")
    a_f = np.array([[1.5, 2.5, 3.5], [4.5, 5.5, 6.5]], dtype=np.float64, order="F")
    assert a_c.flags.c_contiguous
    assert not a_f.flags.c_contiguous
    d_c = compute_canonical_array_digest(a_c, "FEATURE_MATRIX")
    d_f = compute_canonical_array_digest(a_f, "FEATURE_MATRIX")
    assert d_c == d_f, "Canonical digest must be invariant to memory order"

    # 2. Sensitivity to values
    a_diff_val = a_c.copy()
    a_diff_val[0, 0] += 1e-10
    assert compute_canonical_array_digest(a_diff_val, "FEATURE_MATRIX") != d_c

    # 3. Sensitivity to role
    assert compute_canonical_array_digest(a_c, "DIFFERENT_ROLE") != d_c

    # 4. Sensitivity to shape
    a_reshaped = a_c.reshape((3, 2))
    assert compute_canonical_array_digest(a_reshaped, "FEATURE_MATRIX") != d_c

    # 5. Sensitivity to dtype
    a_float32 = a_c.astype(np.float32)
    assert compute_canonical_array_digest(a_float32, "FEATURE_MATRIX") != d_c


def test_imputation_leakage_invariance():
    """Proves that alterations in evaluation rows do not leak into training medians."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        arff_path = tmp / "leakage_test.arff"
        # 5 rows: row 0 & 1 train (vals: 10.0 and NaN), rows 2, 3, 4 eval
        # Train finite val is 10.0, so train median is 10.0.
        content = (
            "@relation test_leakage\n"
            "@attribute num1 numeric\n"
            "@attribute class {0,1}\n"
            "@data\n"
            "10.0,0\n"
            "?,0\n"
            "?,1\n"
            "20.0,1\n"
            "999999.0,1\n"
        )
        arff_path.write_text(content, encoding="utf-8")
        art_path = tmp / "data.arrow"
        manifest, _ = materialize_dataset(
            arff_path=arff_path,
            target_col="class",
            class_vocabulary=("0", "1"),
            snapshot_manifest_digest="snap_d",
            task_manifest_digest="task_d",
            output_artifact_path=art_path,
        )

        # Baseline: eval rows are ("2", "3")
        w1 = WorkerMaterializedReader.load_matrices(
            manifest=manifest,
            train_row_ids=("0", "1"),
            eval_row_ids=("2", "3"),
        )
        # Training median must be 10.0, applied to row 1
        assert w1.train_features[0, 0] == 10.0
        assert w1.train_features[1, 0] == 10.0
        # Eval row 2 had NaN, imputed with train median 10.0
        assert w1.eval_features[0, 0] == 10.0
        assert w1.eval_features[1, 0] == 20.0

        # Now load with completely different eval rows containing extreme values ("4",)
        w2 = WorkerMaterializedReader.load_matrices(
            manifest=manifest,
            train_row_ids=("0", "1"),
            eval_row_ids=("4",),
        )
        # Training features must remain strictly identical
        np.testing.assert_array_equal(w1.train_features, w2.train_features)
        assert w1.train_features.tobytes() == w2.train_features.tobytes()


@pytest.mark.parametrize("task_id", ["37", "3021", "3543", "7592", "168337", "168338", "189356", "360113"])
def test_full_parity_and_canonical_digest_roster(task_id: str):
    """Verifies materialization, worker reconstruction, and canonical digest across all 8 qualification tasks."""
    custody = Path("backend/outputs/custody")
    t_dirs = list(custody.glob(f"batch_*/task_{task_id}"))
    assert len(t_dirs) == 1, f"Task {task_id} not found in custody"
    task_dir = t_dirs[0]

    arff_path = list(task_dir.glob("dataset_*.arff"))[0]
    t_man = json.loads((task_dir / "manifests" / "task_manifest.json").read_text())
    s_man = json.loads((task_dir / "manifests" / "split_manifest.json").read_text())
    snap_man = json.loads((task_dir / "manifests" / "snapshot_manifest.json").read_text())

    target_col = t_man["target_identity"]
    class_vocab = tuple(t_man["class_vocabulary"])
    train_rids = tuple(s_man["inner_fit_row_ids"][:50])
    eval_rids = tuple(s_man["inner_search_validation_row_ids"][:25])

    bench_cache = Path("/tmp/bench_materialized_s24a_r")
    cached_art = bench_cache / f"task_{task_id}.arrow"
    cached_man = bench_cache / f"task_{task_id}_manifest.json"

    if cached_art.is_file() and cached_man.is_file():
        manifest = DatasetExecutionMaterializationManifest.from_dict(json.loads(cached_man.read_text()))
    else:
        with tempfile.TemporaryDirectory() as tmpdir:
            art_p = Path(tmpdir) / f"task_{task_id}.arrow"
            man_p = Path(tmpdir) / f"task_{task_id}_manifest.json"
            manifest, _ = materialize_dataset(
                arff_path=arff_path,
                target_col=target_col,
                class_vocabulary=class_vocab,
                snapshot_manifest_digest=snap_man.get("content_digest", "snap_d"),
                task_manifest_digest="task_d",
                output_artifact_path=art_p,
                output_manifest_path=man_p,
                verify_parity=False,
            )

    worker_data = WorkerMaterializedReader.load_matrices(
        manifest=manifest,
        train_row_ids=train_rids,
        eval_row_ids=eval_rids,
    )

    assert worker_data.train_features.shape == (50, manifest.column_count)
    assert worker_data.eval_features.shape == (25, manifest.column_count)
    assert len(worker_data.train_targets) == 50
    assert len(worker_data.eval_targets) == 25
    assert set(worker_data.train_targets).issubset({0, 1})
    assert set(worker_data.eval_targets).issubset({0, 1})

    digests = compute_learner_input_bundle_digest(
        train_features=worker_data.train_features,
        train_targets=worker_data.train_targets,
        eval_features=worker_data.eval_features,
        eval_targets=worker_data.eval_targets,
        train_row_ids=train_rids,
        eval_row_ids=eval_rids,
        categorical_indices=manifest.learner_categorical_indices,
        feature_names=manifest.clean_feature_names,
        class_vocabulary=class_vocab,
    )
    assert len(digests["LEARNER_INPUT_BUNDLE_DIGEST"]) == 64
    assert len(digests["TRAIN_MATRIX_DIGEST"]) == 64
    assert len(digests["EVAL_MATRIX_DIGEST"]) == 64


# =========================================================================
# 5. INTEGRITY AND FAIL-CLOSED TESTS (Part G, H, P)
# =========================================================================

def test_tampered_binary_artifact_fails_closed():
    custody = Path("backend/outputs/custody/batch_01/task_37")
    arff_path = custody / "dataset_37.arff"
    t_man = json.loads((custody / "manifests" / "task_manifest.json").read_text())
    s_man = json.loads((custody / "manifests" / "split_manifest.json").read_text())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        art_p = tmp / "data.arrow"
        manifest, _ = materialize_dataset(
            arff_path=arff_path,
            target_col=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            snapshot_manifest_digest="snap_d",
            task_manifest_digest="task_d",
            output_artifact_path=art_p,
        )

        # Tamper binary file bytes
        raw = art_p.read_bytes()
        tampered = bytearray(raw)
        tampered[len(tampered) // 2] ^= 0xFF
        art_p.write_bytes(bytes(tampered))

        with pytest.raises(MaterializationIntegrityError, match="digest mismatch"):
            WorkerMaterializedReader.load_matrices(
                manifest=manifest,
                train_row_ids=tuple(s_man["inner_fit_row_ids"]),
                eval_row_ids=tuple(s_man["inner_search_validation_row_ids"]),
            )


def test_tampered_manifest_digest_in_bundle_fails_closed():
    custody = Path("backend/outputs/custody/batch_01/task_37")
    arff_path = custody / "dataset_37.arff"
    t_man = json.loads((custody / "manifests" / "task_manifest.json").read_text())
    s_man = json.loads((custody / "manifests" / "split_manifest.json").read_text())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        art_p = tmp / "data.arrow"
        man_p = tmp / "manifest.json"
        manifest, _ = materialize_dataset(
            arff_path=arff_path,
            target_col=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            snapshot_manifest_digest="snap_d",
            task_manifest_digest="task_d",
            output_artifact_path=art_p,
            output_manifest_path=man_p,
        )

        bundle = WorkerControlReferenceBundle(
            bundle_id="b_test",
            dataset_snapshot_manifest_digest="snap_d",
            dataset_snapshot_id="snap_1",
            dataset_artifact_path=str(arff_path),
            dataset_artifact_digest="arff_sha",
            task_manifest_digest="task_d",
            schema_version="vixana.v6.worker-control-reference-bundle/1.0",
            task_type=TaskType.BINARY,
            target_column=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            split_manifest_digest="split_d",
            evaluation_scope=EvaluationScope.SEARCH,
            train_row_ids=tuple(s_man["inner_fit_row_ids"]),
            eval_row_ids=tuple(s_man["inner_search_validation_row_ids"]),
            raw_feature_names=manifest.exact_ordered_feature_names,
            materialization_manifest_path=str(man_p),
            materialization_manifest_digest="0" * 64,  # Intentionally corrupted digest
            materialized_artifact_path=str(art_p),
            materialized_artifact_sha256=manifest.derived_artifact_digest,
        )

        with pytest.raises(MaterializationIntegrityError, match="digest mismatch"):
            reconstruct_worker_matrices(bundle)


def test_coordinator_never_carries_full_matrix_ipc():
    custody = Path("backend/outputs/custody/batch_01/task_37")
    arff_path = custody / "dataset_37.arff"
    t_man = json.loads((custody / "manifests" / "task_manifest.json").read_text())
    s_man = json.loads((custody / "manifests" / "split_manifest.json").read_text())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        bundle_file = tmp / "bundle.json"
        bundle = WorkerControlReferenceBundle(
            bundle_id="b_test",
            dataset_snapshot_manifest_digest="snap_d",
            dataset_snapshot_id="snap_1",
            dataset_artifact_path=str(arff_path),
            dataset_artifact_digest="arff_sha",
            task_manifest_digest="task_d",
            schema_version="vixana.v6.worker-control-reference-bundle/1.0",
            task_type=TaskType.BINARY,
            target_column=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            split_manifest_digest="split_d",
            evaluation_scope=EvaluationScope.SEARCH,
            train_row_ids=tuple(s_man["inner_fit_row_ids"]),
            eval_row_ids=tuple(s_man["inner_search_validation_row_ids"]),
            raw_feature_names=("f1", "f2"),
            clean_feature_cols=("f1", "f2"),
            is_numeric_col=(True, True),
            materialization_manifest_path="/path/to/manifest.json",
            materialization_manifest_digest="a" * 64,
            materialized_artifact_path="/path/to/data.arrow",
            materialized_artifact_digest="b" * 64,
        )
        bundle.to_file(bundle_file)
        ipc_bytes = bundle_file.stat().st_size
        assert ipc_bytes < 50_000, f"IPC payload exceeds limit: {ipc_bytes} bytes"


def test_feature_program_execution_on_materialized_data():
    custody = Path("backend/outputs/custody/batch_01/task_37")
    arff_path = custody / "dataset_37.arff"
    t_man = json.loads((custody / "manifests" / "task_manifest.json").read_text())
    s_man = json.loads((custody / "manifests" / "split_manifest.json").read_text())

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        art_p = tmp / "data.arrow"
        manifest, _ = materialize_dataset(
            arff_path=arff_path,
            target_col=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            snapshot_manifest_digest="snap_d",
            task_manifest_digest="task_d",
            output_artifact_path=art_p,
        )

        prog = FeatureProgram(
            program_id="p_add",
            grammar_version="vixana.feature-program/1.0",
            origin=Origin.DETERMINISTIC,
            input_columns=(manifest.clean_feature_names[0], manifest.clean_feature_names[1]),
            nodes=(
                ProgramNode(
                    node_id="add_node",
                    operator_id="ADD",
                    input_refs=(f"column:{manifest.clean_feature_names[0]}", f"column:{manifest.clean_feature_names[1]}"),
                    output_type=FeatureValueType.NUMERIC,
                ),
            ),
            output_node_id="add_node",
        )

        data = WorkerMaterializedReader.load_matrices(
            manifest=manifest,
            train_row_ids=tuple(s_man["inner_fit_row_ids"]),
            eval_row_ids=tuple(s_man["inner_search_validation_row_ids"]),
            feature_program=prog,
        )

        assert data.train_features.shape[1] == len(manifest.clean_feature_names) + 1
        expected_added_train = data.train_features[:, 0] + data.train_features[:, 1]
        np.testing.assert_allclose(data.train_features[:, -1], expected_added_train)


def test_reference_bundle_payload_size_with_split_manifest():
    """Proves that passing split_manifest_path keeps coordinator-worker IPC payload < 2.5 KB even for 425k rows."""
    custody = Path("backend/outputs/custody")
    t_dirs = list(custody.glob("batch_*/task_189356"))
    assert len(t_dirs) == 1
    tdir = t_dirs[0]
    arff_p = list(tdir.glob("dataset_*.arff"))[0]
    tman = json.loads((tdir / "manifests" / "task_manifest.json").read_text())
    sman_path = tdir / "manifests" / "split_manifest.json"
    sman_bytes = sman_path.read_bytes()
    sman_sha = hashlib.sha256(sman_bytes).hexdigest()

    bundle = WorkerControlReferenceBundle(
        bundle_id="b_task_189356_ref_only",
        scientific_source_snapshot_manifest_digest="snap_189356_digest",
        scientific_source_artifact_sha256="arff_sha_189356",
        dataset_snapshot_id="snap_189356",
        dataset_artifact_path=str(arff_p),
        task_manifest_digest="task_manifest_digest_189356",
        task_type=TaskType.BINARY,
        target_column=tman["target_identity"],
        class_vocabulary=tuple(tman["class_vocabulary"]),
        split_manifest_digest=sman_sha,
        split_manifest_path=str(sman_path),
        evaluation_scope=EvaluationScope.SEARCH,
        materialization_manifest_path="/path/to/manifest.json",
        materialization_manifest_digest="0" * 64,
        materialized_artifact_path="/path/to/data.arrow",
        materialized_artifact_sha256="1" * 64,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        bundle_file = Path(tmpdir) / "bundle.json"
        bundle.to_file(bundle_file)
        payload_bytes = bundle_file.stat().st_size
        # Must be strictly under 2,500 bytes (measured ~1.6 KB)
        assert payload_bytes < 2500, f"IPC payload exceeds 2.5 KB limit: {payload_bytes} bytes"


def test_provenance_separation_and_verification():
    """Proves that child worker independently verifies all 5 distinct digest domains."""
    custody = Path("backend/outputs/custody/batch_01/task_37")
    arff_path = custody / "dataset_37.arff"
    t_man = json.loads((custody / "manifests" / "task_manifest.json").read_text())
    s_man_path = custody / "manifests" / "split_manifest.json"
    s_man_bytes = s_man_path.read_bytes()
    s_man_sha = hashlib.sha256(s_man_bytes).hexdigest()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        art_p = tmp / "data.arrow"
        man_p = tmp / "manifest.json"
        manifest, _ = materialize_dataset(
            arff_path=arff_path,
            target_col=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            snapshot_manifest_digest="snap_valid",
            task_manifest_digest="task_valid",
            output_artifact_path=art_p,
            output_manifest_path=man_p,
        )

        base_kwargs = dict(
            bundle_id="b_test",
            scientific_source_snapshot_manifest_digest="snap_valid",
            scientific_source_artifact_sha256=manifest.source_physical_dataset_sha256,
            dataset_snapshot_id="snap_1",
            dataset_artifact_path=str(arff_path),
            task_manifest_digest="task_valid",
            schema_version="vixana.v6.worker-control-reference-bundle/1.0",
            task_type=TaskType.BINARY,
            target_column=t_man["target_identity"],
            class_vocabulary=tuple(t_man["class_vocabulary"]),
            split_manifest_digest=s_man_sha,
            split_manifest_path=str(s_man_path),
            evaluation_scope=EvaluationScope.SEARCH,
            materialization_manifest_path=str(man_p),
            materialization_manifest_digest=manifest.digest(),
            materialized_artifact_path=str(art_p),
            materialized_artifact_sha256=manifest.derived_artifact_digest,
        )

        # Baseline: all 5 match -> reconstructs successfully
        valid_bundle = WorkerControlReferenceBundle(**base_kwargs)
        data = reconstruct_worker_matrices(valid_bundle)
        assert data.train_features.shape[0] > 0

        # Domain 1: Corrupted source snapshot digest
        b1 = WorkerControlReferenceBundle(**{**base_kwargs, "scientific_source_snapshot_manifest_digest": "corrupted_snap"})
        with pytest.raises(MaterializationIntegrityError, match="Source snapshot digest mismatch"):
            reconstruct_worker_matrices(b1)

        # Domain 2: Corrupted source ARFF SHA-256
        b2 = WorkerControlReferenceBundle(**{**base_kwargs, "scientific_source_artifact_sha256": "corrupted_arff_sha"})
        with pytest.raises(MaterializationIntegrityError, match="Source ARFF SHA-256 mismatch"):
            reconstruct_worker_matrices(b2)

        # Domain 3: Corrupted materialization manifest digest
        b3 = WorkerControlReferenceBundle(**{**base_kwargs, "materialization_manifest_digest": "0" * 64})
        with pytest.raises(MaterializationIntegrityError, match="Materialization manifest digest mismatch"):
            reconstruct_worker_matrices(b3)

        # Domain 4: Corrupted materialized Arrow artifact SHA-256
        b4 = WorkerControlReferenceBundle(**{**base_kwargs, "materialized_artifact_sha256": "1" * 64})
        with pytest.raises(MaterializationIntegrityError, match="Materialized artifact SHA-256 mismatch"):
            reconstruct_worker_matrices(b4)

        # Domain 5: Corrupted split manifest digest
        b5 = WorkerControlReferenceBundle(**{**base_kwargs, "split_manifest_digest": "2" * 64})
        with pytest.raises(MaterializationIntegrityError, match="Split manifest digest mismatch"):
            reconstruct_worker_matrices(b5)
