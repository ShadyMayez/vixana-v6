from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from backend.brain.v4.experiment_templates import ExperimentTemplate, get_stage2_candidate_templates
from backend.knowledge_base.neural_network_kb import should_try_neural_network


@dataclass
class TemplateSelectionResult:
    eligible_templates: list[str] = field(default_factory=list)
    priority_order: list[str] = field(default_factory=list)
    blocked_templates: dict[str, str] = field(default_factory=dict)
    reasons: dict[str, str] = field(default_factory=dict)
    dependency_gaps: dict[str, list[str]] = field(default_factory=dict)
    skill_hints: list[dict[str, Any]] = field(default_factory=list)
    kb_hints: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def select_experiment_templates(
    profile: dict[str, Any],
    clues: dict[str, Any],
    deduction: dict[str, Any],
    awareness: Any,
    dependency_report: dict[str, Any],
    available_models: list[str],
    skill_hints: list[dict[str, Any]] | None = None,
    kb_hints: list[dict[str, Any]] | None = None,
) -> TemplateSelectionResult:
    task_type = str(profile.get("task_type", "classification"))
    if task_type != "classification":
        return TemplateSelectionResult()

    result = TemplateSelectionResult(
        skill_hints=list(skill_hints or []),
        kb_hints=list(kb_hints or []),
    )
    subtype = str(profile.get("task_subtype") or "unknown")
    high_card_cols = profile.get("high_cardinality_cols") or clues.get("high_cardinality_cols") or []
    high_card_count = len(high_card_cols)
    available = set(available_models)
    installed = {
        str(item.get("package_name")): bool(item.get("installed", False))
        for item in dependency_report.get("dependency_needs", [])
        if isinstance(item, dict)
    }
    awareness_failure_text = " ".join(_extract_failure_labels(awareness)).lower()
    awareness_skill_text = " ".join(_extract_skill_summaries(awareness)).lower()
    skill_signal_text = " ".join(_skill_signal_strings(result.skill_hints)).lower()
    kb_signal_text = " ".join(_kb_signal_strings(result.kb_hints)).lower()
    skill_preprocessing = _skill_preprocessing_tags(result.skill_hints)
    skill_models = _skill_models(result.skill_hints)
    skill_tools = _skill_tools(result.skill_hints)
    kb_ids = _kb_ids(result.kb_hints)
    anchor_model = _extract_anchor_model(awareness).lower()
    imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
    weak_accuracy_detected = bool(profile.get("weak_accuracy_detected", False))
    preprocessing_pivot_needed = bool(profile.get("preprocessing_pivot_needed", False))
    current_best_score = float(profile.get("current_best_score", 0.0) or 0.0)
    neural_decision = should_try_neural_network(profile, current_best_score)
    tried_templates = {
        str(value).strip()
        for value in profile.get("tried_templates", []) or []
        if str(value).strip()
    }
    tried_branches = {
        str(value).strip()
        for value in profile.get("tried_preprocessing_branches", []) or []
        if str(value).strip()
    }
    skill_processing_families = _skill_processing_families(result.skill_hints)
    skill_starter_templates = _skill_starter_templates(result.skill_hints)
    skill_coding_signals = _skill_coding_signals(result.skill_hints)
    weak_preprocessing_branches = {
        str(value).strip().lower()
        for value in profile.get("weak_preprocessing_branches", []) or []
        if str(value).strip()
    }
    promising_preprocessing_branches = {
        str(value).strip().lower()
        for value in profile.get("promising_preprocessing_branches", []) or []
        if str(value).strip()
    }
    branch_summary = profile.get("preprocessing_branch_summary", {}) or {}
    sports_combine_signals = bool(
        profile.get("sports_combine_signals", False)
        or clues.get("sports_combine_signals", False)
        or any(bool(item.get("sports_combine_signals", False)) for item in result.kb_hints if isinstance(item, dict))
    )

    scored: list[tuple[float, str]] = []
    for index, template in enumerate(get_stage2_candidate_templates(task_type)):
        blocked_reason = _block_reason(
            template=template,
            subtype=subtype,
            high_card_count=high_card_count,
            available_models=available,
            installed_dependencies=installed,
            neural_decision=neural_decision,
        )
        if blocked_reason:
            result.blocked_templates[template.template_id] = blocked_reason
            missing = [dep for dep in template.dependency_requirements if not installed.get(dep, False)]
            if missing:
                result.dependency_gaps[template.template_id] = missing
            continue

        reason_parts = [f"eligible for {subtype}"]
        if high_card_count:
            reason_parts.append(f"{high_card_count} high-cardinality columns detected")
        if template.requires_high_cardinality:
            reason_parts.append("uses a high-cardinality-safe preprocessing path")
        if "target_encoding" in template.selector_tags:
            reason_parts.append("sklearn TargetEncoder provides a fold-safe linear bake-off")
            if "target encoding" in skill_signal_text or "targetencoder" in skill_signal_text:
                reason_parts.append("skill hints favor target encoding")
        if "robust_linear" in template.selector_tags:
            reason_parts.append("robust scaling protects the linear path from outlier-heavy numeric drift")
        if "quantile" in template.selector_tags:
            reason_parts.append("quantile-normalized numerics can recover linear signal when raw scales are distorted")
        if "ordinal_frequency" in template.selector_tags:
            reason_parts.append("ordinal plus frequency encoding gives trees a lower-width categorical view")
        if "native_categorical" in template.selector_tags:
            reason_parts.append("native categorical boosting can preserve categorical structure without count inflation")
            if "catboost" in kb_signal_text or "categorical_heavy_data" in kb_signal_text:
                reason_parts.append("registry hints favor native categorical handling")
        if template.default_balancing == "class_weight" and imbalance > 1.5:
            reason_parts.append("class weighting matches the current imbalance profile")
        if weak_accuracy_detected:
            reason_parts.append(f"current best score {current_best_score:.4f} is still below the healthy range")
        if preprocessing_pivot_needed and template.preprocessing_branch not in tried_branches:
            reason_parts.append("untried preprocessing branch is available for a recovery pivot")
        normalized_branch = str(template.preprocessing_branch or "").strip().lower()
        if normalized_branch in weak_preprocessing_branches:
            reason_parts.append("this preprocessing branch has underperformed repeatedly in the current run")
        if normalized_branch in promising_preprocessing_branches:
            reason_parts.append("this preprocessing branch has shown credible lift in the current run")

        score = _priority_score(
            template=template,
            high_card_count=high_card_count,
            awareness_failure_text=awareness_failure_text,
            awareness_skill_text=f"{awareness_skill_text} {skill_signal_text} {kb_signal_text}",
            anchor_model=anchor_model,
            imbalance=imbalance,
            skill_preprocessing=skill_preprocessing,
            skill_models=skill_models,
            skill_tools=skill_tools,
            kb_ids=kb_ids,
            skill_processing_families=skill_processing_families,
            skill_starter_templates=skill_starter_templates,
            skill_coding_signals=skill_coding_signals,
            weak_accuracy_detected=weak_accuracy_detected,
            preprocessing_pivot_needed=preprocessing_pivot_needed,
            tried_templates=tried_templates,
            tried_branches=tried_branches,
            weak_preprocessing_branches=weak_preprocessing_branches,
            promising_preprocessing_branches=promising_preprocessing_branches,
            branch_summary=branch_summary,
            sports_combine_signals=sports_combine_signals,
            order_bias=index,
        )
        result.eligible_templates.append(template.template_id)
        result.reasons[template.template_id] = "; ".join(reason_parts)
        scored.append((score, template.template_id))

    scored.sort(key=lambda item: (-item[0], item[1]))
    result.priority_order = [template_id for _, template_id in scored]
    return result


