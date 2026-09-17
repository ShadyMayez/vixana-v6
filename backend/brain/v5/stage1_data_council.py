"""
Stage 1 — Data Engineering Council
===================================
ZERO model training happens here. Ever.

7 agents ALL receive the same data profile AND the full hypothesis
ledger before deliberating. Sherlock is the team leader.

Output: processed DataFrame + DataHypothesis object for Stage 2.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


from backend.brain.v5.plan_schema import SMALL_DATASET_LIMIT


def compute_dynamic_gate_threshold(
    task_type: str,
    n_samples: int,
    n_classes: int = 2,
    z_score: float = 2.0,
) -> float:
    """
    Compute dynamic baseline feasibility threshold using a 2-sigma confidence bound (default z=2.0).

    Classification (Binary & Multiclass):
        chance_level (p0) = 1.0 / n_classes
        SE_binom = sqrt(p0 * (1 - p0) / N)
        threshold = p0 + z_score * SE_binom

    Regression:
        # Note: sigma_r2 = 2.0 / math.sqrt(n_samples) is a conservative empirical upper-bound approximation
        # (heuristically adapted from 2*sigma_r bounds), NOT an exact null variance derivation.
        threshold = z_score * (2.0 / math.sqrt(N))
    """
    import math
    n = max(10, int(n_samples))
    z = float(z_score)

    if task_type == "regression":
        sigma_r2 = 2.0 / math.sqrt(n)
        return round(z * sigma_r2, 4)
    else:
        k = max(2, int(n_classes))
        p0 = 1.0 / k
        se_binom = math.sqrt(p0 * (1.0 - p0) / n)
        return round(p0 + z * se_binom, 4)


def arbitrate_plan_conflicts(
    plan: dict[str, Any],
    conflicts: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Plan B: Arbitrates unresolved Stage 1 conflicts via selective parameter clamping.
    Preserves all feature engineering, named interactions, and domain hypotheses.
    Returns (arbitrated_plan, arbitration_actions).
    """
    arbitrated = dict(plan)
    actions: list[dict[str, Any]] = []

    for conflict in conflicts:
        c_str = str(conflict).upper()

        # 1. RULE_SMOTE_PCA: Balancing active + PCA causes dimensionality bottleneck
        if "RULE_SMOTE_PCA" in c_str or ("PCA" in c_str and ("BALANCING" in c_str or "SMOTE" in c_str)):
            old_pca = arbitrated.get("pca_components", 0)
            if old_pca != 0:
                arbitrated["pca_components"] = 0
                actions.append({
                    "conflict": conflict,
                    "rule": "RULE_SMOTE_PCA",
                    "parameter": "pca_components",
                    "old_value": old_pca,
                    "new_value": 0,
                    "reason": "Clamped pca_components to 0 to eliminate PCA dimensionality bottleneck while preserving balancing.",
                })

        # 2. RULE_AUG_BALANCING: Augmentation multiplier > 1 + SMOTE/balancing on small dataset
        if "RULE_AUG_BALANCING" in c_str or ("AUG" in c_str and ("BALANCING" in c_str or "SMOTE" in c_str)):
            old_mult = arbitrated.get("augmentation_multiplier", 1)
            if old_mult > 1:
                arbitrated["augmentation_multiplier"] = 1
                actions.append({
                    "conflict": conflict,
                    "rule": "RULE_AUG_BALANCING",
                    "parameter": "augmentation_multiplier",
                    "old_value": old_mult,
                    "new_value": 1,
                    "reason": "Clamped augmentation_multiplier to 1 to prevent synthetic row inflation on small dataset.",
                })

    return arbitrated, actions



def verify_evidence(
    evidence: list[dict[str, Any]],
    target_facts: dict[str, Any],
    column_facts: dict[str, dict[str, Any]],
) -> bool:
    """
    Verify agent's cited evidence against computed target_facts and column_facts.
    Returns True if all evidence checks out, False if any claim is unverified.
    """
    if not isinstance(evidence, list):
        return False
        
    for item in evidence:
        if not isinstance(item, dict):
            return False
        col = item.get("column")
        stat = item.get("stat")
        val = item.get("value")
        
        if col is None or stat is None:
            return False
            
        STAT_ALIASES = {
            "card": "cardinality",
            "unique": "cardinality",
            "distinct": "cardinality",
            "missing": "missing_pct",
            "missing_ratio": "missing_pct",
            "null": "missing_pct",
            "null_pct": "missing_pct",
            "corr": "corr_with_target",
            "correlation": "corr_with_target",
            "imbalance": "imbalance_ratio",
            "imbalance_pct": "imbalance_ratio",
            "classes": "n_classes",
            "num_classes": "n_classes",
            "rows": "n_rows",
            "num_rows": "n_rows",
            "count": "n_rows",
        }
        stat_key = STAT_ALIASES.get(str(stat).strip().lower(), stat)

        # 1. Check if dataset-level or column-level
        if str(col).lower() == "dataset":
            # Dataset-level stat
            if stat_key not in target_facts and stat not in target_facts:
                return False
            actual_val = target_facts.get(stat_key, target_facts.get(stat))
        else:
            # Column-level stat. Check for hallucinated columns:
            if col not in column_facts:
                return False
            col_stats = column_facts[col]
            if stat_key not in col_stats and stat not in col_stats:
                return False
            actual_val = col_stats.get(stat_key, col_stats.get(stat))
            
        # 2. Check for None value
        if actual_val is None:
            if val is not None:
                return False
            continue
            
        # 3. Handle dictionary comparison (e.g. class_counts)
        if isinstance(actual_val, dict):
            if not isinstance(val, dict):
                return False
            for k, act_count in actual_val.items():
                if str(k) not in [str(vk) for vk in val.keys()]:
                    return False
                v_count = None
                for vk, vv in val.items():
                    if str(vk) == str(k):
                        v_count = vv
                        break
                try:
                    v_num = float(v_count)
                    act_num = float(act_count)
                    diff = abs(v_num - act_num)
                    rel_diff = diff / max(abs(act_num), 1e-6)
                    if not (diff < 0.05 or rel_diff < 0.05):
                        return False
                except (ValueError, TypeError):
                    return False
            continue
            
        # 4. Numeric verification with robust float parsing and 5% tolerance
        try:
            val_num = float(val)
            act_num = float(actual_val)
            diff = abs(val_num - act_num)
            rel_diff = diff / max(abs(act_num), 1e-6)
            if diff < 0.05 or rel_diff < 0.05:
                continue
            return False
        except (ValueError, TypeError):
            pass
            
        # 5. Non-numeric verification (exact string match)
        if str(val).strip().lower() != str(actual_val).strip().lower():
            return False
            
    return True


from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.base_agent import BaseStageAgent
from backend.brain.v5.data_enrichment_agent import DataEnrichmentAgent
from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.brain.v5.interaction_ops import apply_interaction_op, canonical_interaction_op
from backend.brain.v5.safe_snippet_exec import SnippetRejected, execute_feature_snippet
from backend.brain.v5.plan_schema import PlanSchemaV2
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger

logger = logging.getLogger(__name__)


