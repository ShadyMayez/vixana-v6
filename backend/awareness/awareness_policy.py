from __future__ import annotations

from typing import Any


def score_action(
    *,
    expected_gain: float,
    cost_penalty: float,
    repetition_penalty: float,
    complexity_risk: float,
    overfit_risk: float,
    failure_penalty: float = 0.0,
) -> float:
    return float(expected_gain) - float(cost_penalty) - float(repetition_penalty) - float(complexity_risk) - float(overfit_risk) - float(failure_penalty)


def bucket_to_penalty(level: str) -> float:
    mapping = {
        "none": 0.0,
        "low": 0.1,
        "medium": 0.25,
        "high": 0.45,
        "extreme": 0.7,
        "fast": 0.05,
        "moderate": 0.2,
        "slow": 0.4,
    }
    return mapping.get(str(level).lower(), 0.15)


def action_expected_gain(action: str, context: dict[str, Any]) -> float:
    weak = context.get("weakness_profile") or {}
    anchor = context.get("current_anchor") or {}
    task_type = str(context.get("task_type", ""))
    if action == "tune_threshold":
        return 0.4 if task_type.endswith("classification") and bool(weak.get("threshold_tuning_needed")) else 0.1
    if action == "calibrate_anchor":
        return 0.35 if bool(weak.get("calibration_needed")) else 0.08
    if action == "limited_feature_repair":
        return 0.3 if bool(weak.get("data_repair_needed")) else 0.12
    if action == "bounded_classical_search":
        return 0.28 if not bool(anchor.get("is_strong_anchor")) else 0.12
    if action == "reduce_model_breadth":
        return 0.2 if bool(weak.get("complexity_overuse_risk")) else 0.05
    if action == "request_stage3_gate":
        return 0.22 if bool(weak.get("stage3_candidate_needed")) else 0.0
    if action == "exploit_anchor":
        return 0.33 if bool(anchor.get("is_strong_anchor")) else 0.1
    return 0.05


def pick_best_action(candidate_actions: list[str], context: dict[str, Any]) -> tuple[str, dict[str, float]]:
    scores: dict[str, float] = {}
    personality = context.get("dataset_personality") or {}
    weak = context.get("weakness_profile") or {}
    repetition_penalty = 0.35 if weak.get("repeated_paths") else 0.0
    complexity_risk = bucket_to_penalty(personality.get("overfit_risk", "low"))
    failure_penalty = 0.2 if weak.get("feature_noise_risk") else 0.0
    for action in candidate_actions:
        cost_level = "high" if action in {"request_stage3_gate", "bounded_classical_search"} else "medium" if action == "limited_feature_repair" else "low"
        if action == "reduce_model_breadth":
            cost_level = "low"
        score = score_action(
            expected_gain=action_expected_gain(action, context),
            cost_penalty=bucket_to_penalty(cost_level),
            repetition_penalty=repetition_penalty,
            complexity_risk=complexity_risk if action not in {"exploit_anchor", "tune_threshold", "calibrate_anchor"} else 0.05,
            overfit_risk=0.25 if action in {"bounded_classical_search", "request_stage3_gate"} and weak.get("feature_noise_risk") else 0.05,
            failure_penalty=failure_penalty,
        )
        scores[action] = round(score, 4)
    best = max(scores, key=scores.get) if scores else "stop_no_safe_move"
    return best, scores
