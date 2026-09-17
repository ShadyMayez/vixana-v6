from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping


@dataclass
class FailureModeDefinition:
    failure_mode: str
    description: str
    recommended_action: str
    patch_hint: str = ""
    retirement_hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FailureModeDecision:
    failure_mode: str
    matched: bool
    reason: str
    recommended_action: str
    policy_action: str
    evidence_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class FailureModeCatalog:
    def __init__(self) -> None:
        self._definitions = {
            item.failure_mode: item
            for item in [
                FailureModeDefinition("weak_anchor_not_exploited", "A strong anchor exists but cheaper anchor-first steps were skipped.", "exploit_anchor", patch_hint="prioritize threshold/calibration before model breadth"),
                FailureModeDefinition("threshold_calibration_skipped", "Threshold or calibration evidence is missing for classification optimization.", "tune_threshold", patch_hint="run threshold sweep before heavy search"),
                FailureModeDefinition("repeated_failed_branch", "A previously failed path is being retried without new evidence.", "block_repeated_path", retirement_hint="retire or patch repeated branch"),
                FailureModeDefinition("complexity_escalation_too_early", "Complexity is being added before bounded classical evidence is exhausted.", "reduce_model_breadth"),
                FailureModeDefinition("noisy_feature_expansion", "Feature expansion risk is high relative to dataset size or overfit risk.", "limited_feature_repair"),
                FailureModeDefinition("missingness_untreated", "Missingness signal exists and is not addressed yet.", "limited_feature_repair"),
                FailureModeDefinition("high_cardinality_mishandled", "High-cardinality categoricals need native categorical or OOF-safe handling.", "bounded_classical_search"),
                FailureModeDefinition("imbalance_untreated", "Class imbalance requires weighting or threshold optimization.", "tune_threshold"),
                FailureModeDefinition("validation_mismatch", "Validation reliability or metric alignment is unclear.", "loop_to_data_layer"),
                FailureModeDefinition("plateau_below_target", "Progress is flat below target after bounded exploration.", "request_stage3_gate"),
                FailureModeDefinition("stage3_without_gate", "Stage 3 was requested without enough gate evidence.", "block_stage3_gate_required"),
                FailureModeDefinition("privacy_risk_payload", "Unsafe payload was detected for awareness artifacts.", "block_privacy_risk"),
                FailureModeDefinition("budget_waste", "The action is too expensive for current evidence strength.", "block_budget_waste"),
                FailureModeDefinition("no_safe_move_remaining", "No safe or justified move remains.", "stop_no_safe_move"),
            ]
        }

    def snapshot(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self._definitions.values()]

    def classify(self, context: Mapping[str, Any]) -> list[FailureModeDecision]:
        decisions: list[FailureModeDecision] = []
        anchor = context.get("current_anchor") or {}
        weakness = context.get("weakness_profile") or {}
        stage3 = context.get("stage3_evidence") or {}
        budget = context.get("budget_state") or {}
        task_type = str(context.get("task_type", ""))
        if bool(anchor.get("is_strong_anchor")) and (bool(weakness.get("threshold_tuning_needed")) or bool(weakness.get("calibration_needed"))):
            decisions.append(self._decision("weak_anchor_not_exploited", "Strong anchor exists while anchor-first tuning is still missing."))
        if bool(weakness.get("threshold_tuning_needed")) or bool(weakness.get("calibration_needed")):
            decisions.append(self._decision("threshold_calibration_skipped", "Threshold or calibration evidence is missing."))
        if weakness.get("repeated_paths"):
            decisions.append(self._decision("repeated_failed_branch", "Repeated failed paths were detected."))
        if bool(weakness.get("complexity_overuse_risk")):
            decisions.append(self._decision("complexity_escalation_too_early", "Complexity use is ahead of the evidence."))
        if bool(weakness.get("feature_noise_risk")):
            decisions.append(self._decision("noisy_feature_expansion", "Feature noise or overfit risk is high."))
        if bool(weakness.get("data_repair_needed")):
            decisions.append(self._decision("missingness_untreated", "Data repair or missingness treatment is still needed."))
        if "high" in str((context.get("dataset_personality") or {}).get("high_cardinality_level", "")):
            decisions.append(self._decision("high_cardinality_mishandled", "High-cardinality categorical handling must stay bounded and safe."))
        if task_type.endswith("classification") and "high" in str((context.get("dataset_personality") or {}).get("imbalance_level", "")):
            decisions.append(self._decision("imbalance_untreated", "Imbalance-sensitive optimization should happen first."))
        if str(anchor.get("anchor_validation_strategy", "")) in {"", "unknown"}:
            decisions.append(self._decision("validation_mismatch", "Validation strategy is missing or unclear."))
        if bool(weakness.get("stage3_candidate_needed")):
            decisions.append(self._decision("plateau_below_target", "Plateau evidence suggests a stage-3 gate review, not direct entry."))
        if stage3 and not bool(stage3.get("gate_unlocked", False)) and bool(stage3.get("requested", False)):
            decisions.append(self._decision("stage3_without_gate", "Stage 3 request exists without gate evidence."))
        if str(budget.get("cost_pressure", "")) == "high":
            decisions.append(self._decision("budget_waste", "Budget pressure is high, so broad search should narrow."))
        if bool(context.get("no_safe_move_remaining", False)):
            decisions.append(self._decision("no_safe_move_remaining", "No safe move remains."))
        return decisions

    def _decision(self, key: str, reason: str) -> FailureModeDecision:
        definition = self._definitions[key]
        policy_action = "patch"
        if key in {"repeated_failed_branch", "stage3_without_gate", "budget_waste"}:
            policy_action = "hold_for_more_evidence"
        if key == "no_safe_move_remaining":
            policy_action = "retire"
        return FailureModeDecision(
            failure_mode=definition.failure_mode,
            matched=True,
            reason=reason,
            recommended_action=definition.recommended_action,
            policy_action=policy_action,
        )
