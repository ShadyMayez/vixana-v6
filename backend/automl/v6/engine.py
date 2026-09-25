"""Isolated Gate 2 scripted integration path.

The path exercises every competitive-engine contract from a declared fitted
feature state through calibrated ensemble predictions.  It consumes committed
predictions and never fits an estimator.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from .calibration import (
    CalibrationLineage,
    CalibrationState,
    CalibratorKind,
    ScriptedCalibrator,
)
from .canonical import canonical_digest, to_primitive
from .contracts import CompletionState, PredictionBlock, TaskSpec
from .ensemble import EnsembleResult, GreedyWeightedEnsemble
from .feature_views import FittedFeatureView, FeatureViewTransformer
from .learner_adapters import (
    AdapterPreparationStatus,
    CpuLearnerRegistry,
)
from .lineage import RowSetIdentity
from .metrics import TargetBlock, score_predictions
from .policies import PolicySet
from .predictions import PredictionContext, PredictionStore
from .probability import ProbabilitySafety
from .scheduler import BoundedScheduler, CandidateSpec, SchedulerMode
from .selection import CandidateEvidence, FrozenShortlist, SelectionAuthority


@dataclass(frozen=True, slots=True)
class ScriptedGate2Candidate:
    candidate_id: str
    learner_id: str
    recipe_digest: str
    feature_view: FittedFeatureView
    prediction_block: PredictionBlock
    standard_error: float
    fidelity_id: str
    complexity_units: int
    diversity_signature: tuple[float, ...]
    incumbent: bool = False
    require_cross_fitted_features: bool = False


@dataclass(frozen=True, slots=True)
class Gate2ScriptedRequest:
    run_id: str
    task: TaskSpec
    policies: PolicySet
    row_ids: tuple[str, ...]
    rows: tuple[Mapping[str, object], ...]
    targets: TargetBlock
    candidates: tuple[ScriptedGate2Candidate, ...]
    fixed_work_budget: int

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_"):
            raise ValueError("V6 run IDs must start with run_v6_")
        if self.row_ids != self.targets.row_ids or len(self.rows) != len(self.row_ids):
            raise ValueError("Gate 2 scripted rows and targets must align")
        if not self.candidates:
            raise ValueError("Gate 2 scripted path requires candidates")

    @property
    def scope_digest(self) -> str:
        return canonical_digest(
            {
                "run_id": self.run_id,
                "task": self.task.digest,
                "policies": self.policies.manifest_entries(),
                "row_ids": self.row_ids,
                "candidate_evidence": tuple(
                    (
                        candidate.candidate_id,
                        candidate.feature_view.digest,
                        candidate.prediction_block.digest,
                    )
                    for candidate in self.candidates
                ),
                "workload": WorkloadKind.SCRIPTED_TEST.value,
            }
        )


@dataclass(frozen=True, slots=True)
class RuntimeEvidence:
    capability: str
    producer: str
    consumer: str
    evidence_digest: str


@dataclass(frozen=True, slots=True)
class Gate2ScriptedResult:
    completion_state: CompletionState
    shortlist: FrozenShortlist
    ensemble: EnsembleResult
    calibrated_prediction: PredictionBlock
    scheduler_digest: str
    prediction_store_digest: str
    trace: tuple[RuntimeEvidence, ...]
    scientific_evidence: bool = False

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


class Gate2ScriptedEngine:
    def __init__(
        self,
        *,
        registry: CpuLearnerRegistry,
        guard: ExecutionGuard | None = None,
    ) -> None:
        self._registry = registry
        self._guard = guard or ExecutionGuard()

    def execute(
        self,
        request: Gate2ScriptedRequest,
        *,
        authorization: ExecutionAuthorization | None,
    ) -> Gate2ScriptedResult:
        self._guard.require(
            WorkloadKind.SCRIPTED_TEST,
            authorization,
            run_id=request.run_id,
            scope_digest=request.scope_digest,
        )

        traces: list[RuntimeEvidence] = []
        prepared = {
            candidate.candidate_id: self._registry.prepare(
                candidate.learner_id, request.task.task_type
            )
            for candidate in request.candidates
        }
        scheduler = BoundedScheduler(
            policy=request.policies.resource,
            candidates=tuple(
                CandidateSpec(
                    candidate_id=candidate.candidate_id,
                    learner_id=candidate.learner_id,
                    recipe_digest=candidate.recipe_digest,
                    fidelity_id=candidate.fidelity_id,
                    stage=0,
                    request=prepared[candidate.candidate_id].resource_request,
                    incumbent=candidate.incumbent,
                    available=(
                        prepared[candidate.candidate_id].status
                        is AdapterPreparationStatus.READY
                    ),
                )
                for candidate in request.candidates
            ),
            mode=SchedulerMode.FIXED_WORK,
            fixed_work_budget=request.fixed_work_budget,
        )
        candidate_by_id = {
            candidate.candidate_id: candidate for candidate in request.candidates
        }
        first_block = request.candidates[0].prediction_block
        store = PredictionStore(
            PredictionContext(
                row_ids=request.row_ids,
                prediction_kind=first_block.effective_kind,
                class_order=first_block.class_order,
                evaluation_scope=first_block.evaluation_scope,
                partition_id=first_block.partition_id or "",
                fold_id=first_block.fold_id,
            )
        )
        evidence: list[CandidateEvidence] = []
        safety = ProbabilitySafety(request.policies.probability)

        while True:
            scheduled = scheduler.next_candidate()
            if scheduled is None:
                break
            candidate = candidate_by_id[scheduled.candidate_id]
            plan = prepared[scheduled.candidate_id]
            if candidate.feature_view.kind is not plan.feature_view:
                scheduler.fail(
                    scheduled.candidate_id,
                    consumed_work_units=0,
                    reason_code="FEATURE_VIEW_INCOMPATIBLE",
                )
                continue
            if (
                candidate.prediction_block.learner_id != candidate.learner_id
                or candidate.prediction_block.recipe_digest != candidate.recipe_digest
                or candidate.feature_view.recipe_digest != candidate.recipe_digest
                or candidate.prediction_block.training_partition_digest
                != candidate.feature_view.training_partition_digest
            ):
                scheduler.fail(
                    scheduled.candidate_id,
                    consumed_work_units=0,
                    reason_code="CANDIDATE_LINEAGE_MISMATCH",
                )
                continue
            matrix = FeatureViewTransformer(candidate.feature_view).transform(
                row_ids=request.row_ids,
                rows=request.rows,
                require_cross_fitted=candidate.require_cross_fitted_features,
            )
            if matrix.fitted_state_digest != candidate.prediction_block.fitted_state_digest:
                scheduler.fail(
                    scheduled.candidate_id,
                    consumed_work_units=0,
                    reason_code="FITTED_STATE_LINEAGE_MISMATCH",
                )
                continue
            protected = safety.apply(candidate.prediction_block)
            store.add(protected.block)
            score = score_predictions(request.task.metric, request.targets, protected.block)
            evidence.append(
                CandidateEvidence(
                    candidate_id=candidate.candidate_id,
                    learner_id=candidate.learner_id,
                    recipe_digest=candidate.recipe_digest,
                    prediction_block_digest=protected.block.digest,
                    comparison_key_digest=canonical_digest(
                        {"comparison_key": protected.block.comparison_key}
                    ),
                    metric_id=request.task.metric.metric_id,
                    score=score,
                    standard_error=candidate.standard_error,
                    fidelity_id=candidate.fidelity_id,
                    complexity_units=candidate.complexity_units,
                    resource_units=scheduled.request.expected_work_units,
                    diversity_signature=candidate.diversity_signature,
                    incumbent=candidate.incumbent,
                )
            )
            scheduler.complete(
                scheduled.candidate_id,
                consumed_work_units=scheduled.request.expected_work_units,
            )
            traces.extend(
                (
                    RuntimeEvidence(
                        "feature_view",
                        "FeatureViewTransformer",
                        candidate.learner_id,
                        matrix.fitted_state_digest,
                    ),
                    RuntimeEvidence(
                        "prediction_block",
                        candidate.learner_id,
                        "PredictionStore",
                        protected.block.digest,
                    ),
                )
            )

        if not evidence:
            raise RuntimeError("no scripted candidate completed within the Search budget")
        shortlist = SelectionAuthority().freeze(
            candidates=tuple(evidence),
            metric=request.task.metric,
            policy=request.policies.shortlist,
        )
        blocks_by_digest = {
            block.digest: block for block in (store.get(block_id) for block_id in store.block_ids)
        }
        evidence_by_id = {item.candidate_id: item for item in evidence}
        shortlisted_blocks = tuple(
            blocks_by_digest[evidence_by_id[candidate_id].prediction_block_digest]
            for candidate_id in shortlist.candidate_ids
        )
        ensemble = GreedyWeightedEnsemble().build(
            blocks=shortlisted_blocks,
            targets=request.targets,
            metric=request.task.metric,
        )
        calibration_state = CalibrationState(
            calibration_id=f"calibration_{request.run_id}_identity",
            kind=CalibratorKind.IDENTITY,
            parameters=(),
            lineage=CalibrationLineage(
                training_membership_digest=(
                    ensemble.prediction_block.fit_lineage.training_membership_digest
                ),
                evaluated_rows=RowSetIdentity.from_rows(request.row_ids),
                calibrator_exclusion_evidence=None,
                cross_fitted=False,
            ),
            source_prediction_digest=ensemble.prediction_block.digest,
        )
        calibrated = ScriptedCalibrator().apply(
            ensemble.prediction_block, calibration_state
        )
        traces.extend(
            (
                RuntimeEvidence(
                    "bounded_scheduler",
                    "BoundedScheduler",
                    "Gate2ScriptedEngine",
                    scheduler.digest,
                ),
                RuntimeEvidence(
                    "frozen_shortlist",
                    "SelectionAuthority",
                    "GreedyWeightedEnsemble",
                    shortlist.digest,
                ),
                RuntimeEvidence(
                    "weighted_ensemble",
                    "GreedyWeightedEnsemble",
                    "ScriptedCalibrator",
                    ensemble.prediction_block.digest,
                ),
                RuntimeEvidence(
                    "calibration",
                    "ScriptedCalibrator",
                    "Gate2ScriptedResult",
                    calibrated.digest,
                ),
            )
        )
        return Gate2ScriptedResult(
            completion_state=CompletionState.INCOMPLETE_FINALIZATION,
            shortlist=shortlist,
            ensemble=ensemble,
            calibrated_prediction=calibrated,
            scheduler_digest=scheduler.digest,
            prediction_store_digest=store.digest,
            trace=tuple(traces),
        )
