from __future__ import annotations

from typing import Any

from .kb_loader import KBLoader
from .kb_ranker import KBRanker


class KBRetriever:
    def __init__(self, base_dir: str) -> None:
        self.loader = KBLoader(base_dir)
        self.ranker = KBRanker()
        self.method_cards = self.loader.load_method_cards()
        self.source_registry = self.loader.load_source_registry()

    def retrieve(self, context: dict[str, Any]) -> dict[str, Any]:
        scored: list[tuple[float, dict[str, Any], list[str]]] = []
        blocked_cards: list[dict[str, Any]] = []
        available_libraries = set(context.get("available_libraries", []))
        for card in self.method_cards:
            score, reasons = self.ranker.score_card(card, context, self.source_registry)
            dependencies = set(card.get("dependencies", []))
            missing_for_card = sorted(dep for dep in dependencies if dep not in available_libraries)
            if missing_for_card and score >= float(card.get("priority", 0.0)):
                blocked_cards.append(
                    {
                        "id": card.get("id"),
                        "title": card.get("title"),
                        "missing_dependencies": missing_for_card,
                    }
                )
            if score >= float(card.get("priority", 0.0)) + 0.2 or reasons:
                scored.append((score, card, reasons))
        scored.sort(key=lambda item: item[0], reverse=True)
        matched = [item[1] for item in scored[:8]]
        why = [{item[1]["id"]: item[2]} for item in scored[:8]]
        recommended = []
        missing_dependencies = set()
        warnings = []
        for _, card, reasons in scored[:8]:
            recommended.extend(card.get("recommended_interventions", [])[:3])
            missing_dependencies.update(dep for dep in card.get("dependencies", []) if dep not in context.get("available_libraries", []))
            warnings.extend(card.get("anti_patterns", [])[:2])
        return {
            "matched_cards": matched,
            "why_matched": why,
            "blocked_cards": blocked_cards[:8],
            "recommended_next_actions": list(dict.fromkeys(recommended))[:12],
            "experiment_candidates": [card.get("experiment_templates", []) for card in matched],
            "missing_dependencies": sorted(missing_dependencies),
            "risk_warnings": list(dict.fromkeys(warnings))[:12],
        }