def run_baseline_probe(df: pd.DataFrame, target_col: str, task_type: str) -> dict[str, Any]:
    """
    Fit a fast RandomForest model with CV to estimate unlearnability / label noise.
    """
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.model_selection import cross_val_predict, KFold, StratifiedKFold

    control_cols = {"_row_id", "_exclude_from_oof"}
    X = df.drop(columns=[target_col] + [c for c in control_cols if c in df.columns], errors="ignore")
    y = df[target_col]

    if len(X.columns) == 0:
        return {"baseline_score": 0.0, "noise_pct": 0.0}

    # Lightweight preprocessing for raw data
    X_proc = X.copy()
    num_cols = X_proc.select_dtypes(include="number").columns
    cat_cols = X_proc.select_dtypes(exclude="number").columns

    for c in num_cols:
        X_proc[c] = X_proc[c].fillna(X_proc[c].median() if not X_proc[c].isna().all() else 0.0)
    for c in cat_cols:
        X_proc[c] = X_proc[c].astype(str).fillna("missing")
        X_proc[c] = X_proc[c].astype("category").cat.codes

    n_splits = max(2, min(5, len(y) // 10))
    if n_splits < 2 or len(y) < 6:
        return {"baseline_score": 0.5, "noise_pct": 0.0}

    if task_type == "regression":
        model = RandomForestRegressor(n_estimators=30, random_state=42, n_jobs=-1)
        cv = KFold(n_splits=n_splits, shuffle=True, random_state=42)
        try:
            oof_preds = cross_val_predict(model, X_proc, y, cv=cv)
            from sklearn.metrics import r2_score
            baseline_score = float(r2_score(y, oof_preds))
            errors = np.abs(y - oof_preds)
            mad = np.median(np.abs(errors - np.median(errors)))
            if mad == 0:
                mad = 1e-5
            noise_rows = errors > (2.5 * mad)
            noise_pct = float(np.mean(noise_rows))
        except Exception as exc:
            logger.warning("[Probe] Regression baseline probe failed: %s", exc)
            baseline_score = 0.0
            noise_pct = 0.0
    else:
        model = RandomForestClassifier(n_estimators=30, random_state=42, n_jobs=-1)
        cv = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        try:
            oof_probs = cross_val_predict(model, X_proc, y, cv=cv, method="predict_proba")
            from sklearn.metrics import accuracy_score
            classes = np.unique(y)
            oof_preds = classes[np.argmax(oof_probs, axis=1)]
            baseline_score = float(accuracy_score(y, oof_preds))

            class_to_idx = {c: i for i, c in enumerate(classes)}
            true_probs = []
            for idx, label in enumerate(y):
                c_idx = class_to_idx.get(label, None)
                if c_idx is not None and c_idx < oof_probs.shape[1]:
                    true_probs.append(oof_probs[idx, c_idx])
                else:
                    true_probs.append(0.0)
            noise_rows = np.array(true_probs) < 0.15
            noise_pct = float(np.mean(noise_rows))
        except Exception as exc:
            logger.warning("[Probe] Classification baseline probe failed: %s", exc)
            baseline_score = 0.5
            noise_pct = 0.0

    return {"baseline_score": baseline_score, "noise_pct": noise_pct}


def format_proposal_text(all_proposals: dict[str, Any]) -> str:
    """
    Deterministically render agent proposals (strings or dicts) into text for Sherlock/Auditor.
    """
    lines = []
    for agent, val in all_proposals.items():
        if isinstance(val, dict):
            prefix = ""
            if val.get("evidence_verified") is False:
                prefix = "[EVIDENCE_VERIFIED: FALSE - WARNING: CITED STATS CONTAIN HALLUCINATED OR UNVERIFIED VALUES] "
            serialized = prefix + json.dumps(val)
            lines.append(f"[{agent}]: {serialized[:400]}")
        else:
            lines.append(f"[{agent}]: {str(val)[:400]}")
    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════
# AGENT DEFINITIONS — each specialist has a role and a way to speak
# ═══════════════════════════════════════════════════════════════════


class SherlockLeadAgent(BaseStageAgent):
    """Team leader. Reads the data profile first, synthesises all proposals last."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="SherlockLead")

    def analyse(self, briefing: str) -> str:
        """Initial read of the data — sets the tone for all agents."""
        return self.speak(
            briefing=briefing,
            my_role=(
                "Lead data detective. You read the data profile and identify "
                "the dominant issues: imbalance, missing data, leakage, low "
                "feature diversity. Your analysis sets the direction for all "
                "other agents."
            ),
            question=(
                "What are the top 3 issues with this dataset that must be "
                "addressed before any model sees it? Be specific."
            ),
        )

    def audit_plan(
        self,
        plan: dict[str, Any],
        all_proposals: dict[str, Any],
        n_features: int,
        n_samples: int,
    ) -> dict[str, Any]:
        """
        Audit the proposed plan against specialist recommendations.
        """
        proposal_text = format_proposal_text(all_proposals)
        
        # Calculate Rule 1 threshold dynamically: max(5, int(0.3 * n_features_post))
        # where n_features_post = n_features - len(plan.get("drop_features", []))
        drop_features = plan.get("drop_features", [])
        n_features_post = max(1, n_features - len(drop_features))
        pca_threshold = max(5, int(0.3 * n_features_post))
        
        briefing = (
            f"PROPOSED DATA PLAN:\n{json.dumps(plan, indent=2)}\n\n"
            f"SPECIALIST RECOMMENDATIONS:\n{proposal_text}\n\n"
            f"METADATA:\n"
            f"  - Original features count (post-leakage/drop_features): {n_features_post}\n"
            f"  - Dataset samples count: {n_samples}\n"
            f"  - Small dataset limit: {SMALL_DATASET_LIMIT}\n\n"
            f"AUDIT CONFLICT RULES:\n"
            f"1. RULE_SMOTE_PCA: If balancing strategy ('balancing') is active (e.g. 'smote' or 'adasyn'), and dimensionality "
            f"reduction ('pca_components') is set to a non-zero value less than {pca_threshold}, "
            f"this creates a PCA dimensionality bottleneck. Flag as an unresolved conflict.\n"
            f"2. RULE_AUG_BALANCING: If row augmentation (gaussian_noise or mixup) is enabled (augmentation_multiplier > 1) "
            f"and balancing strategy is active ('smote' or 'adasyn') on a small dataset (samples count < {SMALL_DATASET_LIMIT}), "
            f"this excessively inflates synthetic rows. Flag as an unresolved conflict."
        )
        
        return self.speak_structured(
            briefing=briefing,
            my_role=(
                "Lead auditor. You must audit the proposed data plan against the specialist recommendations "
                "and check for violations of the Audit Conflict Rules."
            ),
            question=(
                "Check the plan and recommendations. Was each recommendation adopted, modified, or ignored? "
                "Identify any unresolved conflicts based on the Audit Conflict Rules, and any unexplained omissions. "
                "Provide the result as JSON."
            ),
            response_schema={
                "unexplained_omissions": "list[str]",
                "unresolved_conflicts": "list[str]",
            }
        )

    def synthesise(
        self,
        all_proposals: dict[str, Any],
        incoming_hypothesis: DataHypothesis | None,
        n_features: int,
        n_samples: int,
    ) -> dict[str, Any]:
        """
        Read all agent proposals and produce the final data processing plan.
        Returns a structured plan dict for DataTransformExecutor.
        """
        proposal_text = format_proposal_text(all_proposals)

        escalation_directives_text = ""
        if incoming_hypothesis and incoming_hypothesis.failure_analysis:
            fa = incoming_hypothesis.failure_analysis
            rec_data = fa.get("recommended_data_fix", {}) if isinstance(fa, dict) else {}
            rec_model = fa.get("recommended_model_direction", {}) if isinstance(fa, dict) else {}
            action = rec_data.get("action", "") if isinstance(rec_data, dict) else ""
            params = rec_data.get("params", {}) if isinstance(rec_data, dict) else {}
            if action or rec_model:
                escalation_directives_text = (
                    f"\n\n[CRITICAL ESCALATION DIRECTIVES FROM STAGE 2]\n"
                    f"- Recommended Data Fix Action: {action}\n"
                    f"- Action Parameters / Target Features: {params}\n"
                    f"- Recommended Model Direction: {rec_model}\n"
                    f"- Suspected Failure Cause: {fa.get('suspected_cause', 'N/A')}\n"
                    f"MANDATORY INSTRUCTION: You MUST incorporate Stage 2's recommended data fix into your final plan. "
                    f"If action is 'drop_features' or specifies feature names in params, include ALL specified features in your 'drop_features' array."
                )

        result = self.speak_structured(
            briefing=(
                f"ALL AGENT PROPOSALS:\n{proposal_text}\n\n"
                f"INCOMING HYPOTHESIS: "
                f"{incoming_hypothesis.summarise() if incoming_hypothesis else 'None — first iteration.'}"
                f"{escalation_directives_text}"
            ),
            my_role=(
                "Lead data detective for Vixana's Stage 1 council. You synthesize all specialist agent proposals "
                "into ONE final data processing plan, executable by DataTransformExecutor."
            ),
            question=(
                "Produce the final data processing plan as a JSON object with these fields:\n"
                "balancing, smote_k, encoding, scaling, polynomial, pca_components,\n"
                "n_hash_features, named_interactions,\n"
                "drop_features, add_physics_features, physics_signature, log_transform_cols,\n"
                "augmentation_multiplier, augmentation_strategy, mixup_alpha,\n"
                "missing_strategy, add_missingness_indicators, use_class_weight,\n"
                "adopted_auto_features, model_instructions.\n\n"
                "Ground rules:\n"
                "- Some incoming specialist proposals are tagged 'evidence_verified: false' — "
                "treat these with reduced trust. Prefer verified proposals when they conflict, "
                "and do not adopt unverified claims (specific numbers, thresholds) without independent verified reason.\n"
                "- Decide WHAT to do, never HOW it is mechanically executed. Do not specify balancer class selection, "
                "pipeline step ordering, or encoder/sampler internals in model_instructions.\n"
                "- Resolve RULE_SMOTE_PCA and RULE_AUG_BALANCING conflict rules yourself before submitting.\n"
                "- Do not silently drop a specialist's recommendation without a concrete, conflicting reason.\n\n"
                "For augmentation_strategy, choose 'gaussian_noise', 'mixup', or 'none'. If 'mixup', set mixup_alpha (typically 0.2-0.4).\n"
                "For physics_signature, if add_physics_features is true, specify the exact formulas (e.g. {'bmi': 'weight / (height**2)'}).\n"
                "In 'adopted_auto_features', select none, some, or all of the candidate auto-features from the incoming hypothesis's "
                "'Candidate auto-features' list and copy each adopted feature's full dictionary exactly."
            ),
            response_schema={
                "balancing": "str",
                "smote_k": "int",
                "encoding": "str",
                "n_hash_features": "int",
                "named_interactions": "list[dict]",
                "scaling": "str",
                "polynomial": "bool",
                "pca_components": "int",
                "drop_features": "list[str]",
                "add_physics_features": "bool",
                "physics_signature": "dict",
                "log_transform_cols": "list[str]",
                "augmentation_multiplier": "int",
                "augmentation_strategy": "str",
                "mixup_alpha": "float",
                "missing_strategy": "str",
                "add_missingness_indicators": "bool",
                "use_class_weight": "bool",
                "request_code_escalation": "bool",
                "code_escalation_reason": "str",
                "adopted_auto_features": "list[dict]",
                "model_instructions": "dict",
            },
        )

        # Ensure required keys exist with safe defaults
        defaults = {
            "balancing": "none",
            "smote_k": 5,
            "encoding": "target",
            "n_hash_features": 10,
            "named_interactions": [],
            "scaling": "quantile_normal",
            "polynomial": False,
            "pca_components": 0,
            "drop_features": [],
            "add_physics_features": False,
            "physics_signature": {},
            "log_transform_cols": [],
            "augmentation_multiplier": 1,
            "augmentation_strategy": "none",
            "mixup_alpha": 0.3,
            "missing_strategy": "median",
            "add_missingness_indicators": False,
            "use_class_weight": False,
            "request_code_escalation": False,
            "code_escalation_reason": "",
            "adopted_auto_features": [],
            "model_instructions": {},
        }
        for key, default_val in defaults.items():
            if key not in result or result.get("error"):
                result[key] = default_val

        # Post-enforce compliance for Stage 2 recommended data fixes (Fix H4).
        # Only drop_features and use_class_weight are mechanically enforced because
        # they are boolean/list decisions that cannot be lost to LLM output quality.
        # Other action types (feature_engineering, scaling, etc.) are rendered into
        # the prompt as CRITICAL ESCALATION DIRECTIVES and are LLM-dependent.
        if incoming_hypothesis and incoming_hypothesis.failure_analysis:
            fa = incoming_hypothesis.failure_analysis
            rec_data = fa.get("recommended_data_fix", {}) if isinstance(fa, dict) else {}
            if isinstance(rec_data, dict):
                action = rec_data.get("action", "")
                params = rec_data.get("params", {})

                # Enforce drop_features: union with whatever the LLM chose.
                if action == "drop_features":
                    drop_params = params if isinstance(params, list) else (list(params.values()) if isinstance(params, dict) else [])
                    if drop_params:
                        existing_drops = set(result.get("drop_features", []))
                        result["drop_features"] = list(existing_drops.union(drop_params))
                        logger.info(
                            "[Stage1 PostEnforce] Mechanically enforced drop_features from EscalationAgent: %s",
                            drop_params,
                        )

                # Enforce use_class_weight: if the escalation recommended it, set True.
                if (
                    isinstance(params, dict)
                    and params.get("use_class_weight")
                ) or action == "use_class_weight":
                    if not result.get("use_class_weight"):
                        result["use_class_weight"] = True
                        logger.info(
                            "[Stage1 PostEnforce] Mechanically enforced use_class_weight=True from EscalationAgent."
                        )

        # Merge valid domain named_interactions proposed by FeatureEngineerAgent
        feat_prop = all_proposals.get("feature", {})
        if isinstance(feat_prop, dict):
            feat_interactions = feat_prop.get("named_interactions", [])
            if isinstance(feat_interactions, list) and feat_interactions:
                existing_outs = {item.get("out_col") for item in result.get("named_interactions", []) if isinstance(item, dict)}
                for item in feat_interactions:
                    if isinstance(item, dict) and item.get("out_col") not in existing_outs:
                        result.setdefault("named_interactions", []).append(item)
                        existing_outs.add(item.get("out_col"))
                logger.info("[Stage1 Sherlock] Merged %d named interactions from FeatureEngineerAgent.", len(feat_interactions))

        # --- AUDIT PASS ---
        audit_res = self.audit_plan(result, all_proposals, n_features, n_samples)
        unresolved = audit_res.get("unresolved_conflicts", [])
        omissions = audit_res.get("unexplained_omissions", [])

        # If unresolved conflicts, re-prompt once
        if unresolved:
            logger.warning("[Stage1] Audit detected unresolved conflicts: %s. Re-prompting Sherlock for conflict resolution...", unresolved)
            conflicts_summary = "\n".join(f"  - {c}" for c in unresolved)
            result = self.speak_structured(
                briefing=(
                    f"YOUR PREVIOUS DRAFT PLAN:\n{json.dumps(result, indent=2)}\n\n"
                    f"AUDIT UNRESOLVED CONFLICTS:\n{conflicts_summary}\n\n"
                    f"ALL AGENT PROPOSALS:\n{proposal_text}"
                ),
                my_role=(
                    "Lead data detective. You must revise your previous draft plan to resolve the "
                    "explicit unresolved conflicts flagged by the auditor."
                ),
                question=(
                    "Produce a revised data processing plan JSON resolving the conflicts."
                ),
                response_schema={
                    "balancing": "str",
                    "smote_k": "int",
                    "encoding": "str",
                    "scaling": "str",
                    "polynomial": "bool",
                    "pca_components": "int",
                    "drop_features": "list[str]",
                    "add_physics_features": "bool",
                    "physics_signature": "dict",
                    "log_transform_cols": "list[str]",
                    "augmentation_multiplier": "int",
                    "augmentation_strategy": "str",
                    "mixup_alpha": "float",
                    "missing_strategy": "str",
                    "add_missingness_indicators": "bool",
                    "use_class_weight": "bool",
                    "adopted_auto_features": "list[dict]",
                    "model_instructions": "dict",
                },
            )
            for key, default_val in defaults.items():
                if key not in result or result.get("error"):
                    result[key] = default_val
            
            # Re-audit the revised plan
            audit_res = self.audit_plan(result, all_proposals, n_features, n_samples)
            unresolved = audit_res.get("unresolved_conflicts", [])
            omissions = audit_res.get("unexplained_omissions", [])

        # Store audit results on result dict to be bubbled up to Stage1DataCouncil
        result["_audit_unresolved"] = unresolved
        result["_audit_omissions"] = omissions

        return result

    def correct_plan(self, failed_plan: dict, error_msg: str) -> dict[str, Any]:
        """Ask Sherlock to correct a plan that failed Pydantic validation."""
        import json
        return self.speak_structured(
            briefing=(
                f"FAILED PLAN:\n{json.dumps(failed_plan, indent=2)}\n\n"
                f"VALIDATION ERRORS:\n{error_msg}"
            ),
            my_role="Lead data detective. You must correct the failed plan to resolve the validation errors.",
            question="Produce the corrected plan matching the requested fields.",
            response_schema={
                "balancing": "str",
                "smote_k": "int",
                "encoding": "str",
                "scaling": "str",
                "polynomial": "bool",
                "pca_components": "int",
                "drop_features": "list[str]",
                "add_physics_features": "bool",
                "physics_signature": "dict",
                "log_transform_cols": "list[str]",
                "augmentation_multiplier": "int",
                "augmentation_strategy": "str",
                "mixup_alpha": "float",
                "missing_strategy": "str",
                "add_missingness_indicators": "bool",
                "use_class_weight": "bool",
                "adopted_auto_features": "list[dict]",
                "model_instructions": "dict",
            },
        )


class DomainPhysicsAgent(BaseStageAgent):
    """Detects domain-specific patterns (physics, sports, medical, etc.)."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="DomainPhysics")

    def analyse(self, briefing: str, df: pd.DataFrame) -> dict[str, Any]:
        col_summary = ", ".join(df.columns[:30])
        dtypes_summary = str(df.dtypes.value_counts().to_dict())
        res = self.speak_structured(
            briefing=f"{briefing}\nColumns: {col_summary}\nDtype summary: {dtypes_summary}",
            my_role=(
                "Domain and physics specialist. You detect whether the dataset "
                "has domain-specific features (e.g. sports metrics, medical "
                "readings, financial data). You recommend domain-specific "
                "feature engineering."
            ),
            question=(
                "Does this dataset have domain-specific patterns? "
                "If so, what physics/domain features should be added? "
                "Specify them as Python mathematical formulas where the keys are the "
                "new feature names and the values are the formulas using existing column names "
                "(e.g., {'bmi': 'weight / (height**2)'}). Only use features present in the dataset columns."
            ),
            response_schema={
                "analysis": "str",
                "proposed_formulas": "dict",
                "confidence": "float",
            },
        )
        if not isinstance(res, dict):
            res = {}
        formulas = res.get("proposed_formulas")
        if not isinstance(formulas, dict):
            res["proposed_formulas"] = {}
        return res


class BalanceAgent(BaseStageAgent):
    """Specialist in class imbalance — SMOTE, SMOTE-NC, ADASYN, upsampling, downsampling."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="BalanceSpecialist")

    def propose(self, context: str, df: pd.DataFrame, target_col: str) -> dict[str, Any]:
        y = df[target_col]
        is_continuous = (
            pd.api.types.is_float_dtype(y)
            or ("task=regression" in context.lower())
            or ("task_type': 'regression'" in context.lower())
            or ("regression" in context.lower() and "classification" not in context.lower())
            or y.nunique() > 50
        )
        if is_continuous:
            return {
                "evidence": [],
                "claim": "Continuous regression target; class balancing is not applicable.",
                "recommendation": {
                    "balancing": "none",
                    "smote_k": 0,
                    "use_class_weight": False,
                },
            }

        vc = y.value_counts().to_dict()
        imbalance = max(vc.values()) / max(min(vc.values()), 1)
        min_class_ratio = min(vc.values()) / sum(vc.values()) if sum(vc.values()) > 0 else 1.0

        res = self.speak_structured(
            briefing=(
                f"{context}\n"
                f"Class distribution: {vc}\n"
                f"Imbalance ratio: {imbalance:.1f}:1\n"
                f"Min class ratio: {min_class_ratio:.2f}\n"
                f"Total rows: {len(df)}"
            ),
            my_role=(
                "Class imbalance specialist. You recommend minority-class upsampling strategies: SMOTE, SMOTE-NC "
                "(recommended when min_class_ratio < 0.35 or imbalance > 1.5:1, especially on small/medium tabular datasets), "
                "ADASYN, upsample (RandomOverSampler), class_weight, or none. "
                "Note: downsampling majority class rows is strictly prohibited to prevent data loss."
            ),
            question=(
                "What balancing strategy should be used ('smote', 'smotenc', 'adasyn', 'upsample', 'class_weight', or 'none')? "
                "Only recommend minority-class upsampling to expand minority rows to match the majority class. "

                "Identify specific evidence from COMPACT FACTS (e.g. n_rows, imbalance_ratio, "
                "class_counts, or individual column stats) to support your claim and recommendation. "
                "Format each item in 'evidence' strictly as a dictionary with keys: 'column' (column name or 'dataset'), "
                "'stat' (stat name from COMPACT FACTS), and 'value' (cited numerical or string value)."
            ),
            response_schema={
                "evidence": "list[dict]",
                "claim": "str",
                "recommendation": {
                    "balancing": "str",
                    "smote_k": "int",
                    "use_class_weight": "bool",
                },
            }
        )
        if not isinstance(res, dict):
            res = {}
        rec = res.get("recommendation")
        if not isinstance(rec, dict):
            rec = {}
            res["recommendation"] = rec
        if not isinstance(rec.get("balancing"), str):
            rec["balancing"] = "none"
        if not isinstance(rec.get("smote_k"), int):
            rec["smote_k"] = 5
        if not isinstance(rec.get("use_class_weight"), bool):
            rec["use_class_weight"] = False
        return res


class FeatureEngineerAgent(BaseStageAgent):
    """PCA, polynomial features, feature selection, interaction terms."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="FeatureEngineer")

    def propose(
        self,
        context: str,
        df: pd.DataFrame,
        column_facts: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        num_cols = df.select_dtypes(include="number").columns
        n_features = len(num_cols)
        
        # Extract skewness stats from column_facts if available
        skew_summary = {}
        if column_facts:
            for col in num_cols:
                if col in column_facts and column_facts[col].get("skew") is not None:
                    skew_summary[col] = column_facts[col]["skew"]

        res = self.speak_structured(
            briefing=(
                f"{context}\n"
                f"Numeric features count: {n_features}\n"
                f"Total columns: {len(df.columns)}\n"
                f"Column skewness stats: {skew_summary}"
            ),
            my_role=(
                "Feature engineering specialist. You decide: polynomial "
                "features (degree 2), PCA dimensionality reduction, "
                "log-transforms for skewed columns, and domain-meaningful named interactions. "
                "Consider dataset size — polynomial features explode column count."
            ),
            question=(
                "What feature engineering should be applied? "
                "Polynomial features (degree 2)? PCA dimensionality reduction? Log-transforms for skewed columns? "
                "Propose up to 5 domain-meaningful named interactions between numerical features based on column semantics "
                "in 'named_interactions' (each a dict with col_a, col_b, op in ['ratio', 'mult', 'add', 'sub'], and optional out_col). "
                "If recommending PCA, pca_components must be 0 to disable or a positive integer <= total numeric features count "
                "(this is a local upper-bound check; Sherlock lead auditor will enforce cross-agent SMOTE-PCA conflict rules). "
                "If proposing log_transform_cols, only include columns with high positive skew from Column skewness stats."
            ),
            response_schema={
                "analysis": "str",
                "polynomial": "bool",
                "pca_components": "int",
                "log_transform_cols": "list[str]",
                "named_interactions": "list[dict]",
                "confidence": "float",
            },
        )
        if not isinstance(res, dict):
            res = {}
        if not isinstance(res.get("polynomial"), bool):
            res["polynomial"] = False
        if not isinstance(res.get("pca_components"), int):
            res["pca_components"] = 0
        if not isinstance(res.get("log_transform_cols"), list):
            res["log_transform_cols"] = []
        if not isinstance(res.get("named_interactions"), list):
            res["named_interactions"] = []
        else:
            valid_interactions = []
            for item in res["named_interactions"]:
                if isinstance(item, dict) and "col_a" in item and "col_b" in item:
                    col_a = str(item.get("col_a"))
                    col_b = str(item.get("col_b"))
                    if col_a in df.columns and col_b in df.columns:
                        op = str(item.get("op", "ratio")).lower()
                        out_col = item.get("out_col") or f"{col_a}_{op}_{col_b}"
                        valid_interactions.append({
                            "col_a": col_a,
                            "col_b": col_b,
                            "op": op,
                            "out_col": out_col,
                        })
            res["named_interactions"] = valid_interactions
        if not isinstance(res.get("analysis"), str):
            res["analysis"] = ""
        if not isinstance(res.get("confidence"), (int, float)):
            res["confidence"] = 1.0
        return res


class QualityAgent(BaseStageAgent):
    """Detects leakage, noise, and data quality issues."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="QualityAuditor")

    def analyse(self, briefing: str, df: pd.DataFrame, target_col: str = "") -> dict[str, Any]:
        missing_pct = float(df.isnull().mean().mean())
        high_corr_with_idx = []
        num_cols = df.select_dtypes(include="number").columns
        for col in num_cols:
            if col == target_col:
                continue
            try:
                corr = abs(float(df[col].corr(pd.Series(range(len(df))))))
                if corr > 0.95:
                    high_corr_with_idx.append(col)
            except Exception:
                pass

        # Stage 1.2 — Near-Duplicate Label Conflict Noise Ceiling Estimator
        from backend.brain.v5.noise_ceiling import estimate_near_duplicate_noise_ceiling
        noise_ceiling_res = estimate_near_duplicate_noise_ceiling(df, target_col=target_col)

        res = self.speak_structured(
            briefing=(
                f"{briefing}\n"
                f"Missing %: {missing_pct:.1%}\n"
                f"Columns highly correlated with row index (potential leakage): "
                f"{high_corr_with_idx}\n"
                f"STAGE 1.2 NEAR-DUPLICATE NOISE CEILING AUDIT:\n"
                f"- Label Conflict Rate: {noise_ceiling_res.get('label_conflict_rate', 0.0):.2%}\n"
                f"- Noise Ceiling Estimate ({noise_ceiling_res.get('noise_ceiling_type', 'accuracy')}): {noise_ceiling_res.get('noise_ceiling_estimate', 1.0)}"
            ),
            my_role=(
                "Data quality auditor. You detect: leakage (columns that "
                "perfectly predict the target), noise columns, constant "
                "columns, highly missing columns. You recommend which "
                "columns to drop."
            ),
            question=(
                "Are there any leakage, noise, or quality issues? Which columns should be dropped? "
                "Identify specific evidence from COMPACT FACTS to support your claim. "
                "Format each item in 'evidence' strictly as a dictionary with keys: 'column' (column name or 'dataset'), "
                "'stat' (stat name from COMPACT FACTS), and 'value' (cited numerical or string value)."
            ),
            response_schema={
                "evidence": "list[dict]",
                "claim": "str",
                "recommendation": {
                    "drop_features": "list[str]",
                    "reasons": "dict",
                },
            }
        )
        if not isinstance(res, dict):
            res = {}
        rec = res.get("recommendation")
        if not isinstance(rec, dict):
            rec = {}
            res["recommendation"] = rec
        if not isinstance(rec.get("drop_features"), list):
            rec["drop_features"] = []
        if not isinstance(rec.get("reasons"), dict):
            rec["reasons"] = {}
        res["noise_ceiling"] = noise_ceiling_res
        return res


class MemoryAgent(BaseStageAgent):
    """Reads the hypothesis ledger — ensures past failures aren't repeated."""

    def __init__(self, brain: OllamaBrain, ledger: HypothesisLedger) -> None:
        super().__init__(brain, agent_name="MemoryKeeper")
        self.ledger = ledger

    def recall(
        self,
        briefing: str,
        sherlock_read: str = "",
        quality_proposal_str: str = "",
    ) -> str:
        """
        Recall past memories and synthesize anti-patterns for the specialists.

        Execution Order Note: In Stage 1, MemoryKeeper runs after Sherlock (issue identification)
        and QualityAuditor (leakage/drops & evidence verification). It receives both current-round
        findings so it can synthesize current-round warnings alongside past-iteration failure modes.
        Balance, Feature, and Augment specialists have NOT run yet at this point in the sequence.
        """
        ledger_summary = self.ledger.summary_for_agent()
        all_failures = self.ledger.all_failures()

        latest_hypo = self.ledger.latest()
        latest_analysis = ""
        if latest_hypo and latest_hypo.failure_analysis:
            import json
            latest_analysis = f"\nLATEST ITERATION DETAILED DIAGNOSTICS & FAILURE ANALYSIS:\n{json.dumps(latest_hypo.failure_analysis, indent=2)}\n"

        current_round_context = ""
        if sherlock_read or quality_proposal_str:
            current_round_context = (
                f"\nCURRENT ITERATION INITIAL FINDINGS & QUALITY AUDIT:\n"
                f"[Sherlock Initial Read]: {sherlock_read}\n"
                f"{quality_proposal_str}\n"
            )

        if not all_failures and not current_round_context:
            return "No previous iterations. This is the first pass."

        return self.speak(
            briefing=(
                f"{briefing}\n"
                f"{current_round_context}"
                f"{latest_analysis}"
                f"HYPOTHESIS LEDGER:\n{ledger_summary}\n"
                f"ALL PREVIOUS FAILURES ({len(all_failures)}):\n"
                + "\n".join(
                    f"  - iter={f.get('iteration')}, model={f.get('model')}, "
                    f"score={f.get('score')}, failure={f.get('failure_mode')}"
                    for f in all_failures[:20]
                )
            ),
            my_role=(
                "Memory keeper. You read the full hypothesis ledger, all "
                "previous failures, and the current iteration's initial Sherlock "
                "and Quality Auditor findings. Your job is to ensure the team does NOT "
                "repeat any strategy that already failed. You highlight what "
                "was tried, current quality warnings, and what must be different this time."
            ),
            question=(
                "What was tried before and failed? What quality warnings exist in the "
                "current round? What must be different in this iteration?"
            ),
        )


class AugmentationAgent(BaseStageAgent):
    """Row/column synthesis for very small datasets."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="AugmentationSpecialist")

    def propose(
        self,
        context: str,
        df: pd.DataFrame,
        target_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        task_type = "unknown"
        if target_facts and isinstance(target_facts, dict):
            task_type = target_facts.get("task_type", "unknown")

        res = self.speak_structured(
            briefing=(
                f"{context}\n"
                f"Dataset size: {len(df)} rows × {len(df.columns)} columns\n"
                f"Small dataset threshold: {SMALL_DATASET_LIMIT} rows\n"
                f"Task type: {task_type}"
            ),
            my_role=(
                f"Data augmentation specialist. For very small datasets "
                f"(n < {SMALL_DATASET_LIMIT}), you propose synthetic row "
                "augmentation: either 'gaussian_noise' (safe default, works "
                "for any task) or 'mixup' (interpolates between same-class "
                "rows for classification, or target-proximity rows for "
                "regression — generally stronger signal, but requires "
                "clean class/target structure). For larger datasets, "
                "propose 'none'."
            ),
            question=(
                "Should we augment this dataset with synthetic rows? "
                "If so, which strategy ('gaussian_noise', 'mixup', or "
                "'none'), what multiplier (2 or 3), and if mixup, what "
                "mixup_alpha (typically 0.2-0.4)? "
                "Note: augmentation and SMOTE/ADASYN balancing cannot both "
                "be active on datasets under "
                f"{SMALL_DATASET_LIMIT} rows — if you suspect "
                "BalanceSpecialist may propose SMOTE, prefer 'none' here "
                "rather than risk a conflict the auditor will reject (Sherlock lead auditor will enforce cross-agent conflict rules)."
            ),
            response_schema={
                "analysis": "str",
                "augmentation_strategy": "str",
                "augmentation_multiplier": "int",
                "mixup_alpha": "float",
                "confidence": "float",
            },
        )
        if not isinstance(res, dict):
            res = {}
        if not isinstance(res.get("augmentation_strategy"), str):
            res["augmentation_strategy"] = "none"
        if not isinstance(res.get("augmentation_multiplier"), int):
            res["augmentation_multiplier"] = 1
        if not isinstance(res.get("mixup_alpha"), (int, float)):
            res["mixup_alpha"] = 0.3
        else:
            res["mixup_alpha"] = float(res["mixup_alpha"])
        if not isinstance(res.get("analysis"), str):
            res["analysis"] = ""
        if not isinstance(res.get("confidence"), (int, float)):
            res["confidence"] = 1.0
        return res


# ═══════════════════════════════════════════════════════════════════
# STAGE 1 DATA COUNCIL — Orchestrates all 7 agents
# ═══════════════════════════════════════════════════════════════════


class Stage1DataCouncil:
    """
    Stage 1 — 7 agents deliberate on data processing.
    ZERO model training happens here.
    Output: processed DataFrame + DataHypothesis for Stage 2.
    """

    def __init__(
        self,
        brain: OllamaBrain,
        ledger: HypothesisLedger,
        run_dir: str,
    ) -> None:
        self.brain = brain
        self.ledger = ledger
        self.run_dir = run_dir
        self.research_broker = None
        # 8 agents — all receive the same briefing before speaking
        self.agents = {
            "sherlock": SherlockLeadAgent(brain),
            "domain": DomainPhysicsAgent(brain),
            "balance": BalanceAgent(brain),
            "feature": FeatureEngineerAgent(brain),
            "quality": QualityAgent(brain),
            "memory": MemoryAgent(brain, ledger),
            "augment": AugmentationAgent(brain),
            "enrichment": DataEnrichmentAgent(brain),
        }
        self.research_suggestions: dict[str, Any] = {}

    def configure_research(self, broker: Any) -> None:
        """Shared request route for future evidence-backed Stage 1 questions."""
        self.research_broker = broker

    def set_artifact_callbacks(
        self,
        on_decision: Any = None,
        on_proposal: Any = None,
    ) -> None:
        """Register persistence callbacks for agent decisions and feature proposals.

        Called by V5Pipeline after the broker is configured.  Both callbacks
        accept a single argument (AgentDecision or FeatureProposal).
        """
        self._on_decision_callback = on_decision
        self._on_proposal_callback = on_proposal

    def _emit_decision(self, decision: Any) -> None:
        """Fire the decision callback if registered."""
        cb = getattr(self, "_on_decision_callback", None)
        if cb:
            try:
                cb(decision)
            except Exception as exc:
                logger.warning("[Stage1] Decision callback error: %s", exc)

    def _emit_proposal(self, proposal: Any) -> None:
        """Fire the proposal callback if registered."""
        cb = getattr(self, "_on_proposal_callback", None)
        if cb:
            try:
                cb(proposal)
            except Exception as exc:
                logger.warning("[Stage1] Proposal callback error: %s", exc)

    def _extract_and_apply_web_formulas(
        self, df: pd.DataFrame, research_dict: dict[str, Any], target_col: str
    ) -> tuple[pd.DataFrame, list[str]]:
        """
        Sub-Stage 1.4 — Apply structured feature specifications derived from web findings.

        Research output is DATA, never code.  Only structured interaction
        specifications ({col_a, col_b, op}) are applied here, and only via the
        fixed operator table below.  Free-text formula strings scraped from the
        web are deliberately not executed: a page under an attacker's control
        would otherwise reach an interpreter.  Formula prose is turned into
        structured specifications upstream in CloudResearchAgent, where it is
        validated against the real column list.
        """
        df_out = df.copy()
        generated_cols: list[str] = []

        if not isinstance(research_dict, dict):
            return df_out, generated_cols

        # Agent-proposed snippets, gated by the AST whitelist and executed with
        # no builtins.  A rejected snippet is skipped and logged, never run.
        snippets = research_dict.get("feature_code_snippets") or []
        if isinstance(snippets, list):
            for snippet in snippets:
                try:
                    df_out, new_cols = execute_feature_snippet(
                        df_out, snippet, context="Stage1 web feature snippet"
                    )
                except SnippetRejected:
                    continue
                except Exception as exc:
                    logger.warning("[Stage1 WebFeatures] Snippet execution failed: %s", exc)
                    continue
                generated_cols.extend(new_cols)

        interactions = research_dict.get("named_interactions") or []
        if not isinstance(interactions, list):
            return df_out, generated_cols

        protected = {target_col, "_row_id", "_exclude_from_oof", "_sample_weight"}

        for item in interactions:
            if not isinstance(item, dict):
                continue
            col_a, col_b = item.get("col_a"), item.get("col_b")
            op = canonical_interaction_op(item.get("op", "ratio"))
            if op is None or col_a not in df_out.columns or col_b not in df_out.columns:
                continue
            if col_a in protected or col_b in protected:
                continue
            if not (
                pd.api.types.is_numeric_dtype(df_out[col_a])
                and pd.api.types.is_numeric_dtype(df_out[col_b])
            ):
                continue

            out_col = str(item.get("out_col") or f"web_{col_a}_{op}_{col_b}")
            if out_col in df_out.columns:
                continue
            try:
                df_out[out_col] = apply_interaction_op(df_out[col_a], df_out[col_b], op)
            except Exception as exc:
                logger.warning("[Stage1 WebFeatures] Interaction %s failed: %s", out_col, exc)
                continue
            generated_cols.append(out_col)

        logger.info(
            "[Stage1 WebFeatures] Applied %d structured web-derived interaction(s): %s",
            len(generated_cols), generated_cols,
        )
        return df_out, generated_cols

    def run(
        self,
        df: pd.DataFrame,

        target_col: str,
        incoming_hypothesis: DataHypothesis | None = None,
    ) -> tuple[pd.DataFrame, DataHypothesis]:
        """
        Main entry point.

        Called on iteration 1 (no incoming_hypothesis) and on all return
        loops (incoming_hypothesis = H2 or H3 from S2/S3).

        Returns:
            (processed_df, hypothesis_for_stage2)
        """
        iteration = self.ledger.iteration_count() + 1
        logger.info(
            "[Stage1] === DATA COUNCIL — Iteration %d ===", iteration
        )
        if hasattr(self.brain, "reset_circuit_breaker"):
            self.brain.reset_circuit_breaker()

        task_type = "regression" if df[target_col].nunique() > 20 else "binary" if df[target_col].nunique() == 2 else "multiclass"

        # Stage 1.1 — Problem Framing & Target Audit
        from backend.brain.v5.problem_framing import detect_problem_framing
        problem_framing = detect_problem_framing(df, target_col=target_col)
        logger.info("[Stage1.1 Problem Framing] Split Strategy: %s | Temporal Column: %s | Cost Ratio: %.2f",
                    problem_framing["split_strategy"], problem_framing.get("temporal_column"), problem_framing.get("cost_ratio", 1.0))

        if incoming_hypothesis and incoming_hypothesis.created_by.startswith("human_resume"):
            logger.info("[Stage1] Detected human resume hypothesis. Bypassing LLM deliberation.")
            final_plan = incoming_hypothesis.data_instructions
            
            # Execute the plan
            df_processed = self._execute_data_plan(df, target_col, final_plan)
            
            # Run baseline probe after preprocessing
            baseline_post = run_baseline_probe(df_processed, target_col, task_type)
            logger.info("[Stage1 Baseline Probe] Post-transform (human_resume): score=%.4f, estimated noise=%.1f%%",
                        baseline_post["baseline_score"], baseline_post["noise_pct"] * 100)
            
            # Write hypothesis H1 for Stage 2
            data_summary = self._profile(df_processed, target_col)
            data_summary["baseline_score_pre"] = incoming_hypothesis.data_summary.get("baseline_score_pre", 0.0)
            data_summary["noise_pct_pre"] = incoming_hypothesis.data_summary.get("noise_pct_pre", 0.0)
            data_summary["baseline_score_post"] = baseline_post["baseline_score"]
            data_summary["noise_pct_post"] = baseline_post["noise_pct"]
            
            h1 = DataHypothesis(
                created_by=f"stage1_iter{iteration}",
                target_for="stage2",
                iteration=iteration,
                data_summary=data_summary,
                data_instructions=final_plan,
                model_instructions=final_plan.get("model_instructions", {}),
                previous_attempts=self.ledger.all_failures(),
                failure_analysis=incoming_hypothesis.failure_analysis or {},
                requires_review=False,
                requires_review_reasons=[],
                unexplained_omissions=[],
                pydantic_retry_count=0,
                auditor_conflict_count=0,
            )
            self.ledger.add(h1)
            return df_processed, h1

        # === STEP A: BRIEF ALL AGENTS ===
        briefing = self._build_briefing(
            df, target_col, incoming_hypothesis, iteration
        )

        # === STEP A.5: BUILD CONTEXT PACKET (Evidence-Driven Reasoning) ===
        # Build a redacted ContextPacket from the briefing profile.
        # This packet is passed to agents that support the V5 7-step protocol.
        try:
            from backend.brain.v5.context_packet import (
                EvidenceAuditFailed,
                build_context_packet,
                build_evidence_bundle,
            )

            _profile_for_packet = self._profile(df, target_col)
            _prior_attempts = self.ledger.all_failures() or []

            _context_packet = build_context_packet(
                df_columns=list(df.columns),
                df_dtypes={c: str(df[c].dtype) for c in df.columns},
                n_rows=len(df),
                target_col=target_col,
                task_type=task_type,
                profile=_profile_for_packet,
                prior_attempts=[
                    {
                        "score": float(fa.get("score", 0.0)),
                        "strategy": str(fa.get("model", fa.get("strategy", "unknown"))),
                    }
                    for fa in _prior_attempts
                ],
                uploaded_doc_summaries=[],  # Populated by Sherlock post-analysis if available
            )
            _evidence_bundle = build_evidence_bundle(
                packet=_context_packet,
                stage="stage1",
                study_digest=f"stage1:{_context_packet.packet_id}",
            )
            logger.info(
                "[Stage1.5] ContextPacket built: packet_id=%s rows=%s cols=%s",
                _context_packet.packet_id, _context_packet.row_bucket, _context_packet.column_bucket,
            )
            # Persist context packet for audit trail
            import json as _json_cp
            _packet_path = Path(self.run_dir) / "context_packet.json"
            _packet_path.parent.mkdir(parents=True, exist_ok=True)
            _packet_path.write_text(
                _json_cp.dumps(_context_packet.to_dict(), indent=2, default=str),
                encoding="utf-8",
            )
        except EvidenceAuditFailed:
            raise
        except Exception as _cp_exc:
            logger.warning("[Stage1.5] ContextPacket build failed (non-fatal): %s", _cp_exc)
            _context_packet = None
            _evidence_bundle = None

        # === STEP B: EACH AGENT SPEAKS — ROUND TABLE ===
        # Order matters: Sherlock leads, then specialists, then synthesis.
        logger.info("[Stage1] Round table: Sherlock analysing...")
        sherlock_read = self.agents["sherlock"].analyse(briefing)
        logger.info("[Stage1 Agent: Sherlock] %s", str(sherlock_read).strip()[:250])

        # === STEP B.1: REPRESENTATION SUFFICIENCY CHECK ===
        # Sherlock decides if the dataset is already sufficiently representative.
        # A 'no_change_needed' decision short-circuits enrichment and research.
        _sherlock_decision = None
        if _evidence_bundle is not None:
            try:
                _sherlock_decision = self.agents["sherlock"].reason_with_context_packet(
                    evidence_bundle=_evidence_bundle,
                    my_role=(
                        "Team lead and dataset detective. Decide whether the dataset is "
                        "sufficiently representative for the task, or whether a specific, "
                        "evidence-backed gap requires action."
                    ),
                    question=(
                        "Is the dataset sufficiently representative for this task? "
                        "If yes, return no_change_needed. "
                        "If you have concrete, verified evidence of a missing signal that "
                        "would materially improve balanced accuracy, return continue_local or "
                        "feature_proposal with evidence_refs. "
                        "Never activate research for a low score alone."
                    ),
                )
                _sherlock_decision.stage = "stage1"
                self._emit_decision(_sherlock_decision)
                logger.info(
                    "[Stage1 Sufficiency] Sherlock decision: %s (confidence=%.2f)",
                    _sherlock_decision.decision, _sherlock_decision.confidence,
                )
            except EvidenceAuditFailed:
                raise
            except Exception as _sd_exc:
                logger.warning("[Stage1 Sufficiency] Sherlock decision failed (non-fatal): %s", _sd_exc)

        logger.info("[Stage1] Round table: Domain analysing...")
        domain_read = self.agents["domain"].analyse(briefing, df)
        logger.info("[Stage1 Agent: Domain] %s", str(domain_read).strip()[:250])

        logger.info("[Stage1] Round table: Quality analysing...")
        quality_read = self.agents["quality"].analyse(briefing, df, target_col=target_col)
        if not isinstance(quality_read, dict) or not quality_read:
            quality_read = {"evidence": [], "claim": "Failed structured output", "recommendation": {}}

        facts = self._build_compact_fact_table(df, target_col)
        target_facts = facts["target_facts"]
        column_facts = facts["column_facts"]


        quality_verified = verify_evidence(quality_read.get("evidence", []), target_facts, column_facts)
        quality_info = dict(quality_read)
        quality_info["evidence_verified"] = quality_verified
        if not quality_verified:
            logger.warning("[Stage1 Quality Verification] Evidence verification failed for Quality Auditor.")
        logger.info("[Stage1 Agent: Quality] %s", str(quality_info).strip()[:250])
        
        quality_proposal_str = format_proposal_text({"quality": quality_info})

        logger.info("[Stage1] Round table: Memory recalling...")
        memory_read = self.agents["memory"].recall(
            briefing, sherlock_read, quality_proposal_str
        )
        logger.info("[Stage1 Agent: Memory] %s", str(memory_read).strip()[:250])

        # Specialists read all previous outputs before proposing
        specialist_context = (
            f"{briefing}\n"
            f"[Sherlock]: {sherlock_read}\n"
            f"{quality_proposal_str}\n"
            f"[Memory]: {memory_read}"
        )

        logger.info("[Stage1] Round table: Balance proposing...")
        balance_plan = self.agents["balance"].propose(
            specialist_context, df, target_col
        )
        if not isinstance(balance_plan, dict) or not balance_plan:
            balance_plan = {"evidence": [], "claim": "Failed structured output", "recommendation": {}}

        balance_verified = verify_evidence(balance_plan.get("evidence", []), target_facts, column_facts)
        balance_info = dict(balance_plan)
        balance_info["evidence_verified"] = balance_verified
        if not balance_verified:
            logger.warning("[Stage1 Balance Verification] Evidence verification failed for Balance Specialist.")
        logger.info("[Stage1 Agent: Balance] %s", str(balance_info).strip()[:250])

        logger.info("[Stage1] Round table: Feature proposing...")
        feature_plan = self.agents["feature"].propose(specialist_context, df, column_facts)
        logger.info("[Stage1 Agent: Feature] %s", str(feature_plan).strip()[:250])

        logger.info("[Stage1] Round table: Augment proposing...")
        augment_plan = self.agents["augment"].propose(specialist_context, df, target_facts)
        logger.info("[Stage1 Agent: Augment] %s", str(augment_plan).strip()[:250])

        # === STEP C: SHERLOCK SYNTHESISES VOTES ===
        logger.info("[Stage1] Sherlock synthesising all proposals...")
        all_proposals = {
            "sherlock": sherlock_read,
            "domain": domain_read,
            "quality": quality_info,
            "memory": memory_read,
            "balance": balance_info,
            "feature": feature_plan,
            "augment": augment_plan,
        }
        # Validate final_plan via PlanSchemaV2
        control_cols = {"_row_id", "_exclude_from_oof", target_col}
        numeric_cols = [c for c in df.select_dtypes(include="number").columns if c not in control_cols]
        categorical_cols = [c for c in df.select_dtypes(exclude="number").columns if c not in control_cols]

        n_features = len(numeric_cols) + len(categorical_cols)
        n_samples = len(df)

        final_plan = self.agents["sherlock"].synthesise(
            all_proposals, incoming_hypothesis, n_features, n_samples
        )
        logger.info(
            "[Stage1 Decision: Final Plan] balancing=%s, encoding=%s, scaling=%s, poly=%s, pca=%s, named_interactions=%s",
            final_plan.get("balancing"), final_plan.get("encoding"), final_plan.get("scaling"),
            final_plan.get("polynomial"), final_plan.get("pca_components"), final_plan.get("named_interactions"),
        )

        unresolved_conflicts = final_plan.pop("_audit_unresolved", [])
        unexplained_omissions = final_plan.pop("_audit_omissions", [])

        requires_review = False
        requires_review_reasons = []

        if unexplained_omissions:
            logger.info("[Stage1 Audit] Unexplained omissions logged: %s", unexplained_omissions)

        # Compute skewed columns dynamically from facts
        skewed_cols = [col for col, f in column_facts.items() if f.get("skew") is not None and abs(f["skew"]) > 1.0]
        # Compute max categorical cardinality dynamically from facts
        cat_cardinalities = [
            f.get("cardinality", 0) for col, f in column_facts.items() 
            if col in categorical_cols and f.get("cardinality") is not None
        ]
        max_card = max(cat_cardinalities) if cat_cardinalities else 0

        pydantic_retry_count = 0
        auditor_conflict_count = len(unresolved_conflicts) if unresolved_conflicts else 0

        if unresolved_conflicts:
            logger.warning(
                "[Stage1 Audit] Unresolved conflicts detected: %s. Applying Plan B selective parameter arbitration...",
                unresolved_conflicts,
            )
            requires_review = True
            requires_review_reasons.extend([f"AUDIT_CONFLICT: {c}" for c in unresolved_conflicts])

            arbitrated_data, arb_actions = arbitrate_plan_conflicts(final_plan, unresolved_conflicts)
            for act in arb_actions:
                logger.info(
                    "[Stage1 Conflict Arbitration] Rule %s: clamped %s %r -> %r (%s)",
                    act["rule"], act["parameter"], act["old_value"], act["new_value"], act["reason"]
                )

            arbitrated_data["numeric_cols"] = numeric_cols
            arbitrated_data["categorical_cols"] = categorical_cols
            arbitrated_data["skewed_cols"] = skewed_cols
            arbitrated_data["max_categorical_cardinality"] = max_card
            if arb_actions:
                arbitrated_data.setdefault("auto_corrections", []).extend(arb_actions)

            try:
                PlanSchemaV2.validate_plan_rules(arbitrated_data, n_samples, n_features)
                validated_plan = PlanSchemaV2(**arbitrated_data)
                final_plan = validated_plan.model_dump()
                logger.info(
                    "[Stage1] Arbitrated plan successfully validated! Preserved %d named interactions and full feature plan.",
                    len(final_plan.get("named_interactions", []))
                )
            except Exception as arb_exc:
                logger.warning("[Stage1] Arbitrated plan validation failed: %s. Re-prompting Sherlock for recovery...", arb_exc)
                pydantic_retry_count = 1
                try:
                    corrected_plan = self.agents["sherlock"].correct_plan(arbitrated_data, str(arb_exc))
                    plan_data_corr = dict(corrected_plan)
                    plan_data_corr["numeric_cols"] = numeric_cols
                    plan_data_corr["categorical_cols"] = categorical_cols
                    plan_data_corr["skewed_cols"] = skewed_cols
                    plan_data_corr["max_categorical_cardinality"] = max_card
                    PlanSchemaV2.validate_plan_rules(plan_data_corr, n_samples, n_features)
                    validated_plan = PlanSchemaV2(**plan_data_corr)
                    final_plan = validated_plan.model_dump()
                    logger.info("[Stage1] Sherlock one-time plan correction successful!")
                except Exception as exc_corr:
                    logger.error("[Stage1] Sherlock correction failed: %s. Preserving discovered interactions in safe fallback.", exc_corr)
                    requires_review = True
                    requires_review_reasons.append(f"PYDANTIC_VALIDATION_FAILURE: {exc_corr}")
                    validated_plan = PlanSchemaV2(
                        numeric_cols=numeric_cols,
                        categorical_cols=categorical_cols,
                        skewed_cols=skewed_cols,
                        max_categorical_cardinality=max_card,
                        named_interactions=final_plan.get("named_interactions", []),
                    )
                    final_plan = validated_plan.model_dump()
        else:
            try:
                plan_data = dict(final_plan)
                plan_data["numeric_cols"] = numeric_cols
                plan_data["categorical_cols"] = categorical_cols
                plan_data["skewed_cols"] = skewed_cols
                plan_data["max_categorical_cardinality"] = max_card
                PlanSchemaV2.validate_plan_rules(plan_data, n_samples, n_features)
                validated_plan = PlanSchemaV2(**plan_data)
                final_plan = validated_plan.model_dump()
                logger.info("[Stage1] Pydantic validation successful: plan conforms to Schema 2.0")
            except Exception as exc:
                logger.warning("[Stage1] Plan validation failed: %s. Re-prompting Sherlock for recovery...", exc)
                pydantic_retry_count = 1
                try:
                    corrected_plan = self.agents["sherlock"].correct_plan(final_plan, str(exc))
                    plan_data_corr = dict(corrected_plan)
                    plan_data_corr["numeric_cols"] = numeric_cols
                    plan_data_corr["categorical_cols"] = categorical_cols
                    plan_data_corr["skewed_cols"] = skewed_cols
                    plan_data_corr["max_categorical_cardinality"] = max_card
                    PlanSchemaV2.validate_plan_rules(plan_data_corr, n_samples, n_features)
                    validated_plan = PlanSchemaV2(**plan_data_corr)
                    final_plan = validated_plan.model_dump()
                    logger.info("[Stage1] Sherlock one-time plan correction successful!")
                except Exception as exc_corr:
                    logger.error("[Stage1] Sherlock correction failed: %s. Preserving discovered interactions in safe fallback.", exc_corr)
                    requires_review = True
                    requires_review_reasons.append(f"PYDANTIC_VALIDATION_FAILURE: {exc_corr}")
                    validated_plan = PlanSchemaV2(
                        numeric_cols=numeric_cols,
                        categorical_cols=categorical_cols,
                        skewed_cols=skewed_cols,
                        max_categorical_cardinality=max_card,
                        named_interactions=final_plan.get("named_interactions", []),
                    )
                    final_plan = validated_plan.model_dump()

        # Browser research is advisory.  Only a later local feature validator
        # may place fold-safe experiment recipes in this field; raw browser
        # suggestions and formulas are never executed here.
        research_interactions = self.research_suggestions.get("validated_feature_suggestions", [])
        if research_interactions:
            final_plan["named_interactions"] = [*final_plan.get("named_interactions", []), *research_interactions]
            logger.info("[Stage1 Research] Applied %d schema-validated browser research interactions.", len(research_interactions))

        # Run baseline probe before preprocessing
        task_type = "regression" if df[target_col].nunique() > 20 else "binary" if df[target_col].nunique() == 2 else "multiclass"
        if task_type == "regression" or pd.api.types.is_float_dtype(df[target_col]):
            final_plan["balancing"] = "none"
        baseline_pre = run_baseline_probe(df, target_col, task_type)
        logger.info("[Stage1 Baseline Probe] Pre-transform: score=%.4f, estimated noise=%.1f%%",
                    baseline_pre["baseline_score"], baseline_pre["noise_pct"] * 100)

        tm = getattr(self, "target_metric", 0.90)
        target_thresh = float(tm / 100.0) if tm > 1.0 else float(tm)

        is_complex_data = (baseline_pre.get("baseline_score", 0.0) < target_thresh) or (baseline_pre.get("noise_pct", 0.0) > 0.15)
        
        if not is_complex_data:
            logger.info("[Stage1 Sub-Stage 1.3] Dataset is simple/clear (baseline_score=%.4f >= target=%.4f). SKIPPING Browser Agent.",
                        baseline_pre.get("baseline_score", 0.0), target_thresh)
        elif self.research_broker is not None and not self.research_suggestions:

            try:
                question = (_sherlock_decision.experiment_plan if _sherlock_decision and _sherlock_decision.experiment_plan
                            else f"What domain formulas, physical ratios, or feature transformations improve prediction for {target_col}?")
                logger.info("[Stage1 Sub-Stage 1.3] Invoking cloud browser agent for research: %s", question)
                evidence_refs = (_sherlock_decision.evidence_refs if _sherlock_decision and _sherlock_decision.evidence_refs
                                 else [f"baseline_score:{baseline_pre.get('baseline_score', 0.0):.4f}"])
                req = self.research_broker.create_request(
                    requester_stage="stage1",
                    requester_agent="SherlockLeadAgent",
                    reason_code="missing_representation",
                    question=question,
                    decision_to_change="stage1_data_plan",
                    evidence_refs=evidence_refs,
                    df=df,
                    target_col=target_col,
                    task_type=task_type,
                )

                if hasattr(self.research_broker, "query"):
                    brief_obj = self.research_broker.query(req)
                else:
                    brief_obj = self.research_broker.request(req)
                self.research_suggestions = brief_obj.to_dict()
                logger.info("[Stage1 Sub-Stage 1.3] Synchronous cloud browser research complete. Status: %s", getattr(brief_obj, "status", "complete"))

            except Exception as exc:
                logger.warning("[Stage1 Sub-Stage 1.3] Cloud browser research trigger failed: %s", exc)

        # Sub-Stage 1.4 — Extract domain formulas from web findings & generate features
        df_web_enriched, generated_web_cols = self._extract_and_apply_web_formulas(df, self.research_suggestions, target_col)

        # === STEP D: EXECUTE THE PLAN ===
        logger.info("[Stage1 Sub-Stage 1.4] Executing data plan on web-enriched dataset...")
        df_processed = self._execute_data_plan(df_web_enriched, target_col, final_plan)

        # Sub-Stage 1.5 — Baseline probe after preprocessing & web feature generation
        baseline_post = run_baseline_probe(df_processed, target_col, task_type)
        logger.info("[Stage1 Sub-Stage 1.5 Baseline Probe] Post-transform: score=%.4f (gain: %+.4f), estimated noise=%.1f%%",
                    baseline_post["baseline_score"], baseline_post["baseline_score"] - baseline_pre["baseline_score"], baseline_post["noise_pct"] * 100)


        # === STEP E: WRITE HYPOTHESIS H1 FOR STAGE 2 ===
        data_summary = self._profile(df_processed, target_col)
        data_summary["baseline_score_pre"] = baseline_pre["baseline_score"]
        data_summary["noise_pct_pre"] = baseline_pre["noise_pct"]
        data_summary["baseline_score_post"] = baseline_post["baseline_score"]
        data_summary["noise_pct_post"] = baseline_post["noise_pct"]

        noise_ceiling_dict = quality_read.get("noise_ceiling", {}) if isinstance(quality_read, dict) else {}
        data_summary["noise_ceiling"] = noise_ceiling_dict
        data_summary["label_conflict_rate"] = noise_ceiling_dict.get("label_conflict_rate", 0.0)
        data_summary["noise_ceiling_estimate"] = noise_ceiling_dict.get("noise_ceiling_estimate", 1.0)
        data_summary["problem_framing"] = problem_framing

        # Run DataEnrichmentAgent to produce headline enrichment advisories
        try:
            domain_name = str(domain_read.get("analysis", "general") if isinstance(domain_read, dict) else "general")
            enrichment_res = self.agents["enrichment"].propose_enrichment(
                briefing=briefing,
                domain_name=domain_name,
                task_type=task_type,
                baseline_probe=baseline_pre,
                column_facts=column_facts,
            )
            data_summary["feasibility_ceiling"] = enrichment_res.get("feasibility_ceiling", 0.95)
            data_summary["suggested_enrichment"] = enrichment_res.get("suggested_enrichment", [])
            data_summary["observed_gap_analysis"] = enrichment_res.get("observed_gap_analysis", "")
        except Exception as exc:
            logger.warning("[Stage1] DataEnrichmentAgent execution failed: %s", exc)
            data_summary["feasibility_ceiling"] = round(max(baseline_pre.get("baseline_score", 0.5), 1.0 - baseline_pre.get("noise_pct", 0.0)), 4)
            data_summary["suggested_enrichment"] = []
            data_summary["observed_gap_analysis"] = ""

        # Gating check for Stage 4 Early-Trigger escalation request using dynamic 2-sigma threshold
        req_escalation = bool(final_plan.get("request_code_escalation", False))
        code_escalation_approved = False
        if req_escalation:
            b_score = baseline_pre.get("baseline_score", 0.5)
            n_pct = baseline_pre.get("noise_pct", 0.0)
            n_classes = int(target_facts.get("n_classes", 2))

            gate_threshold = compute_dynamic_gate_threshold(
                task_type=task_type,
                n_samples=n_samples,
                n_classes=n_classes,
                z_score=2.0,  # 2-sigma (~95% confidence) threshold
            )

            if b_score < gate_threshold or n_pct > 0.15:
                code_escalation_approved = True
                logger.info(
                    "[Stage1 Early Trigger] Early Stage 4 code escalation APPROVED "
                    "(baseline_score=%.4f < threshold=%.4f or noise_pct=%.4f > 0.15).",
                    b_score, gate_threshold, n_pct
                )
            else:
                logger.info(
                    "[Stage1 Early Trigger] Feasibility gate REJECTED early escalation "
                    "(baseline_score=%.4f >= threshold=%.4f).",
                    b_score, gate_threshold
                )


        data_summary["code_escalation_requested"] = req_escalation
        data_summary["code_escalation_approved"] = code_escalation_approved

        h1 = DataHypothesis(
            created_by=f"stage1_iter{iteration}",
            target_for="stage2",
            iteration=iteration,
            data_summary=data_summary,
            data_instructions=final_plan,
            model_instructions=final_plan.get("model_instructions", {}),
            previous_attempts=self.ledger.all_failures(),
            failure_analysis=(
                incoming_hypothesis.failure_analysis
                if incoming_hypothesis
                else {}
            ),
            requires_review=requires_review,
            requires_review_reasons=requires_review_reasons,
            unexplained_omissions=unexplained_omissions,
            pydantic_retry_count=pydantic_retry_count,
            auditor_conflict_count=auditor_conflict_count,
        )
        self.ledger.add(h1)

        logger.info(
            "[Stage1] Done. Processed: %d rows × %d cols → H1 written",
            len(df_processed),
            len(df_processed.columns),
        )
        return df_processed, h1

    def _build_compact_fact_table(self, df: pd.DataFrame, target_col: str) -> dict[str, Any]:
        """
        Build target_facts and column_facts.
        """
        y = df[target_col]
        vc = y.value_counts()
        
        target_facts = {
            "n_rows": len(df),
            "n_classes": int(y.nunique()),
            "class_counts": vc.to_dict(),
            "imbalance_ratio": round(float(vc.max() / vc.min()) if len(vc) > 1 else 1.0, 4),
            "min_class_ratio": round(float(vc.min() / len(y)) if len(y) > 0 else 1.0, 4),
            "task_type": "regression" if y.nunique() > 20 else "binary" if y.nunique() == 2 else "multiclass",
        }
        
        column_facts = {}
        for col in df.columns:
            if col == target_col:
                continue
            
            col_series = df[col]
            missing_pct = float(col_series.isnull().mean())
            cardinality = int(col_series.nunique())
            dtype = str(col_series.dtype)
            
            corr_with_target = 0.0
            skew = 0.0
            col_min = None
            col_max = None
            
            if pd.api.types.is_numeric_dtype(col_series):
                try:
                    clean_df = df[[col, target_col]].dropna()
                    if len(clean_df) > 1 and clean_df[col].std() > 0:
                        if not pd.api.types.is_numeric_dtype(clean_df[target_col]):
                            target_encoded = pd.Series(pd.factorize(clean_df[target_col])[0], index=clean_df.index)
                            if target_encoded.std() > 0:
                                corr_with_target = float(clean_df[col].corr(target_encoded))
                        else:
                            if clean_df[target_col].std() > 0:
                                corr_with_target = float(clean_df[col].corr(clean_df[target_col]))
                except Exception:
                    pass
                
                try:
                    skew_val = col_series.skew()
                    skew = float(skew_val) if not pd.isna(skew_val) else 0.0
                except Exception:
                    pass
                
                try:
                    col_min = float(col_series.min())
                    col_max = float(col_series.max())
                except Exception:
                    pass
            
            column_facts[col] = {
                "dtype": dtype,
                "missing_pct": round(missing_pct * 100, 2), # as percentage (0-100)
                "cardinality": cardinality,
                "corr_with_target": round(corr_with_target, 4),
                "skew": round(skew, 4),
                "min": round(col_min, 4) if col_min is not None else None,
                "max": round(col_max, 4) if col_max is not None else None,
            }
            
        return {
            "target_facts": target_facts,
            "column_facts": column_facts,
        }

    def _build_briefing(
        self,
        df: pd.DataFrame,
        target_col: str,
        incoming_hypo: DataHypothesis | None,
        iteration: int,
    ) -> str:
        """Build the shared briefing for all agents."""
        profile = self._profile(df, target_col)
        facts = self._build_compact_fact_table(df, target_col)
        ledger_summary = self.ledger.summary_for_agent()
        incoming_summary = (
            incoming_hypo.summarise()
            if incoming_hypo
            else "None — first iteration."
        )

        # Retrieve Knowledge Base (KB) Skill Recommendations via TaskAwarenessGovernor
        kb_skills_text = ""
        try:
            from backend.awareness.task_awareness_governor import run_task_awareness_governor
            runtime_context = {
                "run_id": Path(self.run_dir).name,
                "stage": "stage1_data_council",
                "task_type": profile["task_type"],
                "dataset_profile": profile,
            }
            report = run_task_awareness_governor(runtime_context)
            if report and report.skill_recommendations:
                skill_lines = []
                for sk in report.skill_recommendations[:5]:
                    name = sk.get("skill_name", sk.get("skill_id", "Skill"))
                    reason = sk.get("recommendation", sk.get("reason", sk.get("description", "")))
                    skill_lines.append(f"  - [{name}]: {reason}")
                if skill_lines:
                    kb_skills_text = "\n[KNOWLEDGE BASE SKILL ADVISORIES]\n" + "\n".join(skill_lines) + "\n"
        except Exception as exc:
            logger.debug("[Stage1] TaskAwarenessGovernor skill query skipped: %s", exc)

        # Retrieve cross-run memories
        from backend.memory.memory_manager import VixanaMemoryManager, aggregate_memories
        history_facts_str = ""
        try:
            mem_mgr = VixanaMemoryManager()
            dom_issue = incoming_hypo.data_summary.get("dominant_issue", "") if incoming_hypo else ""
            num_numeric = sum(1 for col in df.columns if col != target_col and pd.api.types.is_numeric_dtype(df[col]))
            num_categorical = sum(1 for col in df.columns if col != target_col and not pd.api.types.is_numeric_dtype(df[col]))
            
            similar_runs = mem_mgr.retrieve_similar_runs(
                rows=profile['n_rows'],
                cols=profile['n_cols'],
                task_type=profile['task_type'],
                class_ratio=profile['imbalance_ratio'],
                missing_ratio=profile['missing_pct'],
                num_numeric=num_numeric,
                num_categorical=num_categorical,
                dominant_issue=dom_issue,
                schema_version="2.0"
            )
            facts_list = aggregate_memories(similar_runs)
            if facts_list:
                history_facts_str = "\n".join(f"  - {f}" for f in facts_list)
            else:
                history_facts_str = "  - No matching historical datasets found in cross-run memory."
        except Exception as exc:
            logger.warning("[Stage1] Failed to retrieve cross-run memories: %s", exc)
            history_facts_str = "  - Failed to load cross-run memory database."

        # Format facts compactly to protect KV cache prefill speed
        target_facts_str = json.dumps(facts.get("target_facts", {}))
        col_lines = []
        for col, f in facts.get("column_facts", {}).items():
            col_lines.append(
                f"  - {col} ({f.get('dtype')}): missing={f.get('missing_pct')}%, card={f.get('cardinality')}, "
                f"corr={f.get('corr_with_target')}, skew={f.get('skew')}, range=[{f.get('min')}, {f.get('max')}]"
            )
        facts_formatted_str = f"Target: {target_facts_str}\nColumns:\n" + "\n".join(col_lines)

        return f"""
STAGE 1 BRIEFING — Iteration {iteration}
=========================================
COMPACT FACTS:
{facts_formatted_str}

Dataset profile:
  Rows: {profile['n_rows']}
  Columns: {profile['n_cols']}
  Imbalance ratio: {profile['imbalance_ratio']:.1f}
  Missing %: {profile['missing_pct']:.1%}
  Task type: {profile['task_type']}

Cross-Run Historical Memory (Lessons from similar past datasets):
{history_facts_str}
{kb_skills_text}
Incoming hypothesis from previous stage:
{incoming_summary}

Full hypothesis ledger (memory of all past iterations):
{ledger_summary}

YOUR ROLE: You are a specialist in Stage 1. Your job is to propose the
best data processing, augmentation, and feature engineering plan for THIS
specific dataset, informed by everything that has been tried and failed
before. You do NOT train models. You process data and write instructions
for Stage 2.
"""

    def _execute_data_plan(
        self,
        df: pd.DataFrame,
        target_col: str,
        plan: dict[str, Any],
    ) -> pd.DataFrame:
        """
        Actually executes what the agents decided.
        This is the only place where real data transformations happen.
        """
        executor = DataTransformExecutor(df, target_col, plan)

        # Must be executed in this order:
        executor.fix_target()
        executor.remove_leakage()
        executor.add_missingness_indicators()

        # fit(), not engineer_features_global().  Label-consuming steps (target
        # encoding) live behind fit() so the stateless global transform cannot
        # apply them to a protected partition.  Calling the global transform
        # directly here would silently drop the encoded features.
        executor.fit(executor.df.copy())
        self.last_transform_executor = executor

        return executor.df

    def _profile(self, df: pd.DataFrame, target_col: str) -> dict[str, Any]:
        """Build a data profile dict."""
        y = df[target_col]
        vc = y.value_counts()
        task_type = (
            "regression"
            if y.nunique() > 20
            else "binary" if y.nunique() == 2 else "multiclass"
        )
        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
        feature_cols = [c for c in df.columns if c not in control_cols]
        return {
            "n_rows": len(df),
            "n_cols": len(feature_cols),
            "task_type": task_type,
            "class_counts": {str(k): int(v) for k, v in vc.items()} if task_type != "regression" else {},
            "imbalance_ratio": (
                float(vc.max() / vc.min()) if len(vc) > 1 else 1.0
            ),
            "missing_pct": float(df[feature_cols].isnull().mean().mean()) if feature_cols else 0.0,
            "columns": feature_cols,
            "column_cardinalities": {c: int(df[c].nunique()) for c in feature_cols},
            "column_missing": {c: float(df[c].isnull().mean()) for c in feature_cols},
        }
