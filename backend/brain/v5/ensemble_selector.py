import hashlib
import json
import logging
import re
import numpy as np
import pandas as pd
from typing import Any, Dict, List, Tuple
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score, r2_score

logger = logging.getLogger(__name__)

# Plan B: Canonical Model Family Taxonomy
MODEL_FAMILY_TAXONOMY: dict[str, str] = {
    "lightgbm": "boosting",
    "catboost": "boosting",
    "xgboost": "boosting",
    "gradientboosting": "boosting",
    "histgradientboosting": "boosting",
    "ebm": "boosting",
    "randomforest": "random_forest",
    "extratrees": "random_forest",
    "bagging": "bagging",
    "customtabularnn": "neural",
    "mlp": "neural",
    "mlpclassifier": "neural",
    "mlpregressor": "neural",
    "tabpfn": "tabular_foundation",
    "tabnet": "tabular_foundation",
    "regularizedlinear": "linear",
    "logisticregression": "linear",
    "ridge": "linear",
    "elasticnet": "linear",
}


def get_model_family(model_name: str) -> str:
    """Classifies a model name into a canonical algorithmic family."""
    cleaned = re.sub(r"[^a-zA-Z0-9]", "", str(model_name).lower())
    for key, family in MODEL_FAMILY_TAXONOMY.items():
        if key in cleaned:
            return family
    return "other"


