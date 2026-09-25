from __future__ import annotations

import pytest

from backend.automl.v6.authorization import AuthorizationRefused, ExecutionAuthorization
from backend.automl.v6.contracts import CompletionState
from backend.automl.v6.engine import (
    Gate2ScriptedEngine,
    Gate2ScriptedRequest,
    ScriptedGate2Candidate,
)
from backend.automl.v6.feature_views import FeatureViewKind
from backend.automl.v6.learner_adapters import CpuLearnerRegistry
from backend.automl.v6.metrics import TargetBlock
from backend.automl.v6.policies import PolicySet
from tests.v6.gate2_fixtures import ROWS, binary_task, fitted_view, prediction_block


def request() -> Gate2ScriptedRequest:
    first_view = fitted_view(FeatureViewKind.NATIVE_CATEGORICAL, "a")
    second_view = fitted_view(FeatureViewKind.ENHANCED_BOOSTING, "b")
    first = prediction_block(
        "a",
        ((0.99, 0.01), (0.01, 0.99), (0.90, 0.10)),
        learner_id="catboost",
        fitted_state_digest=first_view.digest,
    )
    second = prediction_block(
        "b",
        ((0.10, 0.90), (0.01, 0.99), (0.01, 0.99)),
        learner_id="lightgbm",
        fitted_state_digest=second_view.digest,
    )
    return Gate2ScriptedRequest(
        run_id="run_v6_gate2_scripted",
        task=binary_task(),
        policies=PolicySet(),
        row_ids=("r1", "r2", "r3"),
        rows=ROWS,
        targets=TargetBlock(("r1", "r2", "r3"), ("no", "yes", "yes")),
        candidates=(
            ScriptedGate2Candidate(
                candidate_id="candidate_catboost",
                learner_id="catboost",
                recipe_digest=first.recipe_digest or "",
                feature_view=first_view,
                prediction_block=first,
                standard_error=1.0,
                fidelity_id="scripted-full",
                complexity_units=8,
                diversity_signature=(0.99, 0.99, 0.10),
                incumbent=True,
            ),
            ScriptedGate2Candidate(
                candidate_id="candidate_lightgbm",
                learner_id="lightgbm",
                recipe_digest=second.recipe_digest or "",
                feature_view=second_view,
                prediction_block=second,
                standard_error=1.0,
                fidelity_id="scripted-full",
                complexity_units=6,
                diversity_signature=(0.10, 0.99, 0.99),
            ),
        ),
        fixed_work_budget=50,
    )


def authorization(value: Gate2ScriptedRequest) -> ExecutionAuthorization:
    return ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate2_scripted",
        declared_run_id=value.run_id,
        scope_digest=value.scope_digest,
    )


def test_gate2_scripted_caller_to_consumer_path_is_observable_without_training() -> None:
    value = request()
    engine = Gate2ScriptedEngine(
        registry=CpuLearnerRegistry(
            availability_overrides={"catboost": True, "lightgbm": True}
        )
    )
    result = engine.execute(value, authorization=authorization(value))

    assert result.completion_state is CompletionState.INCOMPLETE_FINALIZATION
    assert result.scientific_evidence is False
    assert set(result.shortlist.candidate_ids) == {
        "candidate_catboost",
        "candidate_lightgbm",
    }
    assert result.ensemble.score < result.ensemble.best_individual_score
    assert result.calibrated_prediction.is_complete
    capabilities = {entry.capability for entry in result.trace}
    assert capabilities == {
        "feature_view",
        "prediction_block",
        "bounded_scheduler",
        "frozen_shortlist",
        "weighted_ensemble",
        "calibration",
    }
    assert all(len(entry.evidence_digest) == 64 for entry in result.trace)


def test_gate2_scripted_path_fails_closed_before_processing_without_authorization() -> None:
    value = request()
    engine = Gate2ScriptedEngine(
        registry=CpuLearnerRegistry(
            availability_overrides={"catboost": True, "lightgbm": True}
        )
    )

    with pytest.raises(AuthorizationRefused, match="no authorization"):
        engine.execute(value, authorization=None)
