from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from .awareness_evidence import AwarenessEvidence


DEFAULT_ALPHA = 1.0


@dataclass
class SkillHypothesis:
    skill_id: str
    name: str
    description: str
    applies_to_task_types: list[str]
    applies_to_dataset_personality: list[str]
    recommended_action: str
    blocked_actions: list[str] = field(default_factory=list)
    expected_gain: str = "small"
    risk_level: str = "low"
    cost_level: str = "low"
    minimum_evidence_required: int = 1
    activation_conditions: list[str] = field(default_factory=list)
    retirement_conditions: list[str] = field(default_factory=list)
    source: str = "vixana_native"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SkillBeliefState:
    skill_id: str
    success_count: int = 0
    failure_count: int = 0
    uncertain_count: int = 0
    last_success_delta: float = 0.0
    last_failure_mode: str = ""
    estimated_success_probability: float = 0.5
    confidence_level: str = "low"
    average_cost_bucket: str = "unknown"
    recommended_policy_action: str = "explore"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SkillRegistryUpdate:
    skill_id: str
    belief_state: SkillBeliefState
    changed: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "belief_state": self.belief_state.to_dict(),
            "changed": self.changed,
            "reason": self.reason,
        }


@dataclass
class SkillRecommendation:
    skill_id: str
    recommended_action: str
    policy_action: str
    score: float
    reason: str
    blocked_actions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SkillHypothesisRegistry:
    def __init__(self, alpha: float = DEFAULT_ALPHA) -> None:
        self.alpha = float(alpha)
        self.hypotheses = {item.skill_id: item for item in self._defaults()}
        self.beliefs = {item.skill_id: SkillBeliefState(skill_id=item.skill_id) for item in self.hypotheses.values()}

    def _defaults(self) -> list[SkillHypothesis]:
        return [
            SkillHypothesis("calibrated_logistic_anchor_first", "Calibrated logistic anchor first", "Exploit strong linear anchors before broadening search.", ["classification"], ["small", "medium", "high_imbalance"], "exploit_anchor", blocked_actions=["deep_feature_synthesis", "neural_network"]),
            SkillHypothesis("threshold_tuning_required_for_f1", "Threshold tuning for F1-like goals", "When F1-style metrics matter, threshold evidence should be gathered before broad expensive search.", ["classification"], ["any"], "tune_threshold"),
            SkillHypothesis("missingness_indicator_before_complexity", "Missingness indicators before complexity", "If missingness carries signal, repair it before adding complexity.", ["classification", "regression"], ["medium_missing", "high_missing"], "limited_feature_repair"),
            SkillHypothesis("limited_feature_repair_before_model_zoo", "Limited feature repair before model zoo", "Feature repair should happen before widening model breadth on noisy data.", ["classification", "regression"], ["noisy_small", "noisy_medium"], "limited_feature_repair"),
            SkillHypothesis("high_cardinality_catboost_native", "High-cardinality native categorical path", "Prefer native categorical or OOF-safe handling when high-cardinality exists.", ["classification", "regression"], ["high_cardinality"], "bounded_classical_search"),
            SkillHypothesis("boosting_after_linear_plateau", "Boosting only after linear plateau", "Tree boosting is justified after linear anchors plateau under clean validation.", ["classification", "regression"], ["linear_friendly"], "bounded_classical_search"),
            SkillHypothesis("stage3_only_after_plateau", "Stage 3 only after plateau", "Stage 3 is gated and only justified after stuck evidence exists.", ["classification", "regression"], ["any"], "request_stage3_gate", blocked_actions=["enter_stage3_if_traffic_allows"], minimum_evidence_required=2),
            SkillHypothesis("avoid_wide_feature_expansion_on_noisy_small_data", "Avoid wide feature expansion on noisy small data", "High-overfit noisy small datasets should avoid broad feature expansion.", ["classification", "regression"], ["noisy_small"], "reduce_model_breadth", blocked_actions=["interaction_polynomial", "deep_feature_synthesis"]),
        ]

    def snapshot(self) -> dict[str, Any]:
        return {
            "hypotheses": [item.to_dict() for item in self.hypotheses.values()],
            "beliefs": [item.to_dict() for item in self.beliefs.values()],
        }

    def update_from_evidence(self, evidence: AwarenessEvidence | Iterable[AwarenessEvidence]) -> list[SkillRegistryUpdate]:
        items = [evidence] if isinstance(evidence, AwarenessEvidence) else list(evidence)
        updates: list[SkillRegistryUpdate] = []
        for item in items:
            skill_id = item.skill_id or self._infer_skill_id(item)
            if not skill_id or skill_id not in self.beliefs:
                continue
            belief = self.beliefs[skill_id]
            before = belief.to_dict()
            if item.success:
                belief.success_count += 1
                belief.last_success_delta = float(item.delta)
            elif item.failure_mode:
                belief.failure_count += 1
                belief.last_failure_mode = item.failure_mode
            else:
                belief.uncertain_count += 1
            belief.average_cost_bucket = item.cost_bucket or belief.average_cost_bucket
            belief.estimated_success_probability = (belief.success_count + self.alpha) / (
                belief.success_count + belief.failure_count + 2 * self.alpha
            )
            belief.confidence_level = self._confidence_level(belief)
            belief.recommended_policy_action = self._policy_action(belief)
            updates.append(
                SkillRegistryUpdate(
                    skill_id=skill_id,
                    belief_state=belief,
                    changed=before != belief.to_dict(),
                    reason=f"Updated from evidence success={item.success} failure_mode={item.failure_mode or 'none'}",
                )
            )
        return updates

    def recommend_for_context(self, context: dict[str, Any]) -> list[SkillRecommendation]:
        task_type = str(context.get("task_type", ""))
        personality = context.get("dataset_personality") or {}
        personality_tags = set(str(value) for value in personality.values() if isinstance(value, str))
        recommendations: list[SkillRecommendation] = []
        for skill_id, hypothesis in self.hypotheses.items():
            if hypothesis.applies_to_task_types and task_type not in hypothesis.applies_to_task_types and "classification" not in hypothesis.applies_to_task_types and "regression" not in hypothesis.applies_to_task_types:
                continue
            belief = self.beliefs[skill_id]
            affinity = 0.0
            for tag in hypothesis.applies_to_dataset_personality:
                if tag == "any" or tag in personality_tags:
                    affinity += 0.15
            score = belief.estimated_success_probability + affinity
            if belief.recommended_policy_action == "retire":
                score -= 0.5
            recommendations.append(
                SkillRecommendation(
                    skill_id=skill_id,
                    recommended_action=hypothesis.recommended_action,
                    policy_action=belief.recommended_policy_action,
                    score=round(score, 4),
                    reason=hypothesis.description,
                    blocked_actions=list(hypothesis.blocked_actions),
                )
            )
        recommendations.sort(key=lambda item: item.score, reverse=True)
        return recommendations

    def _infer_skill_id(self, evidence: AwarenessEvidence) -> str:
        action = evidence.action_type.lower()
        if "threshold" in action or evidence.metric_name.lower().endswith("f1"):
            return "threshold_tuning_required_for_f1"
        if "stage3" in action:
            return "stage3_only_after_plateau"
        if evidence.anchor_model_family.lower() in {"logistic_regression", "linear"}:
            return "calibrated_logistic_anchor_first"
        return ""

    def _confidence_level(self, belief: SkillBeliefState) -> str:
        total = belief.success_count + belief.failure_count + belief.uncertain_count
        if total >= 6 and belief.estimated_success_probability >= 0.7:
            return "high"
        if total >= 3:
            return "medium"
        return "low"

    def _policy_action(self, belief: SkillBeliefState) -> str:
        if belief.failure_count >= 3 and belief.estimated_success_probability < 0.35:
            return "retire"
        if belief.failure_count >= 2 and belief.success_count == 0:
            return "patch"
        if belief.success_count >= 3 and belief.estimated_success_probability >= 0.7:
            return "activate"
        if belief.success_count >= 1 and belief.failure_count >= 1:
            return "split"
        if belief.uncertain_count >= 2:
            return "compress"
        if belief.success_count == 0 and belief.failure_count == 0:
            return "explore"
        return "hold_for_more_evidence"