def _block_reason(
    *,
    template: ExperimentTemplate,
    subtype: str,
    high_card_count: int,
    available_models: set[str],
    installed_dependencies: dict[str, bool],
    neural_decision: dict[str, Any],
) -> str:
    if template.model_name not in available_models:
        return f"model {template.model_name} is not available"
    if "neural_network" in template.selector_tags or template.model_name.startswith("VixanaTabularNN"):
        if not neural_decision.get("try_nn", False):
            return f"neural branch deferred: {neural_decision.get('reason', 'not eligible')}"
    if template.task_subtypes and subtype not in template.task_subtypes:
        return f"task subtype {subtype} is not supported"
    if template.requires_high_cardinality and high_card_count <= 0:
        return "high-cardinality evidence is missing"
    if template.requires_binary_target and subtype != "binary_classification":
        return "binary target requirement is not met"
    missing = [dep for dep in template.dependency_requirements if not installed_dependencies.get(dep, False)]
    if missing:
        return f"missing optional dependency: {', '.join(missing)}"
    return ""


def _priority_score(
    *,
    template: ExperimentTemplate,
    high_card_count: int,
    awareness_failure_text: str,
    awareness_skill_text: str,
    anchor_model: str,
    imbalance: float,
    skill_preprocessing: set[str],
    skill_models: set[str],
    skill_tools: set[str],
    kb_ids: set[str],
    skill_processing_families: set[str],
    skill_starter_templates: set[str],
    skill_coding_signals: set[str],
    weak_accuracy_detected: bool,
    preprocessing_pivot_needed: bool,
    tried_templates: set[str],
    tried_branches: set[str],
    weak_preprocessing_branches: set[str],
    promising_preprocessing_branches: set[str],
    branch_summary: dict[str, Any],
    sports_combine_signals: bool,
    order_bias: int,
) -> float:
    score = 10.0 - float(order_bias) * 0.1
    tags = set(template.selector_tags)
    branch = str(template.preprocessing_branch or "").strip().lower()
    if high_card_count > 0 and "high_cardinality" in tags:
        score += 2.5
    if "target_encoding" in tags:
        score += 2.0
    if "native_categorical" in tags:
        score += 1.75
    if "count_safe" in tags:
        score += 1.0
    if "tree_ensemble" in tags:
        score += 0.5
    if "robust_linear" in tags:
        score += 0.75
    if "quantile" in tags:
        score += 0.15
    if "ordinal_frequency" in tags:
        score += 0.9
    if "missingness_recovery" in tags:
        score += 0.85
    if (
        "target encoding" in awareness_skill_text
        or "targetencoder" in awareness_skill_text
        or "targetencoder" in skill_preprocessing
        or "categoricalencodingdecisiontool" in skill_tools
        or "target_encoding" in kb_ids
    ):
        if "target_encoding" in tags:
            score += 1.25
            if "categoricalencodingdecisiontool" in skill_tools:
                score += 0.75
            if "target_encoding" in kb_ids:
                score += 0.5
    if skill_models & {"lightgbm", "xgboost", "histgradientboosting"}:
        if "native_categorical" in tags or "count_safe" in tags:
            score += 0.6
    if "catboost" in skill_models or "catboost" in kb_ids:
        if "catboost_native" in tags:
            score += 1.25
        if "native_categorical" in tags:
            score += 0.5
    if "high-cardinality mishandled" in awareness_failure_text:
        if "target_encoding" in tags or "native_categorical" in tags:
            score += 1.5
    if "physics_math" in kb_ids and high_card_count > 0:
        if "target_encoding" in tags or "native_categorical" in tags:
            score += 0.35
    if weak_accuracy_detected:
        if "weak_accuracy_recovery" in tags:
            score += 1.25
        if "robust_linear" in tags or "quantile" in tags or "ordinal_frequency" in tags:
            score += 0.75
        if "quantile" in tags:
            score += 0.5
    if "missingness" in awareness_failure_text or "missingness" in awareness_skill_text:
        if "missingness_recovery" in tags:
            score += 1.1
    if "missingness_mechanism_strategy" in kb_ids or "missingness_indicator_features" in kb_ids:
        if "missingness_recovery" in tags:
            score += 0.7
    if sports_combine_signals and "domain_first" in tags:
        score += 2.8
    if sports_combine_signals and "position_aware_normalization" in tags:
        score += 1.35
    if sports_combine_signals and "missingness_strategy" in tags:
        score += 1.25
    if preprocessing_pivot_needed:
        if template.template_id not in tried_templates:
            score += 0.8
        if branch and branch not in tried_branches:
            score += 1.4
        elif branch in tried_branches:
            score -= 0.55
    if branch in weak_preprocessing_branches:
        score -= 2.0 if preprocessing_pivot_needed else 1.2
    if branch in promising_preprocessing_branches:
        score += 0.8
    bucket = branch_summary.get(template.preprocessing_branch, {}) if isinstance(branch_summary, dict) else {}
    if isinstance(bucket, dict):
        branch_best = float(bucket.get("best_score", 0.0) or 0.0)
        branch_runs = int(bucket.get("run_count", 0) or 0)
        branch_improvements = int(bucket.get("improvement_count", 0) or 0)
        if branch_runs >= 2 and branch_improvements == 0:
            score -= 0.6
        if branch_best > 0:
            score += min(0.6, branch_best * 0.5)
        if sports_combine_signals and "domain_first" not in tags and branch_runs >= 2 and branch_best < 0.79:
            score -= 0.35
    if template.template_id in skill_starter_templates:
        score += 1.5
    if "robust_linear" in skill_processing_families and "robust_linear" in tags:
        score += 1.0
    if "quantile_target_encoder" in skill_processing_families and ("quantile" in tags or "target_encoding" in tags):
        score += 1.0
    if "ordinal_frequency_tree" in skill_processing_families and "ordinal_frequency" in tags:
        score += 1.0
    if "count_safe_tree" in skill_processing_families and "count_safe" in tags:
        score += 0.75
    if "quantile_transformer" in kb_ids and "quantile" in tags:
        score += 0.85
    if skill_coding_signals and "weak_accuracy_recovery" in tags:
        score += 0.35
    if "complexity escalation too early" in awareness_failure_text and template.stage > 2:
        score -= 1.0
    if "logistic" in anchor_model and "target_encoding" in tags:
        score += 0.75
    if "histgradientboosting" in anchor_model and "native_categorical" in tags:
        score += 0.75
    if imbalance > 1.5 and template.default_balancing == "class_weight":
        score += 0.25
    return score


