from __future__ import annotations

from pathlib import Path
from typing import Any

import json
import numpy as np
import matplotlib.pyplot as plt
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, precision_score, recall_score, roc_auc_score


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


class ThresholdOptimizer:
    def optimize(
        self,
        y_true,
        scores,
        output_dir: str | Path,
        objective: str = "accuracy",
    ) -> dict[str, Any]:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        thresholds = np.arange(0.05, 0.951, 0.05)
        rows: list[dict[str, float]] = []
        best_threshold = 0.5
        best_value = float("-inf")
        best_metrics: dict[str, float] = {}
        for threshold in thresholds:
            preds = (scores >= threshold).astype(int)
            metrics = {
                "accuracy": float(accuracy_score(y_true, preds)),
                "balanced_accuracy": float(balanced_accuracy_score(y_true, preds)),
                "precision": float(precision_score(y_true, preds, zero_division=0)),
                "recall": float(recall_score(y_true, preds, zero_division=0)),
                "f1": float(f1_score(y_true, preds, zero_division=0)),
                "roc_auc": float(roc_auc_score(y_true, scores)) if len(np.unique(y_true)) == 2 else 0.0,
            }
            rows.append({"threshold": float(threshold), **metrics})
            value = metrics.get(objective, metrics["accuracy"])
            if value > best_value:
                best_value = value
                best_threshold = float(threshold)
                best_metrics = metrics

        curve_path = output_dir / "threshold_curve.png"
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.plot([row["threshold"] for row in rows], [row.get(objective, row["accuracy"]) for row in rows], color="#f5f5f5", linewidth=2)
        ax.axvline(best_threshold, color="#888", linestyle="--", linewidth=1)
        ax.set_title(f"Threshold optimization for {objective}")
        ax.set_xlabel("Threshold")
        ax.set_ylabel(objective)
        fig.tight_layout()
        fig.savefig(curve_path)
        plt.close(fig)

        payload = {
            "objective": objective,
            "best_threshold": best_threshold,
            "best_metrics": best_metrics,
            "curve": rows,
            "curve_path": str(curve_path),
        }
        (output_dir / "threshold_optimization.json").write_text(json.dumps(payload, indent=2, default=_json_default), encoding="utf-8")
        return payload
