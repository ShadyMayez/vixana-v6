from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class SkillInjector:
    ORCHESTRATION_SKILLS = {
        "adversarial_self_chat.yaml",
        "sherlock_holmes.yaml",
        "stuck_sign_escape.yaml",
        "custom_neural_architect.yaml",
        "vixana-clue-swarm-escalation.yaml",
    }
    GATING_TRIGGERS = {
        "kb_enabled",
        "stage_1_data_reasoning",
        "stage_2_modeling",
        "stage_3_advanced_lab",
        "stage_3_search",
    }

    def __init__(self, skills_dir: str | Path) -> None:
        self.skills_dir = Path(skills_dir)

    def match_skills(self, profile: dict[str, Any]) -> list[dict[str, Any]]:
        matches: list[dict[str, Any]] = []
        for path in sorted(self.skills_dir.glob("*.yaml")):
            if path.name in self.ORCHESTRATION_SKILLS:
                continue
            skill = yaml.safe_load(path.read_text())
            match_details = self._match_details(profile, skill)
            if match_details is not None:
                matches.append(self._normalize_skill(skill, match_details))
        if not matches:
            matches.append(
                {
                    "name": "general_tabular",
                    "trigger_conditions": {},
                    "confidence_boost": 0.02,
                    "recommended_preprocessing": ["AutoImpute", "AdaptiveEncoding"],
                    "recommended_processing_families": ["count_safe_tree", "linear_safe"],
                    "recommended_model": "LightGBM" if profile.get("task_type") == "classification" else "LightGBMRegressor",
                    "hyperparams": {},
                    "notes": "Fallback general tabular strategy when no specialized skill is triggered.",
                    "mapped_tools": [],
                    "mapped_kb_queries": [],
                    "starter_templates": [],
                    "coding_skills": [],
                    "matched_conditions": [],
                    "matched_triggers": [],
                    "stage": "stage_1_data_reasoning",
                    "category": "general",
                }
            )
        matches.sort(key=lambda item: item.get("confidence_boost", 0.0), reverse=True)
        return matches

    def _match_details(self, profile: dict[str, Any], skill: dict[str, Any]) -> dict[str, Any] | None:
        conditions = skill.get("trigger_conditions") or {}
        triggers = skill.get("triggers") or []

        matched_conditions: list[str] = []
        if conditions:
            for key, expected in conditions.items():
                actual = self._resolve_profile_value(profile, key)
                if not self._compare(actual, expected):
                    return None
                matched_conditions.append(key)
        matched_triggers: list[str] = []
        if triggers:
            gating_triggers = [trigger for trigger in triggers if trigger in self.GATING_TRIGGERS]
            activating_triggers = [trigger for trigger in triggers if trigger not in self.GATING_TRIGGERS]
            matched_gates = [trigger for trigger in gating_triggers if self._is_truthy(self._resolve_profile_value(profile, trigger))]
            if gating_triggers and len(matched_gates) != len(gating_triggers):
                return None
            matched_triggers = [trigger for trigger in activating_triggers if self._is_truthy(self._resolve_profile_value(profile, trigger))]
            if activating_triggers and not matched_triggers:
                return None
            matched_triggers = matched_gates + matched_triggers
        if not conditions and not triggers:
            return None
        return {
            "matched_conditions": matched_conditions,
            "matched_triggers": matched_triggers,
        }

    def _normalize_skill(self, skill: dict[str, Any], match_details: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": str(skill.get("name", "unknown_skill")),
            "stage": str(skill.get("stage", "")),
            "category": str(skill.get("category", "")),
            "confidence_boost": float(skill.get("confidence_boost", 0.0) or 0.0),
            "recommended_preprocessing": list(skill.get("preprocessing", []) or []),
            "recommended_processing_families": list(skill.get("recommended_processing_families", []) or []),
            "recommended_model": str(skill.get("model", "") or ""),
            "hyperparams": dict(skill.get("hyperparams", {}) or {}),
            "notes": str(skill.get("notes", "") or skill.get("description", "") or ""),
            "mapped_tools": list(skill.get("mapped_tools", []) or []),
            "mapped_kb_queries": list(skill.get("mapped_kb_queries", []) or []),
            "starter_templates": list(skill.get("starter_templates", []) or []),
            "coding_skills": list(skill.get("coding_skills", []) or []),
            "matched_conditions": list(match_details.get("matched_conditions", [])),
            "matched_triggers": list(match_details.get("matched_triggers", [])),
            "trigger_conditions": dict(skill.get("trigger_conditions", {}) or {}),
            "trigger_mode": "triggers" if skill.get("triggers") else "conditions",
        }

    def _matches(self, profile: dict[str, Any], conditions: dict[str, Any]) -> bool:
        for key, expected in conditions.items():
            actual = self._resolve_profile_value(profile, key)
            if not self._compare(actual, expected):
                return False
        return True

    def _resolve_profile_value(self, profile: dict[str, Any], key: str) -> Any:
        if key == "high_cardinality_cols_count":
            return len(profile.get("high_cardinality_cols", []))
        if key == "datetime_cols_count":
            return len(profile.get("datetime_cols", []))
        if key == "missing_cols_over_threshold_count":
            missing_pct = profile.get("missing_pct", {})
            threshold = float(profile.get("missing_threshold_for_count", 40))
            return sum(1 for value in missing_pct.values() if float(value) >= threshold)
        if key == "feature_to_row_ratio":
            n_rows = max(int(profile.get("n_rows", 0)), 1)
            n_features = int(profile.get("n_features", max(int(profile.get("n_cols", 1)) - 1, 0)))
            return float(n_features / n_rows)
        if key == "n_numeric_cols":
            return len(profile.get("numeric_cols", []) or profile.get("numeric_columns", []) or [])
        if key == "n_categorical_cols":
            return len(profile.get("categorical_cols", []) or profile.get("categorical_columns", []) or [])
        if key == "high_cardinality_cols":
            return len(profile.get("high_cardinality_cols", []) or [])
        if key == "column_name_theme_count":
            return int(profile.get("column_name_theme_count", 0) or 0)
        return profile.get(key)

    def _is_truthy(self, value: Any) -> bool:
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes", "on"}
        return bool(value)

    def _compare(self, actual: Any, expected: Any) -> bool:
        if isinstance(expected, str) and expected[:1] in {">", "<", "="}:
            operator = expected[:2] if expected[:2] in {">=", "<=", "=="} else expected[:1]
            threshold = float(expected[len(operator) :])
            value = float(actual or 0)
            return {
                ">": value > threshold,
                "<": value < threshold,
                ">=": value >= threshold,
                "<=": value <= threshold,
                "==": value == threshold,
            }[operator]
        return actual == expected
