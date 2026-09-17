from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


TOOL_MAP = {
    "imbalanced_classification": "ImbalanceTool",
    "high_cardinality_categoricals": "EncodingTool",
    "small_dataset": "SmallDatasetTool",
    "many_features": "FeatureSelectionTool",
    "large_dataset_16gb": "LargeDatasetBudgetTool",
    "custom_neural_architect": "NeuralFallbackTool",
    "stuck_sign_escape": "EscalationPolicy/NeuralFallbackTool",
    "vixana-physics-math": "PhysicsMathTool",
    "adversarial_self_chat": "ReviewTool",
    "sherlock_holmes": "DiagnosticGuidance",
    "vixana-clue-swarm-escalation": "EscalationPolicy",
}


class SkillAudit:
    def __init__(self, skills_dir: str | Path) -> None:
        self.skills_dir = Path(skills_dir)

    def run(self, used_skill_names: set[str] | None = None) -> dict[str, Any]:
        used_skill_names = used_skill_names or set()
        skills: list[dict[str, Any]] = []
        for path in sorted(self.skills_dir.glob("*.yaml")):
            record: dict[str, Any] = {
                "file": str(path),
                "name": path.stem,
                "valid_yaml": False,
                "has_trigger_conditions": False,
                "has_actions": False,
                "has_expected_gain": False,
                "has_risk_level": False,
                "mapped_tools": [],
                "currently_loaded": False,
                "currently_used_by_brain_v2": False,
                "problems": [],
                "recommended_fix": "",
            }
            try:
                payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                record["valid_yaml"] = isinstance(payload, dict)
                record["name"] = str(payload.get("name") or path.stem)
                record["has_trigger_conditions"] = bool(payload.get("trigger_conditions"))
                record["has_actions"] = bool(payload.get("actions") or payload.get("model") or payload.get("preprocessing"))
                record["has_expected_gain"] = "expected_gain" in payload or "confidence_boost" in payload
                record["has_risk_level"] = "risk_level" in payload
                record["mapped_tools"] = [TOOL_MAP.get(record["name"], "AdvisoryTool")]
                record["currently_loaded"] = True
                record["currently_used_by_brain_v2"] = record["name"] in used_skill_names
            except Exception as exc:
                record["problems"].append(f"yaml_error: {exc}")
            for key, label in [
                ("has_trigger_conditions", "Add trigger_conditions so Brain V2 can select it deterministically."),
                ("has_actions", "Add actions/model/preprocessing so the skill maps to an executor tool."),
                ("has_expected_gain", "Add expected_gain or confidence_boost for ranking."),
                ("has_risk_level", "Add risk_level for safe/aggressive profile gating."),
            ]:
                if not record[key]:
                    record["problems"].append(label)
            if record["problems"]:
                record["recommended_fix"] = record["problems"][0]
            skills.append(record)
        return {
            "skills_dir": str(self.skills_dir),
            "skill_count": len(skills),
            "loaded_count": sum(1 for item in skills if item["currently_loaded"]),
            "used_count": sum(1 for item in skills if item["currently_used_by_brain_v2"]),
            "skills": skills,
        }


def audit_skills(skills_dir: str | Path, output_path: str | Path, used_skill_names: set[str] | None = None) -> dict[str, Any]:
    report = SkillAudit(skills_dir).run(used_skill_names=used_skill_names)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
