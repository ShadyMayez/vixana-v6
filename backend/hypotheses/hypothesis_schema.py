from __future__ import annotations

from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class PipelinePlan(BaseModel):
    validation: str = "standard_holdout"
    preprocessor: str = "auto_pipeline"
    feature_engineering: list[str] = Field(default_factory=list)
    model: str
    hpo_space: dict[str, Any] = Field(default_factory=dict)
    metric_strategy: str = "primary_metric"
    export_requirements: list[str] = Field(default_factory=list)


class ReflectionReview(BaseModel):
    hypothesis_id: str
    review_status: str = "pass"
    strengths: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    required_fixes: list[str] = Field(default_factory=list)
    validation_requirements: list[str] = Field(default_factory=list)
    estimated_priority: float = 0.5
    notes: str = ""


class MLHypothesis(BaseModel):
    hypothesis_id: str
    parent_hypothesis_id: str | None = None
    cycle_index: int = 0
    claim: str
    data_interpretation: dict[str, Any] = Field(default_factory=dict)
    pipeline_plan: PipelinePlan
    expected_signal: str = ""
    rejection_criteria: list[str] = Field(default_factory=list)
    status: str = "generated"
    scores: dict[str, Any] = Field(default_factory=dict)
    trust_flags: list[str] = Field(default_factory=list)
    cluster_id: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    confidence: float = 0.7
    source: str = "generated"
    force_neural: bool = False
    protected_candidate: bool = False
    must_train: bool = False
    runtime_metadata: dict[str, Any] = Field(default_factory=dict)
    review: ReflectionReview | None = None

    @classmethod
    def from_legacy_candidate(
        cls,
        candidate: dict[str, Any],
        *,
        cycle_index: int = 0,
        parent_hypothesis_id: str | None = None,
        source: str = "generated",
    ) -> "MLHypothesis":
        model_name = str(candidate.get("model") or "HistGradientBoosting")
        preprocessor = str(candidate.get("preprocessor") or "auto_pipeline")
        feature_engineering = [str(item) for item in candidate.get("feature_engineering", [])]
        reason = str(candidate.get("reason") or candidate.get("claim") or f"Test {model_name} with {preprocessor}.")
        hypothesis_id = str(candidate.get("hypothesis_id") or f"H-{uuid4().hex[:8]}")
        validation = str(candidate.get("validation") or "standard_holdout")
        expected_signal = str(candidate.get("expected_signal") or "Improve validation performance on unseen data.")
        rejection_criteria = candidate.get("rejection_criteria", [])
        if isinstance(rejection_criteria, str):
            rejection_criteria = [rejection_criteria]
        data_interpretation = candidate.get("data_interpretation", {})
        if not isinstance(data_interpretation, dict):
            data_interpretation = {"notes": str(data_interpretation)}
        evidence_refs = [str(item) for item in candidate.get("evidence_refs", [])]
        if not evidence_refs and candidate.get("name"):
            evidence_refs = [str(candidate["name"])]
        pipeline_plan = PipelinePlan(
            validation=validation,
            preprocessor=preprocessor,
            feature_engineering=feature_engineering,
            model=model_name,
            hpo_space=dict(candidate.get("hpo_space", {})),
        )
        return cls(
            hypothesis_id=hypothesis_id,
            parent_hypothesis_id=parent_hypothesis_id,
            cycle_index=cycle_index,
            claim=reason,
            data_interpretation=data_interpretation,
            pipeline_plan=pipeline_plan,
            expected_signal=expected_signal,
            rejection_criteria=[str(item) for item in rejection_criteria],
            status=str(candidate.get("status") or "generated"),
            scores=dict(candidate.get("scores", {})),
            trust_flags=[str(item) for item in candidate.get("trust_flags", [])],
            cluster_id=candidate.get("cluster_id"),
            evidence_refs=evidence_refs,
            confidence=float(candidate.get("confidence", 0.7) or 0.7),
            source=str(candidate.get("source") or source),
            force_neural=bool(candidate.get("force_neural", False)),
            protected_candidate=bool(candidate.get("protected_candidate", False)),
            must_train=bool(candidate.get("must_train", False)),
            runtime_metadata=dict(candidate.get("runtime_metadata", {})),
        )

    def to_runtime_candidate(self) -> dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "name": self.hypothesis_id,
            "preprocessor": self.pipeline_plan.preprocessor,
            "model": self.pipeline_plan.model,
            "hpo_space": dict(self.pipeline_plan.hpo_space),
            "confidence": float(self.confidence),
            "force_neural": bool(self.force_neural),
            "protected_candidate": bool(self.protected_candidate),
            "must_train": bool(self.must_train),
            "source": self.source,
            "reason": self.claim,
            "feature_engineering": list(self.pipeline_plan.feature_engineering),
            "validation": self.pipeline_plan.validation,
            "expected_signal": self.expected_signal,
            "rejection_criteria": list(self.rejection_criteria),
            "status": self.status,
            "scores": dict(self.scores),
            "trust_flags": list(self.trust_flags),
            "cluster_id": self.cluster_id,
            "evidence_refs": list(self.evidence_refs),
            "data_interpretation": dict(self.data_interpretation),
        }


def normalize_hypotheses(
    candidates: list[dict[str, Any] | MLHypothesis],
    *,
    cycle_index: int = 0,
    source: str = "generated",
    parent_hypothesis_id: str | None = None,
) -> list[MLHypothesis]:
    normalized: list[MLHypothesis] = []
    for candidate in candidates:
        if isinstance(candidate, MLHypothesis):
            payload = candidate.model_copy(deep=True)
            payload.cycle_index = cycle_index if payload.cycle_index == 0 else payload.cycle_index
            if parent_hypothesis_id and not payload.parent_hypothesis_id:
                payload.parent_hypothesis_id = parent_hypothesis_id
            if payload.source == "generated":
                payload.source = source
            normalized.append(payload)
            continue
        normalized.append(
            MLHypothesis.from_legacy_candidate(
                candidate,
                cycle_index=cycle_index,
                parent_hypothesis_id=parent_hypothesis_id,
                source=source,
            )
        )
    return normalized
