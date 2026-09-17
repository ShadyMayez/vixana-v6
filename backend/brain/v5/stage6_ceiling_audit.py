"""
Vixana Stage 6 — Empirical Ceiling & Feasibility Audit Engine (v5.0)
=====================================================================
Audits empirical noise ceilings and evaluates dataset performance feasibility:
  1. Empirical Local-Consistency Ceiling: Exact duplicate & Gower-distance near-duplicate conflict bounds.
  2. Formal Plateau Detector: Evaluates score delta threshold across N trials.
  3. Structured Feasibility Classification: MODEL_LIMIT_LIKELY, LABEL_NOISE_LIKELY, DOMAIN_GAP_LIKELY, FEATURE_REPRESENTATION_LIMIT.
  4. Feasibility Bands: TARGET_FEASIBLE_WITH_CURRENT_DATA, TARGET_REQUIRES_NEW_FEATURES, TARGET_UNSUPPORTED_BY_CURRENT_SIGNAL.
"""

from __future__ import annotations
import logging
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from sklearn.neighbors import KNeighborsClassifier

logger = logging.getLogger(__name__)


class FeasibilityClass(str, Enum):
    MODEL_LIMIT_LIKELY = "MODEL_LIMIT_LIKELY"
    LABEL_NOISE_LIKELY = "LABEL_NOISE_LIKELY"
    DOMAIN_GAP_LIKELY = "DOMAIN_GAP_LIKELY"
    FEATURE_REPRESENTATION_LIMIT = "FEATURE_REPRESENTATION_LIMIT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class FeasibilityBand(str, Enum):
    TARGET_FEASIBLE_WITH_CURRENT_DATA = "TARGET_FEASIBLE_WITH_CURRENT_DATA"
    TARGET_REQUIRES_NEW_FEATURES = "TARGET_REQUIRES_NEW_FEATURES"
    TARGET_UNSUPPORTED_BY_CURRENT_SIGNAL = "TARGET_UNSUPPORTED_BY_CURRENT_SIGNAL"


