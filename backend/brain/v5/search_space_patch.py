"""
Vixana Phase 3 SearchSpacePatch & Deterministic HPO Controller (v5.0)
======================================================================
Replaces free-text LLM advice with typed SearchSpacePatch schemas validated by family-specific allowlists.
Binds accepted patches directly to Optuna parameter samplers.
"""
from __future__ import annotations
import hashlib
import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


class PatchAction(str, Enum):
    EXPAND_RANGE = "expand_range"
    NARROW_RANGE = "narrow_range"
    ADD_PARAMETER = "add_parameter"
    REMOVE_PARAMETER = "remove_parameter"


@dataclass
class SearchSpacePatch:
    model_family: str
    evidence_ids: List[str]
    diagnosis: str
    patch_action: PatchAction
    param_name: str
    param_type: str  # int, float, categorical
    param_bounds: List[Any]
    dependencies: Dict[str, Any] = field(default_factory=dict)
    proposal_hash: str = ""

    def __post_init__(self) -> None:
        if not self.proposal_hash:
            raw = f"{self.model_family}_{self.param_name}_{self.patch_action.value}_{self.param_bounds}"
            self.proposal_hash = hashlib.sha256(raw.encode()).hexdigest()[:12]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model_family": self.model_family,
            "evidence_ids": self.evidence_ids,
            "diagnosis": self.diagnosis,
            "patch_action": self.patch_action.value,
            "param_name": self.param_name,
            "param_type": self.param_type,
            "param_bounds": self.param_bounds,
            "dependencies": self.dependencies,
            "proposal_hash": self.proposal_hash,
        }


class PatchValidator:
    """
    Family-specific deterministic validator ensuring agent patches stay within safe physical bounds.
    """

    FAMILY_ALLOWLISTS: Dict[str, Dict[str, Tuple[Any, Any]]] = {
        "catboost": {
            "depth": (3, 12),
            "l2_leaf_reg": (1e-4, 50.0),
            "learning_rate": (1e-4, 0.5),
            "random_strength": (1e-4, 20.0),
            "max_leaves": (16, 256),
            "min_data_in_leaf": (1, 100),
        },
        "lightgbm": {
            "num_leaves": (15, 255),
            "max_depth": (3, 15),
            "learning_rate": (1e-4, 0.5),
            "min_child_samples": (5, 100),
            "subsample": (0.4, 1.0),
        },
        "xgboost": {
            "max_depth": (3, 12),
            "learning_rate": (1e-4, 0.5),
            "subsample": (0.4, 1.0),
            "colsample_bytree": (0.4, 1.0),
            "min_child_weight": (1, 20),
        },
    }

    @classmethod
    def validate_patch(cls, patch: SearchSpacePatch) -> bool:
        family = patch.model_family.lower()
        if family not in cls.FAMILY_ALLOWLISTS:
            logger.warning("[PatchValidator] Unknown model family '%s'. Patch rejected.", patch.model_family)
            return False

        allowlist = cls.FAMILY_ALLOWLISTS[family]
        if patch.param_name not in allowlist:
            logger.warning("[PatchValidator] Parameter '%s' not allowed for family '%s'. Patch rejected.", patch.param_name, patch.model_family)
            return False

        min_val, max_val = allowlist[patch.param_name]
        if patch.param_type in ("int", "float"):
            if not isinstance(patch.param_bounds, (list, tuple)) or len(patch.param_bounds) != 2:
                logger.warning("[PatchValidator] Invalid bounds format for '%s'. Patch rejected.", patch.param_name)
                return False
            low, high = patch.param_bounds[0], patch.param_bounds[1]
            if low < min_val or high > max_val or low >= high:
                logger.warning("[PatchValidator] Bounds [%s, %s] exceed allowlist limits [%s, %s]. Patch rejected.", low, high, min_val, max_val)
                return False

        logger.info("[PatchValidator] SearchSpacePatch '%s' for '%s' APPROVED.", patch.param_name, patch.model_family)
        return True


class SearchSpaceController:
    """
    Applies validated patches to dynamic Optuna trial search space configurations.
    """

    def __init__(self, model_family: str) -> None:
        self.model_family = model_family.lower()
        self.active_patches: List[SearchSpacePatch] = []

    def apply_patch(self, patch: SearchSpacePatch) -> bool:
        if PatchValidator.validate_patch(patch):
            self.active_patches.append(patch)
            logger.info("[SearchSpaceController] Patch '%s' applied. Active patches count: %d", patch.proposal_hash, len(self.active_patches))
            return True
        return False

    def sample_parameters(self, trial: Any, base_space_builder: Any) -> Dict[str, Any]:
        """Samples parameters for an Optuna trial, overriding bounds with active patches."""
        params = base_space_builder(trial)
        for patch in self.active_patches:
            name = patch.param_name
            if patch.param_type == "int":
                params[name] = trial.suggest_int(name, int(patch.param_bounds[0]), int(patch.param_bounds[1]))
            elif patch.param_type == "float":
                params[name] = trial.suggest_float(name, float(patch.param_bounds[0]), float(patch.param_bounds[1]))
        return params
