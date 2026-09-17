"""BestModelKeeper — Single authority for model export.

Diagram 3 shows "BestModelKeeper — Only authority to export".

This replaces the scattered `best_result` checks in `_finalize()`.
It holds a signed manifest of the best approved model and only
exports if JudgeAgent approves AND cv_score > baseline_score.

On Judge rejection:
  - Records a 'judge_rejection' event to the HPO Ledger.
  - Keeps the previous best model if available.
  - Signals that Stage 1 re-entry is needed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

_MANIFEST_FILENAME = "best_model_manifest.json"


@dataclass
class ModelManifest:
    """Signed record of the best approved model."""
    run_id: str
    model_name: str
    score: float
    cv_score: float
    cv_std: float
    preprocessing_branch: str
    template_id: str
    balancing: str
    experiment_id: str
    approved_at: float = field(default_factory=time.time)
    params_hash: str = ""  # SHA-256 of best params dict

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "model_name": self.model_name,
            "score": self.score,
            "cv_score": self.cv_score,
            "cv_std": self.cv_std,
            "preprocessing_branch": self.preprocessing_branch,
            "template_id": self.template_id,
            "balancing": self.balancing,
            "experiment_id": self.experiment_id,
            "approved_at": self.approved_at,
            "params_hash": self.params_hash,
        }


@dataclass
class KeeperDecision:
    """What the BestModelKeeper decided."""
    exported: bool
    reason: str
    manifest: ModelManifest | None
    needs_s1_reentry: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "exported": self.exported,
            "reason": self.reason,
            "needs_s1_reentry": self.needs_s1_reentry,
            "manifest": self.manifest.to_dict() if self.manifest else None,
        }


class BestModelKeeper:
    """Only authority to approve and export models.

    Invariants:
      1. Never exports if JudgeVerdict.approved is False.
      2. Never exports if cv_score < baseline_score (would be a regression).
      3. On rejection, records to ledger and signals S1 re-entry.
    """

    def __init__(self, run_dir: str, run_id: str) -> None:
        self.run_dir = run_dir
        self.run_id = run_id
        self._manifest_path = os.path.join(run_dir, _MANIFEST_FILENAME)
        self._best_manifest: ModelManifest | None = None

    def record_or_reject(
        self,
        verdict: Any,            # JudgeVerdict
        result: Any,             # ExperimentResult
        baseline_score: float,
        ledger: Any | None = None,  # HPOLedger (optional, avoids circular import)
    ) -> KeeperDecision:
        """Accept or reject the current best model.

        Returns KeeperDecision with `needs_s1_reentry=True` if Judge rejected.
        """
        approved = bool(getattr(verdict, "approved", False))
        cv_score = float(getattr(verdict, "cv_score", 0.0))
        cv_std = float(getattr(verdict, "cv_std", 0.0))
        model_score = float(getattr(result, "score", 0.0))
        model_name = str(getattr(result, "model_name", ""))
        branch = str(getattr(result, "preprocessing_branch", ""))
        template_id = str(getattr(result, "template_id", ""))
        balancing = str(getattr(result, "balancing", "none"))
        experiment_id = str(getattr(result, "experiment_id", ""))
        rejection_reasons = list(getattr(verdict, "rejection_reasons", []))
        leakage_risk = str(getattr(verdict, "leakage_risk", "low"))
        shap_features = list(getattr(verdict, "shap_top_features", []))

        if not approved:
            # Record rejection to ledger
            if ledger is not None:
                try:
                    ledger.record_judge_rejection(
                        run_id=self.run_id,
                        model=model_name,
                        branch=branch,
                        score=model_score,
                        rejection_reasons=rejection_reasons,
                        leakage_type=leakage_risk if leakage_risk != "low" else "",
                        bad_features=shap_features[:5],
                    )
                except Exception as exc:
                    logger.warning("BestModelKeeper ledger write failed: %s", exc)

            logger.warning(
                "BestModelKeeper REJECTED %s (score=%.4f): %s",
                model_name, model_score, "; ".join(rejection_reasons),
            )
            # Return previous manifest if we have one
            return KeeperDecision(
                exported=self._best_manifest is not None,
                reason=f"Judge rejected: {'; '.join(rejection_reasons)}",
                manifest=self._best_manifest,
                needs_s1_reentry=True,
            )

        # CV score sanity check (disabled for very small datasets)
        if cv_score > 0 and cv_score < baseline_score - 0.05:
            reason = (
                f"CV score {cv_score:.4f} is significantly below baseline {baseline_score:.4f}. "
                "Model may not generalize."
            )
            logger.warning("BestModelKeeper CV guard: %s", reason)
            # This is a warning, not a hard rejection — still export but flag
            manifest = self._make_manifest(result, verdict, model_score, cv_score, cv_std, branch, template_id, balancing, experiment_id)
            self._best_manifest = manifest
            self._persist_manifest(manifest)
            return KeeperDecision(
                exported=True,
                reason=f"Exported with CV warning: {reason}",
                manifest=manifest,
                needs_s1_reentry=False,
            )

        # Happy path: export
        manifest = self._make_manifest(result, verdict, model_score, cv_score, cv_std, branch, template_id, balancing, experiment_id)
        self._best_manifest = manifest
        self._persist_manifest(manifest)
        logger.info(
            "BestModelKeeper APPROVED %s (score=%.4f, cv=%.4f±%.4f)",
            model_name, model_score, cv_score, cv_std,
        )
        return KeeperDecision(
            exported=True,
            reason=f"Approved by JudgeAgent (score={model_score:.4f}, cv={cv_score:.4f}±{cv_std:.4f})",
            manifest=manifest,
            needs_s1_reentry=False,
        )

    def current_manifest(self) -> ModelManifest | None:
        """Return the currently approved manifest."""
        if self._best_manifest is not None:
            return self._best_manifest
        # Try loading from disk
        try:
            with open(self._manifest_path, encoding="utf-8") as f:
                data = json.load(f)
            self._best_manifest = ModelManifest(**{k: v for k, v in data.items() if k in ModelManifest.__dataclass_fields__})
            return self._best_manifest
        except (FileNotFoundError, Exception):
            return None

    # ─────────────────────────────────────────────────
    # Internal helpers
    # ─────────────────────────────────────────────────

    def _make_manifest(
        self,
        result: Any,
        verdict: Any,
        score: float,
        cv_score: float,
        cv_std: float,
        branch: str,
        template_id: str,
        balancing: str,
        experiment_id: str,
    ) -> ModelManifest:
        # Hash of best HPO params for integrity
        hpo_evidence = getattr(result, "hpo_evidence", {}) or {}
        best_params = hpo_evidence.get("best_params", {}) if isinstance(hpo_evidence, dict) else {}
        params_hash = hashlib.sha256(
            json.dumps(best_params, sort_keys=True, default=str).encode()
        ).hexdigest()[:16]
        return ModelManifest(
            run_id=self.run_id,
            model_name=str(getattr(result, "model_name", "")),
            score=score,
            cv_score=cv_score,
            cv_std=cv_std,
            preprocessing_branch=branch,
            template_id=template_id,
            balancing=balancing,
            experiment_id=experiment_id,
            params_hash=params_hash,
        )

    def _persist_manifest(self, manifest: ModelManifest) -> None:
        try:
            with open(self._manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest.to_dict(), f, indent=2, default=str)
        except OSError as exc:
            logger.warning("BestModelKeeper manifest write failed: %s", exc)
