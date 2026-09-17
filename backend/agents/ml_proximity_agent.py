from __future__ import annotations

from typing import Any

from backend.hypotheses import MLHypothesis, deduplicate_hypotheses, pick_diversity_hypothesis, tag_hypothesis_clusters


class MLProximityAgent:
    def analyze(self, hypotheses: list[MLHypothesis]) -> dict[str, Any]:
        tagged = tag_hypothesis_clusters(hypotheses)
        deduplicated, duplicate_ids = deduplicate_hypotheses(tagged)
        clusters: dict[str, list[str]] = {}
        for hypothesis in deduplicated:
            clusters.setdefault(hypothesis.cluster_id or "unknown", []).append(hypothesis.hypothesis_id)
        return {
            "hypotheses": tagged,
            "deduplicated": deduplicated,
            "duplicate_ids": duplicate_ids,
            "clusters": clusters,
        }

    def pick_diversity_candidate(
        self,
        hypotheses: list[MLHypothesis],
        excluded_ids: set[str] | None = None,
    ) -> MLHypothesis | None:
        return pick_diversity_hypothesis(hypotheses, excluded_ids=excluded_ids)
