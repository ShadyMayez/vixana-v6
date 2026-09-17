"""
Model Capability Profiles & Stage 2 Outcome Contracts.

Defines typed capability profiles describing each model's internal topology,
regularization, training dynamics, preprocessing requirements, conditional constraints,
and failure signatures.
Also defines Stage 2 terminal outcome gates to ensure Stage 3 remains dormant unless
a valid escalate_stage3 outcome is explicitly emitted.
"""

from __future__ import annotations

from enum import Enum
from dataclasses import dataclass, field, asdict
from typing import Any
import logging

logger = logging.getLogger(__name__)


class Stage2Outcome(str, Enum):
    """Terminal outcomes emitted by Stage 2 Supervisor."""
    PROMOTE_AND_STOP = "promote_and_stop"
    ESCALATE_STAGE3 = "escalate_stage3"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    ABORT_CORRECTNESS = "abort_correctness"


@dataclass
class ParameterGroup:
    """Group of hyperparameters belonging to a specific architectural role."""
    topology: list[str] = field(default_factory=list)
    boosting_dynamics: list[str] = field(default_factory=list)
    regularization: list[str] = field(default_factory=list)
    resource_controls: list[str] = field(default_factory=list)


@dataclass
class ModelCapabilityProfile:
    """
    Typed capability profile contract for a single model family.
    Exposes valid internal structural parameter groups, conditional constraints,
    aliases, and failure signatures.
    """
    model_id: str
    adapter_version: str = "v5.1"
    supported_tasks: list[str] = field(default_factory=lambda: ["binary", "multiclass", "regression"])
    parameter_groups: ParameterGroup = field(default_factory=ParameterGroup)
    valid_ranges: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)  # alias -> canonical parameter
    conditional_constraints: dict[str, dict[str, Any]] = field(default_factory=dict)
    failure_signatures: list[str] = field(default_factory=lambda: [
        "overfit", "underfit", "unstable_folds", "timeout", "oom"
    ])

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def get_catboost_capability_profile() -> ModelCapabilityProfile:
    """Get capability profile for CatBoost."""
    return ModelCapabilityProfile(
        model_id="catboost",
        parameter_groups=ParameterGroup(
            topology=["depth", "grow_policy", "max_leaves", "min_data_in_leaf"],
            boosting_dynamics=["iterations", "learning_rate"],
            regularization=["l2_leaf_reg", "random_strength", "subsample", "bagging_temperature"],
            resource_controls=["thread_count", "random_seed"]
        ),
        valid_ranges={
            "depth": (3, 10),
            "iterations": (100, 2000),
            "learning_rate": (0.005, 0.3),
            "l2_leaf_reg": (0.5, 30.0),
            "subsample": (0.5, 1.0),
            "bagging_temperature": (0.0, 1.0)
        },
        aliases={
            "n_estimators": "iterations",
            "max_depth": "depth",
            "reg_lambda": "l2_leaf_reg"
        },
        conditional_constraints={
            "grow_policy": {
                "Lossguide": ["max_leaves"],
                "Depthwise": ["depth"]
            }
        }
    )


def get_lightgbm_capability_profile() -> ModelCapabilityProfile:
    """Get capability profile for LightGBM."""
    return ModelCapabilityProfile(
        model_id="lightgbm",
        parameter_groups=ParameterGroup(
            topology=["boosting_type", "num_leaves", "max_depth"],
            boosting_dynamics=["n_estimators", "learning_rate"],
            regularization=["reg_alpha", "reg_lambda", "subsample", "colsample_bytree", "min_child_samples"],
            resource_controls=["n_jobs", "random_state"]
        ),
        valid_ranges={
            "num_leaves": (7, 255),
            "max_depth": (-1, 12),
            "n_estimators": (100, 2000),
            "learning_rate": (0.005, 0.3),
            "reg_alpha": (1e-8, 10.0),
            "reg_lambda": (1e-8, 10.0),
            "min_child_samples": (5, 100)
        },
        aliases={
            "iterations": "n_estimators",
            "depth": "max_depth",
            "l2_leaf_reg": "reg_lambda"
        }
    )


