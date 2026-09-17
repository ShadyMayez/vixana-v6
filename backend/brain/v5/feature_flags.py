"""
Vixana V5 Feature Flags & Configuration Registry.

Provides central governance over optional external adapters, research loops,
stage escalations, and optimization algorithms.

Every external adapter or experimental pipeline upgrade can be cleanly toggled
without modifying runtime core logic.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, asdict
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class VixanaFeatureFlags:
    """Central feature flag configuration."""

    # External Adapter Flags
    flaml_adapter_enabled: bool = False
    tabpfn_sidecar_enabled: bool = False
    autogluon_extract_enabled: bool = True

    # Research & Supervisor Flags
    iterative_browser_research_enabled: bool = True
    supervisor_backtracking_enabled: bool = True

    # Ensembling & Routing Flags
    weighted_greedy_ensemble: bool = True
    dataset_fingerprinting: bool = True

    # Stage Flags
    stage3_lazy_escalation_enabled: bool = True
    stage4_code_lab_enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_env(cls) -> VixanaFeatureFlags:
        """Load feature flags from environment variables with safe defaults."""
        return cls(
            flaml_adapter_enabled=os.getenv("VIXANA_FLAML_ENABLED", "0").lower() in ("1", "true"),
            tabpfn_sidecar_enabled=os.getenv("VIXANA_TABPFN_ENABLED", "0").lower() in ("1", "true"),
            autogluon_extract_enabled=os.getenv("VIXANA_AUTOGLUON_EXTRACT", "1").lower() in ("1", "true"),
            iterative_browser_research_enabled=os.getenv("VIXANA_BROWSER_RESEARCH_ENABLED", "1").lower() in ("1", "true"),
            supervisor_backtracking_enabled=os.getenv("VIXANA_SUPERVISOR_BACKTRACKING", "1").lower() in ("1", "true"),
            weighted_greedy_ensemble=os.getenv("VIXANA_WEIGHTED_ENSEMBLE", "1").lower() in ("1", "true"),
            dataset_fingerprinting=os.getenv("VIXANA_DATASET_FINGERPRINT", "1").lower() in ("1", "true"),
            stage3_lazy_escalation_enabled=os.getenv("VIXANA_STAGE3_LAZY", "1").lower() in ("1", "true"),
            stage4_code_lab_enabled=os.getenv("VIXANA_STAGE4_LAB", "1").lower() in ("1", "true"),
        )


GLOBAL_FEATURE_FLAGS = VixanaFeatureFlags.from_env()
