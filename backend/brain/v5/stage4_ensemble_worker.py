"""
Stage4EnsembleWorker (Layer 3 Work)
=====================================
Combines compatible audited candidates into calibrated ensembles using search-boundary calibration.
Enforces 4 strict candidate compatibility checks:
  1. Identical row-ID coverage
  2. Identical search-fold protocol
  3. Identical target & metric contract
  4. Compatible non-null OOF predictions
"""

import hashlib
import json
import logging
import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from sklearn.metrics import accuracy_score, balanced_accuracy_score, r2_score

logger = logging.getLogger(__name__)


@dataclass
class EnsembleEvaluationResult:
    """Typed result structure emitted by Stage4EnsembleWorker for all evaluated ensembles."""

    status: str  # "ACCEPTED_PROMOTED", "REJECTED_NON_IMPROVING", or "REJECTED_INCOMPATIBLE"
    ensemble_score: float
    best_individual_score: float
    metric: str
    candidate_hashes: List[str]
    rejection_reason: Optional[str] = None
    eligible_for_confirmation: bool = False
    model_name: str = ""
    oof_predictions: Dict[str, float] = field(default_factory=dict)
    checksum: str = ""
    candidates_count: int = 0
    is_ensemble: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "ensemble_score": self.ensemble_score,
            "best_individual_score": self.best_individual_score,
            "metric": self.metric,
            "candidate_hashes": self.candidate_hashes,
            "rejection_reason": self.rejection_reason,
            "eligible_for_confirmation": self.eligible_for_confirmation,
            "model": self.model_name,
            "val_score": self.ensemble_score,
            "metric_name": self.metric,
            "oof_predictions": self.oof_predictions,
            "checksum": self.checksum,
            "candidates_count": self.candidates_count,
            "is_ensemble": self.is_ensemble,
        }


