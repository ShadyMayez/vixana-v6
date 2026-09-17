from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Mapping


class LoopDecision(str, Enum):
    CONTINUE_V1 = "continue_v1"
    RESEED_V1 = "reseed_v1"
    REQUEST_STAGE3_GATE = "request_stage3_gate"
    ENTER_STAGE3 = "enter_stage3"
    EXPORT_KEEPER = "export_keeper"
    STOP_TARGET_MET = "stop_target_met"
    STOP_BUDGET_EXHAUSTED = "stop_budget_exhausted"
    STOP_NO_SAFE_CANDIDATES = "stop_no_safe_candidates"
    STOP_NO_PROGRESS = "stop_no_progress"
    STOP_REPEATED_ACTION = "stop_repeated_action"
    STOP_SAFETY_BLOCKED = "stop_safety_blocked"
    STOP_STAGE_GATE_BLOCKED = "stop_stage_gate_blocked"
    REQUEST_MORE_EVIDENCE = "request_more_evidence"


@dataclass(frozen=True)
class LoopGovernorConfig:
    max_v1_reseed_loops: int = 2
    max_stage1_loopbacks: int = 1
    max_stage3_passes: int = 1
    max_search_passes_per_checkpoint: int = 1
    min_score_improvement: float = 0.0005
    no_progress_warning_streak: int = 2
    no_progress_stop_streak: int = 3


