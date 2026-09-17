"""Execution Compiler module for Vixana V4.

Translates Sherlock clues, dataset meta-features, active skill beliefs,
and dependency availability into a prioritized list of candidate Experiment objects.
"""
from __future__ import annotations

import logging
import importlib.util
from typing import Any

from backend.brain.v4.experiment import Experiment, ExperimentSource
from backend.brain.v4.experiment_templates import (
    get_stage2_candidate_templates,
    get_template,
    ExperimentTemplate,
)

logger = logging.getLogger(__name__)


def is_package_installed(package_name: str) -> bool:
    """Helper to check if a python package is installed in the current environment."""
    return importlib.util.find_spec(package_name) is not None


def determine_dataset_personality(clues: dict[str, Any]) -> str:
    """Deduce high-level dataset personality from Sherlock metadata clues."""
    n_rows = clues.get("n_rows", 2000)
    n_cols = clues.get("n_cols", 20)
    imbalance_ratio = clues.get("imbalance_ratio", 1.0)
    missing_pct = clues.get("missing_pct", {})
    high_cardinality_cols = clues.get("high_cardinality_cols", [])
    numeric_cols = [str(col).lower() for col in clues.get("numeric_cols", [])]
    categorical_cols = [str(col).lower() for col in clues.get("categorical_cols", [])]
    sports_tokens = {
        "position",
        "position_type",
        "player_type",
        "sprint_40yd",
        "vertical_jump",
        "broad_jump",
        "bench_press_reps",
        "agility_3cone",
        "shuttle",
        "drafted",
    }
    sports_combine_signals = bool(
        clues.get("sports_combine_signals")
        or len(sports_tokens.intersection(set(numeric_cols + categorical_cols))) >= 4
    )

    has_missing = any(val > 1.0 for val in missing_pct.values()) if missing_pct else False
    has_high_cardinality = len(high_cardinality_cols) > 0
    if sports_combine_signals:
        return "sports_combine_domain"

    if n_rows < 5000 and (has_missing or imbalance_ratio > 1.5):
        # Small to medium, noisy, potentially imbalanced dataset
        return "noisy_tabular_imbalanced"
    elif has_high_cardinality:
        return "sparse_high_cardinality"
    elif n_rows < 1500 and not has_missing and imbalance_ratio < 1.3:
        return "small_numerical_clean"
    elif n_rows >= 20000:
        return "large_tabular_dense"
    else:
        return "standard_tabular"


