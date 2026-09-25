"""Gate 1 coordinator and truthful scripted API-to-export vertical slice."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .authorization import (
    ExecutionAuthorization,
    ExecutionGuard,
    WorkloadKind,
)
from .canonical import canonical_digest, to_primitive
from .checkpoints import CheckpointStore, CoordinatorStage, RunCheckpoint
from .contracts import (
    AgentAvailability,
    CompletionState,
    EvaluationScope,
    LearnerAvailability,
    ModelBundle,
    PredictionBlock,
    TaskSpec,
    TaskType,
    TrialOutcome,
    TrialStatus,
)
from .manifest import build_run_manifest, write_json_exclusive
from .policies import PolicySet, ProbabilityPolicy
from .probability import ProbabilitySafety
from .scripted import ScriptedLearnerAdapter


@dataclass(frozen=True, slots=True)
class ScriptedRunRequest:
    run_id: str
    task: TaskSpec
    policies: PolicySet
    expected_row_ids: tuple[str, ...]
    scripted_score: float
    output_root: str
    code_identity: str

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_"):
            raise ValueError("V6 run IDs must start with run_v6_")
        if not self.expected_row_ids or len(set(self.expected_row_ids)) != len(
            self.expected_row_ids
        ):
            raise ValueError("expected row IDs must be non-empty and unique")
        if not math.isfinite(self.scripted_score):
            raise ValueError("scripted score must be finite")
        if not self.output_root.strip() or not self.code_identity.strip():
            raise ValueError("output root and code identity are required")

    @property
    def scope_digest(self) -> str:
        return canonical_digest(
            {
                "run_id": self.run_id,
                "task_digest": self.task.digest,
                "policy_identities": self.policies.manifest_entries(),
                "expected_row_ids": self.expected_row_ids,
                "scripted_score": self.scripted_score,
                "code_identity": self.code_identity,
                "workload": WorkloadKind.SCRIPTED_TEST.value,
            }
        )


@dataclass(frozen=True, slots=True)
class ScriptedRunResult:
    run_id: str
    completion_state: CompletionState
    agent_availability: AgentAvailability
    manifest_digest: str
    trial: TrialOutcome
    bundle: ModelBundle
    manifest_path: str
    bundle_path: str
    checkpoint_paths: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def _validate_prediction_block(
    block: PredictionBlock,
    *,
    task: TaskSpec,
    expected_row_ids: tuple[str, ...],
    policy: ProbabilityPolicy,
) -> None:
    if block.row_ids != expected_row_ids:
        raise ValueError("prediction rows or ordering do not match the run contract")
    if not block.is_complete:
        raise ValueError("incomplete predictions cannot be scored")
    if task.task_type is TaskType.REGRESSION:
        if block.class_order:
            raise ValueError("regression predictions cannot declare class order")
        return
    if block.class_order != task.class_labels:
        raise ValueError("prediction class order does not match TaskSpec")
    ProbabilitySafety(policy).apply(block)


class V6Coordinator:
    def __init__(self, guard: ExecutionGuard | None = None) -> None:
        self._guard = guard or ExecutionGuard()

    def run_scripted(
        self,
        request: ScriptedRunRequest,
        *,
        adapter: ScriptedLearnerAdapter,
        authorization: ExecutionAuthorization | None,
    ) -> ScriptedRunResult:
        """Execute a non-training vertical slice and export truthful evidence."""

        decision = self._guard.require(
            WorkloadKind.SCRIPTED_TEST,
            authorization,
            run_id=request.run_id,
            scope_digest=request.scope_digest,
        )
        assert authorization is not None  # narrowed by the fail-closed guard

        if adapter.availability() is not LearnerAvailability.AVAILABLE:
            raise RuntimeError(f"scripted learner unavailable: {adapter.learner_id}")

        run_directory = Path(request.output_root) / request.run_id
        manifest = build_run_manifest(
            run_id=request.run_id,
            task=request.task,
            policies=request.policies,
            authorization=authorization,
            code_identity=request.code_identity,
        )
        manifest_path = run_directory / "run_manifest.json"
        write_json_exclusive(manifest_path, manifest.to_dict())

        checkpoint_store = CheckpointStore(run_directory)
        checkpoint_paths: list[str] = []
        next_sequence = 0

        def checkpoint(
            stage: CoordinatorStage,
            completion: CompletionState,
            *,
            learners: tuple[str, ...] = (),
            omitted: tuple[str, ...] = (),
        ) -> None:
            nonlocal next_sequence
            record = RunCheckpoint(
                run_id=request.run_id,
                sequence=next_sequence,
                stage=stage,
                completion_state=completion,
                evidence_scope=EvaluationScope.SCRIPTED,
                agent_availability=AgentAvailability.DISABLED,
                manifest_digest=manifest.digest,
                learner_ids=learners,
                omitted_work=omitted,
            )
            checkpoint_paths.append(str(checkpoint_store.append(record)))
            next_sequence += 1

        checkpoint(
            CoordinatorStage.MANIFEST_COMMITTED,
            CompletionState.INCOMPLETE_FINALIZATION,
        )

        try:
            fitted = adapter.fit(
                task=request.task,
                authorization_decision_id=decision.decision_id,
            )
            predictions = adapter.predict(fitted)
            _validate_prediction_block(
                predictions,
                task=request.task,
                expected_row_ids=request.expected_row_ids,
                policy=request.policies.probability,
            )
            trial = TrialOutcome(
                trial_id=f"trial_{request.run_id}_scripted",
                learner_id=adapter.learner_id,
                status=TrialStatus.SCORED,
                metric_id=request.task.metric.metric_id,
                score=request.scripted_score,
                prediction_block_digest=predictions.digest,
            )
            checkpoint(
                CoordinatorStage.SCRIPTED_SEARCH_COMPLETE,
                CompletionState.INCOMPLETE_FINALIZATION,
                learners=(adapter.learner_id,),
                omitted=("promotion", "refit", "terminal"),
            )

            artifact_path = run_directory / "artifacts" / "scripted_learner.json"
            adapter.save(fitted, str(artifact_path))
            bundle = ModelBundle(
                bundle_id=f"bundle_{request.run_id}_checkpoint",
                completion_state=CompletionState.INCOMPLETE_FINALIZATION,
                evidence_scope=EvaluationScope.SCRIPTED,
                deployable=False,
                learner_ids=(adapter.learner_id,),
                weights=(1.0,),
                calibration_id=None,
                preprocessing_artifact_digests=(),
                policy_identities=request.policies.manifest_entries(),
                manifest_digest=manifest.digest,
                artifact_digests=(fitted.artifact_digest,),
                prediction_entrypoint=None,
            )
            bundle_path = run_directory / "model_bundle.checkpoint.json"
            write_json_exclusive(
                bundle_path,
                {
                    **to_primitive(bundle),
                    "bundle_digest": bundle.digest,
                    "artifact_path": str(artifact_path),
                    "scientific_evidence": False,
                },
            )
            checkpoint(
                CoordinatorStage.CHECKPOINT_EXPORTED,
                CompletionState.INCOMPLETE_FINALIZATION,
                learners=(adapter.learner_id,),
                omitted=("promotion", "refit", "terminal"),
            )
        except Exception:
            checkpoint(
                CoordinatorStage.FAILED,
                CompletionState.FAILED,
                learners=(adapter.learner_id,),
            )
            raise

        return ScriptedRunResult(
            run_id=request.run_id,
            completion_state=CompletionState.INCOMPLETE_FINALIZATION,
            agent_availability=AgentAvailability.DISABLED,
            manifest_digest=manifest.digest,
            trial=trial,
            bundle=bundle,
            manifest_path=str(manifest_path),
            bundle_path=str(bundle_path),
            checkpoint_paths=tuple(checkpoint_paths),
        )


class V6Application:
    """Application boundary kept isolated from the legacy HTTP dispatcher."""

    def __init__(self, coordinator: V6Coordinator | None = None) -> None:
        self._coordinator = coordinator or V6Coordinator()

    def execute_scripted(
        self,
        request: ScriptedRunRequest,
        *,
        adapter: ScriptedLearnerAdapter,
        authorization: ExecutionAuthorization | None,
    ) -> ScriptedRunResult:
        return self._coordinator.run_scripted(
            request,
            adapter=adapter,
            authorization=authorization,
        )
