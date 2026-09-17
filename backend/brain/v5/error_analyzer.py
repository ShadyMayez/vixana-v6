"""
ErrorAnalyzer — Decision Tree error diagnostics.
Projects out-of-fold prediction error indicators back onto raw, pre-transformed features,
fitting a shallow decision tree to extract interpretable, boolean failure rules.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier, export_text

logger = logging.getLogger(__name__)


class ErrorAnalyzer:
    """
    Error Analyzer that projects validation errors back onto raw pre-transformed features,
    fits a shallow Decision Tree to extract boolean rules for failures, and returns
    structured JSON-based data directions.
    """

    def __init__(self, max_depth: int = 3) -> None:
        self.max_depth = max_depth

    def analyze_errors(
        self,
        df_raw: pd.DataFrame,
        target_col: str,
        oof_predictions: dict[str, Any],
        task_type: str,
        iteration: int = 1,
        hypothesis_id: str = "",
    ) -> dict[str, Any]:
        """
        Analyze prediction errors using a shallow decision tree.

        Args:
            df_raw: DataFrame containing the raw features, target, and _row_id.
            target_col: name of the target column.
            oof_predictions: dict mapping _row_id to predictions (probabilities or float/classes).
            task_type: "regression", "binary", or "multiclass".
            iteration: current loop iteration.
            hypothesis_id: current hypothesis ID.
        """
        if not oof_predictions:
            return {"rules": [], "summary": "No out-of-fold predictions available for error analysis.", "auto_features": []}

        # 1. Align predictions and target via _row_id
        control_cols = {"_row_id", "_exclude_from_oof"}
        df_analysis = df_raw.copy()

        if "_row_id" not in df_analysis.columns:
            logger.warning("[ErrorAnalyzer] Raw DataFrame lacks _row_id. Cannot align predictions.")
            return {"rules": [], "summary": "Missing _row_id for alignment.", "auto_features": []}

        # Drop rows that do not have OOF predictions
        df_analysis = df_analysis[df_analysis["_row_id"].isin(oof_predictions.keys())].copy()
        if len(df_analysis) < 10:
            return {"rules": [], "summary": "Too few samples for error analysis.", "auto_features": []}

        # 2. Compute error indicators (binary target: 1 = error/misclassified, 0 = correct)
        y_true = df_analysis[target_col].values

        errors = []
        for idx, row in df_analysis.iterrows():
            r_id = row["_row_id"]
            preds = oof_predictions[r_id]
            true_val = y_true[len(errors)]

            if task_type == "regression":
                # For regression, error = absolute residual
                errors.append(np.abs(true_val - preds))
            else:
                # For classification, error = argmax prediction != true label
                pred_class = np.argmax(preds) if isinstance(preds, list) else (1 if preds >= 0.5 else 0)
                errors.append(1 if pred_class != true_val else 0)

        if task_type == "regression":
            q75 = np.percentile(errors, 75)
            error_indicators = np.array([1 if e > q75 else 0 for e in errors])
        else:
            error_indicators = np.array(errors)

        # 3. Fit a shallow decision tree on raw features
        X_raw = df_analysis.drop(
            columns=[target_col] + [c for c in control_cols if c in df_analysis.columns],
            errors="ignore",
        )

        X_dt = X_raw.copy()
        num_cols = X_dt.select_dtypes(include="number").columns
        cat_cols = X_dt.select_dtypes(exclude="number").columns

        for c in num_cols:
            X_dt[c] = X_dt[c].fillna(X_dt[c].median() if not X_dt[c].isna().all() else 0.0)
        for c in cat_cols:
            X_dt[c] = X_dt[c].astype(str).fillna("missing")
            X_dt[c] = X_dt[c].astype("category").cat.codes

        if len(X_dt.columns) == 0:
            return {"rules": [], "summary": "No raw features available for error analysis.", "auto_features": []}

        dt = DecisionTreeClassifier(max_depth=self.max_depth, random_state=42)
        try:
            dt.fit(X_dt, error_indicators)
            rules_text = export_text(dt, feature_names=list(X_dt.columns))

            # Walk paths to get leaf node error stats
            children_left = dt.tree_.children_left
            children_right = dt.tree_.children_right
            feature = dt.tree_.feature
            threshold = dt.tree_.threshold
            value = dt.tree_.value

            error_rules = []

            def recurse(node, path_rules, path_conditions):
                if children_left[node] == children_right[node]:  # leaf
                    class_counts = value[node][0]
                    total = sum(class_counts)
                    error_rate = class_counts[1] / total if total > 0 else 0
                    if error_rate > 0.55:  # high error rate leaf
                        error_rules.append({
                            "rule": " AND ".join(path_rules),
                            "conditions": path_conditions,
                            "error_rate": float(error_rate),
                            "samples": int(total),
                            "error_mass": float(class_counts[1]),
                        })
                    return

                feat_name = X_dt.columns[feature[node]]
                thresh = float(threshold[node])

                recurse(children_left[node], path_rules + [f"{feat_name} <= {thresh:.4f}"], path_conditions + [{"feature": feat_name, "op": "<=", "threshold": thresh}])
                recurse(children_right[node], path_rules + [f"{feat_name} > {thresh:.4f}"], path_conditions + [{"feature": feat_name, "op": ">", "threshold": thresh}])

            recurse(0, [], [])

            # Sort error rules by error mass (total error samples in the leaf) to target largest pockets of errors
            error_rules = sorted(error_rules, key=lambda x: x["error_mass"], reverse=True)
            top_rules = error_rules[:3]  # Cap to top 2-3 leaves

            auto_features = []
            for r in top_rules:
                conds = r["conditions"]
                if not conds:
                    continue

                # Helper to sanitize strings for safe column names
                def sanitize(s: str) -> str:
                    return str(s).replace(".", "_").replace("-", "neg").replace(" ", "_")

                if len(conds) >= 2:
                    # Multi-feature leaf -> Propose local indicator
                    name_parts = []
                    for c in conds:
                        op_str = "lte" if c["op"] == "<=" else "gt"
                        name_parts.append(f"{c['feature']}_{op_str}_{c['threshold']:.2f}")
                    feat_name = sanitize(f"ind_err_i{iteration}_{'_and_'.join(name_parts)}")
                    auto_features.append({
                        "type": "indicator",
                        "feature_name": feat_name,
                        "conditions": conds,
                        "error_rate": r["error_rate"],
                        "error_mass": r["error_mass"],
                        "source": "error_analyzer_auto",
                        "origin_iteration": iteration,
                        "origin_hypothesis_id": hypothesis_id
                    })
                elif len(conds) == 1:
                    # Single boundary -> Propose custom bin split
                    c = conds[0]
                    op_str = "lte" if c["op"] == "<=" else "gt"
                    feat_name = sanitize(f"split_err_i{iteration}_{c['feature']}_{op_str}_{c['threshold']:.2f}")
                    auto_features.append({
                        "type": "bin_split",
                        "feature_name": feat_name,
                        "feature": c["feature"],
                        "op": c["op"],
                        "threshold": c["threshold"],
                        "error_rate": r["error_rate"],
                        "error_mass": r["error_mass"],
                        "source": "error_analyzer_auto",
                        "origin_iteration": iteration,
                        "origin_hypothesis_id": hypothesis_id
                    })

                # Also propose a localized sample weight bump for this region
                weight_name = sanitize(f"weight_err_i{iteration}_" + "_and_".join(f"{c['feature']}_{'lte' if c['op'] == '<=' else 'gt'}_{c['threshold']:.2f}" for c in conds))
                auto_features.append({
                    "type": "sample_weight",
                    "feature_name": weight_name,
                    "conditions": conds,
                    "weight_bump": 2.0,
                    "error_rate": r["error_rate"],
                    "error_mass": r["error_mass"],
                    "source": "error_analyzer_auto",
                    "origin_iteration": iteration,
                    "origin_hypothesis_id": hypothesis_id
                })

            if top_rules:
                summary_msg = f"Decision tree error paths:\n" + "\n".join(
                    f"- Rule: {r['rule']} (error_rate={r['error_rate']:.1%}, samples={r['samples']}, error_mass={r['error_mass']:.0f})"
                    for r in top_rules
                )
            else:
                summary_msg = "No distinct high-error patterns detected by shallow decision tree."

            has_high_order = any(len(r.get("conditions", [])) >= 2 for r in top_rules)

            return {
                "rules": top_rules,
                "summary": summary_msg,
                "raw_rules_text": rules_text,
                "auto_features": auto_features,
                "has_high_order_interactions": has_high_order,
            }

        except Exception as exc:
            logger.warning("[ErrorAnalyzer] Failed to fit decision tree error analyzer: %s", exc)
            return {
                "rules": [],
                "summary": f"Failed to fit decision tree error analyzer: {exc}",
                "auto_features": [],
                "has_high_order_interactions": False,
            }

    def has_high_order_interactions(self, analysis_result: dict[str, Any]) -> bool:
        """
        Check whether the error analysis result identified high-order feature interactions
        (i.e., decision tree leaves defined by 2 or more feature conditions).
        """
        if not isinstance(analysis_result, dict):
            return False
        return bool(analysis_result.get("has_high_order_interactions", False))
