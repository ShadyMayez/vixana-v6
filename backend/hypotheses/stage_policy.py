from __future__ import annotations

import dataclasses
import datetime
import json
from pathlib import Path
from typing import Any, Mapping

from .catalog_registry import HypothesisCatalogRegistry, build_unified_hypothesis_catalog
from .candidate_signature_registry import (
    _contains_private_pattern,
    _redact_text,
    _redact_dict_privacy,
)
from .hypothesis_selector import normalize_selector_context

STAGE_POLICY_REPORT_ARTIFACT = "hypothesis_stage_policy_report.json"
STAGE_POLICY_TRACE_ARTIFACT = "hypothesis_stage_policy_trace.jsonl"


@dataclasses.dataclass
class StagePolicyConfig:
    block_stage_2_without_contract: bool = True
    block_stage_3_without_gate: bool = True
    allow_stage_1_planning_only: bool = True
    allow_optional_dependency_templates: bool = True
    block_neural_outside_stage_3: bool = True
    block_training_authority: bool = True
    sanitize_reports: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class StagePolicyItemDecision:
    item_id: str
    hypothesis_id: str
    hypothesis_name: str
    requested_stage: str
    template_stage: str
    kind: str
    tier: str
    decision: str
    allowed: bool
    planning_only: bool
    blocked: bool
    block_reasons: list[str]
    warnings: list[str]
    required_conditions: list[str]
    keeper_rule: str
    execution_authority: str

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class StagePolicyReport:
    run_id: str
    requested_stage: str
    task_type: str
    stage_3_gate_passed: bool
    prepared_data_contract_valid: bool
    total_items: int
    allowed_count: int
    planning_only_count: int
    blocked_count: int
    decisions: list[StagePolicyItemDecision]
    stage_policy_summary: dict[str, Any]
    warnings: list[str]
    artifacts_to_write: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "requested_stage": self.requested_stage,
            "task_type": self.task_type,
            "stage_3_gate_passed": self.stage_3_gate_passed,
            "prepared_data_contract_valid": self.prepared_data_contract_valid,
            "total_items": self.total_items,
            "allowed_count": self.allowed_count,
            "planning_only_count": self.planning_only_count,
            "blocked_count": self.blocked_count,
            "decisions": [d.to_dict() for d in self.decisions],
            "stage_policy_summary": self.stage_policy_summary,
            "warnings": self.warnings,
            "artifacts_to_write": self.artifacts_to_write,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class StagePolicyTraceEvent:
    event_id: str
    event_type: str
    stage: str
    run_id: str
    message: str
    metadata: dict[str, Any]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "stage": self.stage,
            "run_id": self.run_id,
            "message": self.message,
            "metadata": _redact_dict_privacy(self.metadata),
            "created_at": self.created_at,
        }


def normalize_stage_name(stage: object) -> str:
    if not stage:
        return "stage_2_modeling"
    val = str(stage).lower().strip()
    if "stage_1" in val or "reasoning" in val:
        return "stage_1_data_reasoning"
    if "stage_2" in val or "modeling" in val:
        return "stage_2_modeling"
    if "stage_3" in val or "advanced" in val:
        return "stage_3_advanced_lab"
    return val


def is_prepared_data_contract_valid(contract: Mapping[str, Any] | None) -> bool:
    if not contract:
        return False
    valid = contract.get("valid") or contract.get("is_valid")
    if valid is True or str(valid).lower() == "true":
        return True
    if "contract_version" in contract and contract.get("valid") is not False:
        return True
    return False


def is_stage_3_template(template: Any) -> bool:
    t_stage = getattr(template, "stage", None) or template.get("stage")
    if hasattr(t_stage, "value"):
        t_stage = t_stage.value
    return str(t_stage) == "stage_3_advanced_lab"


def is_neural_or_advanced_template(template: Any) -> bool:
    t_tier = getattr(template, "tier", None) or template.get("tier")
    if hasattr(t_tier, "value"):
        t_tier = t_tier.value
    tier_str = str(t_tier)

    t_kind = getattr(template, "kind", None) or template.get("kind")
    if hasattr(t_kind, "value"):
        t_kind = t_kind.value
    kind_str = str(t_kind)

    return "neural" in tier_str or "advanced" in tier_str or "neural" in kind_str


