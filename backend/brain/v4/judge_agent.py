"""JudgeAgent — Quality gate before export.

Cross-validates the final model, checks for leakage, produces
SHAP explanations, and can REJECT a model that doesn't meet standards.
"""

from __future__ import annotations

import hashlib
import logging
import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import accuracy_score, r2_score
from sklearn.model_selection import GroupKFold, KFold, StratifiedKFold

try:
    from sklearn.model_selection import StratifiedGroupKFold
    STRATIFIED_GROUP_KFOLD_AVAILABLE = True
except ImportError:  # pragma: no cover
    StratifiedGroupKFold = None  # type: ignore[assignment]
    STRATIFIED_GROUP_KFOLD_AVAILABLE = False

from backend.brain.v4.experiment import ExperimentResult
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v4.preprocessing_dispatcher import (
    V4PreprocessingDispatcher,
    build_legacy_shared_features,
)

logger = logging.getLogger(__name__)


class JudgeVerdict:
    """The judge's final decision on a model."""

    def __init__(
        self,
        approved: bool,
        score: float,
        cv_score: float,
        cv_std: float,
        leakage_risk: str,
        shap_available: bool,
        shap_top_features: list[str],
        rejection_reasons: list[str],
        recommendations: list[str],
        validation_backend: str = "",
        validation_fold_scores: list[float] | None = None,
        validation_refit_per_fold: bool = False,
        validation_leakage_safe: bool = False,
        ceiling_confidence: str = "unknown",
        target_repair_bias_report: dict[str, Any] | None = None,
        validation_noise_summary: dict[str, Any] | None = None,
    ) -> None:
        self.approved = approved
        self.score = score
        self.cv_score = cv_score
        self.cv_std = cv_std
        self.leakage_risk = leakage_risk
        self.shap_available = shap_available
        self.shap_top_features = shap_top_features
        self.rejection_reasons = rejection_reasons
        self.recommendations = recommendations
        self.validation_backend = validation_backend
        self.validation_fold_scores = list(validation_fold_scores or [])
        self.validation_refit_per_fold = validation_refit_per_fold
        self.validation_leakage_safe = validation_leakage_safe
        self.ceiling_confidence = ceiling_confidence
        self.target_repair_bias_report = dict(target_repair_bias_report or {})
        self.validation_noise_summary = dict(validation_noise_summary or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "score": self.score,
            "cv_score": self.cv_score,
            "cv_std": self.cv_std,
            "leakage_risk": self.leakage_risk,
            "shap_available": self.shap_available,
            "shap_top_features": self.shap_top_features,
            "rejection_reasons": self.rejection_reasons,
            "recommendations": self.recommendations,
            "validation_backend": self.validation_backend,
            "validation_fold_scores": self.validation_fold_scores,
            "validation_refit_per_fold": self.validation_refit_per_fold,
            "validation_leakage_safe": self.validation_leakage_safe,
            "ceiling_confidence": self.ceiling_confidence,
            "target_repair_bias_report": self.target_repair_bias_report,
            "validation_noise_summary": self.validation_noise_summary,
        }