class ExecutionCompiler:
    """Compiles meta-features, beliefs, and dependencies into prioritised Experiment objects."""

    def __init__(self) -> None:
        # Predefined portfolios mapping dataset personality to template lists
        self.portfolios: dict[str, list[str]] = {
            "sports_combine_domain": [
                "stage2_logreg_position_relative_domain_hpo",
                "stage2_rf_position_missingness_strategy_hpo",
                "stage2_histgbm_native_categorical_hpo",
                "stage2_logreg_quantile_target_encoder_safe",
                "stage2_rf_missingness_frequency_hpo",
                "stage2_histgbm_count_safe_hpo",
            ],
            "noisy_tabular_imbalanced": [
                "stage2_lightgbm_knn_impute_hpo",    # Optuna-tuned: best 5-fold CV 0.8037
                "stage2_catboost_knn_impute_hpo",    # Strong regulariser for small noisy tabular
                "stage2_histgbm_knn_impute_hpo",     # Fast fallback with native categoricals
                "stage2_rf_knn_impute_hpo",
                "stage2_xgboost_knn_impute_hpo",
                "stage2_extratrees_count_safe_hpo",
                "stage2_logreg_iterative_impute_hpo",
                "stage2_ridgeclassifier_linear_safe_hpo",
                "stage2_extratrees_polynomial_hpo",
            ],
            "sparse_high_cardinality": [
                "stage2_histgbm_native_categorical_hpo",
                "stage2_catboost_native_if_available",
                "stage2_logreg_target_encoder_safe",
                "stage2_xgboost_count_safe_hpo",
                "stage2_lightgbm_count_safe_hpo",
            ],
            "small_numerical_clean": [
                "stage2_svc_linear_safe_hpo",
                "stage2_knn_linear_safe_hpo",
                "stage2_logreg_robust_linear_safe",
                "stage2_rf_count_safe_hpo",
                "stage2_ridgeclassifier_linear_safe_hpo",
            ],
            "large_tabular_dense": [
                "stage2_lightgbm_count_safe_hpo",
                "stage2_xgboost_count_safe_hpo",
                "stage2_histgbm_count_safe_hpo",
                "stage2_catboost_count_safe_hpo",
            ],
            "standard_tabular": [
                "stage2_histgbm_count_safe_hpo",
                "stage2_rf_count_safe_hpo",
                "stage2_logreg_robust_linear_safe",
                "stage2_xgboost_count_safe_hpo",
                "stage2_lightgbm_count_safe_hpo",
            ],
        }

    def compile_candidates(
        self,
        clues: dict[str, Any],
        active_beliefs: dict[str, Any] | None = None,
        task_type: str = "classification",
    ) -> list[Experiment]:
        """Compile a prioritized list of eligible Experiment candidates."""
        if task_type != "classification":
            logger.info("ExecutionCompiler currently only supports classification tasks. Returning empty list.")
            return []

        active_beliefs = active_beliefs or {}
        personality = determine_dataset_personality(clues)
        logger.info("Deduced dataset personality: %s", personality)

        # Get the portfolio template IDs for this personality
        template_ids = self.portfolios.get(personality, self.portfolios["standard_tabular"])

        # Fetch actual templates
        candidates: list[ExperimentTemplate] = []
        for tid in template_ids:
            t = get_template(tid)
            if t is not None:
                candidates.append(t)

        # Fallback if no templates found
        if not candidates:
            candidates = get_stage2_candidate_templates(task_type)

        compiled_experiments: list[Experiment] = []

        # Check beliefs/hypotheses to adjust priorities and search parameters
        avoid_wide_expansion = active_beliefs.get("avoid_wide_feature_expansion_on_noisy_small_data", False)
        missingness_priority = active_beliefs.get("missingness_indicator_before_complexity", False)

        for template in candidates:
            # 1. Dependency check
            missing_dep = False
            for dep in template.dependency_requirements:
                if not is_package_installed(dep):
                    logger.debug("Skipping template %s due to missing dependency: %s", template.template_id, dep)
                    missing_dep = True
                    break
            if missing_dep:
                # Try to downgrade if possible
                if template.degrade_to_template_id:
                    degraded = get_template(template.degrade_to_template_id)
                    if degraded is not None:
                        template = degraded
                    else:
                        continue
                else:
                    continue

            # 2. Apply strategy-belief rules
            if avoid_wide_expansion and "polynomial_interactions" in template.selector_tags:
                logger.debug("Skipping template %s based on belief 'avoid_wide_feature_expansion'", template.template_id)
                continue

            # Calculate base priority
            priority = 0.70  # default
            
            # Boost priority based on personality matching
            if "knn_impute" in template.selector_tags and personality == "noisy_tabular_imbalanced":
                priority += 0.15
            if "iterative_impute" in template.selector_tags and personality == "noisy_tabular_imbalanced":
                priority += 0.10
            if "native_categorical" in template.selector_tags and personality == "sparse_high_cardinality":
                priority += 0.15
            if personality == "sports_combine_domain" and "domain_first" in template.selector_tags:
                priority += 0.2
            if personality == "sports_combine_domain" and (
                "position_aware_normalization" in template.selector_tags
                or "missingness_strategy" in template.selector_tags
            ):
                priority += 0.15

            # Boost based on active beliefs
            if missingness_priority and ("knn_impute" in template.selector_tags or "iterative_impute" in template.selector_tags):
                priority += 0.10

            # Convert template to Experiment object
            exp = Experiment(
                name=template.template_id,
                model_name=template.model_name,
                reason=f"Compiled for dataset personality '{personality}' (priority: {priority:.2f})",
                source=ExperimentSource.STRATEGIST,  # Keep strategist source so pipeline processes it normally
                priority=round(priority, 2),
                feature_strategy=template.feature_strategy,
                preprocessing="auto",  # pre-processed via dispatcher
                balancing=template.default_balancing,
                hpo_trials=template.default_hpo_trials,
                template_id=template.template_id,
            )
            compiled_experiments.append(exp)

        # Sort by priority desc
        compiled_experiments.sort(key=lambda x: x.priority, reverse=True)
        return compiled_experiments