def is_trainable_model_template(template: Any) -> bool:
    t_kind = getattr(template, "kind", None) or template.get("kind")
    if hasattr(t_kind, "value"):
        t_kind = t_kind.value
    kind_str = str(t_kind)

    non_trainable = {
        "preprocessing",
        "missingness",
        "categorical_encoding",
        "scaling",
        "feature_engineering",
        "feature_selection",
        "data_quality",
        "validation_strategy",
    }
    return kind_str not in non_trainable


def is_stage_1_allowed_template(template: Any) -> bool:
    t_kind = getattr(template, "kind", None) or template.get("kind")
    if hasattr(t_kind, "value"):
        t_kind = t_kind.value
    kind_str = str(t_kind)

    allowed_kinds = {
        "preprocessing",
        "missingness",
        "categorical_encoding",
        "scaling",
        "feature_engineering",
        "feature_selection",
        "data_quality",
        "validation_strategy",
    }
    return kind_str in allowed_kinds


def is_stage_2_allowed_template(template: Any) -> bool:
    if is_neural_or_advanced_template(template):
        return False
    if is_stage_3_template(template):
        return False
    return True


def is_stage_3_allowed_template(template: Any) -> bool:
    return True


class HypothesisStagePolicy:
    def __init__(self, config: StagePolicyConfig | None = None) -> None:
        self.config = config or StagePolicyConfig()

    def evaluate_template(
        self,
        template: Any,
        requested_stage: str,
        task_type: str | None = None,
        prepared_data_contract: Mapping[str, Any] | None = None,
        stage_3_gate_passed: bool = False,
        optional_dependencies_available: list[str] | None = None,
    ) -> StagePolicyItemDecision:
        req_stage = normalize_stage_name(requested_stage)

        def get_val(obj, key, default=None):
            if isinstance(obj, dict):
                return obj.get(key, default)
            return getattr(obj, key, default)

        h_id = get_val(template, "hypothesis_id") or "unknown_id"
        h_name = get_val(template, "name") or "unknown_name"
        t_stage = get_val(template, "stage")
        t_stage_str = t_stage.value if hasattr(t_stage, "value") else str(t_stage)
        t_kind = get_val(template, "kind")
        t_kind_str = t_kind.value if hasattr(t_kind, "value") else str(t_kind)
        t_tier = get_val(template, "tier")
        t_tier_str = t_tier.value if hasattr(t_tier, "value") else str(t_tier)
        keeper_rule = get_val(template, "keeper_rule") or "BestModelKeeper only"
        execution_authority = get_val(template, "execution_authority") or "scheduler_only"

        allowed = True
        planning_only = False
        blocked = False
        block_reasons = []
        warnings = []
        required_conditions = []
        decision = "allowed"

        # 1. Keeper rule check
        if keeper_rule != "BestModelKeeper only":
            blocked = True
            block_reasons.append("keeper_rule_violation")
            decision = "blocked_keeper_violation"

        # 2. Execution authority check
        if execution_authority != "scheduler_only":
            blocked = True
            block_reasons.append("execution_authority_violation")
            decision = "blocked_training_authority"

        # 3. Privacy scanner check
        desc = get_val(template, "description") or ""
        if _contains_private_pattern(h_name) or _contains_private_pattern(desc):
            blocked = True
            block_reasons.append("privacy_risk_detected")
            decision = "blocked_privacy_risk"

        # Stage policies
        if not blocked:
            if req_stage == "stage_1_data_reasoning":
                if is_stage_1_allowed_template(template):
                    decision = "allowed"
                else:
                    if self.config.allow_stage_1_planning_only:
                        planning_only = True
                        decision = "planning_only"
                    else:
                        blocked = True
                        block_reasons.append("model_execution_not_allowed_in_stage_1")
                        decision = "blocked_stage_mismatch"

            elif req_stage == "stage_2_modeling":
                is_trainable = is_trainable_model_template(template)
                has_valid_contract = is_prepared_data_contract_valid(prepared_data_contract)
                if is_trainable and not has_valid_contract:
                    blocked = True
                    block_reasons.append("prepared_data_contract_missing_or_invalid")
                    decision = "blocked_missing_contract"
                elif (
                    is_neural_or_advanced_template(template)
                    or is_stage_3_template(template)
                    or get_val(template, "requires_stage_3_gate")
                ):
                    blocked = True
                    block_reasons.append("neural_or_stage_3_gated_outside_stage_3")
                    if is_neural_or_advanced_template(template):
                        decision = "blocked_neural_outside_stage_3"
                    else:
                        decision = "blocked_stage_3_gate"
                else:
                    if get_val(template, "requires_optional_dependency"):
                        required_deps = get_val(template, "optional_dependencies") or []
                        available_deps = optional_dependencies_available or []
                        missing = [d for d in required_deps if d not in available_deps]
                        if missing:
                            if self.config.allow_optional_dependency_templates:
                                warnings.append(f"Missing optional dependencies: {missing}")
                            else:
                                blocked = True
                                block_reasons.append("missing_optional_dependencies")
                                decision = "blocked_optional_dependency"

            elif req_stage == "stage_3_advanced_lab":
                if not stage_3_gate_passed:
                    blocked = True
                    block_reasons.append("stage_3_gate_required")
                    decision = "blocked_stage_3_gate"
                else:
                    is_trainable = is_trainable_model_template(template)
                    has_valid_contract = is_prepared_data_contract_valid(prepared_data_contract)
                    if is_trainable and not has_valid_contract:
                        blocked = True
                        block_reasons.append("prepared_data_contract_missing_or_invalid")
                        decision = "blocked_missing_contract"
                    else:
                        if get_val(template, "requires_optional_dependency"):
                            required_deps = get_val(template, "optional_dependencies") or []
                            available_deps = optional_dependencies_available or []
                            missing = [d for d in required_deps if d not in available_deps]
                            if missing:
                                blocked = True
                                block_reasons.append("missing_optional_dependencies")
                                decision = "blocked_optional_dependency"
            else:
                blocked = True
                block_reasons.append(f"unknown_requested_stage: {req_stage}")
                decision = "blocked_unknown"

        if blocked:
            allowed = False
            planning_only = False

        if req_stage in {"stage_2_modeling", "stage_3_advanced_lab"}:
            if is_trainable_model_template(template):
                required_conditions.append("prepared_data_contract_valid")
            if req_stage == "stage_3_advanced_lab" and (
                get_val(template, "requires_stage_3_gate") or is_neural_or_advanced_template(template)
            ):
                required_conditions.append("stage_3_gate_passed")

        return StagePolicyItemDecision(
            item_id=f"gate_{h_id}",
            hypothesis_id=h_id,
            hypothesis_name=h_name,
            requested_stage=req_stage,
            template_stage=t_stage_str,
            kind=t_kind_str,
            tier=t_tier_str,
            decision=decision,
            allowed=allowed,
            planning_only=planning_only,
            blocked=blocked,
            block_reasons=block_reasons,
            warnings=warnings,
            required_conditions=required_conditions,
            keeper_rule=keeper_rule,
            execution_authority=execution_authority,
        )

    def evaluate_items(
        self,
        items: list[Any],
        requested_stage: str,
        task_type: str | None = None,
        prepared_data_contract: Mapping[str, Any] | None = None,
        stage_3_gate_passed: bool = False,
        optional_dependencies_available: list[str] | None = None,
        run_id: str = "unknown",
    ) -> StagePolicyReport:
        catalog = build_unified_hypothesis_catalog()
        registry = HypothesisCatalogRegistry(catalog)

        resolved_templates = []
        for item in items:
            h_id = None
            if isinstance(item, str):
                h_id = item
            elif isinstance(item, dict):
                h_id = item.get("hypothesis_id") or item.get("hypothesis", {}).get("hypothesis_id")
            else:
                h_id = getattr(item, "hypothesis_id", None)

            if h_id:
                template = registry.get(h_id)
                if template:
                    resolved_templates.append(template)

        stage_1_planning_only_count = 0
        stage_2_allowed_trainable_count = 0
        stage_3_blocked_before_gate_count = 0
        keeper_violation_count = 0
        privacy_risk_count = 0
        missing_contract_block_count = 0
        optional_dependency_warning_count = 0

        decisions = []
        allowed_count = 0
        planning_only_count = 0
        blocked_count = 0

        for t in resolved_templates:
            dec = self.evaluate_template(
                template=t,
                requested_stage=requested_stage,
                task_type=task_type,
                prepared_data_contract=prepared_data_contract,
                stage_3_gate_passed=stage_3_gate_passed,
                optional_dependencies_available=optional_dependencies_available,
            )
            decisions.append(dec)

            if dec.allowed:
                allowed_count += 1
            if dec.planning_only:
                planning_only_count += 1
                stage_1_planning_only_count += 1
            if dec.blocked:
                blocked_count += 1

            req_stage = normalize_stage_name(requested_stage)
            if req_stage == "stage_2_modeling" and dec.allowed and is_trainable_model_template(t):
                stage_2_allowed_trainable_count += 1

            if req_stage == "stage_3_advanced_lab" and dec.decision == "blocked_stage_3_gate":
                stage_3_blocked_before_gate_count += 1

            if dec.decision in {"blocked_keeper_violation", "blocked_training_authority"}:
                keeper_violation_count += 1

            if dec.decision == "blocked_privacy_risk":
                privacy_risk_count += 1

            if dec.decision == "blocked_missing_contract":
                missing_contract_block_count += 1

            if dec.warnings:
                optional_dependency_warning_count += len(dec.warnings)

        stage_policy_summary = {
            "stage_1_planning_only_count": stage_1_planning_only_count,
            "stage_2_allowed_trainable_count": stage_2_allowed_trainable_count,
            "stage_3_blocked_before_gate_count": stage_3_blocked_before_gate_count,
            "keeper_violation_count": keeper_violation_count,
            "privacy_risk_count": privacy_risk_count,
            "missing_contract_block_count": missing_contract_block_count,
            "optional_dependency_warning_count": optional_dependency_warning_count,
        }

        warnings_report = []
        for dec in decisions:
            warnings_report.extend(dec.warnings)

        return StagePolicyReport(
            run_id=run_id,
            requested_stage=requested_stage,
            task_type=task_type or "binary_classification",
            stage_3_gate_passed=stage_3_gate_passed,
            prepared_data_contract_valid=is_prepared_data_contract_valid(prepared_data_contract),
            total_items=len(resolved_templates),
            allowed_count=allowed_count,
            planning_only_count=planning_only_count,
            blocked_count=blocked_count,
            decisions=decisions,
            stage_policy_summary=stage_policy_summary,
            warnings=list(set(warnings_report)),
            artifacts_to_write=[STAGE_POLICY_REPORT_ARTIFACT, STAGE_POLICY_TRACE_ARTIFACT],
            keeper_safety={
                "promotion_rule": "BestModelKeeper only",
                "can_train_models": False,
                "can_promote_model": False,
                "can_export_model": False,
                "can_mutate_scores": False,
                "can_mutate_best_model_keeper": False,
            },
        )

    def save_report(self, report: StagePolicyReport, output_dir: str | Path) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        report_path = p_dir / STAGE_POLICY_REPORT_ARTIFACT
        rep_dict = report.to_dict()
        if self.config.sanitize_reports:
            rep_dict = _redact_dict_privacy(rep_dict)

        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(rep_dict, f, indent=2)

        trace_path = p_dir / STAGE_POLICY_TRACE_ARTIFACT
        with open(trace_path, "w", encoding="utf-8") as f:
            for dec in report.decisions:
                ev = {
                    "event_id": f"evt_policy_{dec.hypothesis_id}",
                    "event_type": "stage_policy_evaluated",
                    "stage": report.requested_stage,
                    "run_id": report.run_id,
                    "message": f"Evaluated stage policy for {dec.hypothesis_id}: decision={dec.decision}",
                    "metadata": dec.to_dict(),
                    "created_at": datetime.datetime.utcnow().isoformat() + "Z",
                }
                if self.config.sanitize_reports:
                    ev = _redact_dict_privacy(ev)
                f.write(json.dumps(ev) + "\n")

        return report_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> StagePolicyReport:
        norm_ctx = normalize_selector_context(context)

        items = []
        for key in [
            "selected_hypotheses",
            "top_hypotheses",
            "queue_items",
            "selected_batch",
            "hypothesis_selection_report",
            "candidate_queue_report",
        ]:
            val = context.get(key)
            if val:
                if isinstance(val, dict):
                    if "top_hypotheses" in val:
                        items.extend(val["top_hypotheses"])
                    if "queue_items" in val:
                        items.extend(val["queue_items"])
                    if "items" in val:
                        items.extend(val["items"])
                    if "selected_hypothesis_ids" in val:
                        items.extend(val["selected_hypothesis_ids"])
                elif hasattr(val, "top_hypotheses"):
                    items.extend(getattr(val, "top_hypotheses"))
                elif hasattr(val, "queue_items"):
                    items.extend(getattr(val, "queue_items"))
                elif hasattr(val, "items"):
                    items.extend(getattr(val, "items"))
                elif isinstance(val, list):
                    items.extend(val)

        if not items:
            items = [t.hypothesis_id for t in build_unified_hypothesis_catalog()]

        report = self.evaluate_items(
            items=items,
            requested_stage=norm_ctx["stage"],
            task_type=norm_ctx["task_type"],
            prepared_data_contract=norm_ctx["prepared_data_contract"],
            stage_3_gate_passed=norm_ctx["stage_3_gate_passed"],
            optional_dependencies_available=norm_ctx["optional_dependencies_available"],
            run_id=norm_ctx["run_id"],
        )

        self.save_report(report, output_dir)
        return report


