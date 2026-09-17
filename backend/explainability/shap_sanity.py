from __future__ import annotations

from typing import Any

import pandas as pd


def shap_trust_check(
    feature_importance: list[dict[str, Any]],
    column_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    column_policy = column_policy or {}
    id_like = set(column_policy.get("id_like_columns", []))
    warnings: list[str] = []
    fixes: list[str] = []
    trusted = True

    if not feature_importance:
        return {"trusted": True, "warnings": [], "recommended_fixes": [], "top_feature": None}

    total = sum(float(item.get("importance", 0.0)) for item in feature_importance) or 1.0
    top = feature_importance[0]
    top_name = str(top.get("feature", ""))
    top_importance = float(top.get("importance", 0.0))

    lowered = top_name.lower()
    if any(token in lowered for token in {"id", "key", "code", "index"}):
        warnings.append("Top SHAP feature looks like an ID/key/code/index field.")
        fixes.append("Drop ID-like features and retrain with grouped or time-aware validation where needed.")
        trusted = False

    if top_importance / total > 0.5:
        warnings.append("One feature contributes more than 50% of total mean absolute SHAP importance.")
        fixes.append("Check for memorization or leakage and retrain with safer feature handling.")
        trusted = False

    if top_name in id_like:
        warnings.append("A removed ID-like column would have dominated the model explanation.")
        fixes.append("Keep the safe model without ID-like columns and compare against the unsafe baseline.")
        trusted = False

    raw_feature_counts: dict[str, int] = {}
    for item in feature_importance[:20]:
        feature_name = str(item.get("feature", ""))
        raw_name = _raw_feature_name(feature_name)
        raw_feature_counts[raw_name] = raw_feature_counts.get(raw_name, 0) + 1

    repeated_raw_features = [name for name, count in raw_feature_counts.items() if count >= 4]
    if repeated_raw_features:
        warnings.append(
            "Many one-hot categories from the same raw feature appear in the top SHAP features: "
            + ", ".join(sorted(repeated_raw_features))
        )
        fixes.append("Switch high-cardinality raw features away from naive one-hot encoding.")
        trusted = False

    return {
        "trusted": trusted,
        "warnings": warnings,
        "recommended_fixes": fixes,
        "top_feature": top_name,
        "dominance_ratio": round(top_importance / total, 6),
    }


def _raw_feature_name(feature_name: str) -> str:
    working = feature_name
    for prefix in ("cat__", "num__", "remainder__", "encoder__"):
        working = working.replace(prefix, "")
    if "_" in working and working.rsplit("_", 1)[-1].isdigit():
        return working.rsplit("_", 1)[0]
    return working