@dataclass(frozen=True)
class AgentLoopProposal:
    claim: str
    evidence_refs: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)
    recommended_action: str = ""
    allowed_actions: list[str] = field(default_factory=list)
    blocked_actions: list[str] = field(default_factory=list)
    expected_gain: float = 0.0
    risk: str = "medium"
    budget_cost: float = 0.0
    stop_if_no_gain: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LoopEvidence:
    run_id: str
    best_score: float = 0.0
    previous_best_score: float = 0.0
    target_score: float = 0.9
    candidate_count: int = 0
    families_tried: list[str] = field(default_factory=list)
    prepared_data_contract_exists: bool = False
    keeper_state_exists: bool = False
    budget_remaining: float = 0.0
    plateau_streak: int = 0
    action_signature: str = ""
    traffic_decision: str = ""
    target_met: bool = False
    budget_exhausted: bool = False
    no_safe_candidates: bool = False
    safety_blocked: bool = False
    stage3_gate_rejected: bool = False
    stage3_gate_approved: bool = False
    stage3_pass_count: int = 0
    v1_reseed_loop_count: int = 0
    repeated_action_signatures: list[str] = field(default_factory=list)
    agent_proposals: list[AgentLoopProposal] = field(default_factory=list)
    team_consensus: dict[str, Any] = field(default_factory=dict)
    big_awareness_board: dict[str, Any] = field(default_factory=dict)
    blocked_model_families: list[str] = field(default_factory=list)
    hpo_exhausted: bool = False
    stage3_gate_requested_without_evidence: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LoopGovernorDecision:
    decision: str
    allowed: bool
    reason: str
    required_evidence: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    config: dict[str, Any] = field(default_factory=dict)
    keeper_authority: str = "BestModelKeeper only"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HybridV3LoopGovernor:
    """Evidence-bounded loop controller for Hybrid V3."""

    def __init__(self, config: LoopGovernorConfig | None = None) -> None:
        self.config = config or LoopGovernorConfig()

    def evaluate(self, evidence: LoopEvidence | Mapping[str, Any]) -> LoopGovernorDecision:
        loop_evidence = evidence if isinstance(evidence, LoopEvidence) else evidence_from_mapping(evidence)
        warnings = self._proposal_warnings(loop_evidence.agent_proposals)
        if loop_evidence.target_met or loop_evidence.best_score >= loop_evidence.target_score:
            return self._decision(LoopDecision.STOP_TARGET_MET, True, "Target met; export must proceed through BestModelKeeper.", loop_evidence, warnings)
        if loop_evidence.keeper_state_exists and loop_evidence.traffic_decision == "export_keeper":
            return self._decision(LoopDecision.EXPORT_KEEPER, True, "Traffic checkpoint selected keeper export.", loop_evidence, warnings)
        if loop_evidence.budget_exhausted or loop_evidence.budget_remaining <= 0:
            return self._decision(LoopDecision.STOP_BUDGET_EXHAUSTED, False, "Budget exhausted; no further loops allowed.", loop_evidence, warnings)
        if loop_evidence.safety_blocked:
            return self._decision(LoopDecision.STOP_SAFETY_BLOCKED, False, "Privacy or safety guard blocked loop continuation.", loop_evidence, warnings)
        if loop_evidence.stage3_gate_requested_without_evidence:
            return self._decision(LoopDecision.REQUEST_MORE_EVIDENCE, False, "Stage 3 gate request lacks enough evidence.", loop_evidence, warnings, required_evidence=["plateau_evidence", "candidate_count>=3", "keeper_state_exists"])
        if loop_evidence.no_safe_candidates:
            return self._decision(LoopDecision.STOP_NO_SAFE_CANDIDATES, False, "No safe candidates remain.", loop_evidence, warnings)
        if loop_evidence.stage3_gate_rejected:
            return self._decision(LoopDecision.STOP_STAGE_GATE_BLOCKED, False, "Stage 3 gate rejected the escalation.", loop_evidence, warnings)
        if loop_evidence.action_signature and loop_evidence.action_signature in set(loop_evidence.repeated_action_signatures):
            return self._decision(LoopDecision.STOP_REPEATED_ACTION, False, "Repeated action signature detected.", loop_evidence, warnings)
        if loop_evidence.hpo_exhausted and loop_evidence.plateau_streak >= self.config.no_progress_warning_streak and loop_evidence.candidate_count >= 3:
            return self._decision(LoopDecision.REQUEST_STAGE3_GATE, True, "HPO is exhausted and plateau evidence supports a Stage 3 review.", loop_evidence, warnings)

        score_delta = loop_evidence.best_score - loop_evidence.previous_best_score
        no_progress = score_delta < self.config.min_score_improvement
        if no_progress and loop_evidence.plateau_streak >= self.config.no_progress_stop_streak:
            return self._decision(LoopDecision.STOP_NO_PROGRESS, False, "No-progress stop streak reached.", loop_evidence, warnings)
        if loop_evidence.stage3_gate_approved and loop_evidence.stage3_pass_count < self.config.max_stage3_passes:
            return self._decision(LoopDecision.ENTER_STAGE3, True, "Stage 3 gate approved one protected advanced-lab pass.", loop_evidence, warnings)
        if self._has_stage3_evidence(loop_evidence):
            return self._decision(LoopDecision.REQUEST_STAGE3_GATE, True, "V1 plateau evidence is sufficient to request Stage 3 gate.", loop_evidence, warnings)
        if no_progress and loop_evidence.v1_reseed_loop_count < self.config.max_v1_reseed_loops:
            return self._decision(LoopDecision.RESEED_V1, True, "V1 can reseed once more with artifact-backed evidence.", loop_evidence, warnings)
        if self._has_minimum_v1_evidence(loop_evidence):
            return self._decision(LoopDecision.CONTINUE_V1, True, "V1 has budget and has not exhausted evidence-bounded loops.", loop_evidence, warnings)
        return self._decision(
            LoopDecision.REQUEST_MORE_EVIDENCE,
            False,
            "Loop continuation needs more artifact-backed evidence.",
            loop_evidence,
            warnings,
            required_evidence=["candidate_count>=1", "keeper_state_exists", "budget_remaining>0"],
        )

    def write_report(self, run_dir: Path, evidence: LoopEvidence | Mapping[str, Any]) -> Path:
        run_dir.mkdir(parents=True, exist_ok=True)
        decision = self.evaluate(evidence)
        path = run_dir / "hybrid_v3_loop_governor_report.json"
        path.write_text(json.dumps(decision.to_dict(), indent=2, default=str), encoding="utf-8")
        return path

    def _has_minimum_v1_evidence(self, evidence: LoopEvidence) -> bool:
        return evidence.candidate_count > 0 and evidence.budget_remaining > 0

    def _has_stage3_evidence(self, evidence: LoopEvidence) -> bool:
        return (
            evidence.candidate_count >= 3
            and evidence.best_score < evidence.target_score
            and evidence.plateau_streak >= self.config.no_progress_warning_streak
            and evidence.prepared_data_contract_exists
            and evidence.keeper_state_exists
        )

    def _proposal_warnings(self, proposals: list[AgentLoopProposal]) -> list[str]:
        warnings: list[str] = []
        for proposal in proposals:
            if not proposal.evidence_refs or not proposal.artifact_refs:
                warnings.append(f"Agent proposal lacks evidence/artifact refs and cannot unlock loops: {proposal.claim}")
        return warnings

    def _decision(
        self,
        decision: LoopDecision,
        allowed: bool,
        reason: str,
        evidence: LoopEvidence,
        warnings: list[str],
        required_evidence: list[str] | None = None,
    ) -> LoopGovernorDecision:
        return LoopGovernorDecision(
            decision=decision.value,
            allowed=allowed,
            reason=reason,
            required_evidence=required_evidence or [],
            warnings=warnings,
            evidence=evidence.to_dict(),
            config=asdict(self.config),
        )