class JudgeAgent:
    """Quality gate that validates models before export."""

    def __init__(self, brain: OllamaBrain | None = None) -> None:
        self.brain = brain or OllamaBrain()

    def validate(
        self,
        *,
        result: ExperimentResult,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str = "classification",
        target_score: float = 0.9,
        X_train_raw: pd.DataFrame | None = None,
        X_val_raw: pd.DataFrame | None = None,
        clues: dict[str, Any] | None = None,
        target_repair_bias_report: dict[str, Any] | None = None,
        duplicate_grouping_audit: dict[str, Any] | None = None,
        ceiling_confidence: str = "unknown",
    ) -> JudgeVerdict:
        """Full quality check on the best model."""
        rejection_reasons: list[str] = []
        recommendations: list[str] = []

        model = result.model_object
        if model is None:
            return JudgeVerdict(
                approved=False,
                score=result.score,
                cv_score=0.0,
                cv_std=0.0,
                leakage_risk="unknown",
                shap_available=False,
                shap_top_features=[],
                rejection_reasons=["No model object available for validation"],
                recommendations=["Re-train the best model before export"],
                validation_backend="missing_model",
                validation_leakage_safe=False,
                ceiling_confidence=ceiling_confidence,
                target_repair_bias_report=target_repair_bias_report,
                validation_noise_summary={},
            )

        # 1. Cross-validation on full data, refitting preprocessing inside each fold when possible.
        (
            cv_score,
            cv_std,
            fold_scores,
            validation_backend,
            validation_leakage_safe,
            validation_noise_summary,
        ) = self._cross_validate(
            result=result,
            model=model,
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            task_type=task_type,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues or {},
            duplicate_grouping_audit=duplicate_grouping_audit or {},
        )

        # 2. Check for suspiciously perfect scores (leakage)
        leakage_risk = self._check_leakage(result.score, cv_score, cv_std)

        # 3. Overfitting check
        if result.overfitting_gap > 0.08:
            rejection_reasons.append(
                f"Severe overfitting: train-val gap = {result.overfitting_gap:.3f}"
            )
            recommendations.append("Add regularization or reduce model complexity")

        # 4. CV stability check
        if cv_std > 0.05:
            recommendations.append(
                f"High CV variance (std={cv_std:.3f}). Model may not generalize well."
            )

        # 5. CV vs validation score divergence
        if abs(cv_score - result.score) > 0.05:
            recommendations.append(
                f"CV score ({cv_score:.4f}) differs from val score ({result.score:.4f}) "
                f"by {abs(cv_score - result.score):.3f}. Consider using CV score as primary metric."
            )

        # 6. Leakage rejection
        if leakage_risk == "high":
            rejection_reasons.append(
                "Suspected data leakage: score is suspiciously high with near-zero CV variance"
            )
        if not validation_leakage_safe:
            rejection_reasons.append(
                "Leakage-safe validation was not available for the judged branch."
            )
            recommendations.append(
                "Re-run the judge with raw post-intake features so preprocessing can be refit per fold."
            )

        # 7. SHAP analysis
        shap_features = self._shap_analysis(model, X_val, task_type)

        # Final decision
        approved = len(rejection_reasons) == 0

        if not approved:
            logger.warning(
                "JudgeAgent REJECTED model %s (score=%.4f): %s",
                result.model_name, result.score, "; ".join(rejection_reasons),
            )
        else:
            logger.info(
                "JudgeAgent APPROVED model %s (score=%.4f, cv=%.4f±%.4f)",
                result.model_name, result.score, cv_score, cv_std,
            )

        return JudgeVerdict(
            approved=approved,
            score=result.score,
            cv_score=cv_score,
            cv_std=cv_std,
            leakage_risk=leakage_risk,
            shap_available=len(shap_features) > 0,
            shap_top_features=shap_features,
            rejection_reasons=rejection_reasons,
            recommendations=recommendations,
            validation_backend=validation_backend,
            validation_fold_scores=fold_scores,
            validation_refit_per_fold=validation_leakage_safe,
            validation_leakage_safe=validation_leakage_safe,
            ceiling_confidence=ceiling_confidence,
            target_repair_bias_report=target_repair_bias_report,
            validation_noise_summary=validation_noise_summary,
        )

    def _cross_validate(
        self,
        *,
        result: ExperimentResult,
        model: Any,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str,
        X_train_raw: pd.DataFrame | None,
        X_val_raw: pd.DataFrame | None,
        clues: dict[str, Any],
        duplicate_grouping_audit: dict[str, Any],
    ) -> tuple[float, float, list[float], str, bool, dict[str, Any]]:
        """Run k-fold validation, rebuilding preprocessing per fold when possible."""
        try:
            y_full = pd.concat([y_train, y_val], ignore_index=True)
            audit = dict(duplicate_grouping_audit or {})
            if (
                X_train_raw is not None
                and X_val_raw is not None
                and len(X_train_raw) == len(y_train)
                and len(X_val_raw) == len(y_val)
            ):
                X_full = pd.concat([X_train_raw, X_val_raw], ignore_index=True)
                scores, split_meta = self._fold_local_scores(
                    result=result,
                    model=model,
                    X_full=X_full,
                    y_full=y_full,
                    task_type=task_type,
                    clues=clues,
                    duplicate_grouping_audit=audit,
                )
                if not scores:
                    return 0.0, 0.0, [], "insufficient_validation_data", False, {
                        "observed_fold_std": 0.0,
                        "expected_noise_floor": 0.0,
                        "trusted_validation_noise": 0.0,
                        "noise_status": "unavailable",
                        "group_split_used": False,
                        "group_split_key": "",
                    }
                rounded_scores = [round(float(score), 4) for score in scores]
                noise_summary = self._build_validation_noise_summary(
                    scores=scores,
                    task_type=task_type,
                    split_meta=split_meta,
                )
                return (
                    round(float(np.mean(scores)), 4),
                    round(float(np.std(scores)), 4),
                    rounded_scores,
                    "fold_local_branch_refit",
                    True,
                    noise_summary,
                )

            branch_name = str(result.preprocessing_branch or "").strip()
            if branch_name and branch_name != "legacy_shared":
                return 0.0, 0.0, [], "leakage_safe_validation_unavailable", False, {
                    "observed_fold_std": 0.0,
                    "expected_noise_floor": 0.0,
                    "trusted_validation_noise": 0.0,
                    "noise_status": "unavailable",
                    "group_split_used": False,
                    "group_split_key": "",
                }

            X_full = pd.concat([X_train, X_val], ignore_index=True)
            scoring = "accuracy" if task_type == "classification" else "r2"
            splits, split_meta = self._splitter(
                task_type,
                y_full,
                row_count=len(X_full),
                X_full=X_full,
                duplicate_grouping_audit=audit,
            )
            if splits is None:
                return 0.0, 0.0, [], "insufficient_validation_data", False, {
                    "observed_fold_std": 0.0,
                    "expected_noise_floor": 0.0,
                    "trusted_validation_noise": 0.0,
                    "noise_status": "unavailable",
                    "group_split_used": False,
                    "group_split_key": "",
                }

            scores: list[float] = []
            for train_idx, val_idx in splits:
                model_clone = clone(model)
                X_tr = X_full.iloc[train_idx].reset_index(drop=True)
                X_va = X_full.iloc[val_idx].reset_index(drop=True)
                y_tr = y_full.iloc[train_idx].reset_index(drop=True)
                y_va = y_full.iloc[val_idx].reset_index(drop=True)
                model_clone.fit(X_tr, y_tr)
                preds = model_clone.predict(X_va)
                if scoring == "accuracy":
                    scores.append(float(accuracy_score(y_va, preds)))
                else:
                    scores.append(float(r2_score(y_va, preds)))
            rounded_scores = [round(float(score), 4) for score in scores]
            noise_summary = self._build_validation_noise_summary(
                scores=scores,
                task_type=task_type,
                split_meta=split_meta,
            )
            return (
                round(float(np.mean(scores)), 4),
                round(float(np.std(scores)), 4),
                rounded_scores,
                "matrix_fallback_cv",
                False,
                noise_summary,
            )
        except Exception as exc:
            logger.warning("Cross-validation failed: %s", exc)
            return 0.0, 0.0, [], "validation_error", False, {
                "observed_fold_std": 0.0,
                "expected_noise_floor": 0.0,
                "trusted_validation_noise": 0.0,
                "noise_status": "unavailable",
                "group_split_used": False,
                "group_split_key": "",
            }

    def _fold_local_scores(
        self,
        *,
        result: ExperimentResult,
        model: Any,
        X_full: pd.DataFrame,
        y_full: pd.Series,
        task_type: str,
        clues: dict[str, Any],
        duplicate_grouping_audit: dict[str, Any],
    ) -> tuple[list[float], dict[str, Any]]:
        splits, split_meta = self._splitter(
            task_type,
            y_full,
            row_count=len(X_full),
            X_full=X_full,
            duplicate_grouping_audit=duplicate_grouping_audit,
        )
        if splits is None:
            return [], {
                "group_split_used": False,
                "group_split_key": "",
                "noise_status": "unavailable",
                "fold_sizes": [],
            }

        branch_name = str(result.preprocessing_branch or "").strip() or "legacy_shared"
        scores: list[float] = []
        for train_idx, val_idx in splits:
            X_raw_train = X_full.iloc[train_idx].reset_index(drop=True)
            X_raw_val = X_full.iloc[val_idx].reset_index(drop=True)
            y_fold_train = y_full.iloc[train_idx].reset_index(drop=True)
            y_fold_val = y_full.iloc[val_idx].reset_index(drop=True)

            if branch_name == "legacy_shared":
                X_fold_train, X_fold_val = build_legacy_shared_features(X_raw_train, X_raw_val, clues)
            else:
                dispatcher = V4PreprocessingDispatcher(
                    X_raw_train,
                    X_raw_val,
                    clues,
                    y_train=y_fold_train,
                )
                branch = dispatcher.get(branch_name)
                X_fold_train, X_fold_val = branch.X_train, branch.X_val

            model_clone = clone(model)
            model_clone.fit(X_fold_train, y_fold_train)
            preds = model_clone.predict(X_fold_val)
            if task_type == "classification":
                scores.append(float(accuracy_score(y_fold_val, preds)))
            else:
                scores.append(float(r2_score(y_fold_val, preds)))
        return scores, split_meta

    def _splitter(
        self,
        task_type: str,
        y_full: pd.Series,
        row_count: int,
        X_full: pd.DataFrame | None = None,
        duplicate_grouping_audit: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[np.ndarray, np.ndarray]] | None, dict[str, Any]]:
        audit = dict(duplicate_grouping_audit or {})
        groups, group_key = self._build_group_labels(X_full, audit)
        suspicious = bool(audit.get("suspicious_grouping", False))
        base_meta = {
            "group_split_used": False,
            "group_split_key": "",
            "noise_status": "uncertain" if suspicious and groups is None else "trusted",
            "fold_sizes": [],
        }
        if task_type == "classification":
            class_counts = y_full.value_counts(dropna=False)
            min_class_count = int(class_counts.min()) if not class_counts.empty else 0
            n_folds = min(5, min_class_count) if min_class_count >= 2 else 0
            if n_folds < 2:
                return None, base_meta
            if groups is not None:
                unique_groups = int(pd.Series(groups).nunique(dropna=False))
                n_splits = min(n_folds, unique_groups)
                if n_splits >= 2:
                    if STRATIFIED_GROUP_KFOLD_AVAILABLE:
                        splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=42)
                        splits = list(splitter.split(np.zeros(row_count), y_full, groups))
                    else:  # pragma: no cover
                        splitter = GroupKFold(n_splits=n_splits)
                        splits = list(splitter.split(np.zeros(row_count), y_full, groups))
                    meta = {
                        "group_split_used": True,
                        "group_split_key": group_key,
                        "noise_status": "trusted",
                        "fold_sizes": [int(len(val_idx)) for _, val_idx in splits],
                    }
                    return splits, meta
            splitter = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=42)
            splits = list(splitter.split(np.zeros(row_count), y_full))
            meta = {
                **base_meta,
                "fold_sizes": [int(len(val_idx)) for _, val_idx in splits],
            }
            return splits, meta

        n_folds = min(5, row_count)
        if n_folds < 2:
            return None, base_meta
        if groups is not None:
            unique_groups = int(pd.Series(groups).nunique(dropna=False))
            n_splits = min(n_folds, unique_groups)
            if n_splits >= 2:
                splitter = GroupKFold(n_splits=n_splits)
                splits = list(splitter.split(np.zeros(row_count), None, groups))
                meta = {
                    "group_split_used": True,
                    "group_split_key": group_key,
                    "noise_status": "trusted",
                    "fold_sizes": [int(len(val_idx)) for _, val_idx in splits],
                }
                return splits, meta
        splitter = KFold(n_splits=n_folds, shuffle=True, random_state=42)
        splits = list(splitter.split(np.zeros(row_count)))
        meta = {
            **base_meta,
            "fold_sizes": [int(len(val_idx)) for _, val_idx in splits],
        }
        return splits, meta

    def _build_group_labels(
        self,
        X_full: pd.DataFrame | None,
        duplicate_grouping_audit: dict[str, Any],
    ) -> tuple[pd.Series | None, str]:
        if X_full is None or X_full.empty:
            return None, ""
        if not bool(duplicate_grouping_audit.get("suspicious_grouping", False)):
            return None, ""

        priorities: list[tuple[str, list[str], bool]] = [
            ("Id", ["Id"], False),
            ("Player", ["Player"], False),
            ("Year+School+Position", ["Year", "School", "Position"], True),
            ("School+Position", ["School", "Position"], True),
        ]
        for label, columns, hashed in priorities:
            if not all(col in X_full.columns for col in columns):
                continue
            labels = self._compose_group_labels(X_full, columns, hashed=hashed)
            if labels is None or not labels.duplicated(keep=False).any():
                continue
            return labels, label
        return None, ""

    def _compose_group_labels(
        self,
        X_full: pd.DataFrame,
        columns: list[str],
        *,
        hashed: bool,
    ) -> pd.Series | None:
        if not columns:
            return None
        frame = X_full.loc[:, columns].copy()
        for col in columns:
            frame[col] = frame[col].astype("string").fillna("__MISSING__")
        joined = frame.apply(lambda row: "::".join(row.astype(str).tolist()), axis=1)
        if hashed:
            joined = joined.map(lambda value: hashlib.sha1(value.encode("utf-8")).hexdigest()[:12])
        return joined

    def _build_validation_noise_summary(
        self,
        *,
        scores: list[float],
        task_type: str,
        split_meta: dict[str, Any],
    ) -> dict[str, Any]:
        observed_fold_std = round(float(np.std(scores)), 4) if scores else 0.0
        expected_noise_floor = self._expected_noise_floor(
            scores=scores,
            task_type=task_type,
            fold_sizes=list(split_meta.get("fold_sizes", []) or []),
        )
        trusted_validation_noise = observed_fold_std
        noise_status = str(split_meta.get("noise_status", "trusted") or "trusted")
        if noise_status == "trusted":
            trusted_validation_noise = round(max(observed_fold_std, expected_noise_floor), 4)
        return {
            "observed_fold_std": observed_fold_std,
            "expected_noise_floor": expected_noise_floor,
            "trusted_validation_noise": trusted_validation_noise,
            "noise_status": noise_status,
            "group_split_used": bool(split_meta.get("group_split_used", False)),
            "group_split_key": str(split_meta.get("group_split_key", "") or ""),
        }

    def _expected_noise_floor(
        self,
        *,
        scores: list[float],
        task_type: str,
        fold_sizes: list[int],
    ) -> float:
        if not scores or task_type != "classification":
            return 0.0
        mean_accuracy = float(np.mean(scores))
        mean_fold_size = float(np.mean([size for size in fold_sizes if size > 0])) if fold_sizes else 0.0
        if mean_fold_size <= 0:
            return 0.0
        variance = max(mean_accuracy * (1.0 - mean_accuracy), 1e-9)
        return round(float(math.sqrt(variance / mean_fold_size)), 4)

    def _check_leakage(
        self, val_score: float, cv_score: float, cv_std: float
    ) -> str:
        """Check for potential data leakage."""
        if val_score > 0.99 and cv_std < 0.005:
            return "high"
        if val_score > 0.98 and cv_std < 0.01:
            return "moderate"
        if abs(val_score - cv_score) > 0.1:
            return "moderate"
        return "low"

    def _shap_analysis(
        self, model: Any, X_val: pd.DataFrame, task_type: str
    ) -> list[str]:
        """Run SHAP analysis and return top features."""
        try:
            import shap

            # Use TreeExplainer for tree-based models
            if hasattr(model, "feature_importances_"):
                explainer = shap.TreeExplainer(model)
                # Sample for speed
                sample = X_val.head(min(200, len(X_val)))
                shap_values = explainer.shap_values(sample)

                if isinstance(shap_values, list):
                    shap_values = shap_values[1] if len(shap_values) > 1 else shap_values[0]

                mean_abs = np.abs(shap_values).mean(axis=0)
                feature_names = X_val.columns.tolist()
                top_indices = np.argsort(mean_abs)[::-1][:10]
                return [feature_names[i] for i in top_indices if i < len(feature_names)]

        except ImportError:
            logger.info("SHAP not available — skipping SHAP analysis")
        except Exception as exc:
            logger.warning("SHAP analysis failed: %s", exc)

        # Fallback: use model's own feature importances
        if hasattr(model, "feature_importances_"):
            importances = model.feature_importances_
            feature_names = X_val.columns.tolist()
            top_indices = np.argsort(importances)[::-1][:10]
            return [feature_names[i] for i in top_indices if i < len(feature_names)]

        return []
