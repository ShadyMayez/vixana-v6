"""
PlanSchemaV2 — Pydantic schema for validating Stage 1 data plans.
"""

from __future__ import annotations

import logging
from enum import Enum
from typing import Any, List
from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)
SMALL_DATASET_LIMIT = 2000



class LoopOutcome(str, Enum):
    TARGET_REACHED = "TARGET_REACHED"
    CONTINUE_STAGE1_FEATURE_LOOP = "CONTINUE_STAGE1_FEATURE_LOOP"
    CONTINUE_STAGE2_HPO_LOOP = "CONTINUE_STAGE2_HPO_LOOP"
    ESCALATE_STAGE3 = "ESCALATE_STAGE3"
    RESEARCH_REQUIRED = "RESEARCH_REQUIRED"
    AUDIT_REPAIR_REQUIRED = "AUDIT_REPAIR_REQUIRED"
    PLATEAU_STOP = "PLATEAU_STOP"
    RESOURCE_BUDGET_EXHAUSTED = "RESOURCE_BUDGET_EXHAUSTED"
    BLOCKED = "BLOCKED"
    # Added in P2, in the same commit as their emit sites in
    # backend/orchestration/tau_controller.py. Every member above this line spent its
    # existence with ZERO emit sites while a green test certified the vocabulary; adding a
    # member without an emit site is how that happened.
    # tests/backend/test_loop_outcome_reachability.py now fails BY NAME for any terminal
    # member no code path can produce, so this comment is not the enforcement -- that test is.
    FUTILITY = "FUTILITY"
    CEILING_REACHED = "CEILING_REACHED"
    STUDY_INCONCLUSIVE_INTRACTABLE = "STUDY_INCONCLUSIVE_INTRACTABLE"