def _extract_anchor_model(awareness: Any) -> str:
    if hasattr(awareness, "context"):
        anchor = getattr(getattr(awareness, "context"), "current_anchor", None)
        if anchor is not None:
            return str(getattr(anchor, "model_name", "") or getattr(anchor, "model_family", "") or "")
    if isinstance(awareness, dict):
        anchor = awareness.get("context", {}).get("current_anchor", {})
        if isinstance(anchor, dict):
            return str(anchor.get("model_name") or anchor.get("model_family") or "")
    return ""


def _extract_failure_labels(awareness: Any) -> list[str]:
    if hasattr(awareness, "failure_mode_summary"):
        items = getattr(awareness, "failure_mode_summary", [])
    elif isinstance(awareness, dict):
        items = awareness.get("failure_mode_summary", [])
    else:
        items = []
    labels: list[str] = []
    for item in items or []:
        if isinstance(item, dict):
            labels.append(str(item.get("failure_mode", "") or item.get("label", "")))
        else:
            labels.append(str(getattr(item, "failure_mode", "") or getattr(item, "label", "")))
    return [label for label in labels if label]


def _extract_skill_summaries(awareness: Any) -> list[str]:
    if hasattr(awareness, "skill_recommendations"):
        items = getattr(awareness, "skill_recommendations", [])
    elif isinstance(awareness, dict):
        items = awareness.get("skill_recommendations", [])
    else:
        items = []
    summaries: list[str] = []
    for item in items or []:
        if isinstance(item, dict):
            summaries.append(str(item.get("skill_id", "") or item.get("reason", "") or item.get("recommendation", "")))
        else:
            summaries.append(str(getattr(item, "skill_id", "") or getattr(item, "reason", "") or getattr(item, "recommendation", "")))
    return [summary for summary in summaries if summary]


