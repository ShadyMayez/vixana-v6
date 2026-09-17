from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import pandas as pd

from backend.brain import ComplexityBrain, DataRouter, UniversalProfiler
from backend.brain.kb_registry import make_default_kb_card_specs, route_kb_card
from backend.brain.skill_registry import make_skill_registry
from backend.brain.tool_registry import route_default_tools


@dataclass(frozen=True)
class HybridV3CapabilityPassReport:
    run_id: str
    universal_profiler: dict[str, Any]
    data_router: list[dict[str, Any]]
    complexity_brain: dict[str, Any]
    tool_registry_audit: list[dict[str, Any]]
    skills_audit: list[dict[str, Any]]
    knowledge_base_audit: list[dict[str, Any]]
    search_availability_status: dict[str, Any]
    memory_context_summary: dict[str, Any]
    previous_run_lessons: list[dict[str, Any]] = field(default_factory=list)
    boostables_recommendations: list[dict[str, Any]] = field(default_factory=list)
    safe_hypothesis_seeds: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    authority: str = "advisory_only"
    promotion_rule: str = "BestModelKeeper only"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_hybrid_v3_capability_pass(context: Mapping[str, Any]) -> HybridV3CapabilityPassReport:
    run_id = str(context.get("run_id", ""))
    target_col = str(context.get("target_col", ""))
    dataframe = context.get("dataframe")
    warnings: list[str] = []
    profile: dict[str, Any] = {}
    if isinstance(dataframe, pd.DataFrame) and target_col in dataframe.columns:
        profile = UniversalProfiler().profile(dataframe, target_col)
    else:
        warnings.append("Capability pass skipped UniversalProfiler because dataframe/target_col was unavailable.")
        profile = dict(context.get("profile", {}) or {})

    ranked_routes: list[dict[str, Any]] = []
    arc: dict[str, Any] = {}
    try:
        ranked_routes = DataRouter().rank(profile)
    except Exception as exc:
        warnings.append(f"DataRouter audit failed: {exc}")
    try:
        arc = ComplexityBrain().select_arc(
            profile,
            current_best=float(context.get("best_score", 0.0) or 0.0),
            target_score=float(context.get("target_score", 0.9) or 0.9),
            recent_scores=list(context.get("recent_scores", []) or []),
            families_tried=list(context.get("families_tried", []) or []),
            risk_flags=list(profile.get("risk_flags", []) or []),
            evaluated_finalists=int(context.get("evaluated_finalists", 0) or 0),
        )
    except Exception as exc:
        warnings.append(f"ComplexityBrain audit failed: {exc}")

    tool_context = {"profile": profile, "include_context_loop_governance_tools": True}
    try:
        tool_audit = route_default_tools(tool_context)
    except Exception as exc:
        warnings.append(f"Tool registry audit failed: {exc}")
        tool_audit = []

    skill_audit = []
    try:
        registry = make_skill_registry(context.get("skills_dir") or Path("backend") / "skills")
        skill_audit = [decision.to_dict() for decision in registry.match_skills({"profile": profile, "stage": "cross_stage"})]
    except Exception as exc:
        warnings.append(f"Skills audit failed: {exc}")

    kb_audit = []
    try:
        for spec in make_default_kb_card_specs():
            kb_audit.append(route_kb_card(spec, {"profile": profile, "stage": "cross_stage"}).to_dict())
    except Exception as exc:
        warnings.append(f"Knowledge-base audit failed: {exc}")

    search_status = {
        "provider": os.getenv("VIXANA_SEARCH_PROVIDER", "apify_google"),
        "enabled": _env_bool("VIXANA_SEARCH_ENABLED", False) or _env_bool("VIXANA_BRAIN_V2_SEARCH_ENABLED", False),
        "stage3_enabled": _env_bool("VIXANA_STAGE3_SEARCH_ENABLED", False),
        "apify_token_present": bool(os.getenv("APIFY_API_TOKEN") or os.getenv("APIFY_TOKEN")),
        "privacy_rule": "abstract_queries_only",
    }
    seeds = _safe_hypothesis_seeds(profile, tool_audit, skill_audit, kb_audit)
    return HybridV3CapabilityPassReport(
        run_id=run_id,
        universal_profiler=_redact(profile),
        data_router=_redact(ranked_routes),
        complexity_brain=_redact(arc),
        tool_registry_audit=_redact(tool_audit),
        skills_audit=_redact(skill_audit),
        knowledge_base_audit=_redact(kb_audit[:20]),
        search_availability_status=search_status,
        memory_context_summary=dict(context.get("memory_context_summary", {}) or {}),
        previous_run_lessons=list(context.get("previous_run_lessons", []) or []),
        boostables_recommendations=list(context.get("boostables_recommendations", []) or []),
        safe_hypothesis_seeds=seeds,
        warnings=warnings,
    )


