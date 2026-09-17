from __future__ import annotations

from typing import Any

from backend.hypotheses import MLHypothesis


class MLMetaReviewAgent:
    """Extracts loop-back guidance from the scientific cycle without fine-tuning."""

    def review(
        self,
        *,
        cycle_index: int,
        target_score: float,
        leaderboard: list[dict[str, Any]],
        hypotheses: list[MLHypothesis],
        reviews: list[dict[str, Any]],
        clue_ledger: list[dict[str, Any]],
    ) -> dict[str, Any]:
        best_score = max((float(item["score"]) for item in leaderboard), default=0.0)
        gap = float(target_score - best_score)
        top = leaderboard[:3]
        top_hypothesis_ids = [item["hypothesis_id"] for item in top]
        avoid_models = sorted(
            {
                hypothesis.pipeline_plan.model
                for hypothesis in hypotheses
                if "unavailable_model" in hypothesis.trust_flags or "repeat_failure" in hypothesis.trust_flags
            }
        )
        promising_patterns = []
        for hypothesis in hypotheses:
            if hypothesis.hypothesis_id in top_hypothesis_ids:
                promising_patterns.append(
                    {
                        "hypothesis_id": hypothesis.hypothesis_id,
                        "model": hypothesis.pipeline_plan.model,
                        "preprocessor": hypothesis.pipeline_plan.preprocessor,
                        "cluster_id": hypothesis.cluster_id,
                    }
                )
        review_risks = sorted({risk for review in reviews for risk in review.get("risks", [])})
        clue = clue_ledger[-1] if clue_ledger else {}
        summary = (
            f"Cycle {cycle_index} ended with best score {best_score:.4f}, gap {gap:.4f}, "
            f"and strongest clue {clue.get('change_name', 'none')}."
        )
        return {
            "cycle_index": cycle_index,
            "best_score": best_score,
            "target_score": target_score,
            "gap": gap,
            "summary": summary,
            "promising_patterns": promising_patterns,
            "avoid_models": avoid_models,
            "review_risks": review_risks,
            "continue_search": gap > 0.0,
            "next_cycle_directives": [
                "preserve top-ranked validation-safe ideas",
                "evolve only from trusted finalists",
                "prefer unexplored clusters when scores are close",
            ],
        }