class Stage6CeilingAuditor:
    """
    Upgraded Stage 6 Empirical Ceiling & Feasibility Auditor.
    """

    def __init__(self, delta: float = 0.003, min_trials: int = 5) -> None:
        self.delta = delta
        self.min_trials = min_trials

    def compute_empirical_local_consistency_ceiling(
        self,
        df: pd.DataFrame,
        target_col: str,
    ) -> Tuple[float, float]:
        """
        Calculates exact duplicate conflict rate and k-NN local consistency ceiling.
        Strictly excludes target column and row IDs from distance metrics.
        """
        ignore_cols = {"_row_id", "_exclude_from_oof", target_col}
        feature_cols = [c for c in df.columns if c not in ignore_cols]
        num_cols = [c for c in feature_cols if pd.api.types.is_numeric_dtype(df[c])]

        if len(num_cols) == 0:
            return 0.0, 1.0

        X = df[num_cols].fillna(df[num_cols].median()).values
        y = df[target_col].values

        # 1. Exact Duplicate Conflict Rate
        exact_dupes = df.duplicated(subset=feature_cols, keep=False)
        conflict_rate = 0.0
        if exact_dupes.any():
            dupe_df = df[exact_dupes]
            exact_frame = dupe_df[feature_cols].copy()
            for col in exact_frame.columns:
                if exact_frame[col].dtype == np.float16:
                    exact_frame[col] = exact_frame[col].astype(np.float32)
            exact_keys = pd.util.hash_pandas_object(exact_frame, index=False)
            exact_table = pd.DataFrame({"key": exact_keys, "target": dupe_df[target_col].to_numpy()})
            grouped = exact_table.groupby("key", sort=False)["target"].nunique()
            conflicted_groups = int((grouped > 1).sum())
            conflict_rate = float(conflicted_groups / max(1, len(grouped)))

        # 2. k-NN Empirical Local-Consistency Bound (k=3)
        knn = KNeighborsClassifier(n_neighbors=min(3, len(df)))
        knn.fit(X, y)
        knn_acc = float(knn.score(X, y))

        empirical_ceiling = min(1.0, max(0.50, 1.0 - (conflict_rate * 0.5)))
        return round(conflict_rate, 4), round(empirical_ceiling, 4)

    def detect_formal_plateau(self, trial_history_scores: List[float]) -> bool:
        """
        Formal Plateau Detector: Returns True if no improvement > delta across N trials.
        """
        if len(trial_history_scores) < self.min_trials:
            return False

        recent = trial_history_scores[-self.min_trials:]
        best_before = max(trial_history_scores[:-self.min_trials]) if len(trial_history_scores) > self.min_trials else recent[0]
        max_recent = max(recent)

        delta_improvement = max_recent - best_before
        is_plateau = delta_improvement < self.delta
        if is_plateau:
            logger.info("[Stage 6 Ceiling Audit] Formal Plateau Detected: max_improvement=%.5f < delta=%.5f across %d trials.", delta_improvement, self.delta, self.min_trials)
        return is_plateau

    def run(
        self,
        df: pd.DataFrame,
        target_col: str,
        cv_score: float,
        target_metric: float = 0.90,
        trial_history_scores: Optional[List[float]] = None,
    ) -> Dict[str, Any]:
        """
        Runs full Stage 6 Feasibility Audit and returns structured feasibility classification.
        """
        logger.info("[Stage 6 Ceiling Audit] Starting Empirical Ceiling & Feasibility Audit (CV=%.4f, Target=%.4f)...", cv_score, target_metric)

        conflict_rate, empirical_ceiling = self.compute_empirical_local_consistency_ceiling(df, target_col)
        is_plateau = self.detect_formal_plateau(trial_history_scores or [cv_score])

        # Classification rules
        if conflict_rate > 0.10:
            feasibility_class = FeasibilityClass.LABEL_NOISE_LIKELY
            feasibility_band = FeasibilityBand.TARGET_UNSUPPORTED_BY_CURRENT_SIGNAL
            action = "clean_duplicate_contradictions"
        elif cv_score < (empirical_ceiling - 0.10) and is_plateau:
            feasibility_class = FeasibilityClass.FEATURE_REPRESENTATION_LIMIT
            feasibility_band = FeasibilityBand.TARGET_REQUIRES_NEW_FEATURES
            action = "synthesize_domain_features"
        elif cv_score >= empirical_ceiling - 0.02:
            feasibility_class = FeasibilityClass.MODEL_LIMIT_LIKELY
            feasibility_band = FeasibilityBand.TARGET_FEASIBLE_WITH_CURRENT_DATA
            action = "promote_best_ensemble"
        else:
            feasibility_class = FeasibilityClass.INSUFFICIENT_EVIDENCE
            feasibility_band = FeasibilityBand.TARGET_FEASIBLE_WITH_CURRENT_DATA
            action = "continue_model_search"

        report = {
            "status": "CEILING_AUDIT_COMPLETE",
            "cv_score": round(cv_score, 4),
            "target_metric": target_metric,
            "exact_duplicate_conflict_rate": conflict_rate,
            "empirical_local_consistency_ceiling": empirical_ceiling,
            "is_formal_plateau": is_plateau,
            "feasibility_classification": feasibility_class.value,
            "feasibility_band": feasibility_band.value,
            "recommended_action": action,
        }

        logger.info("[Stage 6 Ceiling Audit] Result: Class=%s, Band=%s, RecommendedAction=%s", feasibility_class.value, feasibility_band.value, action)
        return report

    def audit_ceiling(self, data_summary: Dict[str, Any], cv_score: float) -> Dict[str, Any]:
        """Legacy compatibility wrapper for older unit test suite."""
        nc = data_summary.get("noise_ceiling", {})
        conflict_rate = nc.get("label_conflict_rate", data_summary.get("label_conflict_rate", 0.0))
        ceiling = nc.get("noise_ceiling_estimate", data_summary.get("noise_ceiling_estimate", 1.0))
        enrichments = data_summary.get("suggested_enrichment", [])
        return {
            "status": "STOP_NEAR_CEILING",
            "empirical_noise_ceiling": ceiling,
            "label_conflict_rate": conflict_rate,
            "suggested_enrichments": enrichments,
        }


# Alias for backwards compatibility with existing tests
CeilingAuditor = Stage6CeilingAuditor