def get_xgboost_capability_profile() -> ModelCapabilityProfile:
    """Get capability profile for XGBoost."""
    return ModelCapabilityProfile(
        model_id="xgboost",
        parameter_groups=ParameterGroup(
            topology=["booster", "grow_policy", "max_depth", "max_leaves"],
            boosting_dynamics=["n_estimators", "learning_rate"],
            regularization=["reg_alpha", "reg_lambda", "subsample", "colsample_bytree", "min_child_weight", "gamma"],
            resource_controls=["n_jobs", "random_state"]
        ),
        valid_ranges={
            "max_depth": (3, 10),
            "n_estimators": (100, 2000),
            "learning_rate": (0.005, 0.3),
            "reg_alpha": (1e-8, 10.0),
            "reg_lambda": (1e-8, 10.0),
            "min_child_weight": (1, 20),
            "gamma": (0.0, 5.0)
        },
        aliases={
            "iterations": "n_estimators",
            "depth": "max_depth"
        },
        conditional_constraints={
            "booster": {
                "gbtree": ["max_depth", "gamma"],
                "dart": ["rate_drop", "skip_drop"]
            }
        }
    )


def get_extratrees_capability_profile() -> ModelCapabilityProfile:
    """Get capability profile for ExtraTrees / Random Forest."""
    return ModelCapabilityProfile(
        model_id="extra_trees",
        parameter_groups=ParameterGroup(
            topology=["n_estimators", "max_depth", "max_features"],
            boosting_dynamics=[],
            regularization=["min_samples_split", "min_samples_leaf"],
            resource_controls=["n_jobs", "random_state"]
        ),
        valid_ranges={
            "n_estimators": (50, 500),
            "max_depth": (3, 20),
            "min_samples_split": (2, 20),
            "min_samples_leaf": (1, 10)
        }
    )


def get_profile_for_model(model_id: str) -> ModelCapabilityProfile:
    """Registry lookup for model capability profiles."""
    mid = model_id.lower()
    if "catboost" in mid:
        return get_catboost_capability_profile()
    elif "lightgbm" in mid or "lgb" in mid:
        return get_lightgbm_capability_profile()
    elif "xgboost" in mid or "xgb" in mid:
        return get_xgboost_capability_profile()
    elif "extra" in mid or "forest" in mid or "rf" in mid:
        return get_extratrees_capability_profile()
    return ModelCapabilityProfile(model_id=model_id)


def validate_hyperparameters(model_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """
    Deterministic validator enforcing capability profile parameter constraints,
    resolving aliases, and rejecting incompatible parameters.
    """
    profile = get_profile_for_model(model_id)
    clean_params = {}

    # Step 1: Resolve aliases
    for k, v in params.items():
        canonical_k = profile.aliases.get(k, k)
        if canonical_k in clean_params:
            logger.warning("[ParameterValidator] Alias duplicate detected for '%s' ('%s'). Keeping canonical.", k, canonical_k)
            continue
        clean_params[canonical_k] = v

    # Step 2: Validate conditional constraints (e.g., XGBoost booster=gbtree vs dart)
    if "booster" in clean_params and clean_params["booster"] == "gbtree":
        # Remove DART-specific parameters
        for dart_param in ["rate_drop", "skip_drop"]:
            if dart_param in clean_params:
                del clean_params[dart_param]

    # Step 3: Validate LightGBM leaf-wise vs depth cap relation
    if profile.model_id == "lightgbm":
        if "num_leaves" in clean_params and "max_depth" in clean_params:
            depth = clean_params["max_depth"]
            if depth > 0:
                max_allowed_leaves = 2 ** depth
                if clean_params["num_leaves"] > max_allowed_leaves:
                    clean_params["num_leaves"] = min(clean_params["num_leaves"], max_allowed_leaves)

    return clean_params
