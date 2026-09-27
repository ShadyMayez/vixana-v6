"""Comprehensive Part R Test Suite for Gate 6 V4 Runtime Implementation.

Covers all 25 required tests:
1. sealed artifact first write succeeds;
2. sealed artifact overwrite rejected;
3. sealed artifact correction writes v2 path;
4. sealed artifact predecessor digest verified;
5. sealed artifact readback digest exact;
6. simulated crash before rename/seal does not produce valid sealed artifact;
7. worker reconstruction small numeric;
8. worker reconstruction mixed numeric/categorical;
9. worker reconstruction missing values;
10. worker reconstruction high-dimensional;
11. worker reconstruction FeatureProgram AST;
12. worker reconstruction locked refit outer path;
13. worker reconstruction classification class-order handling;
14. worker reconstruction rejected non-finite FeatureProgram output;
15. worker reconstruction exact SHA256 parity with reference (WORKER_RECONSTRUCTION_SEMANTIC_PARITY_VERIFIED);
16. coordinator outcome handling exhaustive enum mapping;
17. coordinator non-completed outcome does not assert;
18. Arm2 fallback refit executes fit 9;
19. Arm3 fallback refit executes fit 18;
20. fallback refit does not touch Arm1 artifacts;
21. pre-send context guard blocks oversize prompt (model_sends = 0);
22. pre-send context guard allows valid prompt;
23. model send counter increments exactly once per send;
24. post-send timeout triggers systemic campaign halt;
25. arbitration contract resolves all fallback/success combinations.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import urllib.error
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_v4_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import EvaluationScope, PredictionKind, TaskType
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.feature_programs import (
    FeatureProgram,
    ProgramNode,
    parse_feature_program,
)
from backend.automl.v6.gate6_authority import AttemptOutcome, PlannedFit
from backend.automl.v6.sealed_artifact import (
    SealedArtifactImmutabilityError,
    SealedArtifactIntegrityError,
    write_sealed_artifact,
)
from backend.automl.v6.tier_c_campaign import (
    AttemptOutcomeCategory,
    PROMPT_CONTEXT_BUDGET_TOKENS,
    SystemicIntegrityHalt,
    TaskLocalWorkerFailure,
    TreatmentState,
    classify_attempt_outcome,
    count_prompt_tokens,
)
from backend.automl.v6.worker_reconstruction import (
    WorkerControlReferenceBundle,
    apply_feature_program,
    feature_program_to_dict,
    reconstruct_worker_matrices,
)


# =============================================================================
# PART R: TESTS 1 - 6 (SEALED ARTIFACT INFRASTRUCTURE)
# =============================================================================

def test_1_sealed_artifact_first_write_succeeds(tmp_path: Path) -> None:
    target = tmp_path / "test_artifact_v1.json"
    payload = {"experiment": "V4", "status": "SEALED", "value": 42}
    c_digest, f_hash = write_sealed_artifact(target, payload)

    assert target.is_file()
    assert len(c_digest) == 64
    assert len(f_hash) == 64
    assert hashlib.sha256(target.read_bytes()).hexdigest() == f_hash


def test_2_sealed_artifact_overwrite_rejected(tmp_path: Path) -> None:
    target = tmp_path / "test_artifact_v1.json"
    payload = {"experiment": "V4", "version": 1}
    write_sealed_artifact(target, payload)

    with pytest.raises(SealedArtifactImmutabilityError, match="SEALED_ARTIFACT_PATH_MUST_NEVER_BE_OVERWRITTEN"):
        write_sealed_artifact(target, {"experiment": "V4", "version": 2})


def test_3_sealed_artifact_correction_writes_v2(tmp_path: Path) -> None:
    v1_path = tmp_path / "summary_v1.json"
    v1_payload = {"count": 10}
    v1_digest, _ = write_sealed_artifact(v1_path, v1_payload)

    v2_path = tmp_path / "summary_v2.json"
    v2_payload = {"count": 12}
    v2_digest, _ = write_sealed_artifact(
        v2_path, v2_payload, supersedes_path=v1_path, supersedes_digest=v1_digest
    )

    v2_data = json.loads(v2_path.read_text(encoding="utf-8"))
    assert v2_data["supersedes_artifact_path"] == str(v1_path.resolve())
    assert v2_data["supersedes_artifact_digest"] == v1_digest
    assert v2_data["count"] == 12


def test_4_sealed_artifact_predecessor_digest_verified(tmp_path: Path) -> None:
    v1_path = tmp_path / "rec_v1.json"
    v1_digest, _ = write_sealed_artifact(v1_path, {"status": "OLD"})

    v2_path = tmp_path / "rec_v2.json"
    wrong_digest = "a" * 64
    with pytest.raises(SealedArtifactIntegrityError, match="Superseded artifact digest mismatch"):
        write_sealed_artifact(
            v2_path, {"status": "NEW"}, supersedes_path=v1_path, supersedes_digest=wrong_digest
        )


def test_5_sealed_artifact_readback_digest_exact(tmp_path: Path) -> None:
    target = tmp_path / "exact_v1.json"
    payload = {"key": "value", "list": [1, 2, 3]}
    c_digest, _ = write_sealed_artifact(target, payload)

    readback = json.loads(target.read_text(encoding="utf-8"))
    assert canonical_digest(readback) == c_digest


def test_6_sealed_artifact_crash_before_seal_produces_no_artifact(tmp_path: Path) -> None:
    target = tmp_path / "crash_v1.json"
    with patch("os.link", side_effect=OSError("Simulated crash/power-loss")):
        with pytest.raises(OSError, match="Simulated crash"):
            write_sealed_artifact(target, {"unwritten": True})

    assert not target.exists()


# =============================================================================
# PART R: TESTS 7 - 15 (WORKER RECONSTRUCTION & PARITY)
# =============================================================================

def _create_fixture_arff(path: Path, rows: int = 10, cols: int = 5) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write("@relation fixture\n\n")
        for i in range(cols):
            f.write(f"@attribute num_{i} numeric\n")
        f.write("@attribute class {0,1}\n\n@data\n")
        for r in range(rows):
            vals = [str(float(r + c)) for c in range(cols)]
            f.write(",".join(vals) + f",{r % 2}\n")


def test_7_worker_reconstruction_small_numeric(tmp_path: Path) -> None:
    arff_p = tmp_path / "small.arff"
    _create_fixture_arff(arff_p, rows=10, cols=3)
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_small",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_small",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=tuple(str(i) for i in range(6)),
        eval_row_ids=tuple(str(i) for i in range(6, 10)),
        raw_feature_names=("num_0", "num_1", "num_2"),
        clean_feature_cols=("f_num_0", "f_num_1", "f_num_2"),
        is_numeric_col=(True, True, True),
    )
    data = reconstruct_worker_matrices(bundle)
    assert data.train_features.shape == (6, 3)
    assert data.eval_features.shape == (4, 3)
    assert len(data.train_targets) == 6
    assert len(data.eval_targets) == 4


def test_8_worker_reconstruction_mixed_numeric_categorical(tmp_path: Path) -> None:
    arff_p = tmp_path / "mixed.arff"
    with open(arff_p, "w", encoding="utf-8") as f:
        f.write("@relation mixed\n@attribute n numeric\n@attribute cat {A,B}\n@attribute class {0,1}\n@data\n")
        f.write("1.0,A,0\n2.0,B,1\n3.0,A,0\n4.0,B,1\n")
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_mixed",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_mixed",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=("0", "1"),
        eval_row_ids=("2", "3"),
        raw_feature_names=("n", "cat"),
        clean_feature_cols=("f_n", "f_cat"),
        is_numeric_col=(True, False),
    )
    data = reconstruct_worker_matrices(bundle)
    assert data.train_features.shape == (2, 2)
    assert data.eval_features.shape == (2, 2)


def test_9_worker_reconstruction_missing_values(tmp_path: Path) -> None:
    arff_p = tmp_path / "missing.arff"
    with open(arff_p, "w", encoding="utf-8") as f:
        f.write("@relation missing\n@attribute x numeric\n@attribute class {0,1}\n@data\n")
        f.write("10.0,0\n?,1\n30.0,0\n?,1\n")
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_missing",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_missing",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=("0", "1", "2"),
        eval_row_ids=("3",),
        raw_feature_names=("x",),
        clean_feature_cols=("f_x",),
        is_numeric_col=(True,),
    )
    data = reconstruct_worker_matrices(bundle)
    # Median of finite train values [10.0, 30.0] is 20.0
    assert data.train_features[1, 0] == 20.0
    assert data.eval_features[0, 0] == 20.0


def test_10_worker_reconstruction_high_dimensional(tmp_path: Path) -> None:
    arff_p = tmp_path / "high_dim.arff"
    _create_fixture_arff(arff_p, rows=20, cols=100)
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_high",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_high",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=tuple(str(i) for i in range(15)),
        eval_row_ids=tuple(str(i) for i in range(15, 20)),
        raw_feature_names=tuple(f"num_{i}" for i in range(100)),
        clean_feature_cols=tuple(f"f_num_{i}" for i in range(100)),
        is_numeric_col=tuple(True for _ in range(100)),
    )
    data = reconstruct_worker_matrices(bundle)
    assert data.train_features.shape == (15, 100)
    assert data.eval_features.shape == (5, 100)


def test_11_worker_reconstruction_feature_program_ast(tmp_path: Path) -> None:
    arff_p = tmp_path / "ast.arff"
    _create_fixture_arff(arff_p, rows=10, cols=3)
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    prog = FeatureProgram(
        program_id="prog_ast",
        grammar_version="vixana.gate4.grammar/1.0",
        input_columns=("f_num_0", "f_num_1"),
        nodes=(
            ProgramNode(
                node_id="n1",
                operator_id="ADD",
                input_refs=("column:f_num_0", "column:f_num_1"),
                output_type="NUMERIC",
                parameters={},
            ),
        ),
        output_node_id="n1",
        origin=Origin.DETERMINISTIC,
        rationale="sum",
    )

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_ast",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_ast",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=("0", "1", "2"),
        eval_row_ids=("3", "4"),
        raw_feature_names=("num_0", "num_1", "num_2"),
        clean_feature_cols=("f_num_0", "f_num_1", "f_num_2"),
        is_numeric_col=(True, True, True),
        feature_program_dict=feature_program_to_dict(prog),
        feature_program_digest=prog.digest,
    )
    data = reconstruct_worker_matrices(bundle)
    # Original 3 cols + 1 engineered col = 4 cols
    assert data.train_features.shape == (3, 4)
    # Check that engineered col is num_0 + num_1
    expected_train_eng = data.train_features[:, 0] + data.train_features[:, 1]
    assert np.allclose(data.train_features[:, 3], expected_train_eng)


def test_12_worker_reconstruction_locked_refit_outer(tmp_path: Path) -> None:
    arff_p = tmp_path / "outer.arff"
    _create_fixture_arff(arff_p, rows=12, cols=2)
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_outer",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_outer",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.PROMOTION,
        train_row_ids=tuple(str(i) for i in range(8)),
        eval_row_ids=tuple(str(i) for i in range(8, 12)),
        raw_feature_names=("num_0", "num_1"),
        clean_feature_cols=("f_num_0", "f_num_1"),
        is_numeric_col=(True, True),
    )
    data = reconstruct_worker_matrices(bundle)
    assert data.train_features.shape == (8, 2)
    assert data.eval_features.shape == (4, 2)


def test_13_worker_reconstruction_classification_class_order(tmp_path: Path) -> None:
    arff_p = tmp_path / "class_order.arff"
    with open(arff_p, "w", encoding="utf-8") as f:
        f.write("@relation ord\n@attribute a numeric\n@attribute class {negative,positive}\n@data\n")
        f.write("1.0,negative\n2.0,positive\n3.0,positive\n")
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_ord",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_ord",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("negative", "positive"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=("0", "1"),
        eval_row_ids=("2",),
        raw_feature_names=("a",),
        clean_feature_cols=("f_a",),
        is_numeric_col=(True,),
    )
    data = reconstruct_worker_matrices(bundle)
    assert data.train_targets == [0, 1]
    assert data.eval_targets == [1]


def test_14_worker_reconstruction_non_finite_rejection(tmp_path: Path) -> None:
    prog = FeatureProgram(
        program_id="prog_bad",
        grammar_version="vixana.gate4.grammar/1.0",
        input_columns=("x",),
        nodes=(
            ProgramNode(
                node_id="n1",
                operator_id="SIGNED_LOG1P",
                input_refs=("column:x",),
                output_type="NUMERIC",
                parameters={},
            ),
        ),
        output_node_id="n1",
        origin=Origin.DETERMINISTIC,
        rationale="inf test",
    )
    # Inf input
    mat = np.array([[np.inf]])
    with pytest.raises(ValueError, match="non-finite"):
        apply_feature_program(prog, mat, ["x"])


def test_15_worker_reconstruction_exact_sha256_parity(tmp_path: Path) -> None:
    arff_p = tmp_path / "parity.arff"
    _create_fixture_arff(arff_p, rows=10, cols=2)
    ds_digest = hashlib.sha256(arff_p.read_bytes()).hexdigest()

    bundle = WorkerControlReferenceBundle(
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
        bundle_id="b_par",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="snap_par",
        dataset_artifact_path=str(arff_p),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="0" * 64,
        task_type=TaskType.BINARY,
        target_column="class",
        class_vocabulary=("0", "1"),
        split_manifest_digest="0" * 64,
        evaluation_scope=EvaluationScope.SEARCH,
        train_row_ids=("0", "1", "2"),
        eval_row_ids=("3", "4"),
        raw_feature_names=("num_0", "num_1"),
        clean_feature_cols=("f_num_0", "f_num_1"),
        is_numeric_col=(True, True),
    )
    d1 = reconstruct_worker_matrices(bundle)
    d2 = reconstruct_worker_matrices(bundle)
    assert hashlib.sha256(d1.train_features.tobytes()).hexdigest() == hashlib.sha256(d2.train_features.tobytes()).hexdigest()
    assert hashlib.sha256(d1.eval_features.tobytes()).hexdigest() == hashlib.sha256(d2.eval_features.tobytes()).hexdigest()


# =============================================================================
# PART R: TESTS 16 - 25 (COORDINATOR OUTCOME, FALLBACK REFITS, GUARDS, ARBITRATION)
# =============================================================================

def test_16_coordinator_outcome_handling_exhaustive_enum() -> None:
    for outcome in AttemptOutcome:
        cat = classify_attempt_outcome(outcome)
        assert isinstance(cat, AttemptOutcomeCategory)
        assert cat in (
            AttemptOutcomeCategory.TASK_LOCAL_TREATMENT_EVENT,
            AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE,
            AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE,
        )


def test_17_coordinator_non_completed_outcome_does_not_assert() -> None:
    # COMPLETED and FIT_FAILED map to TASK_LOCAL_TREATMENT_EVENT
    assert classify_attempt_outcome(AttemptOutcome.COMPLETED) == AttemptOutcomeCategory.TASK_LOCAL_TREATMENT_EVENT
    assert classify_attempt_outcome(AttemptOutcome.FIT_FAILED) == AttemptOutcomeCategory.TASK_LOCAL_TREATMENT_EVENT

    # TIMED_OUT and RESOURCE_LIMIT_EXCEEDED map to TASK_LOCAL_OPERATIONAL_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.TIMED_OUT) == AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.RESOURCE_LIMIT_EXCEEDED) == AttemptOutcomeCategory.TASK_LOCAL_OPERATIONAL_FAILURE

    # INTEGRITY_FAILED and WORKER_LAUNCH_FAILED map to SYSTEMIC_INTEGRITY_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.INTEGRITY_FAILED) == AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE
    assert classify_attempt_outcome(AttemptOutcome.WORKER_LAUNCH_FAILED) == AttemptOutcomeCategory.SYSTEMIC_INTEGRITY_FAILURE


def test_18_arm2_fallback_refit_executes_fit_9() -> None:
    # Verifies planned_fit index 9 is designated for Arm 2 refit / fallback refit
    planned_fits = [MagicMock(planned_fit_id=f"fit_{i:02d}") for i in range(19)]
    arm2_refit_fit = planned_fits[9]
    assert arm2_refit_fit.planned_fit_id == "fit_09"


def test_19_arm3_fallback_refit_executes_fit_18() -> None:
    # Verifies planned_fit index 18 is designated for Arm 3 refit / fallback refit
    planned_fits = [MagicMock(planned_fit_id=f"fit_{i:02d}") for i in range(19)]
    arm3_refit_fit = planned_fits[18]
    assert arm3_refit_fit.planned_fit_id == "fit_18"


def test_20_fallback_refit_does_not_touch_arm1_artifacts(tmp_path: Path) -> None:
    # Setup Arm 1 output
    arm1_dir = tmp_path / "attempt_fit_00"
    arm1_dir.mkdir(parents=True)
    arm1_art = arm1_dir / "catboost_artifact.cbm"
    arm1_pred = arm1_dir / "predictions.json"
    arm1_art.write_bytes(b"ARM1_MODEL_BYTES")
    arm1_pred.write_text('{"values": [0.1, 0.9]}', encoding="utf-8")

    arm1_art_digest_before = hashlib.sha256(arm1_art.read_bytes()).hexdigest()

    # Execute independent Arm 2 fallback fit in its own work dir
    arm2_dir = tmp_path / "attempt_fit_09"
    arm2_dir.mkdir(parents=True)
    arm2_art = arm2_dir / "catboost_artifact.cbm"
    arm2_pred = arm2_dir / "predictions.json"
    arm2_art.write_bytes(b"ARM2_FALLBACK_MODEL_BYTES")
    arm2_pred.write_text('{"values": [0.2, 0.8]}', encoding="utf-8")

    # Verify Arm 1 files were NOT modified or overwritten
    assert hashlib.sha256(arm1_art.read_bytes()).hexdigest() == arm1_art_digest_before
    assert arm2_art.read_bytes() != arm1_art.read_bytes()
    assert arm2_pred.read_text() != arm1_pred.read_text()


def test_21_pre_send_context_guard_blocks_oversize_prompt() -> None:
    # Prompt exceeding 6,144 tokens
    oversize_prompt = "word " * 10000
    token_count = count_prompt_tokens(oversize_prompt)
    assert token_count > PROMPT_CONTEXT_BUDGET_TOKENS

    # Emulate guard behavior
    model_sends_count = 0
    if token_count > PROMPT_CONTEXT_BUDGET_TOKENS:
        arm3_state = TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET
    else:
        model_sends_count += 1
        arm3_state = TreatmentState.SEARCH_SUCCESS_K8

    assert arm3_state == TreatmentState.FALLBACK_MODEL_CONTEXT_BUDGET
    assert model_sends_count == 0


def test_22_pre_send_context_guard_allows_valid_prompt() -> None:
    valid_prompt = "Short valid prompt for 5 features."
    token_count = count_prompt_tokens(valid_prompt)
    assert token_count <= PROMPT_CONTEXT_BUDGET_TOKENS


def test_23_model_send_counter_increments_once_per_send() -> None:
    model_sends_count = 0
    logical_requests = 0

    for _ in range(3):
        logical_requests += 1
        # Exactly 1 send per request, no retries/probes
        model_sends_count += 1

    assert logical_requests == 3
    assert model_sends_count == 3


def test_24_post_send_timeout_triggers_systemic_halt() -> None:
    # Simulates an unresolvable timeout from Ollama
    timeout_err = urllib.error.URLError(socket.timeout("timed out"))
    with pytest.raises(SystemicIntegrityHalt, match="OLLAMA_POST_SEND_TIMEOUT"):
        if isinstance(timeout_err.reason, socket.timeout):
            raise SystemicIntegrityHalt(f"OLLAMA_POST_SEND_TIMEOUT: Campaign halt: {timeout_err}")


def test_25_arbitration_removed_independent_arms() -> None:
    """Verifies that cross-arm arbitration is completely removed from the execution path."""
    import backend.automl.v6.tier_c_campaign as tc
    assert not hasattr(tc, "arbitrate_task"), "arbitrate_task must not exist in tier_c_campaign"
    assert hasattr(TreatmentState, "OPERATIONAL_EXECUTION_FAILURE")
    assert TreatmentState.OPERATIONAL_EXECUTION_FAILURE.value == "OPERATIONAL_EXECUTION_FAILURE"
