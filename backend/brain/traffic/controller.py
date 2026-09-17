from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .common import append_jsonl, utc_now_iso, write_json


@dataclass
class TrafficState:
    current_stage: str
    stage_1_loop_count: int = 0
    stage_2_cycle_number: int = 0
    evaluated_candidates: int = 0
    best_score: float = 0.0
    target_score: float = 0.9
    prepared_data_contract_valid: bool = False
    stage_3_gate_passed: bool = False
    keeper_has_model: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "current_stage": self.current_stage,
            "stage_1_loop_count": int(self.stage_1_loop_count),
            "stage_2_cycle_number": int(self.stage_2_cycle_number),
            "evaluated_candidates": int(self.evaluated_candidates),
            "best_score": float(self.best_score),
            "target_score": float(self.target_score),
            "below_target": float(self.best_score) < float(self.target_score),
            "prepared_data_contract_valid": bool(self.prepared_data_contract_valid),
            "stage_3_gate_passed": bool(self.stage_3_gate_passed),
            "keeper_has_model": bool(self.keeper_has_model),
        }


@dataclass
class TransitionRequest:
    transition: str
    from_stage: str
    to_stage: str
    requested_by: str = "BrainV2Controller"
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class TransitionDecision:
    allowed: bool
    transition: str
    from_stage: str
    to_stage: str
    reason: str
    next_action: str
    required_evidence: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    requested_by: str = "BrainV2Controller"
    timestamp: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": bool(self.allowed),
            "transition": self.transition,
            "from_stage": self.from_stage,
            "to_stage": self.to_stage,
            "reason": self.reason,
            "next_action": self.next_action,
            "required_evidence": list(self.required_evidence),
            "evidence": dict(self.evidence),
            "requested_by": self.requested_by,
            "timestamp": self.timestamp,
        }


