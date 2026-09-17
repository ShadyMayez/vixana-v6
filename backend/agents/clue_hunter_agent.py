from __future__ import annotations

from typing import Any


class ClueHunterAgent:
    def analyze(
        self,
        clue_events: list[dict[str, Any]],
        recent_attempts: list[dict[str, Any]],
        score_timeline: list[float],
        current_best_hypothesis: dict[str, Any] | None,
    ) -> dict[str, Any]:
        positives = sorted(
            [event for event in clue_events if float(event.get("delta", 0.0)) > 0],
            key=lambda item: float(item.get("delta", 0.0)),
            reverse=True,
        )
        negatives = sorted(
            [event for event in clue_events if float(event.get("delta", 0.0)) < 0],
            key=lambda item: float(item.get("delta", 0.0)),
        )
        promising = [event.get("change_name", "") for event in positives[:3]]
        dead = [event.get("change_name", "") for event in negatives[:3]]
        suspicious = [
            event.get("change_name", "")
            for event in clue_events
            if "leakage" in " ".join(event.get("risk_flags", [])).lower()
        ]
        current_model = (current_best_hypothesis or {}).get("model", "current_best")
        recommended = []
        for event in positives[:3]:
            recommended.extend(event.get("follow_up_experiments", []))
        if not recommended and promising:
            recommended.append(
                {
                    "name": f"deepen_{promising[0]}",
                    "model": current_model,
                    "reason": f"Deepen the strongest observed clue: {promising[0]}",
                }
            )
        return {
            "biggest_positive_deltas": positives[:3],
            "biggest_negative_deltas": negatives[:3],
            "promising_directions": promising,
            "dead_directions": dead,
            "suspicious_directions": suspicious,
            "recommended_next_experiments": recommended,
            "score_timeline": score_timeline[-8:],
            "recent_attempt_count": len(recent_attempts),
        }