def enforce_stage_policy_for_context(context: Mapping[str, Any]) -> StagePolicyReport:
    p = HypothesisStagePolicy()
    norm_ctx = normalize_selector_context(context)

    items = []
    for key in [
        "selected_hypotheses",
        "top_hypotheses",
        "queue_items",
        "selected_batch",
        "hypothesis_selection_report",
        "candidate_queue_report",
    ]:
        val = context.get(key)
        if val:
            if isinstance(val, dict):
                if "top_hypotheses" in val:
                    items.extend(val["top_hypotheses"])
                if "queue_items" in val:
                    items.extend(val["queue_items"])
                if "items" in val:
                    items.extend(val["items"])
                if "selected_hypothesis_ids" in val:
                    items.extend(val["selected_hypothesis_ids"])
            elif hasattr(val, "top_hypotheses"):
                items.extend(getattr(val, "top_hypotheses"))
            elif hasattr(val, "queue_items"):
                items.extend(getattr(val, "queue_items"))
            elif hasattr(val, "items"):
                items.extend(getattr(val, "items"))
            elif isinstance(val, list):
                items.extend(val)

    if not items:
        items = [t.hypothesis_id for t in build_unified_hypothesis_catalog()]

    return p.evaluate_items(
        items=items,
        requested_stage=norm_ctx["stage"],
        task_type=norm_ctx["task_type"],
        prepared_data_contract=norm_ctx["prepared_data_contract"],
        stage_3_gate_passed=norm_ctx["stage_3_gate_passed"],
        optional_dependencies_available=norm_ctx["optional_dependencies_available"],
        run_id=norm_ctx["run_id"],
    )