class PlanSchemaV2(BaseModel):
    schema_version: str = "2.0"

    # Column mappings
    drop_features: List[str] = Field(default_factory=list)
    numeric_cols: List[str] = Field(default_factory=list)
    categorical_cols: List[str] = Field(default_factory=list)

    # Imputation
    missing_strategy: str = Field(default="median")  # mean, median
    add_missingness_indicators: bool = Field(default=True)

    # Scaling
    scaling: str = Field(default="quantile_normal")  # quantile_normal, robust, standard, none

    # Encoding
    encoding: str = Field(default="target")  # target, ordinal, onehot, frequency, hashing
    n_hash_features: int = Field(default=10)

    # Named Interaction Terms
    named_interactions: List[dict[str, Any]] = Field(default_factory=list)  # [{"col_a": str, "col_b": str, "op": str}]

    # Balancing
    balancing: str = Field(default="none")  # smote, smotenc, adasyn, upsample, downsample, class_weight, none
    smote_k: int = Field(default=5)
    use_class_weight: bool = Field(default=False)

    # Dimensionality / Feature combinations
    polynomial: bool = Field(default=False)
    pca_components: int = Field(default=0)

    # Augmentation
    augmentation_multiplier: int = Field(default=1)
    augmentation_strategy: str = Field(default="gaussian_noise")  # gaussian_noise, mixup, none
    mixup_alpha: float = Field(default=0.3)
    skewed_cols: List[str] = Field(default_factory=list)
    max_categorical_cardinality: int = Field(default=0)

    # Physics / Domain features
    # Domain features are experiments, never implicit upload-time mutations.
    add_physics_features: bool = Field(default=False)
    log_transform_cols: List[str] = Field(default_factory=list)
    physics_signature: dict[str, Any] = Field(default_factory=dict)

    # Internal metadata
    model_instructions: dict[str, Any] = Field(default_factory=dict)

    # Auto-translated error analyzer features adopted by Sherlock
    adopted_auto_features: List[dict[str, Any]] = Field(default_factory=list)

    # Stage 4 Early-Trigger escalation fields
    request_code_escalation: bool = Field(default=False)
    code_escalation_reason: str = Field(default="")

    # Fix H5: structured record of every auto-correction applied by the schema
    # validator. Written to the ledger so MemoryKeeper can learn from clamps.
    # Format: [{"field": str, "from": Any, "to": Any, "reason": str}, ...]
    auto_corrections: List[dict[str, Any]] = Field(default_factory=list)

    @field_validator("missing_strategy")
    @classmethod
    def validate_missing_strategy(cls, v: str) -> str:
        if v not in ("mean", "median"):
            return "median"
        return v

    @field_validator("scaling")
    @classmethod
    def validate_scaling(cls, v: str) -> str:
        if v not in ("quantile_normal", "robust", "standard", "none"):
            return "quantile_normal"
        return v

    @field_validator("encoding")
    @classmethod
    def validate_encoding(cls, v: str) -> str:
        v_lower = str(v).lower()
        if v_lower in ("target", "ordinal", "onehot", "frequency", "hashing"):
            return v_lower
        return "target"

    @field_validator("balancing")
    @classmethod
    def validate_balancing(cls, v: str) -> str:
        v_lower = str(v).lower()
        if v_lower in ("smote", "smotenc", "adasyn", "upsample", "class_weight", "none"):
            return v_lower
        if v_lower in ("downsample", "undersample"):
            logger.info("[PlanSchemaV2] Downsampling majority class is prohibited; auto-converting to 'upsample'.")
            return "upsample"
        return "none"


    @field_validator("augmentation_strategy")
    @classmethod
    def validate_augmentation_strategy(cls, v: str) -> str:
        v_lower = str(v).lower()
        if v_lower in ("gaussian_noise", "mixup", "none"):
            return v_lower
        return "none"

    @model_validator(mode="before")
    @classmethod
    def coerce_flat_inputs(cls, data: Any) -> Any:
        """Coerce boolean/integer values from potential string representations."""
        if not isinstance(data, dict):
            return data

        # Helper to convert truthy values
        def to_bool(val: Any) -> bool:
            if isinstance(val, bool):
                return val
            return str(val).lower() in ("true", "1", "yes")

        # Convert keys if present
        for key in ("polynomial", "add_missingness_indicators", "use_class_weight", "add_physics_features", "request_code_escalation"):
            if key in data:
                data[key] = to_bool(data[key])

        for key in ("smote_k", "pca_components", "augmentation_multiplier", "max_categorical_cardinality"):
            if key in data:
                try:
                    data[key] = int(data[key])
                except (ValueError, TypeError):
                    data[key] = 0 if key in ("pca_components", "max_categorical_cardinality") else (5 if key == "smote_k" else 1)

        if "mixup_alpha" in data:
            try:
                data["mixup_alpha"] = float(data["mixup_alpha"])
            except (ValueError, TypeError):
                data["mixup_alpha"] = 0.3

        return data

    @model_validator(mode="after")
    def clamp_and_verify_relations(self) -> PlanSchemaV2:
        """Enforce bounds and relations on components."""
        # Fix H5: collect every correction applied so it can be written to the ledger.
        corrections: list[dict[str, Any]] = []

        # PCA components clamp to available numeric columns
        numeric_count = len([c for c in self.numeric_cols if c not in self.drop_features])
        if self.pca_components > numeric_count:
            old_val = self.pca_components
            logger.warning(
                "[PlanSchemaV2] Clamping pca_components from %d to %d (available numeric columns).",
                old_val,
                numeric_count,
            )
            self.pca_components = numeric_count
            corrections.append({
                "field": "pca_components",
                "from": old_val,
                "to": self.pca_components,
                "reason": f"Exceeds available numeric columns ({numeric_count}).",
            })

        # RULE_SMOTE_PCA: If PCA and SMOTE co-exist, PCA must have enough
        # components for SMOTE nearest-neighbor search.
        if self.balancing in ("smote", "smotenc", "adasyn") and self.pca_components > 0:
            pca_min_thresh = max(5, int(0.3 * numeric_count)) if numeric_count >= 5 else numeric_count
            if self.pca_components < pca_min_thresh:
                old_pca = self.pca_components
                self.pca_components = min(numeric_count, pca_min_thresh)
                logger.info(
                    "[PlanSchemaV2] Auto-correcting pca_components: Clamped UP from %d to %d "
                    "for SMOTE neighbor space preservation.",
                    old_pca,
                    self.pca_components,
                )
                corrections.append({
                    "field": "pca_components",
                    "from": old_pca,
                    "to": self.pca_components,
                    "reason": f"RULE_SMOTE_PCA: must be >= {pca_min_thresh} when balancing={self.balancing!r}.",
                })

        # Prevent extreme augmentation
        if self.augmentation_multiplier > 3:
            old_val = self.augmentation_multiplier
            logger.warning("[PlanSchemaV2] Clamping augmentation_multiplier from %d to 3.", old_val)
            self.augmentation_multiplier = 3
            corrections.append({
                "field": "augmentation_multiplier",
                "from": old_val,
                "to": 3,
                "reason": "Exceeds maximum allowed 3x multiplier.",
            })

        # Clamp mixup_alpha
        if self.mixup_alpha < 0.01 or self.mixup_alpha > 1.0:
            old_val = self.mixup_alpha
            self.mixup_alpha = max(0.01, min(1.0, self.mixup_alpha))
            logger.warning("[PlanSchemaV2] Clamping mixup_alpha from %.4f to %.4f.", old_val, self.mixup_alpha)
            corrections.append({
                "field": "mixup_alpha",
                "from": old_val,
                "to": self.mixup_alpha,
                "reason": "Out of bounds [0.01, 1.0].",
            })

        # Disable augmentation when SMOTE/ADASYN is active
        if self.balancing in ("smote", "smotenc", "adasyn") and self.augmentation_multiplier > 1:
            old_val = self.augmentation_multiplier
            logger.warning(
                "[PlanSchemaV2] Disabling row augmentation (was %d) when SMOTE/SMOTENC/ADASYN is active.",
                old_val,
            )
            self.augmentation_multiplier = 1
            corrections.append({
                "field": "augmentation_multiplier",
                "from": old_val,
                "to": 1,
                "reason": f"RULE_AUG_BALANCING: disabled when balancing={self.balancing!r} is active.",
            })

        # Persist corrections to the schema field so they flow into model_dump()
        # and are written to the ledger's action_plan_json (Fix H5).
        if corrections:
            self.auto_corrections = self.auto_corrections + corrections

        return self

    @classmethod
    def sanitize_raw_plan(cls, raw: dict[str, Any] | None) -> dict[str, Any]:
        """
        Sanitize a raw dictionary into a clean dictionary compatible with PlanSchemaV2,
        filtering out non-schema keys while preserving valid ones.
        """
        if not isinstance(raw, dict):
            return {}
        valid_fields = set(cls.model_fields.keys())
        sanitized = {}
        for k, v in raw.items():
            if k in valid_fields and v is not None:
                sanitized[k] = v
        return sanitized

    @classmethod
    def validate_plan_rules(cls, plan_data: dict, n_samples: int, n_features: int) -> None:
        """
        Enforce strict architectural auditor checks on raw user or agent input.
        Throws ValueError if any rule is violated.
        """
        balancing = str(plan_data.get("balancing", "none")).lower()
        pca_components = int(plan_data.get("pca_components") or 0)
        augmentation_multiplier = int(plan_data.get("augmentation_multiplier") or 1)
        drop_features = plan_data.get("drop_features") or []

        # Rule 1: RULE_SMOTE_PCA
        n_features_post = max(1, n_features - len(drop_features))
        pca_threshold = max(5, int(0.3 * n_features_post))

        if balancing in ("smote", "smotenc", "adasyn") and pca_components > 0 and pca_components < pca_threshold:
            raise ValueError(
                f"RULE_SMOTE_PCA Violation: Dimensionality reduction ('pca_components'={pca_components}) "
                f"cannot be set to a non-zero value less than {pca_threshold} when balancing ('balancing'={balancing}) is active, "
                f"as it creates a PCA dimensionality bottleneck."
            )

        # Rule 2: RULE_AUG_BALANCING
        if augmentation_multiplier > 1 and balancing in ("smote", "smotenc", "adasyn") and n_samples < SMALL_DATASET_LIMIT:
            raise ValueError(
                f"RULE_AUG_BALANCING Violation: Row augmentation ('augmentation_multiplier'={augmentation_multiplier}) "
                f"and balancing strategy ('balancing'={balancing}) cannot both be active on a small dataset (samples={n_samples} < {SMALL_DATASET_LIMIT}), "
                f"as it excessively inflates synthetic rows."
            )
