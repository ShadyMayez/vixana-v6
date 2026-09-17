from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
import shap
import pandas as pd
import shutil
import json
from sklearn.inspection import permutation_importance
from sklearn.metrics import ConfusionMatrixDisplay

from . import align_features_for_estimator, compute_metrics, is_linear_model, is_tree_model
from backend.explainability.shap_sanity import shap_trust_check

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def _json_default(value: Any) -> Any:
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    return str(value)


class QualityEvaluator:
    def evaluate(
        self,
        model,
        model_name: str,
        X_eval,
        y_eval,
        task_type: str,
        output_dir: str | Path,
        column_policy: dict[str, Any] | None = None,
    ) -> tuple[dict[str, float], dict[str, str], dict[str, Any]]:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        assets_dir = output_dir / "report_assets"
        assets_dir.mkdir(parents=True, exist_ok=True)

        eval_X = X_eval
        underlying_model = model.named_steps["model"] if hasattr(model, "named_steps") and "model" in model.named_steps else model
        eval_X = align_features_for_estimator(underlying_model, eval_X)
        y_pred = model.predict(eval_X)
        y_proba = model.predict_proba(eval_X)[:, 1] if task_type == "classification" and hasattr(model, "predict_proba") else None
        metrics = compute_metrics(task_type, y_eval, y_pred, y_proba)

        artifact_paths: dict[str, str] = {}
        if task_type == "classification":
            cm_path = output_dir / "confusion_matrix.png"
            fig, ax = plt.subplots(figsize=(5, 4))
            ConfusionMatrixDisplay.from_predictions(y_eval, y_pred, ax=ax, colorbar=False)
            fig.tight_layout()
            fig.savefig(cm_path)
            plt.close(fig)
            artifact_paths["confusion_matrix"] = str(cm_path)
            shutil.copy2(cm_path, assets_dir / cm_path.name)

        shap_path = output_dir / "shap_summary.png"
        feature_importance = self._save_shap_or_permutation(model, model_name, X_eval, y_eval, shap_path)
        artifact_paths["shap_summary"] = str(shap_path)
        if shap_path.exists():
            shutil.copy2(shap_path, assets_dir / shap_path.name)
        trust = shap_trust_check(feature_importance, column_policy=column_policy)
        if not shap_path.exists():
            trust["trusted"] = False
            trust["blocked_final_model"] = True
            trust.setdefault("warnings", []).append("SHAP image packaging failed.")
        else:
            trust["blocked_final_model"] = not trust.get("trusted", True)
        trust_path = output_dir / "shap_trust_check.json"
        trust_path.write_text(json.dumps(trust, indent=2, default=_json_default), encoding="utf-8")
        artifact_paths["shap_trust_check"] = str(trust_path)
        manifest = {
            "assets": [path.name for path in assets_dir.iterdir() if path.is_file()],
            "artifacts": artifact_paths,
        }
        manifest_path = output_dir / "report_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, default=_json_default), encoding="utf-8")
        artifact_paths["report_manifest"] = str(manifest_path)
        return metrics, artifact_paths, trust

    def _save_shap_or_permutation(self, model, model_name: str, X_eval, y_eval, shap_path: Path) -> list[dict[str, Any]]:
        actual_model = model
        actual_X_eval = X_eval
        from sklearn.pipeline import Pipeline
        if isinstance(model, Pipeline):
            actual_model = model.steps[-1][1]
            try:
                transformed = model[:-1].transform(X_eval)
                try:
                    feature_names = list(model[:-1].get_feature_names_out())
                except Exception:
                    feature_names = [f"f_{i}" for i in range(transformed.shape[1])]
                if hasattr(transformed, "toarray"):
                    transformed = transformed.toarray()
                actual_X_eval = pd.DataFrame(transformed, columns=feature_names)
            except Exception:
                actual_model = model
                actual_X_eval = X_eval

        try:
            if is_tree_model(model_name):
                explainer = shap.TreeExplainer(actual_model)
                shap_values = explainer.shap_values(actual_X_eval)
            elif is_linear_model(model_name):
                explainer = shap.LinearExplainer(actual_model, actual_X_eval, feature_perturbation="interventional")
                shap_values = explainer.shap_values(actual_X_eval)
            else:
                raise ValueError("Fallback to permutation")
            importance = self._mean_abs_shap(shap_values, actual_X_eval)
            plt.figure(figsize=(8, 5))
            shap.summary_plot(shap_values, actual_X_eval, plot_type="bar", show=False)
            plt.tight_layout()
            plt.savefig(shap_path)
            plt.close()
            return importance
        except Exception:
            eval_frame = align_features_for_estimator(actual_model, actual_X_eval)
            result = permutation_importance(actual_model, eval_frame, y_eval, n_repeats=5, random_state=42)
            order = np.argsort(result.importances_mean)[-15:]
            if hasattr(eval_frame, "columns"):
                labels = np.array(eval_frame.columns)[order]
            else:
                labels = np.array([f"f_{index}" for index in range(len(result.importances_mean))])[order]
            plt.figure(figsize=(8, 5))
            plt.barh(labels, result.importances_mean[order])
            plt.tight_layout()
            plt.savefig(shap_path)
            plt.close()
            ordered_labels = list(labels[::-1])
            ordered_importance = list(result.importances_mean[order][::-1])
            return [{"feature": feature, "importance": float(importance)} for feature, importance in zip(ordered_labels, ordered_importance)]

    def _mean_abs_shap(self, shap_values, X_eval) -> list[dict[str, Any]]:
        values = shap_values
        if isinstance(values, list):
            values = np.mean([np.abs(item) for item in values], axis=0)
        else:
            values = np.abs(values)
        if getattr(values, "ndim", 1) == 3:
            values = values.mean(axis=2)
        mean_abs = np.asarray(values).mean(axis=0)
        feature_names = list(X_eval.columns) if hasattr(X_eval, "columns") else [f"f_{index}" for index in range(len(mean_abs))]
        ranked = sorted(
            [{"feature": feature, "importance": float(importance)} for feature, importance in zip(feature_names, mean_abs)],
            key=lambda item: item["importance"],
            reverse=True,
        )
        return ranked[:20]
