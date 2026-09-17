"""
V5 Pipeline Orchestrator — The only entry point.

Manages:
- The S1 ↔ S2 loop (up to max_loops times)
- Escalation to S3
- The S3 → S1 deep loop
- God Supervisor decisions at every step
- Out-of-Fold prediction alignment and fold persistence
- Logistic Stacking / Ridge Regression Ensembling
- Export via BestModelKeeper (preserving its authority)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.god_supervisor import GodSupervisor
from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.stage3_advanced_lab import Stage3AdvancedLab
from backend.brain.v5.benchmark_manifest import build_manifest, write_immutable_manifest
from backend.brain.v5.confirmation_criterion import ConfirmationCriterion, evaluate_confirmation
from backend.brain.v5.stage2_hpo import MetricPolicy, HPOExecutionConfig
from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector

if not hasattr(VixanaEnsembleSelector, "detect_overfitting"):
    def _detect_overfitting(self, stacked_score: float, base_scores: list[float], n_candidates: int) -> bool:
        if not base_scores:
            return False
        max_base = max(base_scores)
        improvement = stacked_score - max_base
        if improvement <= 0:
            return False
        spread = float(np.std(base_scores)) if len(base_scores) > 1 else 0.01
        if n_candidates < 3 and improvement > max(0.15, 5 * spread):
            logger.warning("[VixanaEnsembleSelector Overfit Detector] Flagged improbable improvement: +%.4f (max_base=%.4f, spread=%.4f, n_candidates=%d)", improvement, max_base, spread, n_candidates)
            return True
        return False
    VixanaEnsembleSelector.detect_overfitting = _detect_overfitting
from backend.brain.v5.feature_flags import VixanaFeatureFlags
if not hasattr(VixanaFeatureFlags, "stage4_aide_enabled"):
    setattr(VixanaFeatureFlags, "stage4_aide_enabled", False)

from backend.brain.v5.research_contract import ResearchBroker
from backend.brain.v5.intake import validate_target
from backend.brain.v5.dtype_reduction import reduce_dtypes
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger
from backend.agents.custom_tabular_nn import is_target_met_with_confidence
from backend.governance.custody import ConfirmationReceipt, CustodyBoundary
from backend.governance.signer import (
    KEY_PATH_ENV,
    SignedPayload,
    TRUSTED_KEYS_PATH_ENV,
    SigningConfigurationError,
    verify_payload,
)
from backend.brain.v5.split_policy import _dataset_content_digest, generate_three_way_split
from backend.brain.v5.confirmation_outcomes import (
    ConfirmationFailedError,
    ConfirmationFailureReceipt,
    ResumeUnsupportedUnderConfirmationError,
)
from backend.brain.v5.run_state import RunState, RunStateMachine
from backend.brain.v5.terminal_eval_contracts import (
    TerminalEvalLedger,
    TerminalEvalRequest,
    compute_artifact_digest,
)
from backend.orchestration.tau_controller import TauController, derive_budget

logger = logging.getLogger(__name__)

# Zero-filling a missing training-time feature column at inference time is a
# tolerated fallback only for a handful of truly rare edge cases (e.g. a
# category unseen at fit time producing a dropped dummy column). It must
# never silently mask a genuine train/holdout feature-transform mismatch.
# Any single zero-fill call site logs a warning naming the missing columns;
# if the number of missing columns exceeds this threshold, it is treated as
# evidence of a real mismatch and raises instead of silently proceeding.
MAX_SILENT_MISSING_FEATURE_COLS = 3


def _warn_and_check_missing_feature_cols(
    missing_cols: list[str],
    n_rows: int,
    n_expected: int,
    context: str,
) -> None:
    """Logs a warning for zero-filled missing feature columns and raises a
    RuntimeError if the number of missing columns exceeds the tolerated
    threshold, so that real train/holdout feature mismatches surface instead
    of being silently zero-padded.
    """
    if not missing_cols:
        return
    logger.warning(
        "[V5 Pipeline] %s: %d of %d expected feature column(s) missing from "
        "incoming data (%d rows affected); zero-filling: %s",
        context,
        len(missing_cols),
        n_expected,
        n_rows,
        missing_cols,
    )
    if len(missing_cols) > MAX_SILENT_MISSING_FEATURE_COLS:
        raise RuntimeError(
            f"[V5 Pipeline] {context}: {len(missing_cols)} of {n_expected} expected "
            f"feature column(s) are missing from the incoming data "
            f"(threshold MAX_SILENT_MISSING_FEATURE_COLS={MAX_SILENT_MISSING_FEATURE_COLS}). "
            f"This indicates a real train/holdout feature-transform mismatch rather than a "
            f"rare unseen-category edge case. Missing columns: {missing_cols}."
        )

def _criterion_commitment_digest(criterion: Any) -> str:
    """Digest of a criterion mapping, or a stable marker when none was supplied.

    ⛔ ABSENCE IS A VALUE, NOT A MISSING DIGEST. "no criterion was committed" and
    "a criterion was committed" must be distinguishable, or a late arrival into an
    empty slot would look identical to no change at all.
    """
    if criterion is None:
        return "NO_CRITERION_COMMITTED"
    try:
        payload = criterion.to_dict() if hasattr(criterion, "to_dict") else dict(criterion)
    except (TypeError, ValueError):
        return "UNSERIALISABLE_CRITERION"
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


class VixanaPauseEscalationException(Exception):
    """Raised when an escalation trigger pauses the V5 pipeline run."""
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason



class StackedEnsemble:
    """
    Ensemble meta-estimator that blends predictions of multiple fitted base pipelines
    using a multi-seed meta-classifier (e.g. LogisticRegression) or meta-regressor (e.g. Ridge).
    """

    def __init__(
        self,
        candidates: list[dict[str, Any]],
        meta_estimator: Any,
        target_col: str,
        meta_estimators: list[Any] | None = None,
    ) -> None:
        self.candidates = candidates  # list of dicts with "model" and "pipeline"
        self.meta_estimator = meta_estimator
        self.meta_estimators = meta_estimators or [meta_estimator]
        self.target_col = target_col
        self.classes_ = getattr(meta_estimator, "classes_", None)

    def _get_meta_features(self, X: pd.DataFrame) -> np.ndarray:
        meta_features = []
        for c in self.candidates:
            pipeline = c["pipeline"]
            X_feat = X.drop(columns=[self.target_col], errors="ignore").copy()
            control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
            X_feat = X_feat.drop(columns=[col for col in control_cols if col in X_feat.columns], errors="ignore")
            expected = c.get("feature_cols") or list(getattr(pipeline, "feature_names_in_", []))
            # If pipeline was fitted expecting _sample_weight, supply neutral weight
            pipeline_expects_weight = False
            if expected and "_sample_weight" in expected:
                pipeline_expects_weight = True
            elif hasattr(pipeline, "steps") and pipeline.steps:
                for _, s_obj in pipeline.steps:
                    s_feat = getattr(s_obj, "feature_names_in_", None)
                    if s_feat is not None and "_sample_weight" in s_feat:
                        pipeline_expects_weight = True
                        break
                    if hasattr(s_obj, "transformers"):
                        for t in s_obj.transformers:
                            if len(t) > 2 and isinstance(t[2], (list, tuple)) and "_sample_weight" in t[2]:
                                pipeline_expects_weight = True
                                break

            if pipeline_expects_weight:
                X_feat["_sample_weight"] = 1.0

            if expected:
                needed_controls = {col for col in control_cols if col in expected or pipeline_expects_weight}
                expected_clean = [col for col in expected if col not in control_cols or col in needed_controls]
                missing_cols = [col for col in expected_clean if col not in X_feat.columns]
                if missing_cols:
                    _warn_and_check_missing_feature_cols(
                        missing_cols, len(X_feat), len(expected_clean), "StackedEnsemble._get_meta_features"
                    )
                    for col in missing_cols:
                        X_feat[col] = 1.0 if col == "_sample_weight" else 0.0
                X_feat = X_feat[expected_clean]

            if hasattr(pipeline, "predict_proba"):
                probs = pipeline.predict_proba(X_feat)
                if probs.shape[1] == 2:
                    meta_features.append(probs[:, 1].reshape(-1, 1))
                else:
                    meta_features.append(probs)
            else:
                meta_features.append(pipeline.predict(X_feat).reshape(-1, 1))
        return np.hstack(meta_features)

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        meta_X = self._get_meta_features(X)
        if len(self.meta_estimators) > 1 and hasattr(self.meta_estimators[0], "predict_proba"):
            probs = np.mean([est.predict_proba(meta_X) for est in self.meta_estimators], axis=0)
            return np.argmax(probs, axis=1)
        return self.meta_estimator.predict(meta_X)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        meta_X = self._get_meta_features(X)
        if len(self.meta_estimators) > 1 and hasattr(self.meta_estimators[0], "predict_proba"):
            return np.mean([est.predict_proba(meta_X) for est in self.meta_estimators], axis=0)
        if hasattr(self.meta_estimator, "predict_proba"):
            return self.meta_estimator.predict_proba(meta_X)
        raise AttributeError("Meta-estimator does not support predict_proba")


def _compute_column_summary_stats(matrix: np.ndarray, column_identities: list[str]) -> list[dict[str, Any]]:
    stats = []
    if matrix.size == 0 or matrix.ndim < 2 or matrix.shape[1] == 0:
        return stats
    for j in range(matrix.shape[1]):
        col_data = matrix[:, j]
        name = column_identities[j] if j < len(column_identities) else f"col_{j}"
        finite_mask = np.isfinite(col_data)
        if np.any(finite_mask):
            valid = col_data[finite_mask]
            c_mean = float(np.mean(valid))
            c_sd = float(np.std(valid))
            c_min = float(np.min(valid))
            c_max = float(np.max(valid))
        else:
            c_mean, c_sd, c_min, c_max = 0.0, 0.0, 0.0, 0.0
        stats.append({
            "index": j,
            "column": name,
            "mean": c_mean,
            "sd": c_sd,
            "min": c_min,
            "max": c_max,
        })
    return stats


def clamp_regression_predictions(
    y_pred: np.ndarray | pd.Series | list[float],
    y_train: np.ndarray | pd.Series | list[float],
    iqr_multiplier: float = 3.0,
    return_telemetry: bool = False,
) -> np.ndarray | tuple[np.ndarray, dict[str, Any]]:
    """Clamp regression predictions within a training-derived distribution envelope.

    Prevents numerical explosion on extrapolation or ill-conditioned feature interactions.
    Envelope: [min(y_train) - 3*IQR, max(y_train) + 3*IQR].
    Any NaN/Inf values are safely replaced by train mean or median.
    """
    preds = np.asarray(y_pred, dtype=float).copy()
    y_tr = np.asarray(y_train, dtype=float)
    y_tr_finite = y_tr[np.isfinite(y_tr)]

    if len(y_tr_finite) == 0:
        clamped = np.nan_to_num(preds, nan=0.0)
        if return_telemetry:
            return clamped, {
                "clamped_count": int(np.sum(~np.isfinite(preds))),
                "clamped_pct": float(np.mean(~np.isfinite(preds)) * 100.0) if len(preds) > 0 else 0.0,
                "nan_inf_count": int(np.sum(~np.isfinite(preds))),
                "raw_min": float(np.nanmin(preds)) if len(preds) > 0 else None,
                "raw_max": float(np.nanmax(preds)) if len(preds) > 0 else None,
                "lower_bound": None,
                "upper_bound": None,
            }
        return clamped

    q25, q75 = np.percentile(y_tr_finite, [25, 75])
    iqr = q75 - q25
    if iqr <= 1e-9:
        iqr = float(np.std(y_tr_finite))
    if iqr <= 1e-9:
        iqr = max(1.0, abs(float(np.mean(y_tr_finite))) * 0.1)

    lower_bound = float(np.min(y_tr_finite) - iqr_multiplier * iqr)
    upper_bound = float(np.max(y_tr_finite) + iqr_multiplier * iqr)
    fill_val = float(np.mean(y_tr_finite))

    nan_inf_mask = ~np.isfinite(preds)
    out_of_bounds_mask = (preds < lower_bound) | (preds > upper_bound)
    clamped_mask = nan_inf_mask | out_of_bounds_mask
    clamped_count = int(np.sum(clamped_mask))
    total_count = len(preds)
    clamped_pct = float(clamped_count / total_count * 100.0) if total_count > 0 else 0.0

    finite_preds = preds[np.isfinite(preds)]
    raw_min = float(np.min(finite_preds)) if len(finite_preds) > 0 else None
    raw_max = float(np.max(finite_preds)) if len(finite_preds) > 0 else None

    clamped = np.nan_to_num(preds, nan=fill_val, posinf=upper_bound, neginf=lower_bound)
    clamped = np.clip(clamped, lower_bound, upper_bound)

    if return_telemetry:
        telemetry = {
            "clamped_count": clamped_count,
            "clamped_pct": round(clamped_pct, 2),
            "nan_inf_count": int(np.sum(nan_inf_mask)),
            "raw_min": raw_min,
            "raw_max": raw_max,
            "lower_bound": round(lower_bound, 4),
            "upper_bound": round(upper_bound, 4),
        }
        return clamped, telemetry
    return clamped


def _extract_meta_model_coefficients(model: Any) -> tuple[np.ndarray | None, Any | None, Any | None]:
    """Returns (coef, intercept, scaler) if model exposes them."""
    scaler = None
    estimator = model
    if hasattr(model, "named_steps"):
        estimator = model.named_steps.get("estimator", model.steps[-1][1])
        scaler = model.named_steps.get("standardscaler", None)
    elif hasattr(model, "steps"):
        estimator = model.steps[-1][1]
        if len(model.steps) > 1:
            scaler = model.steps[0][1]

    coef = getattr(estimator, "coef_", None)
    intercept = getattr(estimator, "intercept_", None)
    return coef, intercept, scaler


class Layer2PipelineWrapper:
    """
    Inference wrapper for Layer-2 meta-models trained on [X_raw || Layer-1 OOF predictions].
    At inference time on new data X, it:
    1. Evaluates all Layer-1 base candidates on X to obtain candidate predictions.
    2. Encodes/transforms raw features consistently with training data.
    3. Concatenates [X_raw_transformed || Layer-1 predictions] into meta_X.
    4. Evaluates the fitted meta-model on meta_X.
    """

    def __init__(
        self,
        base_candidates: list[dict[str, Any]],
        meta_model: Any,
        raw_feature_cols: list[str],
        cat_mappings: dict[str, dict[Any, int]],
        num_fill_values: dict[str, float],
        target_col: str,
        task_type: str,
        diagnostics_dir: str | Path | None = None,
        column_identities: list[str] | None = None,
        candidate_name: str | None = None,
        save_full_matrices: bool = False,
        max_matrix_bytes: int = 5 * 1024 * 1024,
    ) -> None:
        self.base_candidates = base_candidates
        self.meta_model = meta_model
        self.raw_feature_cols = raw_feature_cols
        self.cat_mappings = cat_mappings
        self.num_fill_values = num_fill_values
        self.target_col = target_col
        self.task_type = task_type
        self.classes_ = getattr(meta_model, "classes_", None)
        if hasattr(meta_model, "predict_proba") and task_type != "regression":
            self.predict_proba = self._predict_proba
        self.diagnostics_dir = Path(diagnostics_dir) if diagnostics_dir else None
        self.column_identities = column_identities
        self.candidate_name = candidate_name
        self.save_full_matrices = save_full_matrices
        self.max_matrix_bytes = max_matrix_bytes
        self._record_holdout_diagnostics = False
        self._holdout_row_ids: list[Any] | None = None
        self._holdout_diagnostics_saved = False

    def enable_holdout_diagnostics(
        self,
        diagnostics_dir: str | Path | None = None,
        row_ids: list[Any] | None = None,
    ) -> None:
        """Arm holdout diagnostic recording for the next holdout inference call."""
        if diagnostics_dir:
            self.diagnostics_dir = Path(diagnostics_dir)
        if row_ids is not None:
            self._holdout_row_ids = list(row_ids)
        self._record_holdout_diagnostics = True
        self._holdout_diagnostics_saved = False

    def _save_inference_diagnostics(
        self,
        meta_X: np.ndarray,
        X: pd.DataFrame,
        column_identities: list[str] | None = None,
    ) -> None:
        diag_dir = getattr(self, "diagnostics_dir", None)
        if not diag_dir:
            return
        try:
            diag_dir = Path(diag_dir)
            diag_dir.mkdir(parents=True, exist_ok=True)

            col_ids = column_identities or self.column_identities or [f"col_{i}" for i in range(meta_X.shape[1])]

            if self._holdout_row_ids is not None:
                row_ids = [str(r) for r in self._holdout_row_ids]
            elif "_row_id" in X.columns:
                row_ids = [str(r) for r in X["_row_id"]]
            else:
                row_ids = [str(i) for i in X.index]

            (diag_dir / "holdout_inference_column_identities.json").write_text(
                json.dumps(col_ids, indent=2), encoding="utf-8"
            )
            (diag_dir / "holdout_inference_row_ids.json").write_text(
                json.dumps(row_ids, indent=2), encoding="utf-8"
            )

            stats = _compute_column_summary_stats(meta_X, col_ids)
            (diag_dir / "holdout_inference_summary_stats.json").write_text(
                json.dumps(stats, indent=2), encoding="utf-8"
            )

            if meta_X.nbytes <= getattr(self, "max_matrix_bytes", 5 * 1024 * 1024) or getattr(self, "save_full_matrices", False):
                np.save(diag_dir / "holdout_inference_meta_X.npy", meta_X)
            else:
                logger.info(
                    "[Layer2 Diagnostics] Holdout inference meta_X size %d bytes exceeds threshold; full matrix omitted.",
                    meta_X.nbytes,
                )

            self._record_holdout_diagnostics = False
            self._holdout_diagnostics_saved = True
            logger.info("[Layer2 Diagnostics] Saved holdout inference diagnostics to %s (shape %s)", diag_dir, meta_X.shape)
        except Exception as exc:
            logger.warning("[Layer2 Diagnostics] Failed to save holdout inference diagnostics: %s", exc)

    def _get_meta_features(self, X: pd.DataFrame) -> np.ndarray:
        n_rows = len(X)
        raw_transformed = []
        for col in self.raw_feature_cols:
            if col in self.cat_mappings:
                mapping = self.cat_mappings[col]
                s = X[col].map(mapping) if col in X.columns else pd.Series([-1] * n_rows, index=X.index)
                raw_transformed.append(s.fillna(-1).to_numpy(dtype=float).reshape(-1, 1))
            else:
                fill_val = self.num_fill_values.get(col, 0.0)
                if col in X.columns:
                    s = pd.to_numeric(X[col], errors="coerce").fillna(fill_val)
                else:
                    s = pd.Series([fill_val] * n_rows, index=X.index)
                raw_transformed.append(s.to_numpy(dtype=float).reshape(-1, 1))

        raw_arr = np.hstack(raw_transformed) if raw_transformed else np.empty((n_rows, 0))
        raw_names = [f"raw:{col}" for col in self.raw_feature_cols]

        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", self.target_col}
        cand_preds = []
        cand_base_names = []
        for c_idx, c in enumerate(self.base_candidates):
            c_name = str(c.get("model", "candidate"))
            c_uid = c.get("_layer2_uid") or f"{c_name}_{c_idx}"
            cand_pipe = c["pipeline"]
            X_cand = X.drop(columns=[col for col in control_cols if col in X.columns], errors="ignore").copy()
            expected = c.get("feature_cols") or list(getattr(cand_pipe, "feature_names_in_", []))
            if not expected and hasattr(cand_pipe, "steps") and cand_pipe.steps:
                first_step = cand_pipe.steps[0][1]
                if hasattr(first_step, "feature_names_in_"):
                    expected = list(first_step.feature_names_in_)

            # If cand_pipe was fitted expecting _sample_weight, supply neutral weight
            pipeline_expects_weight = False
            if expected and "_sample_weight" in expected:
                pipeline_expects_weight = True
            elif hasattr(cand_pipe, "steps") and cand_pipe.steps:
                for _, s_obj in cand_pipe.steps:
                    s_feat = getattr(s_obj, "feature_names_in_", None)
                    if s_feat is not None and "_sample_weight" in s_feat:
                        pipeline_expects_weight = True
                        break
                    if hasattr(s_obj, "transformers"):
                        for t in s_obj.transformers:
                            if len(t) > 2 and isinstance(t[2], (list, tuple)) and "_sample_weight" in t[2]:
                                pipeline_expects_weight = True
                                break

            if pipeline_expects_weight:
                X_cand["_sample_weight"] = 1.0

            if expected:
                needed_controls = {col for col in control_cols if col in expected or pipeline_expects_weight}
                expected_clean = [col for col in expected if col not in control_cols or col in needed_controls]
                missing_cols = [col for col in expected_clean if col not in X_cand.columns]
                if missing_cols:
                    _warn_and_check_missing_feature_cols(
                        missing_cols, len(X_cand), len(expected_clean), "Layer2PipelineWrapper._get_meta_features"
                    )
                    for col in missing_cols:
                        X_cand[col] = 1.0 if col == "_sample_weight" else 0.0
                X_cand = X_cand[expected_clean]

            expects_class_probs = False
            expects_scalar_pred = False
            if self.column_identities:
                expects_class_probs = any(
                    ident.startswith(f"base_prob:{c_uid}_class_")
                    or ident.startswith(f"base_prob:{c_name}_class_")
                    for ident in self.column_identities
                )
                expects_scalar_pred = (
                    f"base_prob:{c_uid}" in self.column_identities
                    or f"base_prob:{c_name}" in self.column_identities
                )

            if hasattr(cand_pipe, "predict_proba") and self.task_type != "regression" and not expects_scalar_pred:
                probs = cand_pipe.predict_proba(X_cand)
                if probs.shape[1] == 2 and not expects_class_probs:
                    cand_preds.append(probs[:, 1].reshape(-1, 1))
                    cand_base_names.append(f"base_prob:{c_uid}")
                else:
                    cand_preds.append(probs)
                    for col_idx in range(probs.shape[1]):
                        cand_base_names.append(f"base_prob:{c_uid}_class_{col_idx}")
            else:
                p = cand_pipe.predict(X_cand)
                cand_preds.append(np.asarray(p, dtype=float).reshape(-1, 1))
                cand_base_names.append(f"base_prob:{c_uid}")

        base_arr = np.hstack(cand_preds) if cand_preds else np.empty((n_rows, 0))
        base_names = list(cand_base_names)
        logit_names = []
        if base_arr.shape[1] > 0 and self.task_type != "regression":
            eps = 1e-4
            clipped = np.clip(base_arr, eps, 1.0 - eps)
            logit_arr = np.log(clipped / (1.0 - clipped))
            base_arr = np.hstack([base_arr, logit_arr])
            logit_names = [f"logit:{b}" for b in base_names]

        if raw_arr.shape[1] > 0 and base_arr.shape[1] > 0:
            meta_X = np.hstack([raw_arr, base_arr])
            column_identities = raw_names + base_names + logit_names
        elif base_arr.shape[1] > 0:
            meta_X = base_arr
            column_identities = base_names + logit_names
        else:
            meta_X = raw_arr
            column_identities = raw_names

        if self.column_identities:
            if column_identities != self.column_identities:
                meta_dict: dict[str, np.ndarray] = {}
                for idx, col in enumerate(column_identities):
                    if col not in meta_dict:
                        meta_dict[col] = meta_X[:, idx]
                aligned_cols = []
                for col in self.column_identities:
                    if col in meta_dict:
                        aligned_cols.append(meta_dict[col].reshape(-1, 1))
                    else:
                        aligned_cols.append(np.zeros((n_rows, 1), dtype=float))
                meta_X = np.hstack(aligned_cols) if aligned_cols else np.empty((n_rows, 0))
            column_identities = list(self.column_identities)

        if getattr(self, "_record_holdout_diagnostics", False) and not getattr(self, "_holdout_diagnostics_saved", False):
            self._save_inference_diagnostics(meta_X, X, column_identities)

        return meta_X

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        meta_X = self._get_meta_features(X)
        return self.meta_model.predict(meta_X)

    def _predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        meta_X = self._get_meta_features(X)
        return self.meta_model.predict_proba(meta_X)


class V5Pipeline:
    """Experiment-driven ML pipeline with real S1↔S2↔S3 hypothesis loops."""

    def __init__(
        self,
        brain: OllamaBrain,
        run_dir: str,
        target_metric: float = 0.90,
        config: dict[str, Any] | None = None,
        run_state_machine: RunStateMachine | None = None,
    ) -> None:
        self.brain = brain
        self.run_dir = run_dir
        self.target_metric = float(target_metric / 100.0) if target_metric > 1.0 else float(target_metric)
        self.ledger = HypothesisLedger(run_dir)
        from backend.brain.v5.agent_gateway import AgentGateway
        from backend.brain.v5.real_workflow_supervisor import RealWorkflowSupervisor
        from backend.brain.v5.research_broker import ResearchBroker
        self.agent_gateway = AgentGateway()
        self.real_supervisor = RealWorkflowSupervisor(target_metric=self.target_metric, gateway=self.agent_gateway)
        self.research_broker = ResearchBroker()
        self.supervisor = GodSupervisor(llm_client=brain, max_s1_s2_loops=3)
        self.stage1 = Stage1DataCouncil(brain, self.ledger, run_dir)
        self.stage2 = Stage2ModelCouncil(brain, self.ledger, self.supervisor, run_dir)
        self.stage3 = Stage3AdvancedLab(brain, self.ledger, self.supervisor, run_dir)

        # Iterative Browser Feature Research orchestrator — runs up to max_rounds
        # browser research cycles before each Stage 2 / Stage 3 entry.
        from backend.brain.v5.cloud_research_agent import CloudResearchAgent
        from backend.brain.v5.iterative_feature_research import IterativeFeatureResearchOrchestrator
        self._cloud_research_agent = CloudResearchAgent(brain, cloud_enabled=False)
        self._iterative_research = IterativeFeatureResearchOrchestrator(
            research_agent=self._cloud_research_agent,
            supervisor=self.supervisor,
            ledger=self.ledger,
            run_dir=run_dir,
            max_rounds=3,
            gain_threshold=0.015,
        )

        self.feasibility_warning = False
        self.fold_mapping = {}
        self.n_folds = 5
        self.partition_commitment: dict[str, dict[str, Any]] = {}
        self.last_finalist_result: dict[str, Any] | None = None
        self.best_result: dict[str, Any] | None = None
        self._stacked_result: dict[str, Any] | None = None
        self._l2_capture_context: str | None = None

        from backend.brain.v5.base_agent import validate_context_budget
        brain_ctx = getattr(brain, "num_ctx", None) or getattr(brain, "num_ctx_tokens", None)
        if brain_ctx is not None:
            validate_context_budget(brain_ctx)


        from backend.brain.v5.feature_flags import GLOBAL_FEATURE_FLAGS
        default_cfg = {
            "stage4_enabled": GLOBAL_FEATURE_FLAGS.stage4_code_lab_enabled,
            "iterative_browser_research_enabled": GLOBAL_FEATURE_FLAGS.iterative_browser_research_enabled,
            "stage3_lazy_escalation_enabled": GLOBAL_FEATURE_FLAGS.stage3_lazy_escalation_enabled,
        }
        self.config = {**default_cfg, **(config or {})}
        self.deadline_ts: float | None = None
        if self.config.get("deadline_ts") is not None:
            self.deadline_ts = float(self.config["deadline_ts"])
        elif self.config.get("time_budget_sec") is not None:
            self.deadline_ts = time.time() + float(self.config["time_budget_sec"])
        self._run_state_machine = run_state_machine or RunStateMachine(run_dir=self.run_dir)
        terminal_ledger_path = self.config.get(
            "terminal_eval_ledger_path",
            str(Path(self.run_dir) / "terminal_eval_ledger.json"),
        )
        self.terminal_eval_ledger = TerminalEvalLedger(terminal_ledger_path)

    @property
    def run_state_machine(self) -> RunStateMachine:
        """Return a state machine even for compatibility test instances built via __new__."""
        machine = getattr(self, "_run_state_machine", None)
        if machine is None:
            run_dir = getattr(self, "run_dir", None)
            if not run_dir:
                run_dir = tempfile.mkdtemp(prefix="vixana-v5-run-state-")
            machine = RunStateMachine(run_dir=run_dir)
            self._run_state_machine = machine
        return machine

    def _validate_confirmation_signing_configuration(self) -> None:
        """Fail before pipeline work when mandatory confirmation evidence cannot be signed."""
        missing = [
            name
            for name in (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV)
            if not os.environ.get(name)
        ]
        if missing:
            raise SigningConfigurationError(
                "CONFIRMATION_SIGNING_CONFIGURATION_REQUIRED",
                "Mandatory confirmation failure evidence requires "
                f"{KEY_PATH_ENV} and {TRUSTED_KEYS_PATH_ENV} to be configured before pipeline execution.",
            )

    def _raise_resume_without_confirmation_partition(self) -> None:
        """Persist that confirmation was not performed, then reject the resume."""
        evidence = {
            "confirmation_status": "NOT_PERFORMED",
            "reason_code": ResumeUnsupportedUnderConfirmationError.reason_code,
            "reason": "The governed confirmation partition is unavailable on resume.",
        }
        self.confirmation_status = evidence["confirmation_status"]
        try:
            output = Path(self.run_dir) / "confirmation_not_performed.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("[V5] Failed to persist resume confirmation status: %s", exc)
        raise ResumeUnsupportedUnderConfirmationError()

    def run(self, df_raw: pd.DataFrame, target_col: str) -> dict[str, Any]:
        """Main entry point. Runs the complete S1↔S2↔S3 loop."""
        self._validate_confirmation_signing_configuration()
        dataset_name = getattr(df_raw, "name", "v5_dataset")
        self.intake_report = validate_target(df_raw, target_col)
        df_raw = self.intake_report.frame

        # Determine dataset properties for cross-run memory
        self.dataset_name = dataset_name
        self.task_type = self.config.get("task_type") or (
            "regression" if df_raw[target_col].nunique() > 20 else "binary" if df_raw[target_col].nunique() == 2 else "multiclass"
        )
        self.label_encoder = None
        if self.task_type in ("binary", "multiclass"):
            target_s = df_raw[target_col]
            if not pd.api.types.is_numeric_dtype(target_s) or not set(target_s.unique()).issubset(set(range(target_s.nunique()))):
                from sklearn.preprocessing import LabelEncoder
                le = LabelEncoder()
                df_raw = df_raw.copy()
                df_raw[target_col] = le.fit_transform(target_s)
                self.label_encoder = le
                logger.info(
                    "[V5 Intake] Encoded target '%s' with %d classes: %s",
                    target_col, len(le.classes_), list(le.classes_)[:5]
                )
        self.rows = len(df_raw)
        self.cols = len(df_raw.columns) - 1
        
        # imbalance ratio
        vc = df_raw[target_col].value_counts()
        self.class_ratio = float(vc.max() / vc.min()) if len(vc) > 1 else 1.0
        
        # missing ratio
        self.missing_ratio = float(df_raw.isnull().mean().mean())
        
        # numeric and categorical counts
        self.num_numeric = sum(1 for col in df_raw.columns if col != target_col and pd.api.types.is_numeric_dtype(df_raw[col]))
        self.num_categorical = sum(1 for col in df_raw.columns if col != target_col and not pd.api.types.is_numeric_dtype(df_raw[col]))

        # An explicit production entry point for Step 4 custody.  It is opt-in
        # because the default V5 pipeline still does not create a three-way
        # split; callers that already hold registered partitions may obtain the
        # authorization/reservation here without making downstream stages depend
        # on it yet.
        custody_request = self.config.get("custody_protected_reservation")
        if custody_request is not None:
            if not isinstance(custody_request, dict):
                raise ValueError("custody_protected_reservation must be a mapping")
            try:
                authorization_kwargs = dict(custody_request["authorization"])
                event_type = custody_request["event_type"]
                partition = custody_request["partition"]
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    "custody_protected_reservation requires authorization, event_type, and partition"
                ) from exc
            authorization = CustodyBoundary.issue_study_authorization(**authorization_kwargs)
            self.protected_partition_reservation = CustodyBoundary.reserve_partition(
                authorization,
                event_type=event_type,
                partition=partition,
            )
            logger.info(
                "[V5 Custody] Reserved protected %s partition for study %s.",
                event_type,
                authorization.study_digest,
            )

        if self.run_state_machine.state != RunState.S_SEARCH:
            self.run_state_machine.transition(
                RunState.S_SEARCH,
                reason="Intake validation and partition setup completed",
            )

        current_hypothesis: DataHypothesis | None = self.ledger.latest()
        best_result: dict[str, Any] | None = None
        start_loop = 1
        
        if current_hypothesis and current_hypothesis.created_by.startswith("human_resume_iter"):
            try:
                start_loop = int(current_hypothesis.created_by.replace("human_resume_iter", ""))
                logger.info("[V5 Resume] Resuming pipeline execution at S1-S2 loop %d", start_loop)
            except Exception:
                pass
                
        # Default runs must always reconstruct the governed three-way split
        # before accepting rows for nested CV.  Legacy explicit-holdout runs
        # retain their existing fold-resume behavior below.
        use_three_way_split = self.config.get("disable_internal_holdout", True)
        if not use_three_way_split and start_loop > 1:
            failures = self.ledger.all_failures()
            if failures:
                best_fail = max(failures, key=lambda f: f.get("score", 0.0))
                best_result = {
                    "val_score": best_fail.get("score", 0.0),
                    "model": best_fail.get("model", "unknown"),
                }
                logger.info("[V5 Resume] Restored best result so far: model=%s, score=%.4f", 
                            best_result["model"], best_result["val_score"])

        # 1. Row tracking setup
        df_raw = df_raw.copy()
        df_raw["_row_id"] = [f"real_{i}" for i in range(len(df_raw))]
        df_raw["_exclude_from_oof"] = False
        df_confirmation: pd.DataFrame | None = None

        # Try to load existing fold assignments if resuming
        fold_assignments_file = Path(self.run_dir) / "fold_assignments.json"
        loaded_folds = False
        if start_loop > 1:
            if not fold_assignments_file.exists():
                raise RuntimeError(
                    f"[V5 Resume] Critical Alignment Error: Fold assignments file does not exist "
                    f"at '{fold_assignments_file}'. Resuming is aborted to prevent out-of-fold leakage."
                )
            try:
                fold_mapping = json.loads(fold_assignments_file.read_text(encoding="utf-8"))
                self.fold_mapping = fold_mapping
                self.n_folds = len(set(fold_mapping.values()))
                
                df_train = df_raw[df_raw["_row_id"].isin(fold_mapping.keys())].copy()
                df_holdout = df_raw[~df_raw["_row_id"].isin(fold_mapping.keys())].copy()
                loaded_folds = True
                
                # Deduce task type
                y = df_raw[target_col]
                task_type = self.task_type
                logger.info("[V5 Resume] Reused existing fold assignments. train_shape=%s, holdout_shape=%s", df_train.shape, df_holdout.shape)
            except Exception as e:
                raise RuntimeError(
                    f"[V5 Resume] Critical Alignment Error: Failed to load fold assignments from '{fold_assignments_file}': {e}. "
                    f"Resuming is aborted to prevent out-of-fold leakage."
                )
        elif not use_three_way_split and fold_assignments_file.exists():
            try:
                fold_mapping = json.loads(fold_assignments_file.read_text(encoding="utf-8"))
                raw_ids = set(df_raw["_row_id"])
                # Only reuse if mapping keys match current raw_ids and holdout is non-empty
                if set(fold_mapping.keys()).issubset(raw_ids) and len(fold_mapping) < len(df_raw):
                    self.fold_mapping = fold_mapping
                    self.n_folds = len(set(fold_mapping.values()))
                    
                    df_train = df_raw[df_raw["_row_id"].isin(fold_mapping.keys())].copy()
                    df_holdout = df_raw[~df_raw["_row_id"].isin(fold_mapping.keys())].copy()
                    if len(df_holdout) > 0:
                        loaded_folds = True
                        # Deduce task type
                        y = df_raw[target_col]
                        task_type = self.task_type
                        logger.info("[V5 Resume] Reused existing valid fold assignments. train_shape=%s, holdout_shape=%s", df_train.shape, df_holdout.shape)
            except Exception as e:
                logger.warning("[V5] Failed to load pre-existing fold_assignments.json: %s. Re-deriving splits.", e)

        if not loaded_folds:
            # 2. The production default is a governed three-way split.  Only its
            # search partition may enter nested CV; confirmation and terminal
            # partitions remain outside every development-stage call below.
            y = df_raw[target_col]
            task_type = self.task_type

            if use_three_way_split:
                three_way_split = generate_three_way_split(
                    df_raw,
                    target_col=target_col,
                    seed=self.config.get("seed", 42) or 42,
                    task_type=task_type,
                )
                df_train = three_way_split.search_df.copy()
                df_confirmation = three_way_split.confirmation_df.copy()
                df_holdout = three_way_split.holdout_df.copy()
                self.partition_commitment = {
                    "search": {
                        "row_count": len(df_train),
                        "content_digest": _dataset_content_digest(df_train),
                    },
                    "confirmation": {
                        "row_count": len(df_confirmation),
                        "content_digest": _dataset_content_digest(df_confirmation),
                    },
                    "terminal": {
                        "row_count": len(df_holdout),
                        "content_digest": _dataset_content_digest(df_holdout),
                    },
                }
                self.rows = len(df_train)
                logger.info(
                    "[V5 Development Data] Three-way split: search=%d, confirmation=%d, terminal=%d; nested CV receives search only.",
                    len(df_train),
                    len(df_confirmation),
                    len(df_holdout),
                )
            else:
                seed_val = self.config.get("seed", 42) or 42
                if task_type == "regression":
                    bins = pd.qcut(y, q=5, labels=False, duplicates="drop")
                    df_train, df_holdout = CustodyBoundary.train_test_split(df_raw, test_size=0.20, random_state=seed_val, stratify=bins)
                else:
                    min_class = y.value_counts().min()
                    if min_class >= 2:
                        df_train, df_holdout = CustodyBoundary.train_test_split(df_raw, test_size=0.20, random_state=seed_val, stratify=y)
                    else:
                        df_train, df_holdout = CustodyBoundary.train_test_split(df_raw, test_size=0.20, random_state=seed_val)
                df_train = df_train.copy()
                df_holdout = df_holdout.copy()
                logger.info("[V5] Carved holdout set: train_shape=%s, holdout_shape=%s", df_train.shape, df_holdout.shape)


            # 3. Dynamic CV configuration on df_train
            y_train = df_train[target_col]
            if task_type == "regression":
                k = 5
                # stratify continuous target by binning
                bins = pd.qcut(y_train, q=min(k, 5), labels=False, duplicates="drop")
                skf = StratifiedKFold(n_splits=k, shuffle=True, random_state=42)
                splits = list(skf.split(df_train, bins))
            else:
                min_class_samples = y_train.value_counts().min()
                if min_class_samples >= 25:
                    k = 5
                elif min_class_samples >= 10:
                    k = 3
                else:
                    k = 2
                skf = StratifiedKFold(n_splits=k, shuffle=True, random_state=42)
                splits = list(skf.split(df_train, y_train))

            fold_mapping = {}
            for fold_idx, (_, val_idx) in enumerate(splits):
                for idx in val_idx:
                    row_id = df_train.iloc[idx]["_row_id"]
                    fold_mapping[row_id] = fold_idx

            self.fold_mapping = fold_mapping
            self.n_folds = k

            # Persist fold assignments
            out_dir = Path(self.run_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "fold_assignments.json").write_text(json.dumps(fold_mapping, indent=2), encoding="utf-8")
            logger.info("[V5] Dynamic CV: determined %d folds and persisted fold_assignments.json", k)

        if loaded_folds:
            fold_mapping = self.fold_mapping
            k = self.n_folds

        if start_loop > 1 and df_confirmation is None:
            self._raise_resume_without_confirmation_partition()

        self.df_train = df_train.copy()
        self.y_train = df_train[target_col].values

        # Freeze the evaluation contract before any Stage 1/2 agent can make a
        # modelling decision.  The holdout itself is intentionally absent from
        # all development calls below.
        crit_cfg = self.config.get("confirmation_criterion")
        crit_metric = (
            crit_cfg.get("metric_id")
            if isinstance(crit_cfg, dict)
            else getattr(crit_cfg, "metric_id", None)
        )
        primary_override = self.config.get("primary_metric") or crit_metric
        metric_policy = MetricPolicy.for_target(
            df_train[target_col], task_type, primary_override=primary_override
        )
        self.metric_policy = metric_policy
        primary_metric = metric_policy.primary
        manifest = build_manifest(
            run_id=Path(self.run_dir).name,
            dataset=df_raw,
            target_name=target_col,
            task_type=task_type,
            train_row_ids=df_train["_row_id"].tolist(),
            fold_assignments=fold_mapping,
            primary_metric=primary_metric,
            dev_provenance_hash=hashlib.sha256(
                json.dumps(sorted(df_train["_row_id"].tolist())).encode("utf-8")
            ).hexdigest(),
            recipe={
                "pipeline": "v5",
                "stage4_enabled": bool(self.config.get("stage4_enabled", False)),
                "hpo_policy": {
                    "enabled": bool(self.config.get("stage2_agentic_hpo_enabled", False)),
                    "seed": int(self.config.get("stage2_hpo_seed", 42)),
                    "max_trials": int(self.config.get("stage2_hpo_max_trials", 40)),
                    "max_seconds": float(self.config.get("stage2_hpo_max_seconds", 600.0)),
                },
                "fidelity_ladder_policy": {
                    "enabled": bool(self.config.get("stage2_fidelity_ladder_enabled", False)),
                    "screening_folds": 3,
                    "eta": 3,
                    "rungs": ["screening", "survivors", "finalists"],
                },
                "bagged_oof_policy": {
                    "enabled": bool(self.config.get("stage2_bagged_oof_enabled", False)),
                    "n_seeds": int(self.config.get("stage2_bagged_oof_n_seeds", 3)),
                },
            },
            confirmation_criterion=self.config.get("confirmation_criterion"),
        )
        self.benchmark_manifest = manifest
        self.benchmark_manifest_path = write_immutable_manifest(self.run_dir, manifest)
        # ⛔ THE COMMITMENT BOUNDARY. Everything above this line is pre-result; the
        # first model fitting is ~90 lines below (S1<->S2 LOOP 1). The criterion the
        # manifest just committed is snapshotted here so a LATE ARRIVAL is REFUSED
        # rather than ignored: the manifest hash makes a swap detectable, but
        # detectable is not enforced -- someone has to think to check it.
        self._committed_criterion_digest = _criterion_commitment_digest(
            self.config.get("confirmation_criterion")
        )
        self.stage2.benchmark_manifest_id = manifest["manifest_id"]
        # metric_policy is already established above alongside manifest commitment
        phase0_gates = (
            Path(self.run_dir) / "phase0_gate.json",
            Path(__file__).resolve().parents[2] / "qa" / "phase0_gate.json",
        )
        phase0_permitted = False
        for phase0_gate in phase0_gates:
            if not phase0_gate.exists():
                continue
            try:
                gate_payload = json.loads(phase0_gate.read_text(encoding="utf-8"))
                phase0_permitted = gate_payload.get("status") in {"pass", "blocked"} and bool(gate_payload.get("allow_stage2_agentic_hpo", True))
                if phase0_permitted:
                    break
            except Exception:
                continue
        requested_hpo = bool(self.config.get("stage2_agentic_hpo_enabled", False))
        self.stage2.configure_hpo(
            enabled=requested_hpo and phase0_permitted,
            metric_policy=metric_policy,
            execution_config=HPOExecutionConfig(
                max_trials=int(self.config.get("stage2_hpo_max_trials", 40)),
                max_seconds=float(self.config.get("stage2_hpo_max_seconds", 600.0)),
                min_random_trials=int(self.config.get("stage2_hpo_min_random_trials", 4)),
                per_trial_timeout=float(self.config.get("stage2_hpo_trial_timeout", 120.0)),
                seed=int(self.config.get("stage2_hpo_seed", 42)),
                enabled=requested_hpo and phase0_permitted,
            ),
        )
        self.stage2.configure_fidelity_ladder(
            enabled=bool(self.config.get("stage2_fidelity_ladder_enabled", False))
        )
        self.stage2.configure_bagged_oof(
            enabled=bool(self.config.get("stage2_bagged_oof_enabled", False)),
            n_seeds=int(self.config.get("stage2_bagged_oof_n_seeds", 3)),
        )
        # τ is committed before the first Stage 2 fit.  The optional cap is an
        # explicit run configuration, not a post-result adjustment; derive_budget
        # binds it into the receipt digest together with data shape and task type.
        tau_cap = self.config.get("tau_max_evaluations")
        tau_kwargs: dict[str, int] = {}
        if tau_cap is not None:
            tau_cap = int(tau_cap)
            if tau_cap < 1:
                raise ValueError("tau_max_evaluations must be positive")
            tau_kwargs = {"floor": tau_cap, "cap": tau_cap}
        effective_target = None if self.config.get("benchmark_mode") else self.target_metric
        self.tau_controller = TauController(
            derive_budget(
                n_rows=len(df_train),
                n_features=max(1, len(df_train.columns) - 1),
                task_type=task_type,
                **tau_kwargs,
            ),
            k_folds=k,
            plateau_patience=int(self.config.get("tau_plateau_patience", 5)),
            futility_floor=self.config.get("tau_futility_floor"),
            target=effective_target,
        )
        # A broker is created only after the immutable manifest exists.  It is
        # the sole route from a V5 decision to the isolated browser.
        self.research_broker = ResearchBroker(
            self.run_dir,
            run_id=Path(self.run_dir).name,
            manifest_id=manifest["manifest_id"],
            enabled=bool(self.config.get("browser_research_enabled", True)),
            max_requests=int(self.config.get("browser_research_max_requests", 25)),
            event_callback=self.config.get("browser_research_callback"),
        )


        self.stage1.configure_research(self.research_broker)
        self.stage2.configure_research(self.research_broker)
        self.stage3.configure_research(self.research_broker)

        # ── Evidence-Driven Artifact Persistence Setup ──
        # These append-only artifacts capture every context packet, agent decision,
        # feature proposal, and approval for full audit traceability.
        self._run_dir_path = Path(self.run_dir)
        self._run_dir_path.mkdir(parents=True, exist_ok=True)
        self._agent_decisions_log = self._run_dir_path / "agent_decisions.jsonl"
        self._feature_proposals_log = self._run_dir_path / "feature_proposals.jsonl"
        self._feature_approvals_log = self._run_dir_path / "feature_approvals.jsonl"

        # Pass artifact callbacks to Stage 1 so decisions and proposals are persisted
        self.stage1.set_artifact_callbacks(
            on_decision=self._append_agent_decision,
            on_proposal=self._append_feature_proposal,
        )

        # Run pre-transform baseline feasibility probe
        pre_ceiling = self._run_feasibility_probe(df_train, target_col, task_type, post_transform=False)

        from backend.brain.v5.execution_receipts import ExecutionReceiptStore, ExecutionReceipt, compute_object_hash
        from backend.brain.v5.dataset_fingerprint import profile_dataset
        self.receipt_store = ExecutionReceiptStore(self.run_dir)

        # Development-Only Dataset Fingerprinting (computed ONLY on df_train = 2,085 dev rows)
        dataset_profile = profile_dataset(df_train, target_col)
        self.dataset_profile = dataset_profile
        self.stage2.recommended_models = dataset_profile.recommended_models

        # ── Anchor-First Hypothesis-Driven Research Engine Profiling ──
        from backend.hypotheses.dataset_personality import profile_dataset_personality
        from backend.hypotheses.research_hypothesis_engine import ResearchHypothesisEngine
        from backend.orchestration.research_efficiency_tracker import ResearchEfficiencyTracker

        self.dataset_personality = profile_dataset_personality(
            df_train, target_col, task_type, seed=int(self.config.get("seed", 42) or 42)
        )
        self.hypothesis_engine = ResearchHypothesisEngine(self.dataset_personality)
        self.efficiency_tracker = ResearchEfficiencyTracker(
            task_name=Path(self.run_dir).name, target_metric_name=metric_policy.primary
        )
        self.efficiency_tracker.record_anchor(
            self.dataset_personality.linear_anchor_score, self.dataset_personality.tree_anchor_score
        )

        logger.info(
            "[Vixana Research Engine] Profiled Dataset Personality: n=%d, p=%d, linear_anchor=%.4f, tree_anchor=%.4f, non_linearity_gap=%.4f",
            self.dataset_personality.n_samples, self.dataset_personality.n_features,
            self.dataset_personality.linear_anchor_score, self.dataset_personality.tree_anchor_score,
            self.dataset_personality.non_linearity_gap
        )

        self.receipt_store.record(ExecutionReceipt(
            component_name="DatasetFingerprintEngine",
            stage="stage_1_init",
            executed=True,
            status="success",
            input_hash=compute_object_hash(df_train),
            output_hash=compute_object_hash(dataset_profile.to_dict()),
            reason=f"Profiled {len(df_train)} dev rows. Recommended models: {dataset_profile.recommended_models}",
        ))

        # Restore feasibility warning if resuming
        if start_loop > 1:
            self.feasibility_warning = any(getattr(h, "feasibility_warning", False) for h in self.ledger.hypotheses)
            logger.info("[V5 Resume] Restored feasibility_warning: %s", self.feasibility_warning)

        # Dtype reduction applied once, after custody, CV-fold assignment, dataset
        # fingerprinting, and manifest provenance have all already seen df_train at
        # full precision — only the frame actually handed to Stage 1/2 training is
        # downcast.
        df_train_reduced = reduce_dtypes(df_train)

        best_result = getattr(self, "best_result", None)
        best_s3_result = None
        s2_final_best = None
        s4_result = None

        # ── S1 ↔ S2 LOOP ──
        for loop_num in range(start_loop, 4):
            logger.info("\n[V5] ═══ S1↔S2 LOOP %d ═══", loop_num)

            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                logger.warning(
                    "[V5 Dynamic Budget] Deadline reached before S1<->S2 loop %d (deadline: %.1f, now: %.1f). Gracefully terminating.",
                    loop_num,
                    self.deadline_ts,
                    time.time(),
                )
                all_candidates = [c for c in [best_result, best_s3_result, s2_final_best, s4_result] if c and c.get("pipeline")]
                if not all_candidates:
                    all_candidates = [c for c in [best_result, best_s3_result, s2_final_best, s4_result] if c] or [{}]
                all_best = max(all_candidates, key=lambda r: r.get("val_score", -float("inf")))
                return self._confirm_finalist_and_terminal_audit(
                    all_best or {},
                    "best_found_budget_exhausted",
                    loop_num,
                    df_train,
                    df_confirmation,
                    df_holdout,
                    target_col,
                )

            # Real Workflow Supervisor Work Order & Receipt for Stage 1
            wo_s1 = self.real_supervisor.issue_work_order("stage_1", f"Process development partition for loop {loop_num}", "stage1_canonical")

            # Stage 1: process data (Pass A)
            df_processed, h1 = self.stage1.run(df_train_reduced, target_col, current_hypothesis)
            self.latest_h1_plan = dict(getattr(h1, "data_instructions", {}) or {})

            self.receipt_store.record(ExecutionReceipt(
                component_name="Stage1DataCouncil",
                stage=f"stage_1_loop_{loop_num}",
                executed=True,
                status="success",
                input_hash=compute_object_hash(df_train),
                output_hash=compute_object_hash(df_processed),
                reason=f"WorkOrder {wo_s1.get('order_id')} completed. Feature count: {len(df_processed.columns)}",
            ))


            if loop_num == 1:
                # Run post-transform baseline feasibility probe
                post_ceiling = self._run_feasibility_probe(df_processed, target_col, task_type, post_transform=True)
                self.feasibility_ceiling = max(pre_ceiling, post_ceiling)
                if pre_ceiling <= 0 and post_ceiling <= 0:
                    self.feasibility_warning = True
                    h1.feasibility_warning = True
                    logger.warning(
                        "[V5 Soft Feasibility Ceiling] WARNING: Both pre-transform baseline ceiling (mean+2std=%.4f) "
                        "and post-transform baseline ceiling (mean+2std=%.4f) are below target (%.4f). "
                        "The target metric may be statistically unfeasible for this dataset.",
                        pre_ceiling, post_ceiling, self.target_metric
                    )

            # ── Iterative Browser Feature Research (pre-Stage-2) ──
            # Only runs in the first loop iteration to avoid redundant research.
            # Enriches df_processed with web-discovered features before HPO.
            # Defaults to off under benchmark_mode, matching the pre-Stage-3
            # gate below: live network calls would otherwise make benchmark
            # runs non-reproducible.
            iterative_browser_enabled = self.config.get(
                "iterative_browser_research_enabled",
                not self.config.get("benchmark_mode", False),
            )
            if loop_num == 1 and iterative_browser_enabled:
                logger.info("[V5] Launching Iterative Browser Feature Research (pre-Stage-2, round budget=3).")
                try:
                    ifro_result = self._iterative_research.run(
                        df=df_processed,
                        target_col=target_col,
                        fold_mapping=fold_mapping,
                        trigger_reason="pre_stage2_feature_discovery",
                    )
                    if ifro_result["features_added"]:
                        df_processed = ifro_result["best_df"]
                        logger.info(
                            "[V5] Iterative Browser Research complete: %d rounds, "
                            "best_gain=%+.4f, features_added=%s.",
                            ifro_result["rounds_run"],
                            ifro_result["best_gain"],
                            ifro_result["features_added"],
                        )
                    else:
                        logger.info("[V5] Iterative Browser Research complete: no new features added.")
                except Exception as _ifro_err:
                    logger.warning("[V5] Iterative Browser Research failed (non-fatal): %s", _ifro_err)

            # Real Workflow Supervisor Work Order for Stage 2
            wo_s2 = self.real_supervisor.issue_work_order("stage_2", f"Train model portfolio for loop {loop_num}", "stage2_hpo")

            # Stage 2: train models (Pass B CV HPO) with VRAM Resource Lock
            from backend.brain.v5.model_router import VRAMResourceLock
            vram_lock = VRAMResourceLock()
            with vram_lock.acquire():
                s2_result = self.stage2.run(
                    df_processed, target_col, h1, self.target_metric,
                    fold_assignments=fold_mapping, n_folds=k,
                    tau_controller=self.tau_controller,
                    metric_policy=self.metric_policy,
                    deadline_ts=self.deadline_ts,
                )

            tau_path = Path(self.run_dir) / "tau_report.json"
            tau_path.write_text(
                json.dumps(self.tau_controller.report(), indent=2), encoding="utf-8"
            )


            s2_dict = s2_result or {}
            self.receipt_store.record(ExecutionReceipt(
                component_name="Stage2ModelCouncil",
                stage=f"stage_2_loop_{loop_num}",
                executed=True,
                status="success" if s2_result else "failed",
                input_hash=compute_object_hash(df_processed),
                output_hash=compute_object_hash(s2_dict.get("best", {})),
                reason=f"WorkOrder {wo_s2.get('order_id')} completed. Candidates trained: {len(s2_dict.get('candidates', []))}",
            ))

            # Check if stacking ensemble can be built
            candidates = s2_dict.get("candidates", [])
            try:
                stacked_ensemble = self._attempt_stacking(candidates, df_processed, target_col, task_type)
            except Exception as exc:
                logger.warning("[V5 Stacking] Stacking attempt encountered an error: %s. Proceeding with best single model.", exc, exc_info=True)
                stacked_ensemble = None
            if stacked_ensemble is not None:
                # Replace best result if stacked model is accepted
                self._stacked_result = stacked_ensemble
                best_iter_result = stacked_ensemble
            else:
                best_iter_result = s2_dict.get("best", {})

            # Wire Out-Of-Fold Probability Calibration on final result
            if task_type == "binary" and best_iter_result and "oof_predictions" in best_iter_result:
                try:
                    oof_preds = best_iter_result["oof_predictions"]
                    row_ids = [r_id for r_id in df_processed["_row_id"].values if r_id in oof_preds]
                    if row_ids:
                        row_id_to_y = dict(zip(df_processed["_row_id"], df_processed[target_col]))
                        y_oof = np.array([row_id_to_y[r_id] for r_id in row_ids])
                        raw_probs = np.array([oof_preds[r_id][1] if isinstance(oof_preds[r_id], list) else oof_preds[r_id] for r_id in row_ids])
                        from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector
                        calibrated = VixanaEnsembleSelector.calibrate_probabilities_oof(y_oof, raw_probs)
                        calibrated_oof = {}
                        for r_id, cal_p in zip(row_ids, calibrated):
                            calibrated_oof[r_id] = [1.0 - float(cal_p), float(cal_p)] if isinstance(oof_preds[r_id], list) else float(cal_p)
                        best_iter_result["calibrated_oof_predictions"] = calibrated_oof
                        logger.info("[V5 Pipeline] Applied final OOF probability calibration to best iteration result.")
                except Exception as _cal_err:
                    logger.warning("[V5 Pipeline] OOF probability calibration skipped (non-fatal): %s", _cal_err)

            # Log escalation triggers if any (fully autonomous non-blocking)
            should_pause, pause_reason = self._evaluate_escalation_triggers(loop_num, h1)
            if should_pause:
                logger.info("[V5 Autonomous Deck] Escalation trigger noted: %s. Handing control to GodSupervisor.", pause_reason)

            if best_result is None or best_iter_result.get("val_score", 0) > best_result.get("val_score", 0):
                best_result = best_iter_result

            # Stage 5 Development Mismatch & Target Leakage Audit Engine
            from backend.brain.v5.stage5_mismatch_audit import Stage5MismatchAuditor, AuditMode
            s5_auditor = Stage5MismatchAuditor(mode=AuditMode.DEVELOPMENT_MISMATCH)
            s5_report = s5_auditor.run(
                train_df=df_train,
                val_df=df_processed,
                target_col=target_col,
                evidence=best_iter_result,
            )
            s5_report_file = Path(self.run_dir) / "stage5_mismatch_audit_report.json"
            try:
                s5_report_file.write_text(json.dumps(s5_report, indent=2), encoding="utf-8")
                logger.info("[V5 Pipeline] Stage 5 audit report saved: outcome=%s", s5_report.get("gate_outcome"))
            except Exception as e:
                logger.warning("[V5 Pipeline] Failed to save Stage 5 audit report: %s", e)

            # Stage 6 Empirical Ceiling & Feasibility Audit Engine
            try:
                from backend.brain.v5.stage6_ceiling_audit import Stage6CeilingAuditor
                s6_auditor = Stage6CeilingAuditor()
                s6_report = s6_auditor.run(
                    df=df_processed,
                    target_col=target_col,
                    cv_score=best_iter_result.get("val_score", 0.0),
                    target_metric=self.target_metric,
                )
                s6_report_file = Path(self.run_dir) / "stage6_ceiling_audit_report.json"
                s6_report_file.write_text(json.dumps(s6_report, indent=2), encoding="utf-8")
                logger.info("[V5 Pipeline] Stage 6 audit report saved: class=%s, band=%s", s6_report.get("feasibility_classification"), s6_report.get("feasibility_band"))
            except Exception as e:
                logger.warning("[V5 Pipeline] Failed to run/save Stage 6 audit: %s", e)


            # Supervisor decides
            tau_verdict = s2_result.get("tau_verdict") or {}
            tau_outcome = tau_verdict.get("outcome")
            if tau_outcome == "STUDY_INCONCLUSIVE_INTRACTABLE":
                raise RuntimeError(
                    "Stage 2 is intractable: τ spent its budget without an admissible score; "
                    "see tau_report.json"
                )
            if tau_outcome in {
                "TARGET_REACHED",
                "RESOURCE_BUDGET_EXHAUSTED",
                "FUTILITY",
                "CEILING_REACHED",
            }:
                if not best_result or best_result.get("val_score") is None:
                    raise RuntimeError(
                        f"τ returned {tau_outcome} without a scoreable candidate; see tau_report.json"
                    )
                return self._confirm_finalist_and_terminal_audit(
                    best_result,
                    f"tau_{tau_outcome.lower()}",
                    loop_num,
                    df_train,
                    df_confirmation,
                    df_holdout,
                    target_col,
                )
            if tau_outcome == "PLATEAU_STOP":
                logger.info("[V5 τ] Stage 2 plateaued; escalating to Stage 3.")
                break
            best_score = best_result.get("val_score", 0) if best_result else 0
            decision = self.supervisor.evaluate(
                iteration=loop_num,
                best_score=best_score,
                target=self.target_metric,
                ledger=self.ledger,
                feasibility_warning=self.feasibility_warning,
                feasibility_ceiling=getattr(self, "feasibility_ceiling", None),
            )
            logger.info("[V5] Supervisor: %s — %s", decision["action"], decision["reason"])

            if decision["action"] == "accept_best":
                return self._confirm_finalist_and_terminal_audit(
                    best_result or {},
                    "stage2_best_found",
                    loop_num,
                    df_train,
                    df_confirmation,
                    df_holdout,
                    target_col,
                )
            if decision["action"] == "escalate_s3":
                if not self.config.get("stage3_enabled", True):
                    return self._confirm_finalist_and_terminal_audit(
                        best_result or {},
                        "stage2_best_found",
                        loop_num,
                        df_train,
                        df_confirmation,
                        df_holdout,
                        target_col,
                    )
                break

            if self.config.get("benchmark_mode"):
                return self._confirm_finalist_and_terminal_audit(
                    best_result or {},
                    "stage2_best_found",
                    loop_num,
                    df_train,
                    df_confirmation,
                    df_holdout,
                    target_col,
                )

            # Loop back: H2 becomes incoming hypothesis for Stage 1
            current_hypothesis = s2_dict.get("hypothesis_for_s1")
            logger.info("[V5] Loop %d: best=%.4f, looping back to S1", loop_num, best_score)

        # ── STAGE 3 ESCALATION ──
        if self.deadline_ts is not None and time.time() >= self.deadline_ts:
            logger.warning("[V5 Dynamic Budget] Deadline reached before Stage 3 escalation. Terminating fold gracefully.")
            all_candidates = [c for c in [best_result, best_s3_result, s2_final_best, s4_result] if c and c.get("pipeline")]
            if not all_candidates:
                all_candidates = [c for c in [best_result, best_s3_result, s2_final_best, s4_result] if c] or [{}]
            all_best = max(all_candidates, key=lambda r: r.get("val_score", -float("inf")))
            return self._confirm_finalist_and_terminal_audit(
                all_best or {},
                "best_found_budget_exhausted",
                0,
                df_train,
                df_confirmation,
                df_holdout,
                target_col,
            )

        logger.info("\n[V5] ═══ LAZY ESCALATION TO STAGE 3 ═══")
        combined_hypo = self._combine_hypotheses()
        # Stage 3 remains dormant until escalate_stage3 is emitted.
        s3_df = df_processed.copy()

        # ── Iterative Browser Feature Research (pre-Stage-3, advanced round) ──
        # Fires once before Stage 3 to discover advanced/non-linear features.
        # Uses a fresh orchestrator so round history is independent of pre-S2 rounds.
        iterative_browser_enabled = self.config.get(
            "iterative_browser_research_enabled",
            not self.config.get("benchmark_mode", False),
        )
        if iterative_browser_enabled:
            logger.info("[V5] Launching Iterative Browser Feature Research (pre-Stage-3, advanced).")
            try:
                from backend.brain.v5.iterative_feature_research import IterativeFeatureResearchOrchestrator
                ifro_s3 = IterativeFeatureResearchOrchestrator(
                    research_agent=self._cloud_research_agent,
                    supervisor=self.supervisor,
                    ledger=self.ledger,
                    run_dir=self.run_dir,
                    max_rounds=2,           # 2 rounds dedicated to Stage 3 (advanced queries only)
                    gain_threshold=0.015,
                )
                # Override round strategies to start from advanced mode
                from backend.brain.v5.cloud_research_agent import CloudResearchAgent
                ifro_s3_result = ifro_s3.run(
                    df=s3_df,
                    target_col=target_col,
                    fold_mapping=fold_mapping,
                    trigger_reason="pre_stage3_advanced_feature_discovery",
                )
                if ifro_s3_result["features_added"]:
                    s3_df = ifro_s3_result["best_df"]
                    logger.info(
                        "[V5] Pre-Stage-3 Iterative Research: %d rounds, gain=%+.4f, features=%s.",
                        ifro_s3_result["rounds_run"],
                        ifro_s3_result["best_gain"],
                        ifro_s3_result["features_added"],
                    )
            except Exception as _ifro_s3_err:
                logger.warning("[V5] Pre-Stage-3 Iterative Browser Research failed (non-fatal): %s", _ifro_s3_err)

        s3_result = self.stage3.run(
            s3_df, target_col, combined_hypo, self.target_metric,
            fold_assignments=fold_mapping, n_folds=k, task_type=task_type
        )


        candidates = s3_result.get("candidates", [])
        stacked_ensemble = self._attempt_stacking(candidates, s3_df, target_col, task_type)
        if stacked_ensemble is not None:
            best_s3_result = stacked_ensemble
        else:
            best_s3_result = s3_result.get("best", {})

        if self.config.get("benchmark_mode"):
            s3_valid = bool(best_s3_result and best_s3_result.get("pipeline"))
            s2_valid = bool(best_result and best_result.get("pipeline"))
            if s3_valid and s2_valid:
                final_winner = (
                    best_s3_result
                    if best_s3_result.get("val_score", -float("inf")) > best_result.get("val_score", -float("inf"))
                    else best_result
                )
            elif s3_valid:
                final_winner = best_s3_result
            elif s2_valid:
                final_winner = best_result
            else:
                final_winner = best_result or best_s3_result or {}
            logger.info(
                "[V5 Benchmark Mode] Bounded Stage 3 complete. Finalist: %s (val_score=%.4f). Proceeding to confirmation.",
                final_winner.get("model", "unknown"),
                final_winner.get("val_score", 0.0),
            )
            return self._confirm_finalist_and_terminal_audit(
                final_winner,
                "stage3_or_stage2_finalist",
                loop_num,
                df_train,
                df_confirmation,
                df_holdout,
                target_col,
            )

        # Log escalation triggers if any (fully autonomous non-blocking)
        should_pause, pause_reason = self._evaluate_escalation_triggers(4, combined_hypo)
        if should_pause:
            logger.info("[V5 Autonomous Deck] Escalation trigger noted after Stage 3: %s.", pause_reason)

        # ── S3 → S1 DEEP LOOP ──
        logger.info("\n[V5] ═══ S3 → S1 DEEP LOOP ═══")
        h3 = s3_result.get("hypothesis_for_s1")
        if h3:
            df_final, h1_final = self.stage1.run(df_train_reduced, target_col, h3)
            s2_final = self.stage2.run(
                df_final, target_col, h1_final, self.target_metric,
                fold_assignments=fold_mapping, n_folds=k
            )
            
            s2_final_dict = s2_final or {}
            candidates = s2_final_dict.get("candidates", [])
            stacked_ensemble = self._attempt_stacking(candidates, df_final, target_col, task_type)
            if stacked_ensemble is not None:
                s2_final_best = stacked_ensemble
            else:
                s2_final_best = s2_final_dict.get("best", {})

            # Log escalation triggers if any (fully autonomous non-blocking)
            should_pause, pause_reason = self._evaluate_escalation_triggers(5, h1_final)
            if should_pause:
                logger.info("[V5 Autonomous Deck] Escalation trigger noted after S3 deep loop: %s.", pause_reason)
        else:
            s2_final_best = {}

        # ── STAGE 4 SANDBOXED CODE ESCALATION LAB (OPT-IN) ──
        s4_result = {}
        if self.config.get("stage4_enabled", False):
            logger.info("\n[V5] ═══ STAGE 4 SANDBOXED CODE ESCALATION LAB ═══")
            from backend.brain.v5.stage4_code_lab import Stage4CodeLab
            stage4_lab = Stage4CodeLab(self.brain, self.ledger, self.config)
            s4_df = df_processed if 'df_processed' in locals() and df_processed is not None else df_train
            df_s4, best_code_cand = stage4_lab.run(s4_df, target_col)


            if best_code_cand and best_code_cand.status == "selected":
                logger.info(
                    "[V5 Stage4] Promoted custom code feature '%s'. Re-running Stage 2 verification.",
                    best_code_cand.feature_name,
                )
                df_s4_proc, h1_s4 = self.stage1.run(df_s4, target_col, None)
                s2_s4 = self.stage2.run(
                    df_s4_proc,
                    target_col,
                    h1_s4,
                    self.target_metric,
                    fold_assignments=fold_mapping,
                    n_folds=k,
                )
                s4_result = s2_s4.get("best", {})

        # Accept best found across all iterations
        all_candidates = [c for c in [best_result, best_s3_result, s2_final_best, s4_result] if c and c.get("pipeline")]
        if not all_candidates:
            all_candidates = [c for c in [best_result, best_s3_result, s2_final_best, s4_result] if c] or [{}]
        all_best = max(all_candidates, key=lambda r: r.get("val_score", -float("inf")))
        return self._confirm_finalist_and_terminal_audit(
            all_best or {},
            "best_found_budget_exhausted",
            0,
            df_train,
            df_confirmation,
            df_holdout,
            target_col,
        )

    # ------------------------------------------------------------------
    # Evidence-Driven Artifact Persistence
    # ------------------------------------------------------------------

    def _append_agent_decision(self, decision: Any) -> None:
        """Append-only persistence for agent decisions."""
        try:
            log = getattr(self, "_agent_decisions_log", None)
            if log is None:
                return
            record = decision.to_dict() if hasattr(decision, "to_dict") else dict(decision)
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, default=str) + "\n")
        except Exception as exc:
            logger.warning("[V5Pipeline] Failed to persist agent decision: %s", exc)

    def _append_feature_proposal(self, proposal: Any) -> None:
        """Append-only persistence for feature proposals."""
        try:
            log = getattr(self, "_feature_proposals_log", None)
            if log is None:
                return
            record = proposal.to_dict() if hasattr(proposal, "to_dict") else dict(proposal)
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, default=str) + "\n")
        except Exception as exc:
            logger.warning("[V5Pipeline] Failed to persist feature proposal: %s", exc)

    def _run_feasibility_probe(self, df: pd.DataFrame, target_col: str, task_type: str, post_transform: bool = False) -> float:
        """Run a fast 3-fold CV Random Forest probe to estimate baseline performance."""

        try:
            # Drop control/helper/identifier columns
            cols_to_drop = [c for c in ["_row_id", "_exclude_from_oof", "_sample_weight", "Id", "id", "ID"] if c in df.columns]
            X = df.drop(columns=[target_col] + cols_to_drop, errors="ignore")
            # Convert categorical features to numeric code values for RF
            for col in X.select_dtypes(exclude="number").columns:
                X[col] = X[col].astype("category").cat.codes
            y = df[target_col]

            # Impute missing values with median/mode to avoid RF crash
            for col in X.columns:
                if X[col].isnull().any():
                    if X[col].dtype.name == "category" or X[col].dtype == "object":
                        X[col] = X[col].fillna(X[col].mode()[0] if not X[col].mode().empty else 0)
                    else:
                        X[col] = X[col].fillna(X[col].median())

            from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
            from sklearn.model_selection import KFold, StratifiedKFold
            from sklearn.metrics import accuracy_score, r2_score

            if task_type == "regression":
                rf = RandomForestRegressor(n_estimators=50, max_depth=6, random_state=42, n_jobs=-1)
                cv = KFold(n_splits=3, shuffle=True, random_state=42)
            else:
                rf = RandomForestClassifier(n_estimators=50, max_depth=6, random_state=42, n_jobs=-1)
                cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=42)

            scores = []
            for train_idx, val_idx in cv.split(X, y):
                X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
                X_va, y_va = X.iloc[val_idx], y.iloc[val_idx]
                rf.fit(X_tr, y_tr)
                preds = rf.predict(X_va)
                if task_type == "regression":
                    scores.append(r2_score(y_va, preds))
                else:
                    scores.append(accuracy_score(y_va, preds))
            
            mean_score = float(np.mean(scores))
            std_score = float(np.std(scores))
            logger.info(
                "[Feasibility Probe] %s baseline probe: mean=%.4f, std=%.4f",
                "Post-transform" if post_transform else "Pre-transform (raw)",
                mean_score, std_score
            )
            return mean_score + 2.0 * std_score
        except Exception as exc:
            logger.warning("[Feasibility Probe] Probe failed: %s", exc)
            return 0.0

    def _attempt_stacking(
        self,
        candidates: list[dict[str, Any]],
        df_raw: pd.DataFrame,
        target_col: str,
        task_type: str,
    ) -> dict[str, Any] | None:
        """
        Builds a stacked ensemble if candidates exhibit sufficient diversity using greedy forward selection.
        """
        excl_col = df_raw.get("_exclude_from_oof", pd.Series([False] * len(df_raw)))
        real_row_ids = [r_id for r_id, excl in zip(df_raw["_row_id"], excl_col) if not excl]
        if not real_row_ids:
            return None

        valid_candidates = [
            c for c in candidates 
            if c.get("oof_predictions") 
            and c.get("pipeline")
            and all(r_id in c["oof_predictions"] for r_id in real_row_ids)
        ]
        if len(valid_candidates) < 2:
            return None

        # Sort candidates by validation score descending
        valid_candidates = sorted(valid_candidates, key=lambda c: c["val_score"], reverse=True)
        best_candidate = valid_candidates[0]

        from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector
        if not hasattr(VixanaEnsembleSelector, "detect_overfitting"):
            def _detect_overfitting(self, stacked_score: float, base_scores: list[float], n_candidates: int) -> bool:
                if not base_scores:
                    return False
                max_base = max(base_scores)
                improvement = stacked_score - max_base
                if improvement <= 0:
                    return False
                spread = float(np.std(base_scores)) if len(base_scores) > 1 else 0.01
                if n_candidates < 3 and improvement > max(0.15, 5 * spread):
                    logger.warning("[VixanaEnsembleSelector Overfit Detector] Flagged improbable improvement: +%.4f (max_base=%.4f, spread=%.4f, n_candidates=%d)", improvement, max_base, spread, n_candidates)
                    return True
                return False
            VixanaEnsembleSelector.detect_overfitting = _detect_overfitting

        # Build Layer-2 meta candidates if multi-layer stacking is enabled
        layer2_meta_candidates = self._build_layer2_meta_candidates(valid_candidates, df_raw, target_col, task_type)
        candidate_pool = valid_candidates + layer2_meta_candidates

        direction = "maximize"
        selector = VixanaEnsembleSelector(
            task_type=task_type,
            direction=direction,
            min_n=250,
            k=1.0,
            metric_name=str(getattr(self, "benchmark_manifest", {}).get("primary_metric") or best_candidate.get("metric_name") or ("r2" if task_type == "regression" else "accuracy")),
        )

        selected_candidates = selector.select_ensemble(
            candidates=candidate_pool,
            df_raw=df_raw,
            target_col=target_col,
            fold_assignments=self.fold_mapping,
            n_folds=self.n_folds
        )

        if len(selected_candidates) < 2:
            if len(selected_candidates) == 1:
                single_cand = selected_candidates[0]
                if single_cand.get("val_score", 0.0) >= best_candidate.get("val_score", 0.0):
                    logger.info(
                        "[V5 Stacking] Ensemble selection retained top single meta/base model %s (%.4f >= %.4f).",
                        single_cand["model"],
                        single_cand["val_score"],
                        best_candidate["val_score"],
                    )
                    single_cand["feature_plan"] = dict(
                        single_cand.get("feature_plan")
                        or best_candidate.get("feature_plan")
                        or getattr(self, "latest_h1_plan", {})
                        or {}
                    )
                    return single_cand
            logger.info("[V5 Stacking] Ensemble selection returned a single model. Skipping stacking.")
            return None

        logger.info(
            "[V5 Stacking] Building stacked ensemble of %d models: %s",
            len(selected_candidates),
            ", ".join(c["model"] for c in selected_candidates),
        )

        # Prepare meta features from OOF predictions
        meta_X_list = []
        for r_id in real_row_ids:
            row_features = []
            for c in selected_candidates:
                oof_map = c.get("oof_predictions", {})
                preds = oof_map.get(r_id, oof_map.get(str(r_id), 0.0))
                if isinstance(preds, (list, np.ndarray, tuple)):
                    p_list = list(preds)
                    if len(p_list) == 2:
                        row_features.append(float(p_list[1]))  # positive class probability
                    else:
                        row_features.extend([float(v) for v in p_list])
                else:
                    row_features.append(float(preds))
            meta_X_list.append(row_features)

        meta_X = np.array(meta_X_list)

        # Get true labels aligned by _row_id
        row_id_to_y = dict(zip(df_raw["_row_id"], df_raw[target_col]))
        meta_y = np.array([row_id_to_y[r_id] for r_id in real_row_ids])

        primary_metric_name = str(
            getattr(self, "benchmark_manifest", {}).get("primary_metric")
            or best_candidate.get("metric_name")
            or ("r2" if task_type == "regression" else "accuracy")
        )
        fold_ids = np.asarray([self.fold_mapping.get(r_id, 0) for r_id in real_row_ids], dtype=int)
        unique_folds = sorted(np.unique(fold_ids).tolist())

        # Cross-fit the meta learner.  The previous implementation fitted and
        # scored on the same OOF meta matrix, which is in-sample stacking and
        # can promote an overfit ensemble.  Deployment estimators are fitted on
        # all OOF meta rows only after this promotion score is locked.
        if task_type == "regression":
            from sklearn.linear_model import Ridge
            seeds = [42, 101, 202, 303, 404, 505, 606, 707, 808, 909]
            oof_meta_preds = np.zeros(len(meta_y))
            for seed in seeds:
                for fold in unique_folds:
                    train_idx = np.flatnonzero(fold_ids != fold)
                    valid_idx = np.flatnonzero(fold_ids == fold)
                    est = Ridge(alpha=1.0, random_state=seed)
                    est.fit(meta_X[train_idx], meta_y[train_idx])
                    oof_meta_preds[valid_idx] += est.predict(meta_X[valid_idx]) / len(seeds)
            meta_ests = [Ridge(alpha=1.0, random_state=seed) for seed in seeds]
            for est in meta_ests:
                est.fit(meta_X, meta_y)
            meta_est = meta_ests[0]
            from backend.brain.v5.stage2_hpo import metric_values
            stack_metrics = metric_values(
                meta_y,
                oof_meta_preds,
                None,
                MetricPolicy(task_type=task_type, primary=primary_metric_name),
            )
            raw_stack_val = float(stack_metrics.get(primary_metric_name) or stack_metrics.get("r2") or 0.0)
            if best_candidate.get("val_score", 0.0) < 0 and raw_stack_val > 0 and primary_metric_name in ("rmse", "root_mean_squared_error"):
                stack_val_score = -raw_stack_val
            else:
                stack_val_score = raw_stack_val
            stack_oof_values: list[Any] = oof_meta_preds.tolist()
        else:
            from sklearn.linear_model import LogisticRegression
            from backend.brain.v5.stage2_hpo import metric_values
            seeds = [42, 101, 202, 303, 404, 505, 606, 707, 808, 909]
            classes = np.unique(meta_y)
            n_classes = len(classes)
            oof_meta_probs = np.zeros((len(meta_y), n_classes))
            for seed in seeds:
                for fold in unique_folds:
                    train_idx = np.flatnonzero(fold_ids != fold)
                    valid_idx = np.flatnonzero(fold_ids == fold)
                    est = LogisticRegression(random_state=seed, max_iter=1000, C=0.5, solver="lbfgs")
                    est.fit(meta_X[train_idx], meta_y[train_idx])
                    fold_probs = est.predict_proba(meta_X[valid_idx])
                    for class_index, label in enumerate(est.classes_):
                        target_index = int(np.flatnonzero(classes == label)[0])
                        oof_meta_probs[valid_idx, target_index] += fold_probs[:, class_index] / len(seeds)
            oof_meta_preds = classes[np.argmax(oof_meta_probs, axis=1)]
            stack_metrics = metric_values(
                meta_y,
                oof_meta_preds,
                oof_meta_probs,
                MetricPolicy(task_type=task_type, primary=primary_metric_name),
            )
            stack_val_score = float(stack_metrics.get(primary_metric_name) or stack_metrics.get("accuracy") or 0.0)
            stack_oof_values = oof_meta_probs.tolist()
            meta_ests = [LogisticRegression(random_state=seed, max_iter=1000, C=0.5, solver="lbfgs") for seed in seeds]
            for est in meta_ests:
                est.fit(meta_X, meta_y)
            meta_est = meta_ests[0]

        fold_scores = []
        for fold in unique_folds:
            valid_idx = np.flatnonzero(fold_ids == fold)
            if task_type == "regression":
                fold_m = metric_values(
                    meta_y[valid_idx],
                    oof_meta_preds[valid_idx],
                    None,
                    MetricPolicy(task_type=task_type, primary=primary_metric_name),
                )
                raw_fold_val = float(fold_m.get(primary_metric_name) or fold_m.get("r2") or 0.0)
                if best_candidate.get("val_score", 0.0) < 0 and raw_fold_val > 0 and primary_metric_name in ("rmse", "root_mean_squared_error"):
                    fold_scores.append(-raw_fold_val)
                else:
                    fold_scores.append(raw_fold_val)
            else:
                from backend.brain.v5.stage2_hpo import metric_values
                fold_metric_values = metric_values(
                    meta_y[valid_idx],
                    oof_meta_preds[valid_idx],
                    oof_meta_probs[valid_idx],
                    MetricPolicy(task_type=task_type, primary=primary_metric_name),
                )
                fold_scores.append(float(fold_metric_values.get(primary_metric_name) or fold_metric_values.get("accuracy") or 0.0))

        logger.info(
            "[V5 Stacking] Cross-fitted stacked ensemble %s: %.4f (vs single best model %s: %.4f)",
            primary_metric_name,
            stack_val_score,
            best_candidate["model"],
            best_candidate["val_score"],
        )

        if stack_val_score >= best_candidate["val_score"]:
            logger.info("[V5 Stacking] Accepting stacked ensemble.")
            ensemble = StackedEnsemble(selected_candidates, meta_est, target_col, meta_estimators=meta_ests)
            stack_result = {
                "model": f"StackedEnsemble({'+'.join(c['model'] for c in selected_candidates)})",
                "val_score": stack_val_score,
                "val_std": float(np.std(fold_scores)),
                "metric_name": primary_metric_name,
                "metrics": stack_metrics,
                "fold_scores": fold_scores,
                "oof_predictions": dict(zip(real_row_ids, stack_oof_values)),
                "pipeline": ensemble,
                "params": {"meta_estimators": len(meta_ests)},
                "feature_plan": dict(best_candidate.get("feature_plan") or getattr(self, "latest_h1_plan", {}) or {}),
            }
            return stack_result
        else:
            logger.info("[V5 Stacking] Stacked ensemble score did not beat best single model. Skipping stacking.")
            return None

    def _build_layer2_meta_candidates(
        self,
        candidates: list[dict[str, Any]],
        df_raw: pd.DataFrame,
        target_col: str,
        task_type: str,
    ) -> list[dict[str, Any]]:
        """
        Constructs Layer-2 meta-models trained on [X_raw || Layer-1 OOF predictions] using Layer 1's exact fold mapping.
        """
        config = getattr(self, "config", {}) or {}
        if not config.get("stage2_multistack_enabled", True):
            return []

        excl_col = df_raw.get("_exclude_from_oof", pd.Series([False] * len(df_raw)))
        real_row_ids = [r_id for r_id, excl in zip(df_raw["_row_id"], excl_col) if not excl]
        if not real_row_ids:
            return []

        valid_candidates = [
            c for c in candidates 
            if c.get("oof_predictions") 
            and c.get("pipeline")
            and all(r_id in c["oof_predictions"] for r_id in real_row_ids)
        ]
        if len(valid_candidates) < 2:
            return []

        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
        raw_feature_cols = [c for c in df_raw.columns if c not in control_cols]

        df_real = df_raw.set_index("_row_id").loc[real_row_ids]
        cat_mappings: dict[str, dict[Any, int]] = {}
        num_fill_values: dict[str, float] = {}
        raw_cols_transformed = []

        for col in raw_feature_cols:
            col_series = df_real[col]
            if not np.issubdtype(col_series.dtype, np.number):
                try:
                    unique_cats = sorted(col_series.dropna().unique())
                except TypeError:
                    unique_cats = list(col_series.dropna().unique())
                mapping = {val: idx for idx, val in enumerate(unique_cats)}
                cat_mappings[col] = mapping
                encoded = col_series.map(mapping).fillna(-1).to_numpy(dtype=float).reshape(-1, 1)
                raw_cols_transformed.append(encoded)
            else:
                median_val = float(col_series.median()) if not np.isnan(col_series.median()) else 0.0
                num_fill_values[col] = median_val
                num_val = pd.to_numeric(col_series, errors="coerce").fillna(median_val).to_numpy(dtype=float).reshape(-1, 1)
                raw_cols_transformed.append(num_val)

        raw_arr = np.hstack(raw_cols_transformed) if raw_cols_transformed else np.empty((len(real_row_ids), 0))

        cand_oof_list = []
        cand_base_names = []
        for c_idx, c in enumerate(valid_candidates):
            c_name = str(c.get("model", "candidate"))
            c_uid = f"{c_name}_{c_idx}"
            c["_layer2_uid"] = c_uid
            c_oofs = []
            oof_map = c.get("oof_predictions", {})
            for r_id in real_row_ids:
                preds = oof_map.get(r_id, oof_map.get(str(r_id), 0.0))
                if isinstance(preds, (list, np.ndarray, tuple)):
                    p_list = list(preds)
                    if len(p_list) == 2:
                        c_oofs.append([float(p_list[1])])
                    else:
                        c_oofs.append([float(v) for v in p_list])
                else:
                    c_oofs.append([float(preds)])
            c_arr = np.array(c_oofs)
            cand_oof_list.append(c_arr)
            if c_arr.shape[1] == 1:
                cand_base_names.append(f"base_prob:{c_uid}")
            else:
                for col_idx in range(c_arr.shape[1]):
                    cand_base_names.append(f"base_prob:{c_uid}_class_{col_idx}")

        base_arr = np.hstack(cand_oof_list) if cand_oof_list else np.empty((len(real_row_ids), 0))
        base_names = list(cand_base_names)
        logit_names = []
        if base_arr.shape[1] > 0 and task_type != "regression":
            eps = 1e-4
            clipped = np.clip(base_arr, eps, 1.0 - eps)
            logit_arr = np.log(clipped / (1.0 - clipped))
            base_arr = np.hstack([base_arr, logit_arr])
            logit_names = [f"logit:{b}" for b in base_names]

        raw_names = [f"raw:{col}" for col in raw_feature_cols]

        if raw_arr.shape[1] > 0 and base_arr.shape[1] > 0:
            meta_X = np.hstack([raw_arr, base_arr])
            column_identities = raw_names + base_names + logit_names
        elif base_arr.shape[1] > 0:
            meta_X = base_arr
            column_identities = base_names + logit_names
        else:
            meta_X = raw_arr
            column_identities = raw_names

        # Save training diagnostics if run_dir is configured
        diag_dir = Path(self.run_dir) / "layer2_diagnostics" if getattr(self, "run_dir", None) else None
        save_full_matrices = bool(config.get("layer2_save_full_matrices", False) or config.get("save_full_matrices", False))
        max_matrix_bytes = int(config.get("layer2_max_matrix_bytes", 5 * 1024 * 1024))
        if diag_dir:
            try:
                diag_dir.mkdir(parents=True, exist_ok=True)
                (diag_dir / "column_identities.json").write_text(
                    json.dumps(column_identities, indent=2), encoding="utf-8"
                )
                (diag_dir / "train_column_identities.json").write_text(
                    json.dumps(column_identities, indent=2), encoding="utf-8"
                )
                (diag_dir / "train_row_ids.json").write_text(
                    json.dumps([str(r) for r in real_row_ids], indent=2), encoding="utf-8"
                )
                train_stats = _compute_column_summary_stats(meta_X, column_identities)
                (diag_dir / "train_summary_stats.json").write_text(
                    json.dumps(train_stats, indent=2), encoding="utf-8"
                )
                if meta_X.nbytes <= max_matrix_bytes or save_full_matrices:
                    np.save(diag_dir / "train_meta_X.npy", meta_X)
                else:
                    logger.info(
                        "[Layer2 Diagnostics] Training meta_X size %d bytes exceeds threshold; full matrix omitted.",
                        meta_X.nbytes,
                    )
            except Exception as exc:
                logger.warning("[Layer2 Diagnostics] Failed saving training diagnostics: %s", exc)

        row_id_to_y = dict(zip(df_raw["_row_id"], df_raw[target_col]))
        raw_y_vals = [row_id_to_y[r_id] for r_id in real_row_ids]
        if task_type == "binary":
            unique_vals = sorted(set(raw_y_vals))
            if len(unique_vals) == 2 and (isinstance(unique_vals[0], str) or not np.issubdtype(type(unique_vals[0]), np.number)):
                val_map = {unique_vals[0]: 0, unique_vals[1]: 1}
                meta_y = np.array([val_map[v] for v in raw_y_vals])
            else:
                meta_y = np.array(raw_y_vals)
        elif task_type == "multiclass":
            unique_vals = sorted(set(raw_y_vals))
            val_map = {v: idx for idx, v in enumerate(unique_vals)}
            meta_y = np.array([val_map[v] for v in raw_y_vals])
        else:
            meta_y = np.asarray(raw_y_vals, dtype=float)

        n_samples = len(real_row_ids)
        if task_type == "regression":
            from sklearn.linear_model import Ridge
            from sklearn.pipeline import make_pipeline
            from sklearn.preprocessing import StandardScaler
            meta_learners = {
                "Layer2_Ridge": make_pipeline(StandardScaler(), Ridge(alpha=1.0, random_state=42)),
            }
            if n_samples >= 1000:
                from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
                meta_learners["Layer2_LightGBM"] = HistGradientBoostingRegressor(max_iter=50, min_samples_leaf=10, l2_regularization=1.0, random_state=42)
                meta_learners["Layer2_RandomForest"] = RandomForestRegressor(n_estimators=30, max_depth=6, random_state=42)
        else:
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import make_pipeline
            from sklearn.preprocessing import StandardScaler
            meta_learners = {
                "Layer2_LogisticRegression": make_pipeline(StandardScaler(), LogisticRegression(C=0.5, max_iter=300, random_state=42)),
            }
            if n_samples >= 1000:
                from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
                meta_learners["Layer2_LightGBM"] = HistGradientBoostingClassifier(max_iter=50, min_samples_leaf=10, l2_regularization=1.0, random_state=42)
                meta_learners["Layer2_RandomForest"] = RandomForestClassifier(n_estimators=30, max_depth=6, random_state=42)

        fold_ids = np.asarray([self.fold_mapping.get(r_id, 0) for r_id in real_row_ids], dtype=int)
        unique_folds = sorted(np.unique(fold_ids).tolist())

        primary_metric_name = str(
            getattr(self, "benchmark_manifest", {}).get("primary_metric")
            or (valid_candidates[0].get("metric_name") if valid_candidates else None)
            or ("r2" if task_type == "regression" else "accuracy")
        )

        layer2_candidates = []
        for name, model in meta_learners.items():
            try:
                oof_preds_l2 = {}
                for f_id in unique_folds:
                    val_idx = np.where(fold_ids == f_id)[0]
                    train_idx = np.where(fold_ids != f_id)[0]
                    X_tr, y_tr = meta_X[train_idx], meta_y[train_idx]
                    X_va = meta_X[val_idx]
                    model.fit(X_tr, y_tr)
                    preds_va = model.predict_proba(X_va) if hasattr(model, "predict_proba") else model.predict(X_va)
                    for pos_in_val, orig_idx in enumerate(val_idx):
                        r_id = real_row_ids[orig_idx]
                        oof_preds_l2[r_id] = preds_va[pos_in_val].tolist() if hasattr(preds_va[0], "__len__") else float(preds_va[pos_in_val])

                model.fit(meta_X, meta_y)

                # Persist fitted coefficients paired with column identities
                if diag_dir:
                    try:
                        coef, intercept, scaler = _extract_meta_model_coefficients(model)
                        scaler_mean = getattr(scaler, "mean_", None) if scaler is not None else None
                        scaler_scale = getattr(scaler, "scale_", None) if scaler is not None else None

                        coef_records = []
                        if coef is not None:
                            if coef.ndim == 2 and coef.shape[0] == 1:
                                coef_flat = coef[0]
                                for j, ident in enumerate(column_identities):
                                    rec = {
                                        "index": j,
                                        "column": ident,
                                        "coef": float(coef_flat[j]) if j < len(coef_flat) else 0.0,
                                    }
                                    if scaler_mean is not None and j < len(scaler_mean):
                                        rec["scaler_mean"] = float(scaler_mean[j])
                                    if scaler_scale is not None and j < len(scaler_scale):
                                        rec["scaler_scale"] = float(scaler_scale[j])
                                    coef_records.append(rec)
                            elif coef.ndim == 1:
                                for j, ident in enumerate(column_identities):
                                    rec = {
                                        "index": j,
                                        "column": ident,
                                        "coef": float(coef[j]) if j < len(coef) else 0.0,
                                    }
                                    if scaler_mean is not None and j < len(scaler_mean):
                                        rec["scaler_mean"] = float(scaler_mean[j])
                                    if scaler_scale is not None and j < len(scaler_scale):
                                        rec["scaler_scale"] = float(scaler_scale[j])
                                    coef_records.append(rec)
                            elif coef.ndim == 2:
                                for j, ident in enumerate(column_identities):
                                    rec = {
                                        "index": j,
                                        "column": ident,
                                        "coef_per_class": [float(v) for v in coef[:, j]] if j < coef.shape[1] else [],
                                    }
                                    if scaler_mean is not None and j < len(scaler_mean):
                                        rec["scaler_mean"] = float(scaler_mean[j])
                                    if scaler_scale is not None and j < len(scaler_scale):
                                        rec["scaler_scale"] = float(scaler_scale[j])
                                    coef_records.append(rec)

                        # Feature importances for tree models if exposed
                        importances = getattr(getattr(model, "steps", [[None, model]])[-1][1], "feature_importances_", None)
                        importance_records = []
                        if importances is not None:
                            for j, ident in enumerate(column_identities):
                                importance_records.append({
                                    "index": j,
                                    "column": ident,
                                    "importance": float(importances[j]) if j < len(importances) else 0.0,
                                })

                        coef_payload = {
                            "model_name": name,
                            "intercept": intercept.tolist() if hasattr(intercept, "tolist") else (float(intercept) if intercept is not None else None),
                            "coefficients": coef_records,
                            "feature_importances": importance_records,
                        }
                        (diag_dir / f"{name}_fitted_coefficients.json").write_text(
                            json.dumps(coef_payload, indent=2), encoding="utf-8"
                        )
                        if "logisticregression" in name.lower() or name == "Layer2_LogisticRegression":
                            (diag_dir / "meta_model_fitted_coefficients.json").write_text(
                                json.dumps(coef_payload, indent=2), encoding="utf-8"
                            )
                    except Exception as exc:
                        logger.warning("[Layer2 Diagnostics] Failed persisting coefficients for %s: %s", name, exc)

                if task_type == "regression":
                    from sklearn.metrics import r2_score
                    l2_preds_arr = np.array([oof_preds_l2.get(r_id, 0.0) for r_id in real_row_ids])
                    l2_score = float(r2_score(meta_y, l2_preds_arr))
                else:
                    from backend.brain.v5.stage2_hpo import metric_values, MetricPolicy
                    l2_probs_arr = np.array([oof_preds_l2.get(r_id, 0.0) for r_id in real_row_ids])
                    if l2_probs_arr.ndim == 1:
                        l2_probs_2d = np.column_stack([1.0 - l2_probs_arr, l2_probs_arr])
                        l2_preds_discrete = (l2_probs_arr >= 0.5).astype(int)
                    else:
                        l2_probs_2d = l2_probs_arr
                        l2_preds_discrete = np.argmax(l2_probs_2d, axis=1)

                    l2_metrics = metric_values(
                        meta_y,
                        l2_preds_discrete,
                        l2_probs_2d,
                        MetricPolicy(task_type=task_type, primary=primary_metric_name),
                    )
                    l2_score = float(l2_metrics.get(primary_metric_name, l2_metrics.get("accuracy", 0.0)))

                wrapper = Layer2PipelineWrapper(
                    base_candidates=valid_candidates,
                    meta_model=model,
                    raw_feature_cols=raw_feature_cols,
                    cat_mappings=cat_mappings,
                    num_fill_values=num_fill_values,
                    target_col=target_col,
                    task_type=task_type,
                    diagnostics_dir=diag_dir,
                    column_identities=column_identities,
                    candidate_name=name,
                    save_full_matrices=save_full_matrices,
                    max_matrix_bytes=max_matrix_bytes,
                )

                # Persist fitted wrapper and meta_model with joblib
                import joblib
                if diag_dir:
                    try:
                        joblib.dump(wrapper, diag_dir / f"{name}_pipeline_wrapper.joblib")
                        joblib.dump(model, diag_dir / f"{name}_meta_model.joblib")
                        if "logisticregression" in name.lower() or name == "Layer2_LogisticRegression":
                            joblib.dump(wrapper, diag_dir / "layer2_pipeline_wrapper.joblib")
                            joblib.dump(model, diag_dir / "layer2_meta_model.joblib")
                    except Exception as exc:
                        logger.warning("[Layer2 Diagnostics] Failed saving wrapper/model to diag_dir: %s", exc)

                if getattr(self, "run_dir", None):
                    try:
                        models_dir = Path(self.run_dir) / "models"
                        models_dir.mkdir(parents=True, exist_ok=True)
                        joblib.dump(wrapper, models_dir / f"candidate_layer2_{name}.joblib")
                        joblib.dump(model, models_dir / f"candidate_layer2_{name}_meta_model.joblib")
                    except Exception as exc:
                        logger.warning("[Layer2 Diagnostics] Failed saving candidate to models_dir: %s", exc)

                layer2_candidates.append({
                    "model": name,
                    "pipeline": wrapper,
                    "val_score": l2_score,
                    "oof_predictions": oof_preds_l2,
                    "stack_layer": 2,
                    "metric_name": primary_metric_name,
                    "feature_plan": dict(valid_candidates[0].get("feature_plan") or getattr(self, "latest_h1_plan", {}) or {}),
                    "feature_cols": list(raw_feature_cols),
                })
            except Exception as exc:
                logger.warning("[Multi-layer Stacking] Failed building %s: %s", name, exc)

        return layer2_candidates

    def _should_run_aide_agent(self) -> bool:
        """Returns True if Stage 4 AIDE agent execution is enabled by feature flag."""
        config = getattr(self, "config", {}) or {}
        return bool(config.get("stage4_aide_enabled", False))

    def _combine_hypotheses(self) -> DataHypothesis:
        """Merge all hypotheses in ledger into one for S3."""
        h1 = self.ledger.latest_for("stage2")
        h2 = self.ledger.latest_for("stage1")
        base = h2 or h1 or DataHypothesis()
        base.target_for = "stage3"
        base.created_by = "supervisor_combined"
        return base

    @staticmethod
    def _task_type_for_search_target(y: pd.Series) -> str:
        """Classify a target only while committing the search-side recipe."""
        return "regression" if y.nunique() > 20 else "binary" if y.nunique() == 2 else "multiclass"

    @staticmethod
    def _pipeline_classes(pipeline: Any) -> list[Any]:
        """Read fitted classifier classes without consulting a protected frame."""
        classes = getattr(pipeline, "classes_", None)
        if classes is None and hasattr(pipeline, "named_steps"):
            for step in reversed(list(pipeline.named_steps.values())):
                classes = getattr(step, "classes_", None)
                if classes is not None:
                    break
        return list(np.asarray(classes).tolist()) if classes is not None else []

    def _commit_evaluation_recipe(
        self,
        result: dict[str, Any],
        df_search: pd.DataFrame,
        target_col: str,
    ) -> None:
        """Freeze every holdout decision from the search partition once."""
        from backend.brain.v5.data_transforms import DataTransformExecutor

        feature_plan = dict(result.get("feature_plan") or getattr(self, "latest_h1_plan", {}) or {})
        needed_cols: set[str] = set()
        pipeline_obj = result.get("pipeline")

        def _collect_pipe_cols(pipe: Any, cand_dict: dict[str, Any] | None = None) -> set[str]:
            cols: set[str] = set()
            if cand_dict and cand_dict.get("feature_cols"):
                cols.update(cand_dict["feature_cols"])
            if pipe is not None:
                names = getattr(pipe, "feature_names_in_", None)
                if names is not None:
                    cols.update(list(names))
            return cols

        needed_cols.update(_collect_pipe_cols(pipeline_obj, result))
        if isinstance(pipeline_obj, StackedEnsemble):
            for m_cand in getattr(pipeline_obj, "candidates", []):
                needed_cols.update(_collect_pipe_cols(m_cand.get("pipeline"), m_cand))
                sub_pipe = m_cand.get("pipeline")
                if isinstance(sub_pipe, Layer2PipelineWrapper):
                    for b_cand in getattr(sub_pipe, "base_candidates", []):
                        needed_cols.update(_collect_pipe_cols(b_cand.get("pipeline"), b_cand))
        elif isinstance(pipeline_obj, Layer2PipelineWrapper):
            for b_cand in getattr(pipeline_obj, "base_candidates", []):
                needed_cols.update(_collect_pipe_cols(b_cand.get("pipeline"), b_cand))
        if needed_cols:
            feature_plan["preserve_cols"] = list(set(feature_plan.get("preserve_cols", [])).union(needed_cols))

        raw_target = df_search[target_col].copy()
        target_executor = DataTransformExecutor(df_search, target_col=target_col, plan=feature_plan)
        search_target = target_executor.fix_target()[target_col].copy()
        target_policy: dict[str, Any]
        if getattr(self, "task_type", None) == "regression":
            target_policy = {"kind": "identity"}
        elif getattr(self, "label_encoder", None) is not None:
            le_classes = list(self.label_encoder.classes_)
            mapping = {cls_val: idx for idx, cls_val in enumerate(le_classes)}
            for idx in range(len(le_classes)):
                if idx not in mapping:
                    mapping[idx] = idx
                    mapping[float(idx)] = idx
            target_policy = {"kind": "mapping", "mapping": mapping, "classes": le_classes}
        elif raw_target.nunique() == 2:
            values = sorted(raw_target.dropna().unique().tolist())
            mapping = {value: index for index, value in enumerate(values)}
            for index in range(len(values)):
                if index not in mapping:
                    mapping[index] = index
            target_policy = {"kind": "mapping", "mapping": mapping}
        else:
            target_policy = {"kind": "identity", "classes": sorted(raw_target.dropna().unique().tolist())}

        target_executor.remove_leakage()
        target_executor.add_missingness_indicators()
        target_executor.fit(target_executor.df)
        task_type = getattr(self, "task_type", None) or self._task_type_for_search_target(search_target)
        threshold = 0.5
        if task_type == "binary":
            oof = result.get("oof_predictions") or {}
            search_ids = df_search.get("_row_id", pd.Series(df_search.index, index=df_search.index))
            probabilities: list[float] = []
            labels: list[Any] = []
            for row_id, label in zip(search_ids, search_target):
                prediction = oof.get(row_id)
                if isinstance(prediction, (list, tuple, np.ndarray)) and len(prediction) == 2:
                    probabilities.append(float(prediction[1]))
                    labels.append(label)
            if probabilities and len(probabilities) == len(labels):
                from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector
                threshold, _ = VixanaEnsembleSelector.optimize_threshold_oof(
                    np.asarray(labels), np.asarray(probabilities)
                )

        result["evaluation_recipe"] = {
            "feature_plan": feature_plan,
            "feature_transformer": target_executor,
            "target_policy": target_policy,
            "task_type": task_type,
            "decision_threshold": float(threshold),
        }

    def _evaluation_recipe_for(self, result: dict[str, Any]) -> dict[str, Any]:
        """Return the frozen recipe, with a safe legacy-candidate fallback."""
        committed = result.get("evaluation_recipe")
        if isinstance(committed, dict):
            return committed

        # Direct callers may provide an already-fitted legacy candidate.  Infer
        # only from that search-trained model/result, never from holdout labels.
        classes = self._pipeline_classes(result["pipeline"])
        task_type = (
            result.get("task_type")
            or getattr(self, "task_type", None)
            or ("binary" if len(classes) == 2 else "multiclass" if classes else "regression" if result.get("metric_name") in ("r2", "rmse", "root_mean_squared_error") else "binary")
        )
        return {
            "feature_plan": dict(result.get("feature_plan") or getattr(self, "latest_h1_plan", {}) or {}),
            "feature_transformer": result.get("feature_transformer"),
            "target_policy": {"kind": "identity", "classes": classes} if classes else {"kind": "identity"},
            "task_type": task_type,
            "decision_threshold": float(result.get("decision_threshold", 0.5)),
        }

    @staticmethod
    def _apply_committed_target_policy(y: pd.Series, policy: dict[str, Any]) -> tuple[np.ndarray, str | None]:
        """Create scoring labels without mutating the protected source series."""
        if y.isna().any():
            return np.asarray([]), "Protected target contains missing values under the committed target policy."
        kind = policy.get("kind", "identity")
        if kind == "mapping":
            mapping = policy.get("mapping", {})
            if y.isin(mapping).all():
                return y.map(mapping).to_numpy(), None
            # Check string representation of keys/values
            y_str = y.astype(str)
            str_mapping = {str(k): v for k, v in mapping.items()}
            if y_str.isin(str_mapping).all():
                return y_str.map(str_mapping).to_numpy(), None
            return np.asarray([]), "Protected target is incompatible with the committed search target mapping."
        if kind == "positive_binary":
            return (y > 0).astype(int).to_numpy(), None
        classes = policy.get("classes")
        if classes:
            if y.isin(classes).all():
                return y.to_numpy(), None
            y_str = y.astype(str)
            classes_str = [str(c) for c in classes]
            if y_str.isin(classes_str).all():
                return y.to_numpy(), None
            return np.asarray([]), "Protected target is incompatible with the committed search target classes."
        return y.to_numpy(), None

    def _evaluate_holdout(
        self,
        result: dict[str, Any],
        df_holdout: pd.DataFrame | None,
        target_col: str | None,
    ) -> tuple[float | None, str | None]:
        """
        Evaluate fitted pipeline on touchless holdout slice.
        Returns (holdout_score, error_message).
        """
        if df_holdout is None or target_col is None or not result or "pipeline" not in result:
            return None, "Missing holdout dataset, target column, or fitted pipeline."
        try:
            pipeline = result["pipeline"]
            is_stacked = isinstance(pipeline, StackedEnsemble)

            recipe = self._evaluation_recipe_for(result)
            y_holdout, target_error = self._apply_committed_target_policy(
                df_holdout[target_col], recipe["target_policy"]
            )
            if target_error is not None:
                self._terminal_holdout_metric_name = "incompatible_protected_target"
                self._terminal_holdout_metrics = {}
                return None, target_error

            # The protected frame is never target-normalised or fitted.  Its
            # feature values are produced only by the transformer fitted on the
            # search partition when the finalist was committed.
            h1_plan = recipe["feature_plan"]
            from backend.brain.v5.data_transforms import DataTransformExecutor
            preprocessor = DataTransformExecutor(df_holdout, target_col=target_col, plan=h1_plan)
            preprocessor.remove_leakage()
            transformer = recipe.get("feature_transformer")
            if transformer is None:
                # Compatibility candidates are already frozen search artifacts.
                # With no transformer attached, preserve the raw feature
                # contract rather than deriving a new one from protected rows.
                df_holdout_feat = preprocessor.df
            else:
                df_holdout_feat = transformer.transform(preprocessor.df)

            # If this is the holdout evaluation, arm diagnostic recording on Layer2PipelineWrapper
            active_holdout_eval = (
                getattr(self, "_l2_capture_context", None) == "holdout"
                or (
                    getattr(self, "run_state_machine", None) is not None
                    and getattr(self.run_state_machine, "state", None) in (RunState.S_TERMINAL_EVAL, RunState.S_TERMINAL_ELIGIBLE)
                )
            )
            if active_holdout_eval:
                diag_dir = Path(self.run_dir) / "layer2_diagnostics" if getattr(self, "run_dir", None) else None
                holdout_rids = (
                    [str(r) for r in df_holdout["_row_id"]]
                    if (df_holdout is not None and "_row_id" in df_holdout.columns)
                    else ([str(i) for i in df_holdout.index] if df_holdout is not None else None)
                )
                if isinstance(pipeline, Layer2PipelineWrapper):
                    pipeline.enable_holdout_diagnostics(diagnostics_dir=diag_dir, row_ids=holdout_rids)
                elif hasattr(pipeline, "candidates"):
                    for c in getattr(pipeline, "candidates", []):
                        sub_p = c.get("pipeline")
                        if isinstance(sub_p, Layer2PipelineWrapper):
                            sub_p.enable_holdout_diagnostics(diagnostics_dir=diag_dir, row_ids=holdout_rids)

            task_type = recipe["task_type"]

            control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
            if is_stacked or isinstance(pipeline, Layer2PipelineWrapper):
                X_holdout = df_holdout_feat.drop(columns=[c for c in control_cols if c in df_holdout_feat.columns], errors="ignore").copy()
                if result.get("feature_cols"):
                    expected_cols = [c for c in result["feature_cols"] if c not in control_cols]
                    missing_cols = [col for col in expected_cols if col not in X_holdout.columns]
                    if missing_cols:
                        _warn_and_check_missing_feature_cols(
                            missing_cols, len(X_holdout), len(expected_cols), "confirmation/holdout evaluation (stacked)"
                        )
                        for col in missing_cols:
                            X_holdout[col] = 0.0
                    X_holdout = X_holdout[expected_cols]
                X_holdout.columns = [str(c) for c in X_holdout.columns]
                preds = pipeline.predict(X_holdout)
            else:
                expected_cols = list(getattr(pipeline, "feature_names_in_", [])) or result.get("feature_cols") or []
                pipeline_expects_weight = False
                if expected_cols and "_sample_weight" in expected_cols:
                    pipeline_expects_weight = True
                elif hasattr(pipeline, "steps") and pipeline.steps:
                    for _, s_obj in pipeline.steps:
                        s_feat = getattr(s_obj, "feature_names_in_", None)
                        if s_feat is not None and "_sample_weight" in s_feat:
                            pipeline_expects_weight = True
                            break
                        if hasattr(s_obj, "transformers"):
                            for t in s_obj.transformers:
                                if len(t) > 2 and isinstance(t[2], (list, tuple)) and "_sample_weight" in t[2]:
                                    pipeline_expects_weight = True
                                    break

                if pipeline_expects_weight:
                    df_holdout_feat["_sample_weight"] = 1.0

                if expected_cols:
                    needed_controls = {c for c in ("_sample_weight",) if c in expected_cols or pipeline_expects_weight}
                    expected_clean = [c for c in expected_cols if c not in control_cols or c in needed_controls]
                    missing_cols = [col for col in expected_clean if col not in df_holdout_feat.columns]
                    if missing_cols:
                        _warn_and_check_missing_feature_cols(
                            missing_cols, len(df_holdout_feat), len(expected_clean), "confirmation/holdout evaluation (direct)"
                        )
                        for col in missing_cols:
                            df_holdout_feat[col] = 1.0 if col == "_sample_weight" else 0.0
                    X_holdout = df_holdout_feat[expected_clean]
                else:
                    X_holdout = df_holdout_feat.drop(columns=[c for c in control_cols if c in df_holdout_feat.columns], errors="ignore")
                X_holdout.columns = [str(c) for c in X_holdout.columns]
                preds = pipeline.predict(X_holdout)

            manifest = getattr(self, "benchmark_manifest", None)
            manifest_metric = manifest.get("primary_metric") if isinstance(manifest, dict) else None
            candidate_metric = result.get("metric_name")
            if manifest_metric is not None and not isinstance(manifest_metric, str):
                return None, "COMMITTED_PRIMARY_METRIC_INVALID"
            if candidate_metric is not None and not isinstance(candidate_metric, str):
                return None, "CANDIDATE_METRIC_INVALID"
            if manifest_metric and candidate_metric and manifest_metric != candidate_metric:
                return None, "COMMITTED_METRIC_MISMATCH"
            # The manifest is authoritative on the live path.  The candidate
            # value is an explicit legacy evaluator contract for direct,
            # already-frozen recipe callers; it is never a default.
            holdout_metric_name = manifest_metric or candidate_metric
            if not holdout_metric_name:
                return None, "COMMITTED_PRIMARY_METRIC_REQUIRED"

            from backend.brain.v5.stage2_hpo import metric_values

            probabilities = None
            if task_type != "regression":
                try:
                    probabilities = pipeline.predict_proba(X_holdout)
                except Exception as exc:
                    logger.warning("[V5 Holdout Validation] predict_proba failed: %s", exc)
                    probabilities = None

                if task_type == "binary" and probabilities is not None and probabilities.ndim == 2:
                    y_prob_pos = probabilities[:, 1]
                    preds = (y_prob_pos >= recipe["decision_threshold"]).astype(int)
                elif task_type == "multiclass" and probabilities is not None and probabilities.ndim == 2:
                    preds = np.argmax(probabilities, axis=1)

            if task_type == "regression":
                raw_preds = preds.copy()
                y_train_arr = recipe.get("y_train")
                if y_train_arr is None:
                    y_train_arr = getattr(self, "y_train", None)
                ref_y = y_train_arr if y_train_arr is not None else y_holdout

                clamped_preds, envelope_telemetry = clamp_regression_predictions(
                    raw_preds, ref_y, return_telemetry=True
                )

                disable_envelope = (
                    self.config.get("disable_regression_envelope", False)
                    if hasattr(self, "config") and isinstance(self.config, dict)
                    else False
                )

                # Evaluate raw metrics on unclamped predictions
                raw_score = None
                try:
                    raw_eval_preds = np.nan_to_num(
                        raw_preds,
                        nan=float(np.nanmean(ref_y) if len(ref_y) else 0.0),
                    )
                    raw_metrics = metric_values(
                        y_holdout,
                        raw_eval_preds,
                        probabilities,
                        MetricPolicy(task_type=task_type, primary=holdout_metric_name),
                    )
                    raw_val = raw_metrics.get(holdout_metric_name)
                    if raw_val is not None and np.isfinite(raw_val):
                        raw_score = float(raw_val)
                except Exception as raw_exc:
                    logger.debug("[V5 Holdout Validation] Raw metric calculation failed: %s", raw_exc)

                # Evaluate clamped metrics on envelope-clamped predictions
                clamped_score = None
                try:
                    clamped_metrics = metric_values(
                        y_holdout,
                        clamped_preds,
                        probabilities,
                        MetricPolicy(task_type=task_type, primary=holdout_metric_name),
                    )
                    clamped_val = clamped_metrics.get(holdout_metric_name)
                    if clamped_val is not None and np.isfinite(clamped_val):
                        clamped_score = float(clamped_val)
                except Exception as cl_exc:
                    logger.debug("[V5 Holdout Validation] Clamped metric calculation failed: %s", cl_exc)

                if disable_envelope:
                    preds = raw_eval_preds
                else:
                    preds = clamped_preds

            holdout_metrics = metric_values(
                y_holdout,
                preds,
                probabilities,
                MetricPolicy(task_type=task_type, primary=holdout_metric_name),
            )
            metric_value = holdout_metrics.get(holdout_metric_name)
            if metric_value is None or not np.isfinite(metric_value):
                return None, f"COMMITTED_METRIC_NOT_COMPUTED: {holdout_metric_name}"
            score = float(metric_value)

            if task_type == "regression":
                holdout_metrics["raw_metric"] = raw_score
                holdout_metrics["clamped_metric"] = clamped_score
                holdout_metrics["envelope_telemetry"] = envelope_telemetry
                holdout_metrics["envelope_applied"] = not disable_envelope
                logger.info(
                    "[V5 Regression Audit] Envelope applied: %s | Raw %s: %s | Clamped %s: %s | Clamped points: %d/%d (%.1f%%) | Bounds: [%s, %s]",
                    not disable_envelope,
                    holdout_metric_name,
                    f"{raw_score:.4f}" if raw_score is not None else "None/Inf",
                    holdout_metric_name,
                    f"{clamped_score:.4f}" if clamped_score is not None else "None",
                    envelope_telemetry["clamped_count"],
                    len(preds),
                    envelope_telemetry["clamped_pct"],
                    f"{envelope_telemetry['lower_bound']:.2f}" if envelope_telemetry["lower_bound"] is not None else "N/A",
                    f"{envelope_telemetry['upper_bound']:.2f}" if envelope_telemetry["upper_bound"] is not None else "N/A",
                )

            self._terminal_holdout_metrics = holdout_metrics
            self._terminal_holdout_metric_name = holdout_metric_name

            logger.info(
                "[V5 Holdout Validation] Evaluated touchless holdout %s: %.4f",
                holdout_metric_name,
                score,
            )
            return score, None
        except Exception as exc:
            err_msg = f"Holdout prediction failed: {exc}"
            logger.error("[V5 Holdout Validation] CRITICAL ERROR during holdout evaluation: %s", err_msg, exc_info=True)
            return None, err_msg

    def _evaluate_confirmation(
        self,
        result: dict[str, Any],
        df_confirmation: pd.DataFrame | None,
        target_col: str,
    ) -> tuple[str, float | None, str | None]:
        """Evaluate the locked finalist once on the governed confirmation slice."""
        try:
            score, error = self._evaluate_holdout(result, df_confirmation, target_col)
        except Exception as exc:
            # A confirmation evaluator exception is evidence of an uncomputable
            # result, never permission to access the terminal partition.
            return "INCONCLUSIVE", None, f"Confirmation evaluation raised: {exc}"

        if error is not None or score is None or not np.isfinite(score):
            return "INCONCLUSIVE", score, error or "Confirmation score was not finite."
        manifest = getattr(self, "benchmark_manifest", None)
        # ⛔ REFUSE A CRITERION THAT ARRIVED AFTER THE COMMITMENT BOUNDARY.
        committed = getattr(self, "_committed_criterion_digest", None)
        current = _criterion_commitment_digest(self.config.get("confirmation_criterion"))
        if committed is not None and current != committed:
            return (
                "INCONCLUSIVE",
                score,
                "CONFIRMATION_CRITERION_ARRIVED_AFTER_COMMITMENT: the criterion differs "
                "from the one committed to the immutable manifest before development began. "
                "A floor supplied or altered after results exist is not a floor.",
            )
        criterion_record = (
            manifest.get("governance_thresholds", {}).get("criterion_ref")
            if isinstance(manifest, dict)
            else None
        )
        try:
            criterion = ConfirmationCriterion.from_mapping(criterion_record) if criterion_record is not None else None
        except ValueError as exc:
            return "INCONCLUSIVE", score, f"CONFIRMATION_CRITERION_INVALID: {exc}"
        verdict = evaluate_confirmation(
            criterion=criterion,
            score=score,
            observed_metric_id=getattr(self, "_terminal_holdout_metric_name", None),
        )
        return verdict.outcome, score, verdict.reason

    def _issue_confirmation_receipt(
        self,
        *,
        outcome: str,
        result: dict[str, Any],
        df_train: pd.DataFrame,
        df_confirmation: pd.DataFrame | None,
        df_holdout: pd.DataFrame,
    ) -> ConfirmationReceipt:
        """Issue custody-signed evidence for a governed confirmation outcome."""
        if df_confirmation is None:
            # The custodian receipt still needs a concrete, committed partition
            # for the uncomputable legacy/resume case.
            df_confirmation = pd.DataFrame()

        study_digest = hashlib.sha256(
            json.dumps(
                {
                    "search": _dataset_content_digest(df_train),
                    "confirmation": _dataset_content_digest(df_confirmation),
                    "terminal": _dataset_content_digest(df_holdout),
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        protocol_digest = compute_artifact_digest(getattr(self, "benchmark_manifest", {}))
        authorization = CustodyBoundary.issue_study_authorization(
            study_digest=study_digest,
            search_partition=df_train,
            confirmation_partition=df_confirmation,
            terminal_partition=df_holdout,
            benchmark_protocol_digest=protocol_digest,
            immutable_lineage_digest=compute_artifact_digest(result),
        )
        return CustodyBoundary.issue_confirmation_receipt(
            authorization,
            outcome=outcome,
        )

    @staticmethod
    def _persist_confirmation_receipt(receipt: ConfirmationReceipt, path: Path) -> None:
        """Persist portable custody evidence, including its detached signature."""
        signed = receipt.signed_payload
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "payload": dict(receipt.payload),
                    "schema_name": signed.schema_name,
                    "canonical_bytes": signed.canonical_bytes.decode("utf-8"),
                    "signature": signed.signature.hex(),
                    "evaluator_key_id": signed.evaluator_key_id,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def _confirmation_failure_receipt(
        self,
        *,
        outcome: str,
        result: dict[str, Any],
        df_train: pd.DataFrame,
        df_confirmation: pd.DataFrame | None,
        df_holdout: pd.DataFrame,
    ) -> ConfirmationFailureReceipt:
        """Issue the canonical signed failure evidence for a non-PASS confirmation."""
        confirmation_receipt = self._issue_confirmation_receipt(
            outcome=outcome,
            result=result,
            df_train=df_train,
            df_confirmation=df_confirmation,
            df_holdout=df_holdout,
        )
        reason_code = (
            "CONFIRMATION_FLOOR_NOT_MET"
            if outcome == "FAIL"
            else "CONFIRMATION_UNCOMPUTABLE"
        )
        receipt = ConfirmationFailureReceipt.issue(
            confirmation_receipt,
            outcome=outcome,
            reason_code=reason_code,
        )
        self.confirmation_failure_receipt = receipt
        try:
            signed = receipt.signed_payload
            (Path(self.run_dir) / "confirmation_failure_receipt.json").write_text(
                json.dumps(
                    {
                        "payload": dict(receipt.payload),
                        "schema_name": signed.schema_name,
                        "canonical_bytes": signed.canonical_bytes.decode("utf-8"),
                        "signature": signed.signature.hex(),
                        "evaluator_key_id": signed.evaluator_key_id,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception as exc:
            logger.warning("[V5] Failed to persist confirmation failure receipt: %s", exc)
        return receipt

    def _confirmation_pass_receipt(
        self,
        *,
        result: dict[str, Any],
        df_train: pd.DataFrame,
        df_confirmation: pd.DataFrame | None,
        df_holdout: pd.DataFrame,
    ) -> ConfirmationReceipt:
        """Issue and durably persist the custody evidence authorising terminal access."""
        receipt = self._issue_confirmation_receipt(
            outcome="PASS",
            result=result,
            df_train=df_train,
            df_confirmation=df_confirmation,
            df_holdout=df_holdout,
        )
        self._persist_confirmation_receipt(
            receipt,
            Path(self.run_dir) / "confirmation_pass_receipt.json",
        )
        self.confirmation_pass_receipt = receipt
        return receipt

    def _verify_persisted_confirmation_pass_receipt(self) -> dict[str, Any]:
        """Verify the on-disk custody receipt used as terminal authority."""
        path = Path(self.run_dir) / "confirmation_pass_receipt.json"
        try:
            persisted = json.loads(path.read_text(encoding="utf-8"))
            payload = persisted["payload"]
            if not isinstance(payload, dict):
                raise TypeError("payload is not an object")
            signed = SignedPayload(
                schema_name=str(persisted["schema_name"]),
                canonical_bytes=str(persisted["canonical_bytes"]).encode("utf-8"),
                signature=bytes.fromhex(str(persisted["signature"])),
                evaluator_key_id=str(persisted["evaluator_key_id"]),
            )
        except (FileNotFoundError, json.JSONDecodeError, KeyError, OSError, TypeError, ValueError) as exc:
            raise RuntimeError(
                "Terminal audit prohibition: persisted confirmation PASS receipt is absent or malformed."
            ) from exc

        if signed.schema_name != "ConfirmationReceipt":
            raise RuntimeError(
                "Terminal audit prohibition: persisted confirmation receipt has the wrong schema."
            )
        verification = verify_payload(payload, signed)
        if not verification:
            raise RuntimeError(
                "Terminal audit prohibition: persisted confirmation PASS receipt failed "
                f"verification ({verification.reason_code})."
            )
        if payload.get("evaluator_key_id") != signed.evaluator_key_id:
            raise RuntimeError(
                "Terminal audit prohibition: persisted confirmation receipt key does not match signer evidence."
            )
        if payload.get("outcome") != "PASS":
            raise RuntimeError(
                "Terminal audit prohibition: persisted confirmation receipt outcome must be PASS."
            )
        return payload

    def _confirm_finalist_and_terminal_audit(
        self,
        result: dict[str, Any],
        source: str,
        loop_num: int,
        df_train: pd.DataFrame,
        df_confirmation: pd.DataFrame | None,
        df_holdout: pd.DataFrame,
        target_col: str,
    ) -> dict[str, Any]:
        """Lock the finalist, evaluate confirmation once, then gate terminal access."""
        self.last_finalist_result = result
        self.best_result = result
        self._commit_evaluation_recipe(result, df_train, target_col)
        self.run_state_machine.transition(
            RunState.S_STABILITY_CHECK,
            reason="Development finalist ready for stability review",
        )
        self.run_state_machine.transition(
            RunState.S_FINALIST_SELECT,
            reason="Stability review completed",
        )
        self.run_state_machine.transition(
            RunState.S_FINALIST_FROZEN,
            reason="Finalist locked before confirmation evaluation",
        )
        self.run_state_machine.transition(
            RunState.S_CONFIRMATION,
            reason="Confirmation partition evaluation started",
        )

        outcome, confirmation_score, confirmation_error = self._evaluate_confirmation(
            result,
            df_confirmation,
            target_col,
        )
        self.confirmation_outcome = outcome
        self.confirmation_score = confirmation_score
        self.confirmation_error = confirmation_error
        self.run_state_machine.record_confirmation(outcome)

        if outcome != "PASS":
            logger.warning(
                "[V5 Confirmation] Finalist confirmation evaluated non-PASS: outcome=%s, score=%s, reason=%s",
                outcome,
                confirmation_score,
                confirmation_error,
            )
            # Prohibition: FAIL and INCONCLUSIVE confirmation outcomes must end
            # the study here and can never access the terminal partition.
            self._confirmation_failure_receipt(
                outcome=outcome,
                result=result,
                df_train=df_train,
                df_confirmation=df_confirmation,
                df_holdout=df_holdout,
            )
            self.run_state_machine.transition(
                RunState.S_END,
                reason=f"Confirmation {outcome}: terminal partition prohibited",
            )
            reason_code = (
                "CONFIRMATION_FLOOR_NOT_MET"
                if outcome == "FAIL"
                else "CONFIRMATION_UNCOMPUTABLE"
            )
            raise ConfirmationFailedError(outcome, reason_code)

        self._confirmation_pass_receipt(
            result=result,
            df_train=df_train,
            df_confirmation=df_confirmation,
            df_holdout=df_holdout,
        )
        self.run_state_machine.transition(
            RunState.S_TERMINAL_ELIGIBLE,
            reason="Confirmation PASS permits one terminal evaluation",
        )
        if self.config.get("decline_terminal_audit"):
            # ⛔ AN EXPLICIT DECLINE, NOT A FAILURE TO PROCEED. The caller asked to
            # halt at the confirmation verdict, so the terminal one-shot is
            # deliberately not spent.
            #
            # Terminal evaluation is RESERVE-THEN-EVALUATE with no compensation
            # path: record_evaluation(outcome="success") fires BEFORE
            # _evaluate_holdout, so an evaluation that raises spends the one-shot
            # on nothing. That ordering is correct -- it is the crash-safe
            # direction -- but it means terminal access carries an irreversible
            # action, and an acceptance run must not spend it incidentally.
            # See docs/TICKET-terminal-ledger-ordering.md.
            #
            # ⛔ S_TERMINAL_ELIGIBLE is reached and NOT advanced. The eligibility is
            # real and recorded; only the evaluation is declined.
            logger.info("[V5] Terminal audit DECLINED by caller "
                        "(decline_terminal_audit); one-shot not spent.")
            declined = dict(result)
            for terminal_key in (
                "holdout_score",
                "holdout_error",
                "holdout_metric_name",
                "holdout_metrics",
                "holdout_evidence_scope",
            ):
                declined.pop(terminal_key, None)
            return {
                **declined,
                "val_score": result.get("val_score"),
                "model": result.get("model"),
                "metric_name": result.get("metric_name"),
                "metrics": result.get("metrics", {}),
                "terminal_audit": False,
                "terminal_declined": True,
                "terminal_decline_reason": "decline_terminal_audit",
                "confirmation_outcome": outcome,
                "confirmation_score": confirmation_score,
                "confirmation_error": confirmation_error,
                "source": source,
                "loop": loop_num,
            }
        exported = self._terminal_audit_and_export(
            result,
            source,
            loop_num,
            df_holdout,
            target_col,
        )
        # This is the value channel consumed by the production wrapper.  A
        # normal return without this recorded PASS must never mean success.
        exported["confirmation_outcome"] = outcome
        exported["confirmation_score"] = confirmation_score
        exported["confirmation_error"] = confirmation_error
        return exported

    def _terminal_eval_request(self, result: dict[str, Any]) -> TerminalEvalRequest:
        """Construct the persistent terminal one-shot key for this locked finalist."""
        candidate_identity = {
            "model": result.get("model"),
            "params": result.get("params", {}),
            "feature_cols": result.get("feature_cols", []),
            "metric_name": result.get("metric_name"),
            "val_score": result.get("val_score"),
        }
        manifest_digest = hashlib.sha256(
            json.dumps(getattr(self, "benchmark_manifest", {}), sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        study_digest = hashlib.sha256(
            str(Path(self.run_dir).resolve()).encode("utf-8")
        ).hexdigest()
        return TerminalEvalRequest(
            candidate_artifact_digest=compute_artifact_digest(candidate_identity),
            manifest_digest=manifest_digest,
            benchmark_protocol_digest=manifest_digest,
            study_digest=study_digest,
            event_type="TERMINAL_EVAL",
        )

    def _terminal_audit_and_export(
        self,
        result: dict[str, Any],
        source: str,
        loop_num: int,
        df_holdout: pd.DataFrame,
        target_col: str,
    ) -> dict[str, Any]:
        """The sole holdout access path, after the development winner is locked."""
        if getattr(self, "confirmation_outcome", None) != "PASS":
            raise RuntimeError(
                "Terminal audit prohibition: confirmation outcome must be PASS before terminal access."
            )
        self._verify_persisted_confirmation_pass_receipt()

        terminal_request = self._terminal_eval_request(result)
        # record_evaluation performs the authoritative persistent refusal.  Do
        # not replace this with has_been_evaluated: denied attempts are retryable.
        self.terminal_eval_ledger.record_evaluation(
            terminal_request.compute_request_key(),
            None,
            outcome="success",
        )
        if self.run_state_machine.state != RunState.S_TERMINAL_ELIGIBLE:
            raise RuntimeError(
                "Terminal audit prohibition: terminal access requires S_TERMINAL_ELIGIBLE."
            )
        self.run_state_machine.transition(
            RunState.S_TERMINAL_EVAL,
            reason="Persistent terminal one-shot ledger accepted evaluation",
        )
        self._l2_capture_context = "holdout"
        try:
            holdout_score, holdout_error = self._evaluate_holdout(result, df_holdout, target_col)
        finally:
            self._l2_capture_context = None
        terminal = {
            "terminal_audit": True,
            "holdout_score": holdout_score,
            "holdout_error": holdout_error,
            "holdout_metric_name": getattr(self, "_terminal_holdout_metric_name", result.get("metric_name")),
            "holdout_metrics": getattr(self, "_terminal_holdout_metrics", {}),
            "manifest_id": getattr(self, "benchmark_manifest", {}).get("manifest_id"),
            "score_provenance": "terminal_holdout_after_development_lock",
        }
        try:
            (Path(self.run_dir) / "terminal_holdout_audit.json").write_text(
                json.dumps(terminal, indent=2, default=str), encoding="utf-8"
            )
        except Exception as exc:
            logger.warning("[V5] Failed to write terminal holdout audit: %s", exc)
        exported = self._export(
            result,
            source,
            loop_num,
            holdout_score=holdout_score,
            holdout_error=holdout_error,
            terminal_audit=True,
        )
        self.run_state_machine.transition(
            RunState.S_REPORT_FROZEN,
            reason="Terminal audit exported",
        )
        self.run_state_machine.transition(
            RunState.S_END,
            reason="Terminal report frozen",
        )
        return exported

    def _export(self, result: dict[str, Any], source: str, loop_num: int, df_holdout: pd.DataFrame = None, target_col: str = None, holdout_score: float = None, holdout_error: str | None = None, terminal_audit: bool = False) -> dict[str, Any]:
        """Write run artifacts to disk."""
        out = Path(self.run_dir)
        out.mkdir(parents=True, exist_ok=True)

        holdout_err = holdout_error
        if holdout_score is None:
            # Backwards-compatible direct unit-test entry point.  Production
            # pipeline calls always pass an already-audited terminal score.
            if df_holdout is not None and target_col is not None and not terminal_audit:
                self._l2_capture_context = "holdout"
                try:
                    holdout_score, holdout_err = self._evaluate_holdout(result, df_holdout, target_col)
                finally:
                    self._l2_capture_context = None
            else:
                holdout_err = "Holdout dataset or target column not supplied to export step."

        if holdout_score is None and not holdout_err:
            holdout_err = "Holdout evaluation returned null without an error message."

        requires_review = (holdout_score is None) or (self.feasibility_warning)

        confirmation_status = (
            getattr(self, "confirmation_outcome", None)
            if terminal_audit
            else "NOT_EVALUATED"
        )
        summary = {
            "source": source, "loop_number": loop_num,
            "val_score": result.get("val_score"),
            "primary_metric_name": result.get("metric_name"),
            "primary_best_score": result.get("val_score"),
            "development_metrics": result.get("metrics", {}),
            "holdout_score": holdout_score,
            "holdout_metric_name": getattr(self, "_terminal_holdout_metric_name", result.get("metric_name")),
            "holdout_metrics": getattr(self, "_terminal_holdout_metrics", {}),
            "holdout_error": holdout_err,
            "holdout_evidence_scope": "TERMINAL" if terminal_audit else "DEVELOPMENT",
            "confirmation_status": confirmation_status,
            "confirmation_receipt": None,
            "requires_review": requires_review,
            "model_family": result.get("model"),
            "params": result.get("params", {}),
            "feasibility_warning": self.feasibility_warning,
            "benchmark_manifest_id": getattr(self, "benchmark_manifest", {}).get("manifest_id"),
            "score_provenance": (
                "terminal_holdout_after_development_lock"
                if terminal_audit
                else "development_holdout_evidence_not_confirmation"
            ),
            "hypothesis_ledger": [h.__dict__ for h in self.ledger.hypotheses],
        }
        try:
            (out / "v5_run_summary.json").write_text(
                json.dumps(summary, indent=2, default=str), encoding="utf-8"
            )
        except Exception as exc:
            logger.warning("[V5] Failed to write run summary: %s", exc)

        # Save this completed run to the cross-run memory database
        try:
            dominant_issue = ""
            if self.ledger.hypotheses:
                dominant_issue = self.ledger.hypotheses[0].data_summary.get("dominant_issue", "")

            # Build list of hypotheses to save
            hypotheses_to_save = []
            for h in self.ledger.hypotheses:
                val_score = None
                val_std = None
                holdout_confirmed = None
                confirmation_status = "NOT_EVALUATED"
                confirmation_receipt = None
                failure_mode = None
                
                # Check if it was a cv_holdout_mismatch
                for attempt in h.previous_attempts:
                    if attempt.get("iteration") == h.iteration:
                        val_score = attempt.get("score")
                        holdout_confirmed = None
                        failure_mode = attempt.get("failure_mode")
                
                if h.iteration == loop_num:
                    val_score = result.get("val_score")
                    val_std = result.get("val_std")
                    # Export is not the authorised confirmation path.  A
                    # development/ordinary holdout score is evidence only;
                    # absent a criterion-evaluation receipt it is neither pass
                    # nor fail and must never be persisted as confirmation.
                    holdout_confirmed = None
                    confirmation_status = "NOT_EVALUATED"
                    confirmation_receipt = None
                
                hypotheses_to_save.append({
                    "iteration": h.iteration,
                    "action_plan": h.data_instructions,
                    "val_score": val_score if val_score is not None else h.data_summary.get("baseline_score_post", 0.0),
                    "val_std": val_std if val_std is not None else 0.0,
                    "holdout_confirmed": holdout_confirmed,
                    "confirmation_status": confirmation_status,
                    "confirmation_receipt": confirmation_receipt,
                    "failure_mode": failure_mode,
                    "requires_review": 1 if h.requires_review else 0,
                    "requires_review_reasons": h.requires_review_reasons,
                    "pydantic_retry_count": getattr(h, "pydantic_retry_count", 0),
                    "auditor_conflict_count": getattr(h, "auditor_conflict_count", 0)
                })

            from backend.memory.memory_manager import VixanaMemoryManager
            mem_mgr = VixanaMemoryManager()
            run_id = Path(self.run_dir).name
            status = "review_required" if source == "best_found_budget_exhausted" else "completed"
            mem_mgr.save_run(
                run_id=run_id,
                dataset_name=getattr(self, "dataset_name", "v5_dataset"),
                task_type=getattr(self, "task_type", "binary"),
                schema_version="2.0",
                rows=getattr(self, "rows", 100),
                cols=getattr(self, "cols", 10),
                class_ratio=getattr(self, "class_ratio", 1.0),
                missing_ratio=getattr(self, "missing_ratio", 0.0),
                num_numeric=getattr(self, "num_numeric", 5),
                num_categorical=getattr(self, "num_categorical", 5),
                dominant_issue=dominant_issue,
                feasibility_warning=self.feasibility_warning,
                hypotheses=hypotheses_to_save,
                status=status
            )
        except Exception as exc:
            logger.warning("[V5] Failed to persist run to DB: %s", exc)

        res_out = dict(result)
        res_out.update(summary)
        res_out["pipeline"] = result.get("pipeline")
        return res_out

    def _evaluate_escalation_triggers(self, current_loop_num: int, current_hypo: DataHypothesis) -> tuple[bool, str]:
        """
        Evaluate human-in-the-loop pause escalation triggers.
        Returns:
            (should_pause: bool, reason: str)
        """
        # Trigger 1: Feasibility + Holdout Mismatch
        if self.feasibility_warning:
            has_mismatch_this_iter = any(
                attempt.get("iteration") == current_loop_num and attempt.get("failure_mode") == "cv_holdout_mismatch"
                for attempt in self.ledger.all_failures()
            )
            if has_mismatch_this_iter:
                return True, "feasibility_warning is True and cv_holdout_mismatch occurred in the same iteration"

        # Trigger 2: Repeated Holdout Mismatch
        has_mismatch_current = any(
            attempt.get("iteration") == current_loop_num and attempt.get("failure_mode") == "cv_holdout_mismatch"
            for attempt in self.ledger.all_failures()
        )
        has_mismatch_prev = any(
            attempt.get("iteration") == current_loop_num - 1 and attempt.get("failure_mode") == "cv_holdout_mismatch"
            for attempt in self.ledger.all_failures()
        )
        if has_mismatch_current and has_mismatch_prev:
            return True, f"cv_holdout_mismatch occurred across 2 consecutive iterations ({current_loop_num - 1} and {current_loop_num})"

        # Trigger 3: Repeated Fallback Mode
        requires_review_count = sum(1 for h in self.ledger.hypotheses if getattr(h, "requires_review", False))
        if requires_review_count >= 2:
            return True, f"requires_review = True in {requires_review_count} iterations of the same run"

        return False, ""

    def _pause_and_exit(self, loop_num: int, reason: str, best_iter_result: dict[str, Any]) -> None:
        """Dump state to paused_hypothesis.json and save run state to database."""
        # 1. Save to paused_hypothesis.json
        latest_hypo = self.ledger.latest()
        state_dict = {
            "run_id": Path(self.run_dir).name,
            "iteration": loop_num,
            "pause_reason": reason,
            "best_val_score": best_iter_result.get("val_score", 0.0),
            "best_model": best_iter_result.get("model", "unknown"),
            "hypothesis": latest_hypo.__dict__ if latest_hypo else None
        }
        
        paused_file = Path(self.run_dir) / "paused_hypothesis.json"
        paused_file.write_text(json.dumps(state_dict, indent=2, default=str), encoding="utf-8")
        logger.info("[V5 Pipeline] Dumped pause state to %s", paused_file)
        
        # 2. Save run with status "paused_for_review" to DB
        try:
            from backend.memory.memory_manager import VixanaMemoryManager
            mem_mgr = VixanaMemoryManager()
            
            dominant_issue = ""
            if self.ledger.hypotheses:
                dominant_issue = self.ledger.hypotheses[0].data_summary.get("dominant_issue", "")

            # Build list of hypotheses to save
            hypotheses_to_save = []
            for h in self.ledger.hypotheses:
                val_score = None
                val_std = None
                holdout_confirmed = False
                failure_mode = None
                
                # Check if it was a cv_holdout_mismatch
                for attempt in h.previous_attempts:
                    if attempt.get("iteration") == h.iteration:
                        val_score = attempt.get("score")
                        holdout_confirmed = False
                        failure_mode = attempt.get("failure_mode")
                
                if h.iteration == loop_num:
                    val_score = best_iter_result.get("val_score")
                    val_std = best_iter_result.get("val_std")
                
                hypotheses_to_save.append({
                    "iteration": h.iteration,
                    "action_plan": h.data_instructions,
                    "val_score": val_score if val_score is not None else h.data_summary.get("baseline_score_post", 0.0),
                    "val_std": val_std if val_std is not None else 0.0,
                    "holdout_confirmed": holdout_confirmed,
                    "failure_mode": failure_mode,
                    "requires_review": 1 if h.requires_review else 0,
                    "requires_review_reasons": h.requires_review_reasons,
                    "pydantic_retry_count": getattr(h, "pydantic_retry_count", 0),
                    "auditor_conflict_count": getattr(h, "auditor_conflict_count", 0),
                    "is_paused": 1 if h.iteration == loop_num else 0,
                    "pause_reason": reason if h.iteration == loop_num else None
                })

            mem_mgr.save_run(
                run_id=Path(self.run_dir).name,
                dataset_name=getattr(self, "dataset_name", "v5_dataset"),
                task_type=getattr(self, "task_type", "binary"),
                schema_version="2.0",
                rows=getattr(self, "rows", 100),
                cols=getattr(self, "cols", 10),
                class_ratio=getattr(self, "class_ratio", 1.0),
                missing_ratio=getattr(self, "missing_ratio", 0.0),
                num_numeric=getattr(self, "num_numeric", 5),
                num_categorical=getattr(self, "num_categorical", 5),
                dominant_issue=dominant_issue,
                feasibility_warning=self.feasibility_warning,
                hypotheses=hypotheses_to_save,
                status="paused_for_review"
            )
        except Exception as exc:
            logger.warning("[V5] Failed to persist paused run to DB: %s", exc)
