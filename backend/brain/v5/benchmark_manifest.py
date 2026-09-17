"""
BenchmarkManifest (Layer 1 Rules — V6 Governance Extension)
============================================================
Freezes all benchmark evaluation contracts before experimentation begins:
  - Dataset identity & development provenance hash
  - Target column & task type
  - Explicit primary_metric (REQUIRED fail-closed, no defaults)
  - Search-fold protocol mapping & split-mode identity
  - Complete random seeds, budgets, and feature policy
  - V6 governance thresholds: min_practical_delta, max_fold_std,
    max_calibration_error, resource_budget, max_confirmation_attempts
  - Three-way split ratios (search / confirmation / sealed holdout)

Production contract: build_manifest() has NO default for primary_metric.
Legacy callers must use legacy_build_manifest() from legacy_adapters.py.
"""

import hashlib
import json
import logging
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.brain.v5.confirmation_criterion import ConfirmationCriterion

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class BenchmarkManifest:
    """Immutable benchmark contract frozen prior to any worker execution."""
    manifest_id: str
    dataset_name: str
    target_col: str
    task_type: str
    primary_metric: str  # Explicit required, no default!
    development_data_hash: str
    search_fold_protocol: Dict[str, Any]
    split_mode_identity: str
    feature_policy: Dict[str, Any]
    secondary_metrics: tuple[str, ...] = ("balanced_accuracy", "macro_f1", "roc_auc", "pr_auc")
    seed: int = 42
    stage1_seed: int = 42
    stage2_seed: int = 42
    target_metric_goal: float = 0.80
    max_loops: int = 3
    max_hpo_trials: int = 40
    max_time_seconds: int = 300

    # ── V6 Governance Threshold Fields ──
    # These are consumed by select_finalist() and the confirmation evaluator.
    # Every field has a default so existing callers don't break.
    min_practical_delta: float = 0.001       # min score gain to consider a candidate over baseline
    max_fold_std: float = 0.05               # max sample std across folds (stability gate)
    max_calibration_error: float = 0.10      # max ECE (calibration gate)
    resource_budget: Dict[str, Any] = field(default_factory=lambda: {
        "max_wall_seconds": 3600,
        "max_vram_mb": 4096,
    })
    max_confirmation_attempts: int = 2       # capped retry budget for confirmation
    paper_mode: bool = False                 # forces max_confirmation_attempts=1
    confirmation_criterion: ConfirmationCriterion | None = None

    # Three-way split ratios (search / confirmation / sealed holdout)
    search_split_ratio: float = 0.64         # fraction of full data for OOF search
    confirmation_split_ratio: float = 0.16   # fraction for confirmation partition
    # holdout = 1 - search - confirmation = 0.20 by default

    SUPPORTED_METRICS = frozenset({
        "accuracy", "balanced_accuracy", "macro_f1", "roc_auc", "pr_auc",
        "log_loss", "r2", "rmse", "mae",
    })

    def __post_init__(self) -> None:
        if not self.primary_metric or not isinstance(self.primary_metric, str):
            raise ValueError("[BenchmarkManifest Fail-Closed] primary_metric is required and cannot be empty.")
        if self.primary_metric not in self.SUPPORTED_METRICS:
            raise ValueError(
                f"[BenchmarkManifest Fail-Closed] Unsupported primary_metric '{self.primary_metric}'. "
                f"Supported: {sorted(self.SUPPORTED_METRICS)}"
            )
        if not self.development_data_hash or not isinstance(self.development_data_hash, str):
            raise ValueError("[BenchmarkManifest Fail-Closed] development_data_hash is required.")
        if not self.search_fold_protocol or not isinstance(self.search_fold_protocol, dict):
            raise ValueError("[BenchmarkManifest Fail-Closed] search_fold_protocol must be a non-empty dict.")
        if not self.split_mode_identity or not isinstance(self.split_mode_identity, str):
            raise ValueError("[BenchmarkManifest Fail-Closed] split_mode_identity is required.")

        # V6 governance validation
        total_split = self.search_split_ratio + self.confirmation_split_ratio
        if not (0.5 < total_split < 1.0):
            raise ValueError(
                f"[BenchmarkManifest Fail-Closed] search_split_ratio ({self.search_split_ratio}) + "
                f"confirmation_split_ratio ({self.confirmation_split_ratio}) = {total_split} "
                f"must be in (0.5, 1.0)."
            )
        if self.max_fold_std <= 0:
            raise ValueError("[BenchmarkManifest Fail-Closed] max_fold_std must be positive.")
        if self.max_calibration_error <= 0:
            raise ValueError("[BenchmarkManifest Fail-Closed] max_calibration_error must be positive.")
        effective_max_conf = 1 if self.paper_mode else self.max_confirmation_attempts
        # Validate via object.__setattr__ since frozen
        if self.paper_mode and self.max_confirmation_attempts != 1:
            object.__setattr__(self, 'max_confirmation_attempts', 1)
        if self.confirmation_criterion is not None:
            criterion = ConfirmationCriterion.from_mapping(self.confirmation_criterion)
            if criterion.metric_id != self.primary_metric:
                raise ValueError(
                    "[BenchmarkManifest Fail-Closed] confirmation criterion metric_id must equal primary_metric."
                )
            object.__setattr__(self, "confirmation_criterion", criterion)

    def compute_manifest_hash(self) -> str:
        payload = {
            "dataset_name": self.dataset_name,
            "target_col": self.target_col,
            "task_type": self.task_type,
            "primary_metric": self.primary_metric,
            "development_data_hash": self.development_data_hash,
            "search_fold_protocol": self.search_fold_protocol,
            "split_mode_identity": self.split_mode_identity,
            "feature_policy": self.feature_policy,
            "seeds": {"seed": self.seed, "stage1_seed": self.stage1_seed, "stage2_seed": self.stage2_seed},
            "budgets": {"max_loops": self.max_loops, "max_hpo_trials": self.max_hpo_trials, "max_time_seconds": self.max_time_seconds},
            # V6 governance fields — included in hash so threshold changes
            # invalidate the manifest and force a new run.
            "governance": {
                "min_practical_delta": self.min_practical_delta,
                "max_fold_std": self.max_fold_std,
                "max_calibration_error": self.max_calibration_error,
                "resource_budget": self.resource_budget,
                "max_confirmation_attempts": self.max_confirmation_attempts,
                "paper_mode": self.paper_mode,
                "search_split_ratio": self.search_split_ratio,
                "confirmation_split_ratio": self.confirmation_split_ratio,
                "criterion_ref": (
                    self.confirmation_criterion.to_dict()
                    if self.confirmation_criterion is not None
                    else None
                ),
            },
        }
        encoded = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        res = asdict(self)
        if self.confirmation_criterion is not None:
            res["confirmation_criterion"] = self.confirmation_criterion.to_dict()
        res["governance_thresholds"] = {
            "min_practical_delta": self.min_practical_delta,
            "resource_budget": self.resource_budget,
            "criterion_ref": res["confirmation_criterion"],
        }
        res["manifest_hash"] = self.compute_manifest_hash()
        return res


