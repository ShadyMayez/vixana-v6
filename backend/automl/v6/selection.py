"""Single direction-aware authority for freezing the Search shortlist."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .canonical import canonical_digest
from .contracts import EvaluationScope, MetricDirection, MetricSpec
from .policies import ShortlistPolicy


@dataclass(frozen=True, slots=True)
class CandidateEvidence:
    candidate_id: str
    learner_id: str
    recipe_digest: str
    prediction_block_digest: str
    comparison_key_digest: str
    metric_id: str
    score: float
    standard_error: float | None
    fidelity_id: str
    complexity_units: int
    resource_units: int
    diversity_signature: tuple[float, ...]
    incumbent: bool = False
    complete: bool = True

    def __post_init__(self) -> None:
        if not all(
            value.strip()
            for value in (
                self.candidate_id,
                self.learner_id,
                self.recipe_digest,
                self.prediction_block_digest,
                self.comparison_key_digest,
                self.metric_id,
                self.fidelity_id,
            )
        ):
            raise ValueError("candidate evidence identities are required")
        if not math.isfinite(self.score):
            raise ValueError("candidate score must be finite")
        if self.standard_error is not None and (
            not math.isfinite(self.standard_error) or self.standard_error < 0.0
        ):
            raise ValueError("candidate standard error must be finite and non-negative")
        if self.complexity_units < 0 or self.resource_units < 0:
            raise ValueError("declared candidate costs cannot be negative")
        if any(not math.isfinite(value) for value in self.diversity_signature):
            raise ValueError("diversity signature must be finite")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class RejectedCandidate:
    candidate_id: str
    reason_code: str


@dataclass(frozen=True, slots=True)
class FrozenShortlist:
    shortlist_id: str
    candidate_ids: tuple[str, ...]
    evidence_digests: tuple[str, ...]
    policy_digest: str
    metric_digest: str
    evaluation_scope: EvaluationScope
    rejected: tuple[RejectedCandidate, ...]

    def __post_init__(self) -> None:
        if self.evaluation_scope is not EvaluationScope.SEARCH:
            raise ValueError("the Gate 2 shortlist must be frozen from Search evidence")
        if not self.candidate_ids or len(set(self.candidate_ids)) != len(
            self.candidate_ids
        ):
            raise ValueError("shortlist candidates must be non-empty and distinct")
        if len(self.candidate_ids) != len(self.evidence_digests):
            raise ValueError("shortlist evidence must align with candidates")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class SelectionAuthority:
    def freeze(
        self,
        *,
        candidates: tuple[CandidateEvidence, ...],
        metric: MetricSpec,
        policy: ShortlistPolicy,
    ) -> FrozenShortlist:
        if not candidates:
            raise ValueError("selection requires candidate evidence")
        ids = [candidate.candidate_id for candidate in candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("selection candidate IDs must be unique")

        rejected: list[RejectedCandidate] = []
        valid: list[CandidateEvidence] = []
        reference_key = next(
            (
                candidate.comparison_key_digest
                for candidate in candidates
                if candidate.complete and candidate.metric_id == metric.metric_id
            ),
            None,
        )
        for candidate in candidates:
            reason = None
            if not candidate.complete:
                reason = "INCOMPLETE_PREDICTIONS"
            elif candidate.metric_id != metric.metric_id:
                reason = "METRIC_MISMATCH"
            elif candidate.comparison_key_digest != reference_key:
                reason = "NONCOMPARABLE_EVIDENCE"
            elif policy.use_one_standard_error_regularization and (
                candidate.standard_error is None
            ):
                reason = "MISSING_REQUIRED_DISPERSION"
            if reason:
                rejected.append(RejectedCandidate(candidate.candidate_id, reason))
            else:
                valid.append(candidate)
        if not valid:
            raise ValueError("no complete, comparable candidate evidence is selectable")

        score_key = (
            (lambda candidate: (candidate.score, candidate.candidate_id))
            if metric.direction is MetricDirection.MINIMIZE
            else (lambda candidate: (-candidate.score, candidate.candidate_id))
        )
        ranked = sorted(valid, key=score_key)
        best = ranked[0]
        if policy.use_one_standard_error_regularization:
            assert best.standard_error is not None
            if metric.direction is MetricDirection.MINIMIZE:
                boundary = best.score + best.standard_error
                eligible = [candidate for candidate in valid if candidate.score <= boundary]
            else:
                boundary = best.score - best.standard_error
                eligible = [candidate for candidate in valid if candidate.score >= boundary]
        else:
            eligible = valid

        selected: list[CandidateEvidence] = [best]
        if policy.preserve_incumbent:
            incumbent = next(
                (
                    candidate
                    for candidate in sorted(eligible, key=score_key)
                    if candidate.incumbent and candidate.candidate_id != best.candidate_id
                ),
                None,
            )
            if incumbent is not None and len(selected) < policy.max_distinct_pipelines:
                selected.append(incumbent)

        while len(selected) < policy.max_distinct_pipelines:
            remaining = [candidate for candidate in eligible if candidate not in selected]
            if not remaining:
                break
            remaining.sort(
                key=lambda candidate: self._selection_key(
                    candidate,
                    selected,
                    metric,
                    consider_diversity=policy.consider_predictive_diversity,
                    consider_complexity=policy.consider_complexity,
                )
            )
            selected.append(remaining[0])

        selected_ids = {candidate.candidate_id for candidate in selected}
        for candidate in valid:
            if candidate.candidate_id not in selected_ids and candidate not in eligible:
                rejected.append(RejectedCandidate(candidate.candidate_id, "OUTSIDE_ONE_SE_BAND"))
        payload = {
            "candidate_ids": tuple(candidate.candidate_id for candidate in selected),
            "evidence": tuple(candidate.digest for candidate in selected),
            "policy": policy.digest,
            "metric": metric.digest,
            "scope": EvaluationScope.SEARCH.value,
        }
        return FrozenShortlist(
            shortlist_id=f"shortlist_{canonical_digest(payload)[:20]}",
            candidate_ids=payload["candidate_ids"],
            evidence_digests=payload["evidence"],
            policy_digest=policy.digest,
            metric_digest=metric.digest,
            evaluation_scope=EvaluationScope.SEARCH,
            rejected=tuple(sorted(rejected, key=lambda item: item.candidate_id)),
        )

    @staticmethod
    def _selection_key(
        candidate: CandidateEvidence,
        selected: list[CandidateEvidence],
        metric: MetricSpec,
        *,
        consider_diversity: bool,
        consider_complexity: bool,
    ) -> tuple[object, ...]:
        diversity = 0.0
        if consider_diversity and candidate.diversity_signature:
            distances: list[float] = []
            for chosen in selected:
                if len(candidate.diversity_signature) != len(chosen.diversity_signature):
                    raise ValueError("diversity signatures must have equal width")
                distances.append(
                    math.sqrt(
                        sum(
                            (left - right) ** 2
                            for left, right in zip(
                                candidate.diversity_signature,
                                chosen.diversity_signature,
                                strict=True,
                            )
                        )
                    )
                )
            diversity = min(distances) if distances else 0.0
        directional_score = (
            candidate.score
            if metric.direction is MetricDirection.MINIMIZE
            else -candidate.score
        )
        complexity = candidate.complexity_units if consider_complexity else 0
        return (
            -diversity,
            complexity,
            candidate.resource_units,
            directional_score,
            candidate.candidate_id,
        )