def run_tool(context: Mapping[str, Any] | None = None, output_dir: str | Path | None = None) -> dict[str, Any]:
    ctx = context or {}
    p = HypothesisStagePolicy()

    if output_dir:
        report = p.decide_and_save(ctx, output_dir)
    else:
        norm_ctx = normalize_selector_context(ctx)
        items = []
        for key in [
            "selected_hypotheses",
            "top_hypotheses",
            "queue_items",
            "selected_batch",
            "hypothesis_selection_report",
            "candidate_queue_report",
        ]:
            val = ctx.get(key)
            if val:
                if isinstance(val, dict):
                    if "top_hypotheses" in val:
                        items.extend(val["top_hypotheses"])
                    if "queue_items" in val:
                        items.extend(val["queue_items"])
                    if "items" in val:
                        items.extend(val["items"])
                    if "selected_hypothesis_ids" in val:
                        items.extend(val["selected_hypothesis_ids"])
                elif hasattr(val, "top_hypotheses"):
                    items.extend(getattr(val, "top_hypotheses"))
                elif hasattr(val, "queue_items"):
                    items.extend(getattr(val, "queue_items"))
                elif hasattr(val, "items"):
                    items.extend(getattr(val, "items"))
                elif isinstance(val, list):
                    items.extend(val)

        if not items:
            items = [t.hypothesis_id for t in build_unified_hypothesis_catalog()]

        report = p.evaluate_items(
            items=items,
            requested_stage=norm_ctx["stage"],
            task_type=norm_ctx["task_type"],
            prepared_data_contract=norm_ctx["prepared_data_contract"],
            stage_3_gate_passed=norm_ctx["stage_3_gate_passed"],
            optional_dependencies_available=norm_ctx["optional_dependencies_available"],
            run_id=norm_ctx["run_id"],
        )

    rep_dict = report.to_dict()
    if p.config.sanitize_reports:
        rep_dict = _redact_dict_privacy(rep_dict)
    return rep_dict
