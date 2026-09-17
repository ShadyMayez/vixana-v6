from __future__ import annotations

from itertools import combinations
from typing import Any

from .hypothesis_schema import MLHypothesis


class HypothesisTournament:
    def __init__(self, *, base_elo: float = 1500.0, k_factor: float = 24.0) -> None:
        self.base_elo = float(base_elo)
        self.k_factor = float(k_factor)

    def rank(
        self,
        hypotheses: list[MLHypothesis],
        *,
        phase: str,
        score_key: str,
    ) -> dict[str, Any]:
        elos = {hypothesis.hypothesis_id: float(hypothesis.scores.get("elo", self.base_elo)) for hypothesis in hypotheses}
        matches: list[dict[str, Any]] = []
        margins: list[float] = []

        for left, right in combinations(hypotheses, 2):
            left_metric = float(left.scores.get(score_key, 0.0) or 0.0)
            right_metric = float(right.scores.get(score_key, 0.0) or 0.0)
            left_penalty = 0.01 * len(left.trust_flags)
            right_penalty = 0.01 * len(right.trust_flags)
            left_composite = left_metric - left_penalty
            right_composite = right_metric - right_penalty
            winner, loser = (left, right) if left_composite >= right_composite else (right, left)
            winner_score = 1.0
            loser_score = 0.0
            winner_before = elos[winner.hypothesis_id]
            loser_before = elos[loser.hypothesis_id]
            expected_winner = self._expected(winner_before, loser_before)
            expected_loser = self._expected(loser_before, winner_before)
            winner_after = winner_before + self.k_factor * (winner_score - expected_winner)
            loser_after = loser_before + self.k_factor * (loser_score - expected_loser)
            elos[winner.hypothesis_id] = winner_after
            elos[loser.hypothesis_id] = loser_after
            margin = abs(left_composite - right_composite)
            margins.append(margin)
            matches.append(
                {
                    "match_id": f"{phase}_{winner.hypothesis_id}_{loser.hypothesis_id}",
                    "phase": phase,
                    "hypothesis_a": left.hypothesis_id,
                    "hypothesis_b": right.hypothesis_id,
                    "metric_a": left_metric,
                    "metric_b": right_metric,
                    "composite_a": left_composite,
                    "composite_b": right_composite,
                    "trust_a": list(left.trust_flags),
                    "trust_b": list(right.trust_flags),
                    "winner": winner.hypothesis_id,
                    "elo_before": {
                        left.hypothesis_id: winner_before if winner.hypothesis_id == left.hypothesis_id else loser_before,
                        right.hypothesis_id: loser_before if loser.hypothesis_id == right.hypothesis_id else winner_before,
                    },
                    "elo_after": {
                        left.hypothesis_id: elos[left.hypothesis_id],
                        right.hypothesis_id: elos[right.hypothesis_id],
                    },
                    "reason": self._reason(left, right, left_metric, right_metric, left_penalty, right_penalty, winner.hypothesis_id),
                }
            )

        leaderboard = []
        for hypothesis in hypotheses:
            elo = elos[hypothesis.hypothesis_id]
            hypothesis.scores["elo"] = elo
            hypothesis.scores[f"{phase}_elo"] = elo
            leaderboard.append(
                {
                    "hypothesis_id": hypothesis.hypothesis_id,
                    "elo": elo,
                    "score": float(hypothesis.scores.get(score_key, 0.0) or 0.0),
                    "trust": "warning" if hypothesis.trust_flags else "candidate",
                    "cluster_id": hypothesis.cluster_id,
                    "model": hypothesis.pipeline_plan.model,
                    "preprocessor": hypothesis.pipeline_plan.preprocessor,
                }
            )
        leaderboard.sort(key=lambda item: (-item["elo"], -item["score"], item["hypothesis_id"]))
        ranking_confidence = 0.0
        if len(leaderboard) > 1:
            top_gap = leaderboard[0]["elo"] - leaderboard[1]["elo"]
            ranking_confidence = min(1.0, max(top_gap / 120.0, (sum(margins) / max(len(margins), 1)) * 4.0))
        elif leaderboard:
            ranking_confidence = 1.0
        return {
            "leaderboard": leaderboard,
            "matches": matches,
            "debate_summaries": [{"winner": item["winner"], "reason": item["reason"]} for item in matches],
            "ranking_confidence": ranking_confidence,
        }

    def _expected(self, current: float, opponent: float) -> float:
        return 1.0 / (1.0 + 10.0 ** ((opponent - current) / 400.0))

    def _reason(
        self,
        left: MLHypothesis,
        right: MLHypothesis,
        left_metric: float,
        right_metric: float,
        left_penalty: float,
        right_penalty: float,
        winner_id: str,
    ) -> str:
        if winner_id == left.hypothesis_id:
            better = left
            better_metric = left_metric
            other_metric = right_metric
            better_penalty = left_penalty
            other_penalty = right_penalty
        else:
            better = right
            better_metric = right_metric
            other_metric = left_metric
            better_penalty = right_penalty
            other_penalty = left_penalty
        reason = f"{better.hypothesis_id} won with score {better_metric:.4f}"
        if better_penalty < other_penalty:
            reason += " and lower trust risk."
        elif better_metric > other_metric:
            reason += " and better validation performance."
        else:
            reason += "."
        return reason
