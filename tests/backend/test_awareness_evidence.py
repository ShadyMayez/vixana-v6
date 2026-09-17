from backend.awareness.awareness_evidence import (
    build_evidence_from_candidate_result,
    bucket_cost,
    bucket_runtime,
    bucket_score_delta,
)
from backend.brain.v4.experiment import ExperimentResult


def test_evidence_helpers_bucket_values() -> None:
    assert bucket_score_delta(0.04) == "strong"
    assert bucket_cost(0.2) == "low"
    assert bucket_runtime(120) == "slow"


def test_build_candidate_evidence_uses_aggregate_fields_only() -> None:
    result = ExperimentResult(
        experiment_id="exp1",
        experiment_name="logistic",
        model_name="LogisticRegression",
        score=0.86,
        training_time_seconds=12.0,
    )
    evidence = build_evidence_from_candidate_result(
        run_id="run1",
        stage="stage_2_modeling",
        task_type="classification",
        dataset_personality_id="classification:medium:moderate:low",
        anchor_model_family="logistic_regression",
        agent_name="V4Pipeline",
        result=result,
        previous_best_score=0.82,
        artifact_refs=["artifact.json"],
    )
    payload = evidence.to_dict()
    assert payload["delta"] == 0.04
    assert payload["success"] is True
    assert payload["artifact_refs"] == ["artifact.json"]
    assert "raw_rows" not in payload
