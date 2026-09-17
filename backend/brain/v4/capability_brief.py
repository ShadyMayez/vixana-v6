from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


def _sorted_unique(values: list[str]) -> list[str]:
    cleaned = {str(value).strip() for value in values if str(value).strip()}
    return sorted(cleaned)


@dataclass
class AgentCapabilityBrief:
    processing_families: list[str] = field(default_factory=list)
    starter_templates: list[str] = field(default_factory=list)
    coding_skills: list[str] = field(default_factory=list)
    mapped_tools: list[str] = field(default_factory=list)
    kb_ids: list[str] = field(default_factory=list)
    recommended_models: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def summary_line(self) -> str:
        parts: list[str] = []
        if self.processing_families:
            parts.append(f"branches={', '.join(self.processing_families[:3])}")
        if self.starter_templates:
            parts.append(f"templates={', '.join(self.starter_templates[:3])}")
        if self.coding_skills:
            parts.append(f"coding={', '.join(self.coding_skills[:3])}")
        if self.mapped_tools:
            parts.append(f"tools={', '.join(self.mapped_tools[:3])}")
        return " | ".join(parts) if parts else "no specialized capabilities activated"


def build_agent_capability_brief(
    skill_hints: list[dict[str, Any]] | None = None,
    kb_hints: list[dict[str, Any]] | None = None,
) -> AgentCapabilityBrief:
    skill_items = list(skill_hints or [])
    kb_items = list(kb_hints or [])
    return AgentCapabilityBrief(
        processing_families=_sorted_unique(
            [
                str(value)
                for item in skill_items
                for value in (item.get("recommended_processing_families", []) or [])
            ]
        ),
        starter_templates=_sorted_unique(
            [
                str(value)
                for item in skill_items
                for value in (item.get("starter_templates", []) or [])
            ]
        ),
        coding_skills=_sorted_unique(
            [
                str(value)
                for item in skill_items
                for value in (item.get("coding_skills", []) or [])
            ]
        ),
        mapped_tools=_sorted_unique(
            [
                str(value)
                for item in skill_items
                for value in (item.get("mapped_tools", []) or [])
            ]
        ),
        kb_ids=_sorted_unique([str(item.get("id", "")) for item in kb_items if item.get("id")]),
        recommended_models=_sorted_unique(
            [str(item.get("recommended_model", "")) for item in skill_items if item.get("recommended_model")]
        ),
    )