def _stringify_hint(item: dict[str, Any]) -> str:
    return " ".join(str(value) for value in item.values() if value is not None)


def _skill_signal_strings(items: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for item in items:
        values.extend(
            [
                str(item.get("name", "")),
                str(item.get("notes", "")),
                str(item.get("recommended_model", "")),
                " ".join(str(value) for value in item.get("recommended_preprocessing", []) or []),
                " ".join(str(value) for value in item.get("mapped_tools", []) or []),
            ]
        )
    return [value for value in values if value]


def _kb_signal_strings(items: list[dict[str, Any]]) -> list[str]:
    values: list[str] = []
    for item in items:
        values.extend(
            [
                str(item.get("id", "")),
                str(item.get("kind", "")),
                str(item.get("notes", "")),
                str(item.get("reason", "")),
                " ".join(str(value) for value in item.get("best_for", []) or []),
                " ".join(str(value) for value in item.get("recommended_techniques", []) or []),
            ]
        )
    return [value for value in values if value]


def _skill_preprocessing_tags(items: list[dict[str, Any]]) -> set[str]:
    tags: set[str] = set()
    for item in items:
        for value in item.get("recommended_preprocessing", []) or []:
            tags.add(str(value).strip().lower())
    return tags


def _skill_models(items: list[dict[str, Any]]) -> set[str]:
    return {
        str(item.get("recommended_model", "")).strip().lower()
        for item in items
        if item.get("recommended_model")
    }


def _skill_tools(items: list[dict[str, Any]]) -> set[str]:
    tools: set[str] = set()
    for item in items:
        for value in item.get("mapped_tools", []) or []:
            tools.add(str(value).strip().lower())
    return tools


def _skill_processing_families(items: list[dict[str, Any]]) -> set[str]:
    families: set[str] = set()
    for item in items:
        for value in item.get("recommended_processing_families", []) or []:
            families.add(str(value).strip().lower())
    return families


def _skill_starter_templates(items: list[dict[str, Any]]) -> set[str]:
    templates: set[str] = set()
    for item in items:
        for value in item.get("starter_templates", []) or []:
            templates.add(str(value).strip())
    return templates


def _skill_coding_signals(items: list[dict[str, Any]]) -> set[str]:
    signals: set[str] = set()
    for item in items:
        for value in item.get("coding_skills", []) or []:
            signals.add(str(value).strip().lower())
    return signals


def _kb_ids(items: list[dict[str, Any]]) -> set[str]:
    return {
        str(item.get("id", "")).strip().lower()
        for item in items
        if item.get("id")
    }