def evidence_from_mapping(value: Mapping[str, Any]) -> LoopEvidence:
    proposals = []
    for raw in value.get("agent_proposals", []) or []:
        if isinstance(raw, AgentLoopProposal):
            proposals.append(raw)
        elif isinstance(raw, Mapping):
            proposals.append(AgentLoopProposal(**{key: raw.get(key) for key in AgentLoopProposal.__dataclass_fields__ if key in raw}))
    return LoopEvidence(
        run_id=str(value.get("run_id", "")),
        best_score=float(value.get("best_score", 0.0) or 0.0),
        previous_best_score=float(value.get("previous_best_score", 0.0) or 0.0),
        target_score=float(value.get("target_score", 0.9) or 0.9),
        candidate_count=int(value.get("candidate_count", 0) or 0),
        families_tried=[str(item) for item in value.get("families_tried", []) or []],
        prepared_data_contract_exists=bool(value.get("prepared_data_contract_exists", False)),
        keeper_state_exists=bool(value.get("keeper_state_exists", False)),
        budget_remaining=float(value.get("budget_remaining", 0.0) or 0.0),
        plateau_streak=int(value.get("plateau_streak", 0) or 0),
        action_signature=str(value.get("action_signature", "")),
        traffic_decision=str(value.get("traffic_decision", "")),
        target_met=bool(value.get("target_met", False)),
        budget_exhausted=bool(value.get("budget_exhausted", False)),
        no_safe_candidates=bool(value.get("no_safe_candidates", False)),
        safety_blocked=bool(value.get("safety_blocked", False)),
        stage3_gate_rejected=bool(value.get("stage3_gate_rejected", False)),
        stage3_gate_approved=bool(value.get("stage3_gate_approved", False)),
        stage3_pass_count=int(value.get("stage3_pass_count", 0) or 0),
        v1_reseed_loop_count=int(value.get("v1_reseed_loop_count", 0) or 0),
        repeated_action_signatures=[str(item) for item in value.get("repeated_action_signatures", []) or []],
        agent_proposals=proposals,
        team_consensus=dict(value.get("team_consensus", {}) or {}),
        big_awareness_board=dict(value.get("big_awareness_board", {}) or {}),
        blocked_model_families=[str(item) for item in value.get("blocked_model_families", []) or []],
        hpo_exhausted=bool(value.get("hpo_exhausted", False)),
        stage3_gate_requested_without_evidence=bool(value.get("stage3_gate_requested_without_evidence", False)),
    )


def action_signature(payload: Mapping[str, Any]) -> str:
    safe_payload = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(safe_payload.encode("utf-8")).hexdigest()[:16]