def write_capability_pass_report(run_dir: Path, report: HybridV3CapabilityPassReport) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "hybrid_v3_capability_pass_report.json"
    path.write_text(json.dumps(report.to_dict(), indent=2, default=str), encoding="utf-8")
    return path


def _safe_hypothesis_seeds(
    profile: dict[str, Any],
    tool_audit: list[dict[str, Any]],
    skill_audit: list[dict[str, Any]],
    kb_audit: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    seeds: list[dict[str, Any]] = []
    task_type = str(profile.get("task_type", "classification"))
    missing_rate = float(profile.get("missing_rate", 0.0) or 0.0)
    if missing_rate > 0:
        seeds.append(
            {
                "id": "hybrid_v3_missingness_indicators",
                "source": "capability_pass",
                "hypothesis_type": "missingness_strategy",
                "model": "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor",
                "preprocessor": "raw_numeric",
                "priority": 0.72,
                "reason": "Profiler detected missingness; seed null-indicator/native-missing strategies for V1.",
            }
        )
    high_cardinality = bool(profile.get("high_cardinality_categoricals") or profile.get("categorical_high_cardinality"))
    if high_cardinality:
        seeds.append(
            {
                "id": "hybrid_v3_high_cardinality_catboost",
                "source": "capability_pass",
                "hypothesis_type": "high_cardinality_encoding",
                "model": "CatBoostClassifier" if task_type == "classification" else "CatBoostRegressor",
                "preprocessor": "categorical_native_or_frequency",
                "priority": 0.74,
                "reason": "High-cardinality categorical signal detected; seed CatBoost/native categorical strategy.",
            }
        )
    if not seeds:
        seeds.append(
            {
                "id": "hybrid_v3_classical_portfolio_seed",
                "source": "capability_pass",
                "hypothesis_type": "classical_tabular_portfolio",
                "model": "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor",
                "preprocessor": "auto_pipeline",
                "priority": 0.55,
                "reason": "Keep V1 anchored on a strong classical tabular baseline.",
            }
        )
    for decision in tool_audit[:4] + skill_audit[:4] + kb_audit[:4]:
        reason = str(decision.get("reason") or decision.get("description") or "")
        if reason:
            seeds.append(
                {
                    "id": f"hybrid_v3_advisory_{len(seeds)}",
                    "source": str(decision.get("tool_name") or decision.get("skill_name") or decision.get("card_id") or "advisory"),
                    "hypothesis_type": "advisory_priority",
                    "priority": 0.3,
                    "reason": reason,
                    "artifact_refs": [],
                }
            )
    return seeds


def _redact(value: Any) -> Any:
    value = _strip_forbidden(value)
    text = json.dumps(value, default=str)
    for marker in ("/home/", "/Users/", "C:\\", "api_key", "token", "password", "secret"):
        text = text.replace(marker, "[redacted]")
    return json.loads(text)


def _strip_forbidden(value: Any) -> Any:
    forbidden = {
        "raw_rows",
        "rows",
        "sample_rows",
        "raw_target_values",
        "target_values",
        "raw_predictions",
        "predictions",
        "row_level_probabilities",
        "probabilities",
        "raw_search_results",
        "page_html",
        "full_text",
        "local_path",
        "absolute_path",
        "api_key",
        "token",
        "password",
        "secret",
    }
    if isinstance(value, dict):
        return {
            str(key): _strip_forbidden(item)
            for key, item in value.items()
            if str(key).lower() not in forbidden
        }
    if isinstance(value, list):
        return [_strip_forbidden(item) for item in value]
    return value


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}
