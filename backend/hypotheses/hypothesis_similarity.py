from __future__ import annotations

from collections import Counter

from .hypothesis_schema import MLHypothesis


def _model_family(model_name: str) -> str:
    lowered = model_name.lower()
    if "catboost" in lowered:
        return "catboost"
    if "lightgbm" in lowered:
        return "lightgbm"
    if "xgboost" in lowered:
        return "xgboost"
    if "forest" in lowered or "trees" in lowered:
        return "forest"
    if "gradientboost" in lowered or "histgradient" in lowered:
        return "boosting"
    if "svc" in lowered or "svr" in lowered:
        return "kernel"
    if "mlp" in lowered or "neural" in lowered or "tabularnn" in lowered:
        return "neural"
    if "ridge" in lowered or "logistic" in lowered or "elastic" in lowered:
        return "linear"
    return model_name


def hypothesis_signature(hypothesis: MLHypothesis) -> tuple[str, str, tuple[str, ...], str]:
    return (
        _model_family(hypothesis.pipeline_plan.model),
        hypothesis.pipeline_plan.preprocessor,
        tuple(sorted(hypothesis.pipeline_plan.feature_engineering)),
        hypothesis.pipeline_plan.validation,
    )


def tag_hypothesis_clusters(hypotheses: list[MLHypothesis]) -> list[MLHypothesis]:
    for hypothesis in hypotheses:
        family, preprocessor, _, validation = hypothesis_signature(hypothesis)
        hypothesis.cluster_id = f"{family}:{preprocessor}:{validation}"
    return hypotheses


def deduplicate_hypotheses(hypotheses: list[MLHypothesis]) -> tuple[list[MLHypothesis], list[str]]:
    deduplicated: list[MLHypothesis] = []
    duplicate_ids: list[str] = []
    seen: set[tuple[str, str, tuple[str, ...], str]] = set()
    for hypothesis in tag_hypothesis_clusters(hypotheses):
        signature = hypothesis_signature(hypothesis)
        if signature in seen:
            duplicate_ids.append(hypothesis.hypothesis_id)
            continue
        seen.add(signature)
        deduplicated.append(hypothesis)
    return deduplicated, duplicate_ids


def pick_diversity_hypothesis(
    ranked_hypotheses: list[MLHypothesis],
    excluded_ids: set[str] | None = None,
) -> MLHypothesis | None:
    excluded_ids = excluded_ids or set()
    cluster_counts = Counter(
        hypothesis.cluster_id
        for hypothesis in ranked_hypotheses
        if hypothesis.hypothesis_id not in excluded_ids and hypothesis.cluster_id
    )
    if not cluster_counts:
        return None
    target_cluster = min(cluster_counts.items(), key=lambda item: (item[1], item[0]))[0]
    for hypothesis in ranked_hypotheses:
        if hypothesis.hypothesis_id in excluded_ids:
            continue
        if hypothesis.cluster_id == target_cluster:
            return hypothesis
    return None
