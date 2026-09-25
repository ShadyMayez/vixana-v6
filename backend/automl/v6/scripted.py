"""Non-training learner adapter used only by the Gate 1 scripted vertical slice."""

from __future__ import annotations

from pathlib import Path

from .canonical import canonical_digest
from .contracts import (
    EvaluationScope,
    FittedLearner,
    LearnerAvailability,
    PredictionBlock,
    TaskSpec,
)
from .manifest import write_json_exclusive


class ScriptedLearnerAdapter:
    """Returns committed predictions without importing or fitting an estimator.

    This adapter exists to prove application wiring while real fitting remains
    unauthorized. Its identity and SCRIPTED evidence scope prevent its output
    from being represented as trained or deployable model evidence.
    """

    def __init__(
        self,
        *,
        learner_id: str,
        prediction_block: PredictionBlock,
    ) -> None:
        if not learner_id.startswith("scripted_"):
            raise ValueError("scripted learner IDs must start with scripted_")
        if prediction_block.evaluation_scope is not EvaluationScope.SCRIPTED:
            raise ValueError("scripted adapters require SCRIPTED prediction evidence")
        self._learner_id = learner_id
        self._prediction_block = prediction_block
        self._fit_calls = 0

    @property
    def learner_id(self) -> str:
        return self._learner_id

    @property
    def fit_calls(self) -> int:
        return self._fit_calls

    def availability(self) -> LearnerAvailability:
        return LearnerAvailability.AVAILABLE

    def fit(self, *, task: TaskSpec, authorization_decision_id: str) -> FittedLearner:
        """Record a scripted boundary crossing; no estimator is constructed."""

        if not authorization_decision_id.startswith("decision_"):
            raise ValueError("scripted execution requires an authorization decision")
        self._fit_calls += 1
        artifact_digest = canonical_digest(
            {
                "kind": "scripted-learner",
                "learner_id": self.learner_id,
                "task_digest": task.digest,
                "prediction_block_digest": self._prediction_block.digest,
                "authorization_decision_id": authorization_decision_id,
            }
        )
        return FittedLearner(
            requested_learner_id=self.learner_id,
            actual_backend_id=self.learner_id,
            artifact_digest=artifact_digest,
            execution_scope=EvaluationScope.SCRIPTED,
        )

    def predict(self, fitted: FittedLearner) -> PredictionBlock:
        if fitted.requested_learner_id != self.learner_id:
            raise ValueError("fitted learner does not belong to this adapter")
        return self._prediction_block

    def save(self, fitted: FittedLearner, destination: str) -> str:
        if fitted.execution_scope is not EvaluationScope.SCRIPTED:
            raise ValueError("scripted adapter cannot save non-scripted evidence")
        path = Path(destination)
        write_json_exclusive(
            path,
            {
                "schema_version": "vixana.v6.scripted-learner/1.0",
                "learner_id": self.learner_id,
                "artifact_digest": fitted.artifact_digest,
                "evidence_scope": fitted.execution_scope.value,
                "contains_fitted_model": False,
                "deployable": False,
            },
        )
        return str(path)