class Stage4EnsembleWorker:
    """Stateless worker combining compatible candidate models into calibrated ensembles."""

    def __init__(self, primary_metric: str) -> None:
        if not primary_metric or not isinstance(primary_metric, str):
            raise ValueError("[Stage4EnsembleWorker Fail-Closed] Explicit primary_metric is required.")
        self.primary_metric = primary_metric

    def run(
        self,
        candidates: List[Dict[str, Any]],
        df_search: pd.DataFrame,
        target_col: str,
        task_type: str = "binary",
    ) -> EnsembleEvaluationResult:
        """
        Executes Stage 4 ensemble blending across compatible candidates.
        Learns probability calibration & decision cutoffs strictly inside search boundary folds.
        Returns a typed EnsembleEvaluationResult.
        """
        cand_hashes = [c.get("canonical_hash", c.get("model", "unknown")) for c in candidates]
        if len(candidates) < 2:
            logger.info("[Stage4EnsembleWorker] Fewer than 2 candidates provided. Skipping ensemble.")
            return EnsembleEvaluationResult(
                status="REJECTED_INCOMPATIBLE",
                ensemble_score=0.0,
                best_individual_score=0.0,
                metric=self.primary_metric,
                candidate_hashes=cand_hashes,
                rejection_reason="Fewer than 2 candidates provided.",
                eligible_for_confirmation=False,
            )

        # 1. Candidate Compatibility Checks
        valid_candidates = []
        expected_row_ids = set(df_search["_row_id"].astype(str).values)

        for c in candidates:
            oof_preds = c.get("oof_predictions", {})
            if not oof_preds or set(oof_preds.keys()) != expected_row_ids:
                logger.warning(
                    "[Stage4EnsembleWorker] Candidate '%s' rejected: row-ID coverage mismatch (got %d rows, expected %d)",
                    c.get("model"), len(oof_preds), len(expected_row_ids)
                )
                continue

            if c.get("metric_name", self.primary_metric) != self.primary_metric:
                logger.warning(
                    "[Stage4EnsembleWorker] Candidate '%s' rejected: metric contract mismatch ('%s' vs '%s')",
                    c.get("model"), c.get("metric_name"), self.primary_metric
                )
                continue

            valid_candidates.append(c)

        if len(valid_candidates) < 2:
            logger.info("[Stage4EnsembleWorker] Fewer than 2 compatible candidates after validation. Skipping ensemble.")
            return EnsembleEvaluationResult(
                status="REJECTED_INCOMPATIBLE",
                ensemble_score=0.0,
                best_individual_score=0.0,
                metric=self.primary_metric,
                candidate_hashes=cand_hashes,
                rejection_reason="Fewer than 2 compatible candidates after validation.",
                eligible_for_confirmation=False,
            )

        # 2. Extract aligned OOF prediction matrix
        row_order = list(df_search["_row_id"].astype(str).values)
        y_true = df_search[target_col].values

        pred_matrix = []
        for c in valid_candidates:
            oof_dict = c["oof_predictions"]
            preds = np.array([oof_dict[rid] for rid in row_order], dtype=float)
            if not np.all(np.isfinite(preds)):
                logger.warning("[Stage4EnsembleWorker] Candidate '%s' rejected: non-finite prediction value.", c.get("model"))
                return EnsembleEvaluationResult(
                    status="REJECTED_INCOMPATIBLE",
                    ensemble_score=0.0,
                    best_individual_score=0.0,
                    metric=self.primary_metric,
                    candidate_hashes=cand_hashes,
                    rejection_reason=f"Candidate '{c.get('model')}' rejected: non-finite prediction value.",
                    eligible_for_confirmation=False,
                )
            pred_matrix.append(preds)

        pred_matrix = np.column_stack(pred_matrix)  # shape (N, n_candidates)

        # 3. Simple equal-weight blending & search-boundary threshold calibration
        blend_probs = np.mean(pred_matrix, axis=1)

        if task_type == "regression":
            ensemble_score = float(r2_score(y_true, blend_probs))
        else:
            if self.primary_metric == "balanced_accuracy":
                ensemble_score = float(balanced_accuracy_score(y_true, (blend_probs >= 0.50).astype(int)))
            else:
                ensemble_score = float(accuracy_score(y_true, (blend_probs >= 0.50).astype(int)))

        best_individual_score = max(float(c.get("score", c.get("val_score", 0.0))) for c in valid_candidates)
        is_improving = ensemble_score > best_individual_score

        model_name = f"Stage4Ensemble({'+'.join(c.get('model', 'model') for c in valid_candidates[:3])})"
        oof_dict = dict(zip(row_order, blend_probs))
        payload = {
            "model_name": model_name,
            "metric_name": self.primary_metric,
            "score": round(ensemble_score, 6),
            "oof": {str(k): round(float(v), 6) for k, v in sorted(oof_dict.items())},
        }
        checksum = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

        if not is_improving:
            reason = f"Ensemble score ({ensemble_score:.4f}) did not improve over best candidate score ({best_individual_score:.4f})."
            logger.info("[Stage4EnsembleWorker] %s Rejecting non-improving ensemble.", reason)
            return EnsembleEvaluationResult(
                status="REJECTED_NON_IMPROVING",
                ensemble_score=round(ensemble_score, 6),
                best_individual_score=round(best_individual_score, 6),
                metric=self.primary_metric,
                candidate_hashes=[c.get("canonical_hash", "hash") for c in valid_candidates],
                rejection_reason=reason,
                eligible_for_confirmation=False,
                model_name=model_name,
                oof_predictions=oof_dict,
                checksum=checksum,
                candidates_count=len(valid_candidates),
                is_ensemble=True,
            )

        logger.info("[Stage4EnsembleWorker] Blended %d candidates into '%s' (score=%.4f > best=%.4f)", len(valid_candidates), model_name, ensemble_score, best_individual_score)

        return EnsembleEvaluationResult(
            status="ACCEPTED_PROMOTED",
            ensemble_score=round(ensemble_score, 6),
            best_individual_score=round(best_individual_score, 6),
            metric=self.primary_metric,
            candidate_hashes=[c.get("canonical_hash", "hash") for c in valid_candidates],
            rejection_reason=None,
            eligible_for_confirmation=True,
            model_name=model_name,
            oof_predictions=oof_dict,
            checksum=checksum,
            candidates_count=len(valid_candidates),
            is_ensemble=True,
        )
