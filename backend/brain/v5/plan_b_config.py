"""
Plan B: Universal Generalization Architecture Configuration.
=============================================================
Centralizes all Plan B thresholds, resource policies, hardware partitioning,
ensemble tolerances, and small-N feature gating limits. Supports configuration
via direct instantiation or environment variable overrides.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PlanBConfig:
    # Hardware & Resource Partitioning
    ml_device: str = field(
        default_factory=lambda: os.getenv("VIXANA_ML_DEVICE", "cpu").lower()
    )
    cpu_thread_budget: int = field(
        default_factory=lambda: int(
            os.getenv(
                "VIXANA_CPU_THREADS",
                str(min(4, max(1, (os.cpu_count() or 4) // 2))),
            )
        )
    )
    keep_ollama_warm: bool = field(
        default_factory=lambda: os.getenv("VIXANA_KEEP_OLLAMA_WARM", "1") == "1"
    )

    # Adaptive Small-N Feature Gating
    small_n_threshold: int = field(
        default_factory=lambda: int(os.getenv("VIXANA_SMALL_N_THRESHOLD", "2000"))
    )
    max_small_n_features: int = field(
        default_factory=lambda: int(os.getenv("VIXANA_MAX_SMALL_N_FEATURES", "15"))
    )
    max_interaction_features: int = field(
        default_factory=lambda: int(os.getenv("VIXANA_MAX_INTERACTION_FEATURES", "10"))
    )
    max_polynomial_features: int = field(
        default_factory=lambda: int(os.getenv("VIXANA_MAX_POLYNOMIAL_FEATURES", "10"))
    )
    max_generated_features: int = field(
        default_factory=lambda: int(os.getenv("VIXANA_MAX_GENERATED_FEATURES", "25"))
    )

    # Diversity-Aware Ensemble Selection
    ensemble_family_tolerance: float = field(
        default_factory=lambda: float(
            os.getenv("VIXANA_ENSEMBLE_FAMILY_TOLERANCE", "0.045")
        )
    )
    ensemble_diversity_weight: float = field(
        default_factory=lambda: float(
            os.getenv("VIXANA_ENSEMBLE_DIVERSITY_WEIGHT", "0.02")
        )
    )
    ensemble_variance_weight: float = field(
        default_factory=lambda: float(
            os.getenv("VIXANA_ENSEMBLE_VARIANCE_WEIGHT", "0.5")
        )
    )
    ensemble_complexity_weight: float = field(
        default_factory=lambda: float(
            os.getenv("VIXANA_ENSEMBLE_COMPLEXITY_WEIGHT", "0.005")
        )
    )

    @classmethod
    def from_env(cls) -> PlanBConfig:
        """Construct configuration with active environment variables."""
        return cls()

    def get_cpu_thread_budget(self) -> int:
        """Returns thread budget for multi-model concurrent execution."""
        if hasattr(self, "cpu_thread_budget") and self.cpu_thread_budget is not None:
            return self.cpu_thread_budget
        cores = os.cpu_count() or 4
        raw = os.getenv("VIXANA_CPU_THREADS")
        if raw is not None:
            try:
                return max(1, min(int(raw), cores))
            except ValueError:
                pass
        return max(1, min(4, max(1, cores // 2)))


# Singleton instance
_GLOBAL_PLAN_B_CONFIG: PlanBConfig | None = None


def get_plan_b_config() -> PlanBConfig:
    """Retrieve global Plan B configuration."""
    global _GLOBAL_PLAN_B_CONFIG
    if _GLOBAL_PLAN_B_CONFIG is None:
        _GLOBAL_PLAN_B_CONFIG = PlanBConfig.from_env()
    return _GLOBAL_PLAN_B_CONFIG


def set_plan_b_config(config: PlanBConfig) -> None:
    """Set global Plan B configuration (useful for testing and ablations)."""
    global _GLOBAL_PLAN_B_CONFIG
    _GLOBAL_PLAN_B_CONFIG = config