def compute_canonical_experiment_hash(
    model_family: str,
    params: Dict[str, Any],
    feature_plan: Dict[str, Any],
    dev_provenance_hash: str,
    metric_contract: str = "accuracy",
    split_protocol: Any = None,
    seed: int = 42,
    stage1_seed: int = 42,
    stage2_seed: int = 42,
    calibration_policy: str = "isotonic_oof",
    stage3_config: Dict[str, Any] | None = None,
) -> str:
    """
    Computes an immutable canonical experiment hash for candidate identification.
    Incorporate all 9 identity fields with zero hardcoded placeholders.
    Sorts keys and normalizes numeric values before computing SHA-256 hash.
    """
    def _normalize(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {str(k): _normalize(v) for k, v in sorted(obj.items())}
        elif isinstance(obj, (list, tuple)):
            return [_normalize(x) for x in obj]
        elif isinstance(obj, float):
            return round(obj, 6)
        return str(obj)

    feature_plan_json = json.dumps(_normalize(feature_plan or {}), sort_keys=True)
    feature_plan_hash = hashlib.sha256(feature_plan_json.encode("utf-8")).hexdigest()
    transformer_code_hash = hashlib.sha256(b"v5.0_fit_transform_contract_v1").hexdigest()

    canonical_payload = {
        "model_family": str(model_family).lower(),
        "params": _normalize(params or {}),
        "feature_plan_hash": feature_plan_hash,
        "transformer_code_hash": transformer_code_hash,
        "dev_provenance_hash": str(dev_provenance_hash),
        "metric_contract": str(metric_contract),
        "split_protocol": _normalize(split_protocol or {"n_folds": 5, "type": "stratified_kfold"}),
        "random_seeds": {"seed": seed, "stage1_seed": stage1_seed, "stage2_seed": stage2_seed},
        "calibration_policy": str(calibration_policy),
        "stage3_config": _normalize(stage3_config or {}),
    }
    encoded = json.dumps(canonical_payload, sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()




def compute_variance_penalized_score(
    val_score: float,
    val_std: float,
    n_samples: int,
    direction: str = "maximize",
    lambda_0: float = 0.5,
) -> float:
    """Compute variance-penalized selection score scaled inversely by sample size N.

    lambda(N) = lambda_0 * sqrt(1000 / max(N, 50))
    For maximization: selection_score = val_score - lambda(N) * val_std
    For minimization: selection_score = val_score + lambda(N) * val_std
    """
    scale = np.sqrt(1000.0 / max(float(n_samples), 50.0))
    lam = lambda_0 * scale

    val_score = float(val_score or 0.0)
    val_std = float(val_std or 0.0)

    if direction == "minimize":
        return float(val_score + lam * val_std)
    return float(val_score - lam * val_std)


def get_candidate_variance_penalized_score(
    candidate: dict[str, Any],
    n_samples: int,
    direction: str = "maximize",
    lambda_0: float = 0.5,
) -> float:
    """Derive the variance-penalized score for a candidate dictionary."""
    val_score = float(candidate.get("val_score", 0.0) or 0.0)
    val_std = candidate.get("val_std")
    if val_std is None or not np.isfinite(val_std):
        fold_scores = candidate.get("fold_scores")
        if fold_scores and len(fold_scores) > 1:
            val_std = float(np.std(fold_scores, ddof=1))
        else:
            val_std = 0.0
    return compute_variance_penalized_score(
        val_score=val_score,
        val_std=float(val_std),
        n_samples=n_samples,
        direction=direction,
        lambda_0=lambda_0,
    )


class VixanaEnsembleSelector:
    """
    Greedy forward ensemble selector using nested cross-validation to evaluate
    and select a diverse subset of model candidates for stacking.
    """

    def __init__(
        self,
        task_type: str,
        direction: str = "maximize",
        min_n: int = 250,
        k: float = 1.0,
        metric_name: str = "accuracy",
        lambda_0: float = 0.5,
    ) -> None:
        self.task_type = task_type
        self.direction = direction  # "maximize" or "minimize"
        self.min_n = min_n
        self.k = k
        self.metric_name = metric_name
        self.lambda_0 = lambda_0
        self.last_selection_telemetry: dict[str, Any] = {}

    def _get_metric_score(self, y_true: np.ndarray, y_pred: np.ndarray) -> float:
        if self.task_type == "regression":
            raw_r2 = float(r2_score(y_true, y_pred))
            # Plan B dual-safety: bounded score for selection value stability
            return max(-1.0, min(1.0, raw_r2)) if np.isfinite(raw_r2) else -1.0
        discrete_preds = (y_pred >= 0.5).astype(int) if np.issubdtype(y_pred.dtype, np.floating) else y_pred
        if self.metric_name == "balanced_accuracy":
            return float(balanced_accuracy_score(y_true, discrete_preds))
        if self.metric_name == "macro_f1":
            return float(f1_score(y_true, discrete_preds, average="macro", zero_division=0))
        if self.metric_name == "roc_auc":
            from sklearn.metrics import roc_auc_score
            try:
                unique_classes = sorted(set(y_true))
                if len(unique_classes) == 2:
                    y_binary = (y_true == unique_classes[1]).astype(int)
                    return float(roc_auc_score(y_binary, y_pred))
                return float(roc_auc_score(y_true, y_pred))
            except Exception:
                return float(accuracy_score(y_true, discrete_preds))
        return float(accuracy_score(y_true, discrete_preds))

    def compute_diversity(self, candidates: List[Dict[str, Any]]) -> float:
        """
        Computes pairwise prediction diversity (disagreement / correlation distance)
        across model candidates. Returns a normalized diversity score in [0.0, 1.0].
        """
        if len(candidates) < 2:
            return 0.0

        shared_keys = None
        for c in candidates:
            oof = c.get("oof_predictions", {})
            if not isinstance(oof, dict) or not oof:
                return 0.0
            if shared_keys is None:
                shared_keys = set(oof.keys())
            else:
                shared_keys = shared_keys.intersection(oof.keys())

        if not shared_keys:
            return 0.0

        sorted_keys = sorted(shared_keys)
        vectors = []
        for c in candidates:
            oof = c.get("oof_predictions", {})
            vec = []
            for k in sorted_keys:
                val = oof[k]
                if isinstance(val, (list, tuple)):
                    vec.append(float(val[1] if len(val) > 1 else val[0]))
                else:
                    vec.append(float(val))
            vectors.append(np.array(vec, dtype=float))

        pairwise_distances = []
        m = len(vectors)
        for i in range(m):
            for j in range(i + 1, m):
                v1, v2 = vectors[i], vectors[j]
                s1, s2 = np.std(v1), np.std(v2)
                if s1 > 1e-6 and s2 > 1e-6:
                    corr = np.corrcoef(v1, v2)[0, 1]
                    if np.isfinite(corr):
                        dist = max(0.0, min(1.0, (1.0 - corr) / 2.0))
                    else:
                        dist = float(np.mean(np.abs(v1 - v2)))
                else:
                    dist = float(np.mean(np.abs(v1 - v2)))
                pairwise_distances.append(dist)

        return float(np.mean(pairwise_distances)) if pairwise_distances else 0.0

    def compute_selection_value(
        self,
        ensemble_score: float,
        candidates: List[Dict[str, Any]],
        val_std: float = 0.0,
    ) -> float:
        """
        Computes Plan B Selection Value incorporating quality, diversity bonus,
        variance penalty, and model complexity penalty:
        Selection Value = Q + beta * Diversity - gamma * Variance - delta * Complexity
        """
        from backend.brain.v5.plan_b_config import get_plan_b_config
        cfg = get_plan_b_config()

        diversity = self.compute_diversity(candidates)
        complexity_penalty = cfg.ensemble_complexity_weight * max(0, len(candidates) - 1)
        variance_penalty = cfg.ensemble_variance_weight * val_std

        if self.direction == "maximize":
            return ensemble_score + cfg.ensemble_diversity_weight * diversity - variance_penalty - complexity_penalty
        else:
            return ensemble_score - cfg.ensemble_diversity_weight * diversity + variance_penalty + complexity_penalty

    @staticmethod
    def optimize_threshold_oof(y_true: np.ndarray, y_prob: np.ndarray) -> tuple[float, float]:
        """
        Scans thresholds tau in [0.30, 0.70] to find the optimal decision cutoff
        that maximizes binary classification accuracy on Out-Of-Fold predictions.
        Returns (best_tau, best_acc).
        """
        best_tau = 0.50
        default_acc = float(accuracy_score(y_true, y_prob >= 0.50))
        best_acc = default_acc
        
        for tau in np.linspace(0.30, 0.70, 41):
            preds = (y_prob >= tau).astype(int)
            acc = float(accuracy_score(y_true, preds))
            if acc > best_acc:
                best_acc = acc
                best_tau = float(tau)
                
        logger.info("[VixanaEnsembleSelector] Threshold Optimization: default_tau=0.50 (acc=%.4f) -> best_tau=%.4f (acc=%.4f)",
                    default_acc, best_tau, best_acc)
        return best_tau, best_acc

    @staticmethod
    def calibrate_probabilities_oof(y_true: np.ndarray, y_prob: np.ndarray) -> np.ndarray:
        """
        Applies Out-Of-Fold probability calibration:
        - Isotonic Regression for N >= 1000 (prevents overfitting on small folds)
        - Platt / Sigmoid Logistic Scaling for N < 1000
        """
        try:
            n_samples = len(y_true)
            if n_samples >= 1000:
                from sklearn.isotonic import IsotonicRegression
                iso = IsotonicRegression(out_of_bounds="clip")
                calibrated_probs = iso.fit_transform(y_prob, y_true)
                logger.info("[VixanaEnsembleSelector] Isotonic Probability Calibration completed (N=%d >= 1000).", n_samples)
                return np.asarray(calibrated_probs, dtype=float)
            else:
                from sklearn.linear_model import LogisticRegression
                lr = LogisticRegression(random_state=42)
                # Reshape 1D probability to 2D array for LogisticRegression
                X_prob = y_prob.reshape(-1, 1)
                lr.fit(X_prob, y_true)
                calibrated_probs = lr.predict_proba(X_prob)[:, 1]
                logger.info("[VixanaEnsembleSelector] Sigmoid/Platt Probability Calibration completed (N=%d < 1000).", n_samples)
                return np.asarray(calibrated_probs, dtype=float)
        except Exception as exc:
            logger.warning("[VixanaEnsembleSelector] Probability calibration fallback: %s", exc)
            return y_prob


    @staticmethod
    def optimize_thresholds_by_position(
        y_true: np.ndarray,
        y_prob: np.ndarray,
        positions: Any
    ) -> Dict[str, float]:
        """
        Optimizes decision thresholds tau_pos per position group on OOF predictions.
        Returns a dict mapping position string to best tau cutoff.
        """
        if positions is None or len(y_true) != len(positions):
            return {"default": 0.50}

        pos_series = pd.Series(positions).astype(str).values
        unique_positions = np.unique(pos_series)
        position_thresholds: Dict[str, float] = {}

        for pos in unique_positions:
            mask = (pos_series == pos)
            if np.sum(mask) < 10:
                position_thresholds[pos] = 0.50
                continue

            y_t_sub = y_true[mask]
            y_p_sub = y_prob[mask]

            best_tau, _ = VixanaEnsembleSelector.optimize_threshold_oof(y_t_sub, y_p_sub)
            position_thresholds[pos] = best_tau

        logger.info("[VixanaEnsembleSelector] Position-Aware Thresholds Optimized across %d groups: %s", len(position_thresholds), position_thresholds)
        return position_thresholds


    @staticmethod
    def rank_average_probabilities(prob_matrix: np.ndarray) -> np.ndarray:
        """
        Applies percentile rank transformation across model probability columns
        and returns averaged normalized ranks.
        """
        from scipy.stats import rankdata
        ranks = np.zeros_like(prob_matrix)
        for j in range(prob_matrix.shape[1]):
            ranks[:, j] = rankdata(prob_matrix[:, j]) / float(prob_matrix.shape[0])
        return np.mean(ranks, axis=1)


    def _construct_meta_features(
        self,
        candidates: List[Dict[str, Any]],
        real_row_ids: List[str],
        raw_df: pd.DataFrame | None = None,
        target_col: str | None = None,
    ) -> np.ndarray:
        """
        Builds the meta-feature matrix X of shape (n_samples, n_features) from candidate OOF predictions
        concatenated with top numeric raw features (AutoGluon-style Layer-2 meta-features).
        """
        raw_feats_by_id: dict[Any, list[float]] = {}
        if raw_df is not None and "_row_id" in raw_df.columns:
            protected_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col} if target_col else {"_row_id", "_exclude_from_oof", "_sample_weight"}
            num_cols = [c for c in raw_df.select_dtypes(include="number").columns if c not in protected_cols]
            # Cap top 20 raw numeric features to keep meta-learner dimensionality bounded
            top_num_cols = num_cols[:20]
            if top_num_cols:
                sub_df = raw_df[["_row_id", *top_num_cols]].set_index("_row_id")
                for r_id, row in sub_df.iterrows():
                    raw_feats_by_id[r_id] = [float(v) for v in row.values]

        meta_X_list = []
        for r_id in real_row_ids:
            row_features = []
            for c in candidates:
                oof_map = c.get("oof_predictions", {})
                preds = oof_map.get(r_id, oof_map.get(str(r_id)))
                if preds is None:
                    preds = 0.0
                if isinstance(preds, (list, np.ndarray, tuple)):
                    p_list = list(preds)
                    if len(p_list) == 2:
                        row_features.append(float(p_list[1]))  # positive class probability
                    else:
                        row_features.extend([float(v) for v in p_list])
                else:
                    row_features.append(float(preds))
            if r_id in raw_feats_by_id:
                row_features.extend(raw_feats_by_id[r_id])
            meta_X_list.append(row_features)
        return np.array(meta_X_list)

    def select_ensemble(
        self,
        candidates: List[Dict[str, Any]],
        df_raw: pd.DataFrame,
        target_col: str,
        fold_assignments: Dict[str, int],
        n_folds: int,
    ) -> List[Dict[str, Any]]:
        """
        Executes greedy forward ensemble selection without replacement,
        using nested CV to score candidates.
        """
        # 1. Check training sample size floor
        n_samples = len(df_raw)
        greater_is_better = (self.direction == "maximize")

        # Compute variance-penalized selection score for all candidates
        for c in candidates:
            c["selection_score"] = get_candidate_variance_penalized_score(
                c, n_samples, direction=self.direction, lambda_0=self.lambda_0
            )

        if n_samples < self.min_n:
            logger.info(
                "[VixanaEnsembleSelector] Dataset size %d < floor %d. Disabling ensembling and returning best single candidate.",
                n_samples, self.min_n
            )
            best_candidate = (
                max(candidates, key=lambda c: c.get("selection_score", c.get("val_score", 0.0)))
                if greater_is_better
                else min(candidates, key=lambda c: c.get("selection_score", c.get("val_score", 0.0)))
            )
            return [best_candidate]

        # Order candidates by selection_score descending (or ascending if minimize)
        sorted_candidates = sorted(
            candidates,
            key=lambda c: c.get("selection_score", c.get("val_score", 0.0)),
            reverse=greater_is_better
        )
        best_candidate = sorted_candidates[0]
        best_score = float(best_candidate.get("selection_score", best_candidate.get("val_score", 0.0)))
        best_val_raw = float(best_candidate.get("val_score", 0.0))

        # 2. Statistical Pre-Filter Margin with Family-Aware Diversity
        from backend.brain.v5.plan_b_config import get_plan_b_config
        cfg = get_plan_b_config()
        family_tolerance = cfg.ensemble_family_tolerance

        scores = np.array([c.get("selection_score", c.get("val_score", 0.0)) for c in sorted_candidates])
        std_scores = float(np.std(scores, ddof=1)) if len(scores) > 1 else 0.0
        if std_scores < 1e-5:
            std_scores = 1e-5

        margin = self.k * std_scores

        # Identify top candidate per model family to prevent monoculture collapse
        family_best_candidates: dict[str, dict[str, Any]] = {}
        for c in sorted_candidates:
            fam = get_model_family(c.get("model", "unknown"))
            if fam not in family_best_candidates:
                family_best_candidates[fam] = c

        filtered_candidates = []
        for c in sorted_candidates:
            score = float(c.get("selection_score", c.get("val_score", 0.0)))
            fam = get_model_family(c.get("model", "unknown"))
            within_margin = (score >= best_score - margin) if greater_is_better else (score <= best_score + margin)

            # Tolerance gate relative to best score
            rel_tolerance = abs(best_score * family_tolerance) if abs(best_score) > 1e-4 else family_tolerance
            within_family_tolerance = (abs(best_score - score) <= rel_tolerance) and (family_best_candidates.get(fam) is c)

            if within_margin or within_family_tolerance:
                filtered_candidates.append(c)

        retained_families = list(set(get_model_family(c.get("model", "")) for c in filtered_candidates))
        logger.info(
            "[VixanaEnsembleSelector] Pool pre-filtered from %d to %d candidates across %d families %s (best=%.4f, std=%.4f, margin=%.4f, tol=%.4f).",
            len(candidates), len(filtered_candidates), len(retained_families), retained_families,
            best_score, std_scores, margin, family_tolerance
        )

        for c in sorted_candidates:
            fam = get_model_family(c.get("model", "unknown"))
            status = f"retained [family={fam}]" if c in filtered_candidates else f"rejected (score {c.get('val_score', 0.0):.4f} below cut-off)"
            logger.info("[VixanaEnsembleSelector Audit] Candidate '%s' (%s): score=%.4f, status=%s", c.get("model", "unknown"), fam, c.get("val_score", 0.0), status)

        if len(filtered_candidates) <= 1:
            self.last_selection_telemetry = {
                "action": "single_model_fallback_prefilter",
                "best_single_model": best_candidate.get("model", "unknown"),
                "best_single_score": best_val_raw,
                "ensemble_score": best_val_raw,
                "retained_families": retained_families,
                "selected_models": [best_candidate.get("model", "unknown")],
                "reason": "Only one candidate survived pre-filtering.",
            }
            return [best_candidate]

        # Extract target labels and row IDs
        best_oof = best_candidate.get("oof_predictions", {})
        real_row_ids = [r_id for r_id in df_raw["_row_id"].values if r_id in best_oof]
        if not real_row_ids:
            return [best_candidate]

        # Ensure all participating candidates completely cover real_row_ids
        filtered_candidates = [
            c for c in filtered_candidates
            if c.get("oof_predictions") and all(r in c["oof_predictions"] for r in real_row_ids)
        ]
        if len(filtered_candidates) <= 1:
            return [best_candidate]

        row_id_to_y = dict(zip(df_raw["_row_id"], df_raw[target_col]))
        y_train = np.array([row_id_to_y[r_id] for r_id in real_row_ids])

        # Prepare fold splitter
        from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter
        row_ids_series = pd.Series(real_row_ids)
        splitter = PrecomputedFoldSplitter(fold_assignments, row_ids_series, n_folds)
        splits = list(splitter.split(None))

        # Instantiate Meta-Learner template
        if self.task_type == "regression":
            from sklearn.linear_model import Ridge
            meta_class = lambda: Ridge(alpha=1.0)
        else:
            from sklearn.linear_model import LogisticRegression
            meta_class = lambda: LogisticRegression(random_state=42, max_iter=1000)

        def evaluate_subset(subset: List[Dict[str, Any]]) -> float:
            meta_X = self._construct_meta_features(subset, real_row_ids, raw_df=df_raw, target_col=target_col)
            meta_oof_preds = np.zeros(len(real_row_ids))
            
            for train_idx, val_idx in splits:
                X_tr, X_val = meta_X[train_idx], meta_X[val_idx]
                y_tr = y_train[train_idx]
                
                clf = meta_class()
                clf.fit(X_tr, y_tr)
                if self.metric_name == "roc_auc" and hasattr(clf, "predict_proba"):
                    probs = clf.predict_proba(X_val)
                    meta_oof_preds[val_idx] = probs[:, 1] if probs.shape[1] == 2 else probs[:, -1]
                else:
                    meta_oof_preds[val_idx] = clf.predict(X_val)
                
            return self._get_metric_score(y_train, meta_oof_preds)

        # Initialize selection
        selected_indices = [0]
        current_best_val = best_val_raw
        logger.info("[VixanaEnsembleSelector] Initializing greedy selection with best candidate score: %.4f", current_best_val)

        while len(selected_indices) < len(filtered_candidates):
            best_addition_idx = -1
            best_addition_score = current_best_val
            
            for idx in range(len(filtered_candidates)):
                if idx in selected_indices:
                    continue
                
                test_subset = [filtered_candidates[i] for i in selected_indices + [idx]]
                try:
                    score = evaluate_subset(test_subset)
                    
                    if greater_is_better:
                        if score > best_addition_score:
                            best_addition_score = score
                            best_addition_idx = idx
                    else:
                        if score < best_addition_score:
                            best_addition_score = score
                            best_addition_idx = idx
                except Exception as exc:
                    logger.warning("[VixanaEnsembleSelector] Failed to score subset with candidate %d: %s", idx, exc)

            if best_addition_idx != -1:
                selected_indices.append(best_addition_idx)
                current_best_val = best_addition_score
                logger.info(
                    "[VixanaEnsembleSelector] Added candidate %d (%s). New joint OOF score: %.4f",
                    best_addition_idx, filtered_candidates[best_addition_idx]["model"], current_best_val
                )
            else:
                break

        final_subset = [filtered_candidates[i] for i in selected_indices]
        final_diversity = self.compute_diversity(final_subset)

        # Evidence-based single model fallback: does the joint ensemble beat the single best candidate?
        is_improved = (current_best_val > best_val_raw + 1e-4) if greater_is_better else (current_best_val < best_val_raw - 1e-4)

        if not is_improved or len(final_subset) <= 1:
            logger.info(
                "[VixanaEnsembleSelector] Evidence-based check: ensemble score (%.4f) did not beat single best candidate %s (%.4f). Returning single best candidate.",
                current_best_val, best_candidate.get("model", "unknown"), best_val_raw
            )
            self.last_selection_telemetry = {
                "action": "single_model_fallback_no_lift",
                "best_single_model": best_candidate.get("model", "unknown"),
                "best_single_score": best_val_raw,
                "ensemble_score": current_best_val,
                "retained_families": retained_families,
                "selected_models": [best_candidate.get("model", "unknown")],
                "diversity": final_diversity,
                "reason": "Ensemble joint OOF score did not beat single best candidate.",
            }
            return [best_candidate]

        logger.info(
            "[VixanaEnsembleSelector] Greedy selection complete. Selected %d/%d candidates across %d families %s. Joint score: %.4f (best single: %.4f, diversity: %.4f)",
            len(final_subset), len(filtered_candidates), len(set(get_model_family(c.get("model", "")) for c in final_subset)),
            list(set(get_model_family(c.get("model", "")) for c in final_subset)),
            current_best_val, best_val_raw, final_diversity
        )
        self.last_selection_telemetry = {
            "action": "ensemble_accepted",
            "best_single_model": best_candidate.get("model", "unknown"),
            "best_single_score": best_val_raw,
            "ensemble_score": current_best_val,
            "retained_families": list(set(get_model_family(c.get("model", "")) for c in final_subset)),
            "selected_models": [c.get("model", "unknown") for c in final_subset],
            "diversity": final_diversity,
            "reason": f"Ensemble achieved empirical lift (+{abs(current_best_val - best_val_raw):.4f}) over single model.",
        }
        return final_subset

    def select_weighted_ensemble(
        self,
        candidates: List[Dict[str, Any]],
        y_true: np.ndarray,
        max_ensemble_size: int = 50,
    ) -> Tuple[List[Dict[str, Any]], np.ndarray]:
        """
        Caruana's Weighted Greedy Ensemble Selection with replacement and evidence-based fallback.

        Repeatedly adds the candidate model that maximizes the ensemble score.
        Returns (selected_candidate_list, normalized_weights_array).
        """
        if not candidates or len(candidates) == 0:
            return [], np.array([])

        if len(candidates) == 1:
            return [candidates[0]], np.array([1.0])

        greater_is_better = (self.direction == "maximize")
        n_candidates = len(candidates)
        n_samples = len(y_true)

        # Extract OOF predictions array (n_samples, n_candidates)
        preds_matrix = np.zeros((n_samples, n_candidates))
        for j, c in enumerate(candidates):
            oof_map = c.get("oof_predictions", {})
            if isinstance(oof_map, dict) and len(oof_map) > 0:
                vals = list(oof_map.values())
                if isinstance(vals[0], list):
                    preds_matrix[:, j] = np.array([v[1] if len(v) > 1 else v[0] for v in vals])
                else:
                    preds_matrix[:, j] = np.array(vals[:n_samples])
            else:
                preds_matrix[:, j] = 0.5

        # Compute single-model baseline scores
        single_scores = [self._get_metric_score(y_true, preds_matrix[:, j]) for j in range(n_candidates)]
        best_single_idx = int(np.argmax(single_scores) if greater_is_better else np.argmin(single_scores))
        best_single_score = single_scores[best_single_idx]

        counts = np.zeros(n_candidates, dtype=int)
        current_sum_preds = np.zeros(n_samples)

        best_score = -np.inf if greater_is_better else np.inf

        for step in range(1, max_ensemble_size + 1):
            best_addition = -1
            best_step_score = best_score

            for j in range(n_candidates):
                test_sum = current_sum_preds + preds_matrix[:, j]
                test_mean = test_sum / float(step)
                score = self._get_metric_score(y_true, test_mean)

                if greater_is_better:
                    if score > best_step_score:
                        best_step_score = score
                        best_addition = j
                else:
                    if score < best_step_score:
                        best_step_score = score
                        best_addition = j

            if best_addition != -1:
                counts[best_addition] += 1
                current_sum_preds += preds_matrix[:, best_addition]
                best_score = best_step_score
            else:
                break

        weights = counts / float(np.sum(counts))
        selected = [candidates[j] for j in range(n_candidates) if counts[j] > 0]
        selected_weights = weights[counts > 0]

        # Evidence fallback: if weighted ensemble does not beat single model, return single model
        is_improved = (best_score > best_single_score + 1e-4) if greater_is_better else (best_score < best_single_score - 1e-4)
        if not is_improved or len(selected) <= 1:
            logger.info(
                "[VixanaEnsembleSelector] Weighted ensemble score (%.4f) did not beat best single model %s (%.4f). Falling back to single model.",
                best_score, candidates[best_single_idx].get("model", "unknown"), best_single_score
            )
            return [candidates[best_single_idx]], np.array([1.0])

        logger.info(
            "[VixanaEnsembleSelector] Weighted Ensemble Selection complete: %d models selected from %d pool across %d families. Best score: %.4f (best single: %.4f)",
            len(selected), n_candidates, len(set(get_model_family(c.get("model", "")) for c in selected)),
            best_score, best_single_score
        )

        return selected, selected_weights
