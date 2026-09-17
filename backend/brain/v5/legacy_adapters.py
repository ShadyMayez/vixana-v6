"""
Legacy Adapters (Migration Compatibility Layer)
=================================================
Provides backwards-compatible wrappers for callers that cannot yet supply
explicit keyword-only arguments required by the production contract.

These adapters are OUTSIDE the production path and clearly inject defaults.
Production entry points (V5Pipeline, Supervisor, ExperimentRunner) must NEVER
use these adapters — they must supply explicit values.
"""

import logging
from typing import Any, Dict, List, Optional

from backend.brain.v5.benchmark_manifest import build_manifest

logger = logging.getLogger(__name__)


def legacy_build_manifest(
    run_id: str,
    dataset: Any,
    target_name: str,
    task_type: str,
    train_row_ids: List[str],
    holdout_row_ids: Optional[List[str]] = None,
    fold_assignments: Optional[Dict[str, int]] = None,
    primary_metric: str = "accuracy",
    dev_provenance_hash: str = "dev_provenance_v5_token",
    recipe: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Legacy-compatible wrapper that explicitly injects 'accuracy' as the default metric.

    This adapter exists ONLY for backwards compatibility with legacy callers.
    It is NOT part of the production path.

    New production code MUST call ``build_manifest()`` directly with explicit
    ``primary_metric=`` and ``dev_provenance_hash=`` keyword arguments.
    """
    logger.warning(
        "[legacy_build_manifest] Using legacy adapter with default metric='%s'. "
        "Production callers should use build_manifest() directly.",
        primary_metric,
    )
    return build_manifest(
        run_id=run_id,
        dataset=dataset,
        target_name=target_name,
        task_type=task_type,
        train_row_ids=train_row_ids,
        fold_assignments=fold_assignments,
        primary_metric=primary_metric,
        dev_provenance_hash=dev_provenance_hash,
        recipe=recipe,
    )
