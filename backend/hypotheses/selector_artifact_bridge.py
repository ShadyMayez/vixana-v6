from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Mapping

from .candidate_signature_registry import (
    _redact_dict_privacy,
)
from .stage_policy import normalize_stage_name, is_prepared_data_contract_valid

BRAIN_V2_SELECTOR_BRIDGE_ARTIFACT = "brain_v2_hypothesis_selector_bridge.json"
STAGE_1_HYPOTHESIS_PLAN_ARTIFACT = "stage_1_hypothesis_plan.json"
STAGE_2_READY_BATCH_ARTIFACT = "stage_2_ready_candidate_batch.json"
STAGE_3_READY_BATCH_ARTIFACT = "stage_3_ready_candidate_batch.json"
GOD_SUPERVISOR_HYPOTHESIS_BRIEF_ARTIFACT = "god_supervisor_hypothesis_brief.json"
TRAFFIC_CONTROLLER_HYPOTHESIS_BRIEF_ARTIFACT = "traffic_controller_hypothesis_brief.json"
UI_HYPOTHESIS_PANEL_ARTIFACT = "ui_hypothesis_panel.json"
SELECTOR_ARTIFACT_INDEX = "hypothesis_artifact_index.json"

KEEPER_SAFETY = {
    "promotion_rule": "BestModelKeeper only",
    "can_train_models": False,
    "can_promote_model": False,
    "can_export_model": False,
    "can_mutate_scores": False,
    "can_mutate_best_model_keeper": False,
}


@dataclasses.dataclass
class SelectorBridgeConfig:
    sanitize_reports: bool = True
    write_artifacts: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class StageHypothesisPlan:
    run_id: str
    stage: str
    task_type: str
    planning_only: bool
    selected_hypothesis_ids: list[str]
    selected_candidate_signature_ids: list[str]
    batch_size: int
    batch_artifact: str
    queue_artifact: str
    policy_status: str
    blocked_count: int
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class SupervisorHypothesisBrief:
    run_id: str
    stage: str
    task_type: str
    catalog_count: int
    selected_count: int
    blocked_count: int
    queue_size: int
    selected_batch_size: int
    stage_3_gate_passed: bool
    top_recommended_hypotheses: list[dict[str, Any]]
    blocked_stage_3_count: int
    duplicate_count: int
    missing_contract_blocks: int
    budget_summary: dict[str, Any]
    diversity_summary: dict[str, Any]
    recommended_supervisor_action: str
    reasons: list[str]
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class TrafficControllerHypothesisBrief:
    run_id: str
    requested_stage: str
    stage_policy_allowed_count: int
    stage_policy_blocked_count: int
    stage_3_gate_passed: bool
    prepared_data_contract_valid: bool
    can_start_stage_2_batch: bool
    can_start_stage_3_batch: bool
    blocked_reasons: list[str]
    required_artifacts: list[str]
    artifacts_ready: list[str]
    artifacts_missing: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class UIHypothesisPanel:
    run_id: str
    stage: str
    task_type: str
    catalog_count: int
    selected_count: int
    queue_size: int
    selected_batch_size: int
    stage_3_locked: bool
    stage_3_locked_reason: str
    top_cards: list[dict[str, Any]]
    blocked_summary: dict[str, Any]
    diversity_summary: dict[str, Any]
    budget_summary: dict[str, Any]
    artifact_links: dict[str, str]
    warnings: list[str]
    keeper_message: str

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class HypothesisArtifactIndex:
    run_id: str
    stage: str
    artifacts: dict[str, str]
    keeper_safety: dict[str, Any]
    can_train_models: bool
    can_promote_model: bool
    can_export_model: bool

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class BrainV2HypothesisBridge:
    run_id: str
    stage: str
    task_type: str
    selector_report_artifact: str
    stage_policy_artifact: str
    queue_artifact: str
    batch_artifact: str
    supervisor_brief_artifact: str
    traffic_controller_brief_artifact: str
    ui_panel_artifact: str
    artifact_index: str
    stage_plan: StageHypothesisPlan
    supervisor_brief: SupervisorHypothesisBrief
    traffic_brief: TrafficControllerHypothesisBrief
    ui_panel: UIHypothesisPanel
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "stage": self.stage,
            "task_type": self.task_type,
            "selector_report_artifact": self.selector_report_artifact,
            "stage_policy_artifact": self.stage_policy_artifact,
            "queue_artifact": self.queue_artifact,
            "batch_artifact": self.batch_artifact,
            "supervisor_brief_artifact": self.supervisor_brief_artifact,
            "traffic_controller_brief_artifact": self.traffic_controller_brief_artifact,
            "ui_panel_artifact": self.ui_panel_artifact,
            "artifact_index": self.artifact_index,
            "stage_plan": self.stage_plan.to_dict(),
            "supervisor_brief": self.supervisor_brief.to_dict(),
            "traffic_brief": self.traffic_brief.to_dict(),
            "ui_panel": self.ui_panel.to_dict(),
            "warnings": self.warnings,
            "keeper_safety": self.keeper_safety,
        }


