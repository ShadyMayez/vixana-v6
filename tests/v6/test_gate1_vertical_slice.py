from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.automl.v6.authorization import (
    AuthorizationRefused,
    ExecutionAuthorization,
)
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    AgentAvailability,
    CompletionState,
    EvaluationScope,
    FitLineage,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.coordinator import ScriptedRunRequest, V6Application
from backend.automl.v6.policies import PolicySet
from backend.automl.v6.scripted import ScriptedLearnerAdapter


def _digest(label: str) -> str:
    return canonical_digest({"label": label})


def _lineage(label: str) -> FitLineage:
    return FitLineage(
        training_membership_digest=_digest(f"{label}-training"),
        preprocessing_state_digest=_digest(f"{label}-preprocessing"),
        learner_fit_digest=_digest(f"{label}-fit"),
    )


def _request(
    tmp_path: Path,
    *,
    run_id: str,
    task_type: TaskType,
) -> tuple[ScriptedRunRequest, ScriptedLearnerAdapter]:
    if task_type is TaskType.BINARY:
        metric = MetricSpec(
            "log_loss", MetricDirection.MINIMIZE, "binary_probability", "Log loss"
        )
        labels = ("no", "yes")
        values = ((0.8, 0.2), (0.25, 0.75), (0.6, 0.4))
    elif task_type is TaskType.MULTICLASS:
        metric = MetricSpec(
            "log_loss", MetricDirection.MINIMIZE, "multiclass_probability", "Log loss"
        )
        labels = ("a", "b", "c")
        values = ((0.7, 0.2, 0.1), (0.1, 0.8, 0.1), (0.2, 0.2, 0.6))
    else:
        metric = MetricSpec("rmse", MetricDirection.MINIMIZE, "squared_error", "RMSE")
        labels = ()
        values = ((1.2,), (3.4,), (5.6,))

    task = TaskSpec(
        task_id=f"task_{task_type.value.lower()}",
        task_type=task_type,
        target_column="target",
        metric=metric,
        class_labels=labels,
    )
    row_ids = ("row_1", "row_2", "row_3")
    block = PredictionBlock(
        block_id=f"pred_{task_type.value.lower()}",
        row_ids=row_ids,
        values=values,
        class_order=labels,
        completeness_mask=(True, True, True),
        evaluation_scope=EvaluationScope.SCRIPTED,
        fit_lineage=_lineage(task_type.value),
    )
    request = ScriptedRunRequest(
        run_id=run_id,
        task=task,
        policies=PolicySet(),
        expected_row_ids=row_ids,
        scripted_score=0.5,
        output_root=str(tmp_path),
        code_identity="gate1-scripted-test",
    )
    return request, ScriptedLearnerAdapter(
        learner_id=f"scripted_{task_type.value.lower()}_baseline",
        prediction_block=block,
    )


def _authorization(request: ScriptedRunRequest) -> ExecutionAuthorization:
    return ExecutionAuthorization.implementation_only(
        authorization_id=f"auth_v6_{request.run_id.removeprefix('run_v6_')}",
        declared_run_id=request.run_id,
        scope_digest=request.scope_digest,
    )


@pytest.mark.parametrize(
    "task_type,suffix",
    [
        (TaskType.BINARY, "binary"),
        (TaskType.MULTICLASS, "multiclass"),
        (TaskType.REGRESSION, "regression"),
    ],
)
def test_scripted_agent_off_api_to_export_path_without_training(
    tmp_path: Path,
    task_type: TaskType,
    suffix: str,
) -> None:
    request, adapter = _request(
        tmp_path,
        run_id=f"run_v6_{suffix}",
        task_type=task_type,
    )
    result = V6Application().execute_scripted(
        request,
        adapter=adapter,
        authorization=_authorization(request),
    )

    assert adapter.fit_calls == 1  # scripted boundary call; no estimator is fitted
    assert result.completion_state is CompletionState.INCOMPLETE_FINALIZATION
    assert result.agent_availability is AgentAvailability.DISABLED
    assert result.bundle.deployable is False
    assert result.bundle.evidence_scope is EvaluationScope.SCRIPTED
    assert len(result.checkpoint_paths) == 3
    assert all(Path(path).is_file() for path in result.checkpoint_paths)

    manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
    bundle = json.loads(Path(result.bundle_path).read_text(encoding="utf-8"))
    learner_artifact = json.loads(
        (tmp_path / request.run_id / "artifacts" / "scripted_learner.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(manifest["policy_identities"]) == 6
    assert manifest["scientific_evidence"] is False
    assert bundle["completion_state"] == "INCOMPLETE_FINALIZATION"
    assert bundle["scientific_evidence"] is False
    assert learner_artifact["contains_fitted_model"] is False
    assert learner_artifact["deployable"] is False


def test_authorization_is_refused_before_files_or_scripted_fit(tmp_path: Path) -> None:
    request, adapter = _request(
        tmp_path,
        run_id="run_v6_refused",
        task_type=TaskType.BINARY,
    )

    with pytest.raises(AuthorizationRefused, match="no authorization"):
        V6Application().execute_scripted(request, adapter=adapter, authorization=None)

    assert adapter.fit_calls == 0
    assert not (tmp_path / request.run_id).exists()


def test_invalid_prediction_evidence_records_failure_checkpoint(tmp_path: Path) -> None:
    request, _valid_adapter = _request(
        tmp_path,
        run_id="run_v6_bad_probability",
        task_type=TaskType.BINARY,
    )
    bad_block = PredictionBlock(
        block_id="pred_bad_probability",
        row_ids=request.expected_row_ids,
        values=((0.8, 0.8), (0.2, 0.8), (0.5, 0.5)),
        class_order=request.task.class_labels,
        completeness_mask=(True, True, True),
        evaluation_scope=EvaluationScope.SCRIPTED,
        fit_lineage=_lineage("bad"),
    )
    adapter = ScriptedLearnerAdapter(
        learner_id="scripted_bad_probability",
        prediction_block=bad_block,
    )

    with pytest.raises(ValueError, match="sum to one"):
        V6Application().execute_scripted(
            request,
            adapter=adapter,
            authorization=_authorization(request),
        )

    checkpoints = sorted((tmp_path / request.run_id / "checkpoints").glob("*.json"))
    assert len(checkpoints) == 2
    failure = json.loads(checkpoints[-1].read_text(encoding="utf-8"))
    assert failure["stage"] == "FAILED"
    assert failure["completion_state"] == "FAILED"


def test_manifest_and_export_are_immutable_once_written(tmp_path: Path) -> None:
    request, adapter = _request(
        tmp_path,
        run_id="run_v6_immutable",
        task_type=TaskType.REGRESSION,
    )
    authorization = _authorization(request)
    application = V6Application()
    application.execute_scripted(request, adapter=adapter, authorization=authorization)

    second_adapter = _request(
        tmp_path,
        run_id="run_v6_immutable",
        task_type=TaskType.REGRESSION,
    )[1]
    with pytest.raises(FileExistsError, match="already exists"):
        application.execute_scripted(
            request,
            adapter=second_adapter,
            authorization=authorization,
        )
    assert second_adapter.fit_calls == 0