def build_manifest(
    run_id: str,
    dataset: Any,
    target_name: str,
    task_type: str,
    train_row_ids: List[str],
    fold_assignments: Optional[Dict[str, int]] = None,
    *,
    primary_metric: str,  # REQUIRED, no default — fail-closed
    dev_provenance_hash: str,  # REQUIRED, no default — fail-closed
    recipe: Optional[Dict[str, Any]] = None,
    confirmation_criterion: ConfirmationCriterion | Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Builds a complete BenchmarkManifest dictionary with 0 holdout references.

    Production contract: primary_metric and dev_provenance_hash are keyword-only
    with no defaults. Callers MUST supply them explicitly. Legacy callers should
    use ``legacy_build_manifest()`` from ``legacy_adapters.py``.
    """
    if not primary_metric or not isinstance(primary_metric, str):
        raise ValueError("[build_manifest Fail-Closed] Explicit primary_metric is required.")
    if primary_metric not in BenchmarkManifest.SUPPORTED_METRICS:
        raise ValueError(
            f"[build_manifest Fail-Closed] Unsupported primary_metric '{primary_metric}'. "
            f"Supported: {sorted(BenchmarkManifest.SUPPORTED_METRICS)}"
        )
    if not dev_provenance_hash or not isinstance(dev_provenance_hash, str):
        raise ValueError("[build_manifest Fail-Closed] Explicit dev_provenance_hash is required.")

    manifest_obj = BenchmarkManifest(
        manifest_id=f"manifest_{run_id}",
        dataset_name=getattr(dataset, "name", "v5_dataset"),
        target_col=target_name,
        task_type=task_type,
        primary_metric=primary_metric,
        development_data_hash=dev_provenance_hash,
        search_fold_protocol=fold_assignments or {"0": 0},
        split_mode_identity="fixed_search_cv",
        feature_policy={"max_features": 50, "scaling": "robust"},
        confirmation_criterion=confirmation_criterion,
    )
    res = manifest_obj.to_dict()
    res["run_id"] = run_id
    res["train_row_ids"] = train_row_ids
    res["recipe"] = recipe or {}
    return res


def write_immutable_manifest(run_dir: str, manifest: Dict[str, Any]) -> str:
    """
    Persists immutable manifest using atomic x-mode creation.
    Rejects overwrite attempts if file already exists.
    """
    out_path = Path(run_dir) / "benchmark_manifest.json"
    if out_path.exists():
        raise FileExistsError(f"[write_immutable_manifest Fail-Closed] Manifest already exists at '{out_path}'. Overwrite rejected.")

    content = json.dumps(manifest, indent=2, sort_keys=True)
    with open(out_path, "x", encoding="utf-8") as f:
        f.write(content)

    logger.info("[write_immutable_manifest] Manifest atomically written to '%s'", out_path)
    return str(out_path)


def compare_manifests(m1: Dict[str, Any], m2: Dict[str, Any]) -> Dict[str, Any]:
    """Compares two manifests and returns comparison status dict."""
    invalid_keys = ["target_col", "primary_metric", "task_type", "development_data_hash", "split_seed", "search_fold_protocol"]
    for key in invalid_keys:
        if m1.get(key) != m2.get(key):
            return {"status": "invalid", "reason": f"Manifest mismatch on '{key}': {m1.get(key)} vs {m2.get(key)}"}
    
    informational_keys = ["code_commit", "manifest_id"]
    for key in informational_keys:
        if m1.get(key) != m2.get(key):
            return {"status": "informational_only", "reason": f"Informational change on '{key}': {m1.get(key)} vs {m2.get(key)}"}
            
    return {"status": "valid", "reason": "Manifests match"}