def _get_val(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class SelectorArtifactBridge:
    def __init__(self, config: SelectorBridgeConfig | None = None) -> None:
        self.config = config or SelectorBridgeConfig()

    def build_bridge(
        self,
        selector_report: Any,
        stage_policy_report: Any | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> BrainV2HypothesisBridge:
        ctx = dict(context) if context else {}
        run_id = _get_val(selector_report, "run_id") or ctx.get("run_id") or "unknown_run"
        stage = _get_val(selector_report, "stage") or ctx.get("stage") or "stage_2_modeling"
        task_type = _get_val(selector_report, "task_type") or ctx.get("task_type") or "binary_classification"
        stage_3_gate_passed = _get_val(selector_report, "stage_3_gate_passed") or False
        catalog_count = _get_val(selector_report, "catalog_count") or 0
        comp_selected_count = _get_val(selector_report, "compatibility_selected_count") or 0
        comp_blocked_count = _get_val(selector_report, "compatibility_blocked_count") or 0
        queue_size = _get_val(selector_report, "queue_size") or 0
        selected_batch_size = _get_val(selector_report, "selected_batch_size") or 0
        duplicate_count = _get_val(selector_report, "duplicate_count") or 0
        warnings = _get_val(selector_report, "warnings") or []

        normalized_stage = normalize_stage_name(stage)

        # Determine batch filenames
        if normalized_stage == "stage_1_data_reasoning":
            batch_artifact_fn = STAGE_1_HYPOTHESIS_PLAN_ARTIFACT
        elif normalized_stage == "stage_3_advanced_lab":
            batch_artifact_fn = STAGE_3_READY_BATCH_ARTIFACT
        else:
            batch_artifact_fn = STAGE_2_READY_BATCH_ARTIFACT

        # Extract counts from stage policy summary
        stage_policy_sum = _get_val(stage_policy_report, "stage_policy_summary") or {}
        policy_blocked_count = _get_val(stage_policy_report, "blocked_count") or 0
        blocked_stage_3_count = stage_policy_sum.get("stage_3_blocked_before_gate_count") or 0
        missing_contract_blocks = stage_policy_sum.get("missing_contract_block_count") or 0

        # Build StageHypothesisPlan
        stage_plan = StageHypothesisPlan(
            run_id=run_id,
            stage=normalized_stage,
            task_type=task_type,
            planning_only=(normalized_stage == "stage_1_data_reasoning"),
            selected_hypothesis_ids=_get_val(selector_report, "selected_hypothesis_ids") or [],
            selected_candidate_signature_ids=_get_val(selector_report, "selected_candidate_signature_ids") or [],
            batch_size=selected_batch_size,
            batch_artifact=batch_artifact_fn,
            queue_artifact="candidate_queue.json",
            policy_status="enforced",
            blocked_count=policy_blocked_count,
            warnings=warnings,
            keeper_safety=KEEPER_SAFETY,
        )

        # Extract budget and diversity summaries
        queue_rep = _get_val(selector_report, "candidate_queue_report") or {}
        budget_summary = queue_rep.get("budget_summary") or {}
        diversity_summary = queue_rep.get("diversity_summary") or {}

        # Determine recommended supervisor action
        contract = ctx.get("prepared_data_contract") or _get_val(selector_report, "prepared_data_contract") or {}
        contract_valid = is_prepared_data_contract_valid(contract)

        reasons = []
        if normalized_stage == "stage_2_modeling" and not contract_valid:
            supervisor_action = "hold_missing_contract"
            reasons.append("prepared_data_contract_missing_or_invalid")
        elif normalized_stage == "stage_3_advanced_lab" and not stage_3_gate_passed:
            supervisor_action = "hold_stage_3_locked"
            reasons.append("stage_3_gate_locked")
        elif selected_batch_size == 0 and policy_blocked_count > 0:
            supervisor_action = "loop_to_stage_1"
            reasons.append("all_candidates_blocked_by_policy")
        elif selected_batch_size == 0:
            supervisor_action = "stop_no_safe_candidates"
            reasons.append("no_safe_candidates_available")
        else:
            if normalized_stage == "stage_1_data_reasoning":
                supervisor_action = "continue_stage_1_preparation"
            elif normalized_stage == "stage_2_modeling":
                supervisor_action = "continue_stage_2_candidates"
            else:
                supervisor_action = "continue_stage_3_candidates"

        # Build Top Recommended cards for Supervisor
        top_recommended = []
        queue_items = queue_rep.get("queue_items") or queue_rep.get("items") or []
        for item in queue_items[:5]:
            top_recommended.append({
                "hypothesis_id": _get_val(item, "hypothesis_id"),
                "name": _get_val(item, "name") or _get_val(item, "hypothesis_id"),
                "score": float(_get_val(item, "score") or 0.0),
                "priority": _get_val(item, "priority") or "medium",
                "estimated_cost": float(_get_val(item, "estimated_cost") or 0.0),
            })

        supervisor_brief = SupervisorHypothesisBrief(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            catalog_count=catalog_count,
            selected_count=comp_selected_count,
            blocked_count=policy_blocked_count,
            queue_size=queue_size,
            selected_batch_size=selected_batch_size,
            stage_3_gate_passed=stage_3_gate_passed,
            top_recommended_hypotheses=top_recommended,
            blocked_stage_3_count=blocked_stage_3_count,
            duplicate_count=duplicate_count,
            missing_contract_blocks=missing_contract_blocks,
            budget_summary=budget_summary,
            diversity_summary=diversity_summary,
            recommended_supervisor_action=supervisor_action,
            reasons=reasons,
            warnings=warnings,
            keeper_safety=KEEPER_SAFETY,
        )

        # Build Traffic brief
        can_start_s2 = (
            normalized_stage == "stage_2_modeling"
            and contract_valid
            and selected_batch_size > 0
            and policy_blocked_count < catalog_count
        )
        can_start_s3 = (
            normalized_stage == "stage_3_advanced_lab"
            and stage_3_gate_passed
            and contract_valid
            and selected_batch_size > 0
        )

        blocked_reasons = []
        if not contract_valid and normalized_stage in {"stage_2_modeling", "stage_3_advanced_lab"}:
            blocked_reasons.append("prepared_data_contract_missing_or_invalid")
        if normalized_stage == "stage_3_advanced_lab" and not stage_3_gate_passed:
            blocked_reasons.append("stage_3_gate_not_passed")
        if selected_batch_size == 0:
            blocked_reasons.append("empty_selection_batch")

        required_artifacts = [batch_artifact_fn, SELECTOR_ARTIFACT_INDEX]
        artifacts_ready = [
            BRAIN_V2_SELECTOR_BRIDGE_ARTIFACT,
            GOD_SUPERVISOR_HYPOTHESIS_BRIEF_ARTIFACT,
            TRAFFIC_CONTROLLER_HYPOTHESIS_BRIEF_ARTIFACT,
            UI_HYPOTHESIS_PANEL_ARTIFACT,
        ]
        if selected_batch_size > 0:
            artifacts_ready.append(batch_artifact_fn)

        artifacts_missing = [art for art in required_artifacts if art not in artifacts_ready]

        traffic_brief = TrafficControllerHypothesisBrief(
            run_id=run_id,
            requested_stage=stage,
            stage_policy_allowed_count=_get_val(stage_policy_report, "allowed_count") or 0,
            stage_policy_blocked_count=policy_blocked_count,
            stage_3_gate_passed=stage_3_gate_passed,
            prepared_data_contract_valid=contract_valid,
            can_start_stage_2_batch=can_start_s2,
            can_start_stage_3_batch=can_start_s3,
            blocked_reasons=blocked_reasons,
            required_artifacts=required_artifacts,
            artifacts_ready=artifacts_ready,
            artifacts_missing=artifacts_missing,
            keeper_safety=KEEPER_SAFETY,
        )

        # Build top UI cards
        top_cards = []
        added_ids = set()
        selected_ids_set = set(stage_plan.selected_hypothesis_ids)

        for q_item in queue_items:
            h_id = _get_val(q_item, "hypothesis_id")
            if not h_id or h_id in added_ids:
                continue

            status = "queued"
            if h_id in selected_ids_set:
                status = "selected"
            elif _get_val(q_item, "planning_only"):
                status = "planning_only"

            card = {
                "hypothesis_id": h_id,
                "name": _get_val(q_item, "name") or h_id,
                "stage": _get_val(q_item, "stage") or "stage_2_modeling",
                "kind": _get_val(q_item, "kind") or "model_selection",
                "tier": _get_val(q_item, "tier") or "tier_1_standard",
                "priority": _get_val(q_item, "priority") or "medium",
                "score": float(_get_val(q_item, "score") or 0.0),
                "model_family": _get_val(q_item, "model_family") or "unknown",
                "estimated_cost": str(_get_val(q_item, "estimated_cost") or "0.0"),
                "expected_gain": str(_get_val(q_item, "expected_gain") or "0.0"),
                "reason": _get_val(q_item, "comment") or "Allowed by queue builder",
                "status": status,
            }
            top_cards.append(card)
            added_ids.add(h_id)

        if stage_policy_report:
            decisions = _get_val(stage_policy_report, "decisions") or []
            for dec in decisions:
                h_id = _get_val(dec, "hypothesis_id")
                if not h_id or h_id in added_ids:
                    continue
                if _get_val(dec, "blocked"):
                    card = {
                        "hypothesis_id": h_id,
                        "name": _get_val(dec, "hypothesis_name") or h_id,
                        "stage": _get_val(dec, "requested_stage") or "stage_2_modeling",
                        "kind": _get_val(dec, "kind") or "model_selection",
                        "tier": _get_val(dec, "tier") or "tier_1_standard",
                        "priority": "low",
                        "score": 0.0,
                        "model_family": "unknown",
                        "estimated_cost": "0.0",
                        "expected_gain": "0.0",
                        "reason": ", ".join(_get_val(dec, "block_reasons") or ["Blocked by policy"]),
                        "status": "blocked",
                    }
                    top_cards.append(card)
                    added_ids.add(h_id)

        artifact_links = {
            "selector_report": "hypothesis_selection_report.json",
            "stage_policy_report": "hypothesis_stage_policy_report.json",
            "candidate_queue": "candidate_queue.json",
            "selected_batch": batch_artifact_fn,
            "bridge": BRAIN_V2_SELECTOR_BRIDGE_ARTIFACT,
            "supervisor_brief": GOD_SUPERVISOR_HYPOTHESIS_BRIEF_ARTIFACT,
            "traffic_controller_brief": TRAFFIC_CONTROLLER_HYPOTHESIS_BRIEF_ARTIFACT,
            "ui_panel": UI_HYPOTHESIS_PANEL_ARTIFACT,
        }

        ui_panel = UIHypothesisPanel(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            catalog_count=catalog_count,
            selected_count=comp_selected_count,
            queue_size=queue_size,
            selected_batch_size=selected_batch_size,
            stage_3_locked=not stage_3_gate_passed,
            stage_3_locked_reason="Stage 3 gate not passed yet." if not stage_3_gate_passed else "",
            top_cards=top_cards,
            blocked_summary={"policy_blocked_count": policy_blocked_count},
            diversity_summary=diversity_summary,
            budget_summary=budget_summary,
            artifact_links=artifact_links,
            warnings=warnings,
            keeper_message="BestModelKeeper only",
        )

        return BrainV2HypothesisBridge(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            selector_report_artifact="hypothesis_selection_report.json",
            stage_policy_artifact="hypothesis_stage_policy_report.json",
            queue_artifact="candidate_queue.json",
            batch_artifact=batch_artifact_fn,
            supervisor_brief_artifact=GOD_SUPERVISOR_HYPOTHESIS_BRIEF_ARTIFACT,
            traffic_controller_brief_artifact=TRAFFIC_CONTROLLER_HYPOTHESIS_BRIEF_ARTIFACT,
            ui_panel_artifact=UI_HYPOTHESIS_PANEL_ARTIFACT,
            artifact_index=SELECTOR_ARTIFACT_INDEX,
            stage_plan=stage_plan,
            supervisor_brief=supervisor_brief,
            traffic_brief=traffic_brief,
            ui_panel=ui_panel,
            warnings=warnings,
            keeper_safety=KEEPER_SAFETY,
        )

    def write_bridge_artifacts(
        self,
        bridge: BrainV2HypothesisBridge,
        output_dir: str | Path,
    ) -> HypothesisArtifactIndex:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        bridge_path = p_dir / BRAIN_V2_SELECTOR_BRIDGE_ARTIFACT
        bridge_dict = bridge.to_dict()
        if self.config.sanitize_reports:
            bridge_dict = _redact_dict_privacy(bridge_dict)
        with open(bridge_path, "w", encoding="utf-8") as f:
            json.dump(bridge_dict, f, indent=2)

        plan_path = p_dir / bridge.batch_artifact
        plan_dict = bridge.stage_plan.to_dict()
        if self.config.sanitize_reports:
            plan_dict = _redact_dict_privacy(plan_dict)
        with open(plan_path, "w", encoding="utf-8") as f:
            json.dump(plan_dict, f, indent=2)

        sup_path = p_dir / GOD_SUPERVISOR_HYPOTHESIS_BRIEF_ARTIFACT
        sup_dict = bridge.supervisor_brief.to_dict()
        if self.config.sanitize_reports:
            sup_dict = _redact_dict_privacy(sup_dict)
        with open(sup_path, "w", encoding="utf-8") as f:
            json.dump(sup_dict, f, indent=2)

        tr_path = p_dir / TRAFFIC_CONTROLLER_HYPOTHESIS_BRIEF_ARTIFACT
        tr_dict = bridge.traffic_brief.to_dict()
        if self.config.sanitize_reports:
            tr_dict = _redact_dict_privacy(tr_dict)
        with open(tr_path, "w", encoding="utf-8") as f:
            json.dump(tr_dict, f, indent=2)

        ui_path = p_dir / UI_HYPOTHESIS_PANEL_ARTIFACT
        ui_dict = bridge.ui_panel.to_dict()
        if self.config.sanitize_reports:
            ui_dict = _redact_dict_privacy(ui_dict)
        with open(ui_path, "w", encoding="utf-8") as f:
            json.dump(ui_dict, f, indent=2)

        index = HypothesisArtifactIndex(
            run_id=bridge.run_id,
            stage=bridge.stage,
            artifacts={
                "selector_report": bridge.selector_report_artifact,
                "stage_policy_report": bridge.stage_policy_artifact,
                "candidate_queue": bridge.queue_artifact,
                "selected_batch": bridge.batch_artifact,
                "bridge": BRAIN_V2_SELECTOR_BRIDGE_ARTIFACT,
                "supervisor_brief": GOD_SUPERVISOR_HYPOTHESIS_BRIEF_ARTIFACT,
                "traffic_controller_brief": TRAFFIC_CONTROLLER_HYPOTHESIS_BRIEF_ARTIFACT,
                "ui_panel": UI_HYPOTHESIS_PANEL_ARTIFACT,
            },
            keeper_safety=bridge.keeper_safety,
            can_train_models=False,
            can_promote_model=False,
            can_export_model=False,
        )

        idx_path = p_dir / SELECTOR_ARTIFACT_INDEX
        idx_dict = index.to_dict()
        if self.config.sanitize_reports:
            idx_dict = _redact_dict_privacy(idx_dict)
        with open(idx_path, "w", encoding="utf-8") as f:
            json.dump(idx_dict, f, indent=2)

        return index

    def build_and_write(
        self,
        selector_report: Any,
        stage_policy_report: Any | None = None,
        context: Mapping[str, Any] | None = None,
        output_dir: str | Path | None = None,
    ) -> BrainV2HypothesisBridge:
        bridge = self.build_bridge(selector_report, stage_policy_report, context)
        if output_dir:
            self.write_bridge_artifacts(bridge, output_dir)
        return bridge


def build_selector_bridge_for_context(
    context: Mapping[str, Any],
    output_dir: str | Path | None = None,
) -> BrainV2HypothesisBridge:
    from .hypothesis_selector import select_hypotheses_for_context

    sel_report = select_hypotheses_for_context(context, output_dir=output_dir)

    from .stage_policy import enforce_stage_policy_for_context

    policy_context = {
        **context,
        "hypothesis_selection_report": sel_report.to_dict(),
    }
    policy_report = enforce_stage_policy_for_context(policy_context)
    if output_dir:
        from .stage_policy import HypothesisStagePolicy

        HypothesisStagePolicy().save_report(policy_report, output_dir)

    bridge_obj = SelectorArtifactBridge()
    return bridge_obj.build_and_write(sel_report, policy_report, context, output_dir)


def bridge_selector_outputs(
    selector_report: Any,
    stage_policy_report: Any | None = None,
    context: Mapping[str, Any] | None = None,
    output_dir: str | Path | None = None,
) -> BrainV2HypothesisBridge:
    bridge_obj = SelectorArtifactBridge()
    return bridge_obj.build_and_write(selector_report, stage_policy_report, context, output_dir)


def run_tool(
    context: Mapping[str, Any] | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    ctx = context or {}
    bridge = build_selector_bridge_for_context(ctx, output_dir)
    ret = bridge.to_dict()
    return _redact_dict_privacy(ret)
