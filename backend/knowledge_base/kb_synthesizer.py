from __future__ import annotations

from typing import Any


class KBSynthesizer:
    def synthesize(self, retrieval: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        cards = retrieval.get("matched_cards", [])
        actions = retrieval.get("recommended_next_actions", [])
        hypotheses: list[dict[str, Any]] = []
        for card in cards:
            for template in card.get("experiment_templates", [])[:2]:
                hypotheses.append(
                    {
                        "source_card": card.get("id"),
                        "template": template,
                        "reason": f"{card.get('title')} matched the current failure pattern.",
                    }
                )
        return {
            "matched_card_ids": [card.get("id") for card in cards],
            "actions": actions,
            "hypotheses": hypotheses,
            "missing_dependencies": retrieval.get("missing_dependencies", []),
            "risk_warnings": retrieval.get("risk_warnings", []),
            "context_summary": {
                "task_type": context.get("task_type"),
                "target_score": context.get("target_score"),
                "best_score": context.get("best_score"),
                "score_gap": context.get("score_gap"),
            },
        }

