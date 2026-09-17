from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

from .awareness_sanitizer import sanitize_awareness_value


def bucket_score_delta(delta: float) -> str:
    if delta <= -0.01:
        return "negative"
    if delta < 0.003:
        return "neutral"
    if delta < 0.01:
        return "small"
    if delta < 0.03:
        return "useful"
    return "strong"


def bucket_cost(cost: float | int | str | None) -> str:
    if isinstance(cost, str):
        text = cost.lower()
        if text in {"low", "medium", "high"}:
            return text
        return "unknown"
    numeric = float(cost or 0.0)
    if numeric <= 1.0:
        return "low"
    if numeric <= 3.0:
        return "medium"
    return "high"


def bucket_runtime(seconds: float | int | None) -> str:
    value = float(seconds or 0.0)
    if value < 15:
        return "fast"
    if value < 90:
        return "moderate"
    return "slow"


@dataclass
class AwarenessEvidence:
    run_id: str
    stage: str
    task_type: str
    dataset_personality_id: str
    anchor_model_family: str
    action_type: str
    agent_name: str
    skill_id: str = ""
    hypothesis_id: str = ""
    candidate_signature_id: str = ""
    metric_name: str = ""
    score_before: float | None = None
    score_after: float | None = None
    delta: float = 0.0
    cost_bucket: str = "unknown"
    time_bucket: str = "unknown"
    failure_mode: str = ""
    success: bool = False
    evidence_strength: str = "weak"
    artifact_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return sanitize_awareness_value(asdict(self))


@dataclass
class CandidateEvidence(AwarenessEvidence):
    model_name: str = ""
    feature_strategy: str = ""
    preprocessing: str = ""
    preprocessing_branch: str = ""
    balancing: str = ""
    template_id: str = ""


@dataclass
class SkillEvidence(AwarenessEvidence):
    recommended_action: str = ""
    policy_action: str = ""


@dataclass
class FailureModeEvidence(AwarenessEvidence):
    failure_reason: str = ""
    recommended_response: str = ""


@dataclass
class EvidenceUpdateResult:
    evidence: AwarenessEvidence
    updated_skill_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return sanitize_awareness_value(asdict(self))


def sanitize_evidence(value: AwarenessEvidence | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(value, AwarenessEvidence):
        return value.to_dict()
    return sanitize_awareness_value(dict(value))


def build_evidence_from_candidate_result(
    *,
    run_id: str,
    stage: str,
    task_type: str,
    dataset_personality_id: str,
    anchor_model_family: str,
    agent_name: str,
    result: Any,
    previous_best_score: float,
    artifact_refs: list[str] | None = None,
) -> CandidateEvidence:
    score_after = float(getattr(result, "score", 0.0) or 0.0)
    score_before = float(previous_best_score or 0.0)
    delta = score_after - score_before
    return CandidateEvidence(
        run_id=run_id,
        stage=stage,
        task_type=task_type,
        dataset_personality_id=dataset_personality_id,
        anchor_model_family=anchor_model_family,
        action_type="candidate_evaluation",
        agent_name=agent_name,
        hypothesis_id=str(getattr(result, "experiment_id", "")),
        candidate_signature_id=str(getattr(result, "experiment_id", "")),
        metric_name=str(getattr(result, "metric_name", "")),
        score_before=score_before,
        score_after=score_after,
        delta=round(delta, 6),
        cost_bucket=bucket_cost(1 if getattr(result, "training_time_seconds", 0.0) < 30 else 2 if getattr(result, "training_time_seconds", 0.0) < 120 else 4),
        time_bucket=bucket_runtime(getattr(result, "training_time_seconds", 0.0)),
        failure_mode="" if score_after >= score_before else "candidate_underperformed",
        success=score_after > score_before,
        evidence_strength=bucket_score_delta(delta),
        artifact_refs=list(artifact_refs or []),
        model_name=str(getattr(result, "model_name", "")),
        feature_strategy=str(getattr(result, "feature_strategy", "")),
        preprocessing=str(getattr(result, "preprocessing", "")),
        preprocessing_branch=str(getattr(result, "preprocessing_branch", "")),
        balancing=str(getattr(result, "balancing", "")),
        template_id=str(getattr(result, "template_id", "")),
    )
