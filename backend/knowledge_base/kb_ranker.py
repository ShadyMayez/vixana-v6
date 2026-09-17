from __future__ import annotations

from typing import Any


TRUST_SCORES = {
    "official_docs": 6,
    "peer_reviewed_paper": 5,
    "book": 4,
    "library_docs": 3,
    "kaggle_community": 2,
    "blog_use_with_caution": 1,
}


class KBRanker:
    def _sources_for_card(self, source_registry: list[dict[str, Any]], card: dict[str, Any]) -> list[dict[str, Any]]:
        refs = set(card.get("source_refs", []))
        return [
            entry
            for entry in source_registry
            if entry.get("source_id") in refs or entry.get("title", "").lower() in refs
        ]

    def source_strength(self, source_registry: list[dict[str, Any]], source_refs: list[str]) -> int:
        score = 0
        for entry in source_registry:
            if entry.get("source_id") in source_refs or entry.get("title", "").lower() in source_refs:
                score = max(score, TRUST_SCORES.get(entry.get("trusted_level", ""), 0))
        return score

    def _source_penalty(self, source_registry: list[dict[str, Any]], card: dict[str, Any]) -> float:
        matching = self._sources_for_card(source_registry, card)
        if not matching:
            return 0.0
        strongest = max(TRUST_SCORES.get(entry.get("trusted_level", ""), 0) for entry in matching)
        if strongest > 1:
            return 0.0
        stronger_available = any(
            card.get("id") in entry.get("used_by_cards", [])
            and TRUST_SCORES.get(entry.get("trusted_level", ""), 0) >= TRUST_SCORES["official_docs"]
            for entry in source_registry
        )
        return -0.2 if stronger_available else 0.0

    def score_card(self, card: dict[str, Any], context: dict[str, Any], source_registry: list[dict[str, Any]]) -> tuple[float, list[str]]:
        reasons: list[str] = []
        score = float(card.get("priority", 0.0))
        high_card = list((context.get("dataset_profile") or {}).get("high_cardinality_cols", []))
        if high_card and card["id"] in {"high_cardinality_encoding", "feature_engineering", "tabular_model_selection"}:
            score += 0.3
            reasons.append("high-cardinality signal present")
        if context.get("dataset_profile") and card["id"] == "schema_and_drift_checks":
            score += 0.18
            reasons.append("always-on schema and drift checks should run for every dataset")
        if context.get("score_gap", 0.0) >= 0.1 and card["id"] in {"plateau_recovery", "benchmark_models", "metric_alignment"}:
            score += 0.25
            reasons.append("large target gap")
        if context.get("failed_models") and card["id"] == "capability_failure":
            score += 0.3
            reasons.append("capability failure detected")
        if (context.get("dataset_profile") or {}).get("requires_group_validation") and card["id"] == "validation_strategy":
            score += 0.25
            reasons.append("group validation risk")
        if (context.get("dataset_profile") or {}).get("warnings") and card["id"] == "schema_and_drift_checks":
            score += 0.18
            reasons.append("dataset warnings suggest schema or drift validation")
        if (context.get("sherlock_deduction") or {}).get("time_series_profile", {}).get("is_time_series") and card["id"] in {"time_series_handling", "validation_strategy"}:
            score += 0.25
            reasons.append("time-series signal present")
        if (context.get("dataset_profile") or {}).get("missing_cols_over_threshold_count", 0) > 0 and card["id"] == "missingness_handling":
            score += 0.25
            reasons.append("material missingness present")
        if context.get("metric_mismatch") and card["id"] == "metric_alignment":
            score += 0.35
            reasons.append("metric mismatch detected")
        if (context.get("dataset_profile") or {}).get("task_type") and context.get("dataset_profile", {}).get("task_type") not in card.get("supports_tasks", []) and card.get("supports_tasks"):
            score -= 0.08
        if context.get("metric") and card.get("supports_metrics") and context.get("metric") in card.get("supports_metrics", []):
            score += 0.05
            reasons.append("metric is explicitly supported")
        if context.get("best_score", 1.0) < context.get("target_score", 1.0) and card["id"] in {"benchmark_models", "plateau_recovery", "feature_engineering"}:
            score += 0.18
            reasons.append("target not met")
        if (context.get("successful_clues") or []) and card["id"] in {"feature_engineering", "high_cardinality_encoding", "missingness_handling", "custom_neural_architectures"}:
            score += 0.12
            reasons.append("useful clue available for deepening")
        if (context.get("dataset_profile") or {}).get("missing_cols_over_threshold_count", 0) > 0 and card["id"] == "imputation_strategy":
            score += 0.34
            reasons.append("missingness suggests testing imputation branches")
        if context.get("current_errors") and card["id"] == "diagnostics_and_explainability":
            score += 0.28
            reasons.append("current validation errors need explainability-driven diagnosis")
        if context.get("export_goal") and card["id"] == "export_formats":
            score += 0.34
            reasons.append("export portability goal active")
        if (context.get("dataset_profile") or {}).get("n_features", 0) > 40 and card["id"] == "feature_selection_and_ablation":
            score += 0.3
            reasons.append("feature count suggests pruning or ablation")
        if (
            (context.get("dataset_profile") or {}).get("high_cardinality_cols")
            or (context.get("dataset_profile") or {}).get("n_features", 0) > 20
        ) and card["id"] == "scaling_and_normalization":
            score += 0.24
            reasons.append("mixed representation stack may need model-aware scaling")
        score += self._source_penalty(source_registry, card)
        score += 0.02 * self.source_strength(source_registry, list(card.get("source_refs", [])))
        if self._source_penalty(source_registry, card) < 0:
            reasons.append("stronger official sources exist than the cited weak sources")
        return score, reasons
