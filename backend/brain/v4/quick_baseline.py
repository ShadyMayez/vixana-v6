"""Quick Baseline — establishes floor score with zero tuning."""

from __future__ import annotations

import logging
import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support, r2_score
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_score

from backend.agents import apply_balancing_params, build_estimator
from backend.brain.v4.experiment import ExperimentResult, ExperimentStatus
from backend.brain.v4.experiment_templates import (
    ExperimentTemplate,
    get_stage0_baseline_templates,
    resolve_degraded_template,
)
from backend.brain.v4.preprocessing_dispatcher import V4PreprocessingDispatcher

logger = logging.getLogger(__name__)


class QuickBaseline:
    """Run untuned models to get baseline scores and rich diagnostics."""

    @staticmethod
    def _selection_score(score: float, overfitting_gap: float) -> float:
        gap = max(0.0, float(overfitting_gap))
        if gap <= 0.05:
            penalty = 0.3 * gap
        elif gap <= 0.10:
            penalty = 0.015 + 0.5 * (gap - 0.05)
        else:
            penalty = 0.04 + 1.0 * (gap - 0.10)
        return float(score) - penalty

    def run(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str = "classification",
        *,
        dispatcher: V4PreprocessingDispatcher | None = None,
    ) -> list[ExperimentResult]:
        if dispatcher is None:
            return self._run_legacy(X_train, y_train, X_val, y_val, task_type)
        return self._run_templates(dispatcher, y_train, y_val, task_type)

    def _run_templates(
        self,
        dispatcher: V4PreprocessingDispatcher,
        y_train: pd.Series,
        y_val: pd.Series,
        task_type: str,
    ) -> list[ExperimentResult]:
        results: list[ExperimentResult] = []
        sports_combine_signals = bool(dispatcher.clues.get("sports_combine_signals", False))
        for template in get_stage0_baseline_templates(
            task_type,
            sports_combine_signals=sports_combine_signals,
        ):
            result = self._run_template_with_fallback(
                template=template,
                dispatcher=dispatcher,
                y_train=y_train,
                y_val=y_val,
                task_type=task_type,
            )
            results.append(result)
            if result.is_successful:
                logger.info("Baseline %s[%s]: %.4f", result.model_name, result.preprocessing_branch, result.score)
            else:
                logger.warning("Baseline %s[%s] failed: %s", result.model_name, result.preprocessing_branch, result.error_message)
        return results

    def _run_template_with_fallback(
        self,
        *,
        template: ExperimentTemplate,
        dispatcher: V4PreprocessingDispatcher,
        y_train: pd.Series,
        y_val: pd.Series,
        task_type: str,
    ) -> ExperimentResult:
        primary = self._run_single_template(template, dispatcher, y_train, y_val, task_type)
        if primary.is_successful:
            return primary
        degraded = resolve_degraded_template(template)
        if degraded is None:
            return primary
        logger.warning(
            "Baseline %s degraded from template %s to %s due to: %s",
            template.model_name, template.template_id, degraded.template_id, primary.error_message,
        )
        return self._run_single_template(degraded, dispatcher, y_train, y_val, task_type)

    def _run_single_template(
        self,
        template: ExperimentTemplate,
        dispatcher: V4PreprocessingDispatcher,
        y_train: pd.Series,
        y_val: pd.Series,
        task_type: str,
    ) -> ExperimentResult:
        try:
            branch = dispatcher.get(template.preprocessing_branch)
            params = apply_balancing_params(
                template.model_name,
                task_type,
                dict(template.estimator_params),
                template.default_balancing,
            )
            model = build_estimator(template.model_name, task_type, params)
            start = time.time()
            model.fit(branch.X_train, y_train)
            y_pred = model.predict(branch.X_val)
            train_pred = model.predict(branch.X_train)
            elapsed = time.time() - start
            cv_scores, cv_std = self._template_cv(template, dispatcher, pd.concat([y_train, y_val], ignore_index=True), task_type)
            return self._build_result(
                experiment_id=f"baseline_{template.template_id}",
                experiment_name=f"baseline_{template.model_name}",
                model_name=template.model_name,
                task_type=task_type,
                model=model,
                X_train=branch.X_train,
                X_val=branch.X_val,
                y_train=y_train,
                y_val=y_val,
                y_pred=y_pred,
                train_pred=train_pred,
                elapsed=elapsed,
                template_id=template.template_id,
                preprocessing_branch=template.preprocessing_branch,
                preprocessing=template.preprocessing_branch,
                balancing=template.default_balancing,
                cv_scores=cv_scores,
                cv_std=cv_std,
            )
        except Exception as exc:
            return ExperimentResult(
                experiment_id=f"baseline_{template.template_id}",
                experiment_name=f"baseline_{template.model_name}",
                model_name=template.model_name,
                score=0.0,
                template_id=template.template_id,
                preprocessing_branch=template.preprocessing_branch,
                preprocessing=template.preprocessing_branch,
                balancing=template.default_balancing,
                status=ExperimentStatus.FAILED,
                error_message=str(exc),
            )

    def _template_cv(
        self,
        template: ExperimentTemplate,
        dispatcher: V4PreprocessingDispatcher,
        y_full: pd.Series,
        task_type: str,
    ) -> tuple[list[float], float]:
        X_full = pd.concat([dispatcher.X_train_raw, dispatcher.X_val_raw], ignore_index=True)
        if task_type == "classification":
            class_counts = y_full.value_counts(dropna=False)
            min_class_count = int(class_counts.min()) if not class_counts.empty else 0
            n_folds = min(5, min_class_count) if min_class_count >= 2 else 0
            if n_folds < 2:
                return [], 0.0
            splitter = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=42)
            scoring = "accuracy"
        else:
            n_folds = min(5, len(X_full))
            if n_folds < 2:
                return [], 0.0
            splitter = KFold(n_splits=n_folds, shuffle=True, random_state=42)
            scoring = "r2"

        scores: list[float] = []
        for train_idx, val_idx in splitter.split(X_full, y_full):
            fold_dispatcher = V4PreprocessingDispatcher(
                X_full.iloc[train_idx].reset_index(drop=True),
                X_full.iloc[val_idx].reset_index(drop=True),
                dispatcher.clues,
                y_train=y_full.iloc[train_idx].reset_index(drop=True),
            )
            branch = fold_dispatcher.get(template.preprocessing_branch)
            params = apply_balancing_params(
                template.model_name,
                task_type,
                dict(template.estimator_params),
                template.default_balancing,
            )
            model = build_estimator(template.model_name, task_type, params)
            model.fit(branch.X_train, y_full.iloc[train_idx].reset_index(drop=True))
            preds = model.predict(branch.X_val)
            truth = y_full.iloc[val_idx].reset_index(drop=True)
            if scoring == "accuracy":
                scores.append(float(accuracy_score(truth, preds)))
            else:
                scores.append(float(r2_score(truth, preds)))
        rounded = [round(score, 4) for score in scores]
        return rounded, round(float(np.std(scores)), 4) if scores else 0.0

    def _run_legacy(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str,
    ) -> list[ExperimentResult]:
        baselines = []
        if task_type == "classification":
            baselines = [
                ("RandomForest", {"n_estimators": 100, "n_jobs": -1, "random_state": 42, "class_weight": "balanced_subsample"}),
                (
                    "HistGradientBoosting",
                    {
                        "max_iter": 150,
                        "random_state": 42,
                        "early_stopping": True,
                        "validation_fraction": 0.15,
                        "n_iter_no_change": 15,
                        "max_leaf_nodes": 31,
                        "min_samples_leaf": 20,
                        "l2_regularization": 0.1,
                        "learning_rate": 0.05,
                    },
                ),
                ("LogisticRegression", {"max_iter": 2000, "solver": "saga", "random_state": 42, "class_weight": "balanced"}),
            ]
        else:
            baselines = [
                ("RandomForestRegressor", {"n_estimators": 100, "n_jobs": -1, "random_state": 42}),
                ("HistGradientBoostingRegressor", {"max_iter": 100, "random_state": 42}),
                ("Ridge", {"alpha": 1.0}),
            ]
        results: list[ExperimentResult] = []
        for model_name, params in baselines:
            try:
                start = time.time()
                model = build_estimator(model_name, task_type, params)
                model.fit(X_train, y_train)
                y_pred = model.predict(X_val)
                train_pred = model.predict(X_train)
                elapsed = time.time() - start
                cv_scores, cv_std = self._legacy_cv(model_name, params, X_train, y_train, X_val, y_val, task_type)
                results.append(
                    self._build_result(
                        experiment_id=f"baseline_{model_name.lower()}",
                        experiment_name=f"baseline_{model_name}",
                        model_name=model_name,
                        task_type=task_type,
                        model=model,
                        X_train=X_train,
                        X_val=X_val,
                        y_train=y_train,
                        y_val=y_val,
                        y_pred=y_pred,
                        train_pred=train_pred,
                        elapsed=elapsed,
                        template_id="",
                        preprocessing_branch="legacy_shared",
                        preprocessing="legacy_shared",
                        balancing=params.get("class_weight", "none") if task_type == "classification" else "none",
                        cv_scores=cv_scores,
                        cv_std=cv_std,
                    )
                )
            except Exception as exc:
                results.append(
                    ExperimentResult(
                        experiment_id=f"baseline_{model_name.lower()}",
                        experiment_name=f"baseline_{model_name}",
                        model_name=model_name,
                        score=0.0,
                        preprocessing_branch="legacy_shared",
                        preprocessing="legacy_shared",
                        status=ExperimentStatus.FAILED,
                        error_message=str(exc),
                    )
                )
        return results

    def _legacy_cv(
        self,
        model_name: str,
        params: dict[str, Any],
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str,
    ) -> tuple[list[float], float]:
        X_full = pd.concat([X_train, X_val], ignore_index=True)
        y_full = pd.concat([y_train, y_val], ignore_index=True)
        try:
            if task_type == "classification":
                class_counts = y_full.value_counts(dropna=False)
                min_class_count = int(class_counts.min()) if not class_counts.empty else 0
                n_folds = min(5, min_class_count) if min_class_count >= 2 else 0
                if n_folds < 2:
                    return [], 0.0
                splitter = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=42)
                scoring = "accuracy"
            else:
                n_folds = min(5, len(X_full))
                if n_folds < 2:
                    return [], 0.0
                splitter = KFold(n_splits=n_folds, shuffle=True, random_state=42)
                scoring = "r2"
            scores = cross_val_score(
                build_estimator(model_name, task_type, params),
                X_full,
                y_full,
                cv=splitter,
                scoring=scoring,
                n_jobs=-1,
            )
            rounded = [round(float(score), 4) for score in scores]
            return rounded, round(float(np.std(scores)), 4)
        except Exception:
            return [], 0.0

    def _build_result(
        self,
        *,
        experiment_id: str,
        experiment_name: str,
        model_name: str,
        task_type: str,
        model: Any,
        X_train: pd.DataFrame,
        X_val: pd.DataFrame,
        y_train: pd.Series,
        y_val: pd.Series,
        y_pred: np.ndarray,
        train_pred: np.ndarray,
        elapsed: float,
        template_id: str,
        preprocessing_branch: str,
        preprocessing: str,
        balancing: str,
        cv_scores: list[float],
        cv_std: float,
    ) -> ExperimentResult:
        if task_type == "classification":
            score = float(accuracy_score(y_val, y_pred))
            train_score = float(accuracy_score(y_train, train_pred))
            metric_name = "accuracy"
            cm = confusion_matrix(y_val, y_pred).tolist()
            precision, recall, f1, support = precision_recall_fscore_support(y_val, y_pred, zero_division=0)
            unique_labels = sorted(np.unique(np.concatenate([y_val.values, y_pred])))
            class_scores = {}
            for i, label in enumerate(unique_labels):
                if i < len(precision):
                    class_scores[str(label)] = {
                        "precision": round(float(precision[i]), 4),
                        "recall": round(float(recall[i]), 4),
                        "f1": round(float(f1[i]), 4),
                        "support": int(support[i]) if i < len(support) else 0,
                    }
            top_error_features = self._identify_error_features(X_val, y_val, y_pred)
        else:
            score = float(r2_score(y_val, y_pred))
            train_score = float(r2_score(y_train, train_pred))
            metric_name = "r2"
            cm = None
            class_scores = {}
            top_error_features = []
        overfitting_gap = round(train_score - score, 4)

        return ExperimentResult(
            experiment_id=experiment_id,
            experiment_name=experiment_name,
            model_name=model_name,
            score=score,
            selection_score=self._selection_score(score, overfitting_gap),
            metric_name=metric_name,
            confusion_matrix=cm,
            feature_importances=self._get_feature_importances(model, X_train.columns.tolist()),
            top_error_features=top_error_features,
            class_scores=class_scores,
            overfitting_gap=overfitting_gap,
            training_time_seconds=round(elapsed, 2),
            cv_scores=cv_scores,
            cv_std=cv_std,
            model_object=model,
            feature_strategy="pass_through",
            preprocessing=preprocessing,
            preprocessing_branch=preprocessing_branch,
            balancing=balancing,
            template_id=template_id,
        )

    def _get_feature_importances(self, model: Any, feature_names: list[str]) -> dict[str, float]:
        importances: dict[str, float] = {}
        if hasattr(model, "feature_importances_"):
            raw = model.feature_importances_
            for i, name in enumerate(feature_names):
                if i < len(raw):
                    importances[name] = round(float(raw[i]), 6)
        elif hasattr(model, "coef_"):
            coef = np.abs(model.coef_)
            if coef.ndim > 1:
                coef = coef.mean(axis=0)
            for i, name in enumerate(feature_names):
                if i < len(coef):
                    importances[name] = round(float(coef[i]), 6)
        return dict(sorted(importances.items(), key=lambda item: item[1], reverse=True))

    def _identify_error_features(
        self,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        y_pred: np.ndarray,
    ) -> list[str]:
        try:
            mask_wrong = y_val.values != y_pred
            if mask_wrong.sum() == 0 or mask_wrong.sum() == len(mask_wrong):
                return []
            numeric_cols = X_val.select_dtypes(include="number").columns.tolist()
            if not numeric_cols:
                return []
            diffs: dict[str, float] = {}
            for col in numeric_cols[:30]:
                correct_mean = float(X_val.loc[~mask_wrong, col].mean())
                wrong_mean = float(X_val.loc[mask_wrong, col].mean())
                col_std = float(X_val[col].std()) or 1.0
                diffs[col] = abs(correct_mean - wrong_mean) / col_std
            return sorted(diffs, key=diffs.get, reverse=True)[:10]
        except Exception:
            return []