class TrafficController:
    """Enforces Brain V2 stage transitions from evidence, not wishes."""

    def request_transition(self, state: TrafficState | dict[str, Any], request: TransitionRequest) -> TransitionDecision:
        traffic_state = state if isinstance(state, TrafficState) else self.from_state_dict(state)
        evidence = {**traffic_state.to_dict(), **dict(request.evidence or {})}
        transition = request.transition

        if transition == "stage1_to_stage2":
            return self._require(
                request,
                evidence,
                conditions=[("prepared_data_contract_valid", bool(evidence.get("prepared_data_contract_valid")))],
                allowed_reason="Stage 1 prepared-data contract is valid; Stage 2 may train.",
                blocked_reason="Stage 2 blocked until Stage 1 writes a valid prepared-data contract.",
                next_action_allowed="start_stage_2_micro_cycle",
                next_action_blocked="repair_stage_1_preparation_contract",
            )
        if transition == "stage2_continue":
            if float(evidence.get("best_score", 0.0) or 0.0) >= float(evidence.get("target_score", 0.9) or 0.9):
                return self._decision(False, request, evidence, "target_already_met", "stop_target_met", [])
            if int(evidence.get("remaining_candidate_estimate", 1) or 0) <= 0 and int(evidence.get("evaluated_candidates", 0) or 0) >= 3:
                return self._decision(False, request, evidence, "no_remaining_stage_2_candidates", "ask_supervisor", ["remaining_candidate_estimate>0"])
            return self._decision(True, request, evidence, "Stage 2 has budget or insufficient evidence; continue bounded cycle.", "continue_stage_2_micro_cycle", [])
        if transition == "stage2_to_stage1_loop":
            return self._require(
                request,
                evidence,
                conditions=[
                    ("evaluated_candidates>=3", int(evidence.get("evaluated_candidates", 0) or 0) >= 3),
                    ("below_target", bool(evidence.get("below_target", False))),
                    ("stage_2_stuck_evidence", bool(evidence.get("stage_2_stuck_evidence", False))),
                ],
                allowed_reason="Stage 2 plateaued below target; loop back to Stage 1 with failure context.",
                blocked_reason="Stage 1 loopback blocked until Stage 2 has real below-target stuck evidence.",
                next_action_allowed="rerun_stage_1_with_loop_context",
                next_action_blocked="continue_stage_2_or_collect_more_evidence",
            )
        if transition == "stage2_to_stage3":
            return self._require(
                request,
                evidence,
                conditions=[
                    ("evaluated_candidates>=3", int(evidence.get("evaluated_candidates", 0) or 0) >= 3),
                    ("below_target", bool(evidence.get("below_target", False))),
                    ("stage_1_feature_ablation_completed", bool(evidence.get("stage_1_feature_ablation_completed", False))),
                    ("stage_2_stuck_evidence", bool(evidence.get("stage_2_stuck_evidence", False))),
                    ("loopback_or_family_diversity", bool(evidence.get("loopback_or_family_diversity", False))),
                    ("supervisor_recommends_stage3", bool(evidence.get("supervisor_recommends_stage3", False))),
                ],
                allowed_reason="Stage 3 gate evidence passed; Advanced Lab may run.",
                blocked_reason="Stage 3 locked because gate evidence is incomplete.",
                next_action_allowed="enter_stage_3_advanced_lab",
                next_action_blocked="continue_or_loop_before_stage_3",
            )
        if transition in {"stage2_to_export", "stage3_to_export"}:
            return self._require(
                request,
                evidence,
                conditions=[("keeper_has_model", bool(evidence.get("keeper_has_model", False)))],
                allowed_reason="BestModelKeeper has a model; export may proceed from keeper only.",
                blocked_reason="Export blocked until BestModelKeeper has a model object.",
                next_action_allowed="export_keeper_model",
                next_action_blocked="train_or_abort_without_export",
            )
        return self._decision(False, request, evidence, f"unknown_transition_{transition}", "inspect_transition_request", ["known_transition"])

    def from_state_dict(self, state: dict[str, Any]) -> TrafficState:
        contract_status = state.get("prepared_data_contract_status", {})
        if isinstance(contract_status, dict):
            contract_valid = bool(contract_status.get("valid", False))
        else:
            contract_valid = str(contract_status).lower() in {"valid", "ready"}
        return TrafficState(
            current_stage=str(state.get("brain_v2_stage") or state.get("stage") or "unknown"),
            stage_1_loop_count=int(state.get("stage_1_loop_count", 0) or 0),
            stage_2_cycle_number=int(state.get("stage_2_loop_count", 0) or 0),
            evaluated_candidates=int(state.get("evaluated_finalists", 0) or len(state.get("candidate_results", []) or [])),
            best_score=float(state.get("best_score", state.get("accuracy_so_far", 0.0)) or 0.0),
            target_score=float(state.get("target_score", 0.9) or 0.9),
            prepared_data_contract_valid=contract_valid,
            stage_3_gate_passed=bool(state.get("stage_3_gate_passed", False)),
            keeper_has_model=bool(state.get("export_from_keeper", False) or state.get("best_model_name")),
        )

    def _require(
        self,
        request: TransitionRequest,
        evidence: dict[str, Any],
        *,
        conditions: list[tuple[str, bool]],
        allowed_reason: str,
        blocked_reason: str,
        next_action_allowed: str,
        next_action_blocked: str,
    ) -> TransitionDecision:
        missing = [name for name, passed in conditions if not passed]
        if missing:
            return self._decision(False, request, evidence, blocked_reason, next_action_blocked, missing)
        return self._decision(True, request, evidence, allowed_reason, next_action_allowed, [])

    def _decision(
        self,
        allowed: bool,
        request: TransitionRequest,
        evidence: dict[str, Any],
        reason: str,
        next_action: str,
        required_evidence: list[str],
    ) -> TransitionDecision:
        return TransitionDecision(
            allowed=allowed,
            transition=request.transition,
            from_stage=request.from_stage,
            to_stage=request.to_stage,
            reason=reason,
            next_action=next_action,
            required_evidence=required_evidence,
            evidence=evidence,
            requested_by=request.requested_by,
        )


class TransitionLedger:
    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        self.ledger_path = run_dir / "transition_ledger.jsonl"
        self.decisions_path = run_dir / "transition_decisions.json"
        self.state_path = run_dir / "traffic_state.json"
        self.gate_report_path = run_dir / "stage_gate_report.json"
        self.runtime_report_path = run_dir / "runtime_discipline_report.json"
        self._decisions: list[dict[str, Any]] = []

    def record(self, decision: TransitionDecision, traffic_state: TrafficState | dict[str, Any]) -> None:
        payload = decision.to_dict()
        append_jsonl(self.ledger_path, payload)
        self._decisions.append(payload)
        state_payload = traffic_state.to_dict() if isinstance(traffic_state, TrafficState) else dict(traffic_state)
        write_json(self.decisions_path, {"decisions": self._decisions})
        write_json(self.state_path, state_payload)
        write_json(
            self.gate_report_path,
            {
                "latest_transition": payload,
                "traffic_state": state_payload,
                "stage_3_gate_passed": bool(state_payload.get("stage_3_gate_passed", False)),
            },
        )
        write_json(
            self.runtime_report_path,
            {
                "status": "active",
                "traffic_state": state_payload,
                "decision_count": len(self._decisions),
                "latest_decision": payload,
                "artifacts": {
                    "traffic_state_path": str(self.state_path),
                    "transition_ledger_path": str(self.ledger_path),
                    "transition_decisions_path": str(self.decisions_path),
                    "stage_gate_report_path": str(self.gate_report_path),
                },
            },
        )

    @property
    def decisions(self) -> list[dict[str, Any]]:
        return list(self._decisions)

