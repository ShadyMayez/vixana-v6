from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any, Mapping

from backend.llm import AgentModelRole, SharedOllamaClient, get_default_reasoning_model

from .awareness_sanitizer import sanitize_awareness_value
from .schemas import (
    BigAwarenessBoard,
    CodingAgentStatus,
    TaskAwarenessReport,
    TeamAgentProposal,
    TeamConsensusDecision,
)


_FORBIDDEN_PATCH_MARKERS = (
    "bestmodelkeeper",
    "keeper.score",
    "best_score",
    "target_col",
    "target column",
    "promote(",
    "export_keeper",
    "rm -rf",
    "git reset --hard",
    "pip install",
    "apt install",
    "api_key",
    "secret",
    "token",
)

_TEAM_CONSENSUS_TIMEOUT_SECONDS = 8.0


def _score_bucket(value: float | int | None, *, low: float, medium: float) -> str:
    numeric = float(value or 0.0)
    if numeric <= low:
        return "low"
    if numeric <= medium:
        return "medium"
    return "high"


def _safe_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def _dedupe_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        value = str(item or "").strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _clamp_confidence(value: Any, *, default: float) -> float:
    try:
        numeric = float(value)
    except Exception:
        numeric = default
    return round(max(0.2, min(0.95, numeric)), 4)


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else None
    except Exception:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            payload = json.loads(text[start : end + 1])
            return payload if isinstance(payload, dict) else None
        except Exception:
            return None
    return None


def _team_deliberation_enabled(board: BigAwarenessBoard) -> bool:
    capabilities = dict(board.available_capabilities or {})
    if "team_deliberation_enabled" in capabilities:
        return bool(capabilities.get("team_deliberation_enabled"))
    return _env_flag("VIXANA_ENABLE_BIG_AWARENESS_LLM", runtime_default=False)


def build_big_awareness_board(
    runtime_context: Mapping[str, Any],
    awareness_report: TaskAwarenessReport | None = None,
) -> BigAwarenessBoard:
    report_context = awareness_report.context if awareness_report is not None else None
    report_decision = awareness_report.decision if awareness_report is not None else None
    model_history = list((report_context.model_history if report_context is not None else runtime_context.get("model_history", [])) or [])
    failure_modes = []
    if awareness_report is not None:
        failure_modes = list(awareness_report.failure_mode_summary)
    blocked_model_families = sorted(
        {
            str(item.get("family", item.get("model", "")))
            for item in model_history
            if str(item.get("status", "")).lower() in {"failed", "repeat", "repeated"}
        }
    )
    recommended_families = sorted(
        {
            str(item.get("family", item.get("model", "")))
            for item in model_history
            if str(item.get("status", "")).lower() in {"candidate", "strong_anchor", "best"}
        }
    )
    hpo_status = dict(runtime_context.get("hpo_status", {}) or {})
    hpo_history = list(runtime_context.get("hpo_history", []) or [])
    stage3_evidence = dict((report_context.stage3_evidence if report_context is not None else {}) or {})
    stage3_evidence.update(dict(runtime_context.get("stage3_evidence", {}) or {}))
    board = BigAwarenessBoard(
        run_id=str(runtime_context.get("run_id", getattr(report_context, "run_id", ""))),
        stage=str(runtime_context.get("stage", getattr(report_context, "stage", "stage_2_modeling"))),
        task_type=str(runtime_context.get("task_type", getattr(report_context, "task_type", "unknown"))),
        target_metric=str(runtime_context.get("target_metric", getattr(report_context, "target_metric", "unknown"))),
        target_score=runtime_context.get("target_score", getattr(report_context, "target_score", None)),
        trusted_best_score=float(runtime_context.get("trusted_best_score", runtime_context.get("best_score", 0.0)) or 0.0),
        trusted_best_model=str(runtime_context.get("trusted_best_model", runtime_context.get("best_model_name", "")) or ""),
        raw_best_score=float(runtime_context.get("raw_best_score", 0.0) or 0.0),
        raw_best_model=str(runtime_context.get("raw_best_model", runtime_context.get("raw_best_model_name", "")) or ""),
        current_anchor=(report_context.current_anchor.to_dict() if report_context is not None else dict(runtime_context.get("current_anchor", {}) or {})),
        dataset_personality=(
            report_context.dataset_personality.to_dict() if report_context is not None else dict(runtime_context.get("dataset_personality", {}) or {})
        ),
        weakness_profile=(
            report_context.weakness_profile.to_dict() if report_context is not None else dict(runtime_context.get("weakness_profile", {}) or {})
        ),
        budget_state=(report_context.budget_state.to_dict() if report_context is not None else dict(runtime_context.get("budget_state", {}) or {})),
        model_history=model_history,
        failure_modes=failure_modes,
        stage3_evidence=stage3_evidence,
        loop_governor_evidence=dict(runtime_context.get("loop_governor_evidence", {}) or {}),
        hpo_status=hpo_status,
        hpo_history=hpo_history,
        available_tools=sorted({str(item) for item in runtime_context.get("available_tools", []) or [] if str(item).strip()}),
        available_capabilities=sanitize_awareness_value(dict(runtime_context.get("available_capabilities", {}) or {})),
        sanitized_artifacts=sanitize_awareness_value(dict(runtime_context.get("artifacts", {}) or {})),
        blocked_model_families=blocked_model_families,
        recommended_model_families=recommended_families,
        evidence_summary=list(runtime_context.get("evidence_summary", getattr(awareness_report, "evidence_summary", [])) or []),
        warnings=list(runtime_context.get("warnings", getattr(awareness_report, "warnings", [])) or []),
    )
    if report_decision is not None:
        board.available_capabilities.setdefault("task_awareness_decision", report_decision.to_dict())
    if hpo_status:
        stop_reason = str(hpo_status.get("stop_reason", "") or "")
        if stop_reason:
            board.available_capabilities["hpo_stop_reason"] = stop_reason
    return board


def build_team_proposals(
    board: BigAwarenessBoard,
    awareness_report: TaskAwarenessReport | None = None,
    additional_proposals: list[Mapping[str, Any]] | None = None,
) -> list[TeamAgentProposal]:
    weak = dict(board.weakness_profile or {})
    stage3 = dict(board.stage3_evidence or {})
    hpo_status = dict(board.hpo_status or {})
    proposals: list[TeamAgentProposal] = []
    if awareness_report is not None:
        proposals.append(
            TeamAgentProposal(
                agent_name="TaskAwarenessGovernor",
                agent_role="awareness",
                action=str(awareness_report.decision.decision or "continue_v1"),
                claim=f"Current weak point is {weak.get('primary_weakness', 'unknown')}.",
                recommended_action=str(awareness_report.decision.next_best_action or awareness_report.decision.decision),
                evidence_refs=["task_awareness_decision.json"],
                artifact_refs=["task_awareness_report.json"],
                expected_gain=0.38 if awareness_report.decision.next_best_action in {"exploit_anchor", "tune_threshold"} else 0.22,
                risk="low" if not weak.get("feature_noise_risk") else "medium",
                cost="low",
                preconditions=[],
                blocked_actions=list(awareness_report.decision.blocked_actions),
                stop_rule="Stop if no validated lift appears after the bounded action.",
                rationale="Deterministic task-awareness policy selected the next safest move.",
            )
        )
    if hpo_status:
        proposals.append(
            TeamAgentProposal(
                agent_name="HPOEvidence",
                agent_role="hpo",
                action="hpo_followup",
                claim=f"HPO is {str(hpo_status.get('status', 'not_available'))}.",
                recommended_action="bounded_classical_search" if str(hpo_status.get("status", "")) in {"running", "completed"} else "inspect_hpo_fallback",
                evidence_refs=["hpo_status"],
                artifact_refs=["v4_trace.jsonl"],
                expected_gain=0.18,
                risk="medium" if bool(hpo_status.get("fallback_used", False)) else "low",
                cost=_score_bucket(hpo_status.get("requested_trials", 0), low=4, medium=12),
                preconditions=["validation_evidence_present"],
                stop_rule="Stop HPO expansion once fallback or timeout evidence dominates.",
                rationale="HPO evidence should influence whether we keep searching or redirect.",
            )
        )
    if bool(stage3.get("plateau_evidence", False)):
        proposals.append(
            TeamAgentProposal(
                agent_name="Stage3Advisor",
                agent_role="stage3",
                action="request_stage3_gate",
                claim="Plateau evidence suggests advanced recovery may be justified.",
                recommended_action="request_stage3_gate",
                evidence_refs=["stage3_evidence"],
                artifact_refs=["stage_3_gate_report.json"] if stage3.get("gate_unlocked") else [],
                expected_gain=0.24,
                risk="medium",
                cost="high",
                preconditions=["candidate_count>=3", "keeper_state_exists", "prepared_data_contract_exists"],
                stop_rule="Do not enter Stage 3 without gate proof.",
                blocked_actions=["enter_stage3_without_gate"],
                rationale="Stage 3 remains gated even when the plateau signal is strong.",
            )
        )
    if weak.get("repeated_paths"):
        proposals.append(
            TeamAgentProposal(
                agent_name="Skeptic",
                agent_role="skeptic",
                action="stop_repeated_family",
                claim="Repeated failed families should not keep consuming the loop.",
                recommended_action="reduce_model_breadth",
                evidence_refs=["model_history"],
                artifact_refs=["task_awareness_report.json"],
                expected_gain=0.16,
                risk="low",
                cost="low",
                blocked_actions=[f"retry_{item}" for item in _safe_list(weak.get("repeated_paths"))],
                stop_rule="Stop after repeated-signature detection.",
                rationale="Loop quality improves when stale families are explicitly blocked.",
            )
        )
    coding_dev_mode = _env_flag("VIXANA_CODING_AGENT_DEV_MODE", runtime_default=False)
    proposals.append(
        TeamAgentProposal(
            agent_name="Coder",
            agent_role="coding_agent",
            action="dev_patch_lane",
            claim="Coding-agent patching is available only in explicit dev mode and never mutates the live repo.",
            recommended_action="sandbox_patch_review" if coding_dev_mode else "skip_coding_agent",
            evidence_refs=["coding_agent_policy"],
            artifact_refs=[],
            expected_gain=0.12 if coding_dev_mode else 0.0,
            risk="medium" if coding_dev_mode else "low",
            cost="medium" if coding_dev_mode else "low",
            preconditions=["dev_mode_enabled", "isolated_worktree", "tests_pass"],
            blocked_actions=["live_repo_mutation", "keeper_mutation", "score_mutation"],
            stop_rule="Block patch execution on unsafe intents or failing tests.",
            rationale="Dev-mode coding should be visible to the same awareness system as training actions.",
        )
    )
    for raw in additional_proposals or []:
        proposals.append(
            TeamAgentProposal(
                agent_name=str(raw.get("agent_name", "Agent")),
                agent_role=str(raw.get("agent_role", "agent")),
                action=str(raw.get("action", "")),
                claim=str(raw.get("claim", "")),
                recommended_action=str(raw.get("recommended_action", raw.get("action", ""))),
                target_model_family=str(raw.get("target_model_family", "")),
                target_template_id=str(raw.get("target_template_id", "")),
                evidence_refs=[str(item) for item in raw.get("evidence_refs", []) or []],
                artifact_refs=[str(item) for item in raw.get("artifact_refs", []) or []],
                expected_gain=float(raw.get("expected_gain", 0.0) or 0.0),
                risk=str(raw.get("risk", "medium") or "medium"),
                cost=str(raw.get("cost", "medium") or "medium"),
                preconditions=[str(item) for item in raw.get("preconditions", []) or []],
                blocked_actions=[str(item) for item in raw.get("blocked_actions", []) or []],
                stop_rule=str(raw.get("stop_rule", "") or ""),
                allowed=bool(raw.get("allowed", True)),
                source=str(raw.get("source", "runtime") or "runtime"),
                rationale=str(raw.get("rationale", "") or ""),
            )
        )
    return proposals


def build_team_consensus(
    board: BigAwarenessBoard,
    proposals: list[TeamAgentProposal],
    *,
    llm_client: SharedOllamaClient | None = None,
    model_name: str | None = None,
) -> TeamConsensusDecision:
    fallback = _build_deterministic_team_consensus(board, proposals)
    if not _team_deliberation_enabled(board) or len(proposals) <= 1:
        return fallback
    try:
        llm_consensus = _build_llm_team_consensus(
            board,
            proposals,
            fallback,
            llm_client=llm_client,
            model_name=model_name,
        )
        if llm_consensus is not None:
            return llm_consensus
        fallback.warnings.append("LLM team deliberation returned no valid advisory decision; using deterministic fallback.")
        fallback.stop_reason = fallback.stop_reason or "llm_deliberation_unusable"
    except Exception as exc:
        fallback.warnings.append(f"LLM team deliberation failed: {exc}")
        fallback.stop_reason = fallback.stop_reason or "llm_deliberation_failed"
    return fallback


def _build_deterministic_team_consensus(
    board: BigAwarenessBoard,
    proposals: list[TeamAgentProposal],
) -> TeamConsensusDecision:
    missing_evidence: list[str] = []
    warnings: list[str] = []
    scored: list[tuple[float, TeamAgentProposal]] = []
    for proposal in proposals:
        if not proposal.evidence_refs:
            missing_evidence.append(f"{proposal.agent_name}:evidence_refs")
        if proposal.allowed and proposal.recommended_action:
            score = float(proposal.expected_gain or 0.0)
            if proposal.risk == "low":
                score += 0.08
            elif proposal.risk == "high":
                score -= 0.06
            if proposal.cost == "low":
                score += 0.05
            elif proposal.cost == "high":
                score -= 0.04
            if proposal.evidence_refs:
                score += 0.03
            if proposal.blocked_actions:
                score += 0.01
            scored.append((score, proposal))
    scored.sort(key=lambda item: item[0], reverse=True)
    selected = scored[0][1] if scored else None
    blocked_actions = sorted({action for proposal in proposals for action in proposal.blocked_actions})
    blocked_model_families = sorted(
        set(board.blocked_model_families)
        | {
            proposal.target_model_family
            for proposal in proposals
            if proposal.target_model_family and proposal.action in {"stop_repeated_family", "block_family"}
        }
    )
    action_queue = [
        {
            "action": proposal.recommended_action,
            "agent_name": proposal.agent_name,
            "expected_gain": round(float(score), 4),
            "risk": proposal.risk,
            "cost": proposal.cost,
        }
        for score, proposal in scored[:6]
    ]
    if not selected:
        warnings.append("No proposal was strong enough to unlock a new action; using deterministic fallback.")
    if any("request_stage3_gate" == item.action for item in proposals) and not bool(board.stage3_evidence.get("gate_unlocked", False)):
        blocked_actions.append("enter_stage3_without_gate")
    decision = TeamConsensusDecision(
        run_id=board.run_id,
        status="fallback_deterministic",
        decision=selected.action if selected is not None else "request_more_evidence",
        recommended_next_action=selected.recommended_action if selected is not None else "request_more_evidence",
        recommended_actions=[item["action"] for item in action_queue],
        blocked_actions=sorted(set(blocked_actions)),
        blocked_model_families=blocked_model_families,
        action_queue=action_queue,
        selected_proposal=selected.to_dict() if selected is not None else {},
        supporting_proposals=[proposal.to_dict() for _, proposal in scored[:3]],
        dissenting_proposals=[proposal.to_dict() for _, proposal in scored[3:6]],
        missing_evidence=sorted(set(missing_evidence)),
        warnings=warnings,
        confidence=round(max(0.2, min(0.95, scored[0][0] if scored else 0.25)), 4),
        llm_used=False,
        fallback_used=True,
        stop_reason="" if selected is not None else "no_evidence_backed_proposal",
    )
    return decision


def _build_llm_team_consensus(
    board: BigAwarenessBoard,
    proposals: list[TeamAgentProposal],
    fallback: TeamConsensusDecision,
    *,
    llm_client: SharedOllamaClient | None = None,
    model_name: str | None = None,
) -> TeamConsensusDecision | None:
    client = llm_client or SharedOllamaClient(timeout=_TEAM_CONSENSUS_TIMEOUT_SECONDS)
    prompt = _team_consensus_prompt(board, proposals, fallback)
    response = client.generate_text(
        prompt=prompt,
        role=AgentModelRole.DEFAULT_REASONING,
        caller_name="BigAwareness.team_consensus",
        preferred_model=(model_name or get_default_reasoning_model()).strip(),
        temperature=0.1,
        max_tokens=900,
        thinking_requested=False,
        request_timeout=_TEAM_CONSENSUS_TIMEOUT_SECONDS,
        expect_json=True,
    )
    payload = _extract_json_object(response.text)
    if not payload:
        return None

    selected = _match_selected_proposal(
        proposals,
        payload.get("selected_agent_name"),
        payload.get("recommended_next_action"),
    )
    recommended_action = _validated_recommended_action(payload, proposals, fallback)
    blocked_actions = sorted(
        set(fallback.blocked_actions)
        | {str(item) for item in _safe_list(payload.get("blocked_actions")) if str(item).strip()}
    )
    blocked_model_families = sorted(
        set(fallback.blocked_model_families)
        | {str(item) for item in _safe_list(payload.get("blocked_model_families")) if str(item).strip()}
    )
    if "enter_stage3_without_gate" in blocked_actions and recommended_action in {
        "enter_stage3",
        "forced_neural",
        "ensemble",
        "stage3_search",
    }:
        recommended_action = "request_stage3_gate"

    supporting = _resolve_agent_proposal_refs(
        proposals,
        payload.get("supporting_agents"),
        fallback.supporting_proposals,
    )
    dissenting = _resolve_agent_proposal_refs(
        proposals,
        payload.get("dissenting_agents"),
        fallback.dissenting_proposals,
    )
    action_queue = _build_llm_action_queue(
        proposals,
        payload.get("recommended_actions"),
        fallback.action_queue,
    )
    warnings = list(fallback.warnings)
    warnings.extend(str(item) for item in _safe_list(response.metadata.get("warnings")) if str(item).strip())
    if response.metadata.get("fallback_used"):
        warnings.append("LLM deliberation used a fallback model path.")
    warnings.extend(str(item) for item in _safe_list(payload.get("warnings")) if str(item).strip())
    warnings = _dedupe_strings(warnings)

    missing_evidence = sorted(
        set(fallback.missing_evidence)
        | {str(item) for item in _safe_list(payload.get("missing_evidence")) if str(item).strip()}
    )
    confidence = _clamp_confidence(payload.get("confidence"), default=fallback.confidence)
    decision_name = _validated_decision_name(
        payload,
        selected,
        proposals,
        fallback,
        recommended_action,
    )
    stop_reason = str(payload.get("stop_reason", "") or "")

    return TeamConsensusDecision(
        run_id=board.run_id,
        status="llm_advisory",
        decision=decision_name or fallback.decision,
        recommended_next_action=recommended_action,
        recommended_actions=[item.get("action", "") for item in action_queue if str(item.get("action", "")).strip()],
        blocked_actions=blocked_actions,
        blocked_model_families=blocked_model_families,
        action_queue=action_queue,
        selected_proposal=(selected.to_dict() if selected is not None else dict(fallback.selected_proposal)),
        supporting_proposals=supporting,
        dissenting_proposals=dissenting,
        missing_evidence=missing_evidence,
        warnings=warnings,
        confidence=confidence,
        llm_used=True,
        fallback_used=bool(response.metadata.get("fallback_used", False)),
        stop_reason=stop_reason,
    )


def _team_consensus_prompt(
    board: BigAwarenessBoard,
    proposals: list[TeamAgentProposal],
    fallback: TeamConsensusDecision,
) -> str:
    board_payload = {
        "run_id": board.run_id,
        "stage": board.stage,
        "task_type": board.task_type,
        "target_metric": board.target_metric,
        "target_score": board.target_score,
        "trusted_best_score": board.trusted_best_score,
        "trusted_best_model": board.trusted_best_model,
        "current_anchor": board.current_anchor,
        "dataset_personality": board.dataset_personality,
        "weakness_profile": board.weakness_profile,
        "budget_state": board.budget_state,
        "hpo_status": board.hpo_status,
        "stage3_evidence": board.stage3_evidence,
        "blocked_model_families": board.blocked_model_families,
        "recommended_model_families": board.recommended_model_families,
        "evidence_summary": board.evidence_summary[:8],
        "warnings": board.warnings[:8],
        "available_capabilities": board.available_capabilities,
    }
    proposal_payload = [proposal.to_dict() for proposal in proposals]
    fallback_payload = {
        "recommended_next_action": fallback.recommended_next_action,
        "recommended_actions": fallback.recommended_actions,
        "blocked_actions": fallback.blocked_actions,
        "blocked_model_families": fallback.blocked_model_families,
        "missing_evidence": fallback.missing_evidence,
        "confidence": fallback.confidence,
    }
    return (
        "You are the Big Awareness advisory deliberation engine for Vixana V4.\n"
        "You must choose between existing agent proposals using only the supplied evidence.\n"
        "Training, scoring, HPO, keeper promotion, and exports remain deterministic. "
        "You are advisory only and must never invent new unsupported actions.\n"
        "Preserve all existing safety blocks. If Stage 3 is blocked, recommend request_stage3_gate rather than enter_stage3.\n"
        "Return only valid JSON with this exact schema:\n"
        "{\n"
        '  "selected_agent_name": "agent name from proposals",\n'
        '  "decision": "selected proposal action or request_more_evidence",\n'
        '  "recommended_next_action": "one recommended action drawn from the proposals or request_more_evidence",\n'
        '  "recommended_actions": ["ordered actions from strongest to weakest"],\n'
        '  "supporting_agents": ["agent names that support the decision"],\n'
        '  "dissenting_agents": ["agent names that disagree or raise caution"],\n'
        '  "blocked_actions": ["any actions that must stay blocked"],\n'
        '  "blocked_model_families": ["model families to avoid repeating"],\n'
        '  "missing_evidence": ["evidence still needed before a riskier move"],\n'
        '  "confidence": 0.0,\n'
        '  "warnings": ["short warnings"],\n'
        '  "stop_reason": "optional short reason if no action is justified"\n'
        "}\n\n"
        f"Board: {json.dumps(board_payload, default=str)}\n"
        f"Proposals: {json.dumps(proposal_payload, default=str)}\n"
        f"Deterministic fallback: {json.dumps(fallback_payload, default=str)}"
    )


def _match_selected_proposal(
    proposals: list[TeamAgentProposal],
    selected_agent_name: Any,
    recommended_action: Any,
) -> TeamAgentProposal | None:
    selected_name = str(selected_agent_name or "").strip().lower()
    if selected_name:
        for proposal in proposals:
            if proposal.agent_name.strip().lower() == selected_name:
                return proposal
    action_name = str(recommended_action or "").strip().lower()
    if action_name:
        for proposal in proposals:
            if proposal.recommended_action.strip().lower() == action_name or proposal.action.strip().lower() == action_name:
                return proposal
    return None


def _validated_recommended_action(
    payload: Mapping[str, Any],
    proposals: list[TeamAgentProposal],
    fallback: TeamConsensusDecision,
) -> str:
    allowed = {
        str(proposal.recommended_action or proposal.action).strip()
        for proposal in proposals
        if str(proposal.recommended_action or proposal.action).strip()
    }
    allowed.add("request_more_evidence")
    requested = str(payload.get("recommended_next_action", "") or "").strip()
    if requested in allowed:
        return requested
    return fallback.recommended_next_action or "request_more_evidence"


def _validated_decision_name(
    payload: Mapping[str, Any],
    selected: TeamAgentProposal | None,
    proposals: list[TeamAgentProposal],
    fallback: TeamConsensusDecision,
    recommended_action: str,
) -> str:
    allowed = {
        str(proposal.action).strip()
        for proposal in proposals
        if str(proposal.action).strip()
    }
    allowed.add("request_more_evidence")
    requested = str(payload.get("decision", "") or "").strip()
    if requested in allowed:
        return requested
    if selected is not None and str(selected.action).strip():
        return str(selected.action).strip()
    return recommended_action or fallback.decision or "request_more_evidence"


def _resolve_agent_proposal_refs(
    proposals: list[TeamAgentProposal],
    raw_names: Any,
    fallback_payloads: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    desired = {str(item).strip().lower() for item in _safe_list(raw_names) if str(item).strip()}
    if not desired:
        return list(fallback_payloads)
    resolved = [
        proposal.to_dict()
        for proposal in proposals
        if proposal.agent_name.strip().lower() in desired
    ]
    return resolved or list(fallback_payloads)


def _build_llm_action_queue(
    proposals: list[TeamAgentProposal],
    raw_actions: Any,
    fallback_queue: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    proposal_map: dict[str, TeamAgentProposal] = {}
    for proposal in proposals:
        for key in {proposal.recommended_action, proposal.action}:
            normalized = str(key or "").strip()
            if normalized and normalized not in proposal_map:
                proposal_map[normalized] = proposal

    queue: list[dict[str, Any]] = []
    seen: set[str] = set()
    for action in _safe_list(raw_actions):
        normalized = str(action or "").strip()
        proposal = proposal_map.get(normalized)
        if not normalized or proposal is None or normalized in seen:
            continue
        seen.add(normalized)
        queue.append(
            {
                "action": proposal.recommended_action or proposal.action,
                "agent_name": proposal.agent_name,
                "expected_gain": round(float(proposal.expected_gain or 0.0), 4),
                "risk": proposal.risk,
                "cost": proposal.cost,
            }
        )
    for item in fallback_queue:
        action = str(item.get("action", "") or "").strip()
        if not action or action in seen:
            continue
        seen.add(action)
        queue.append(dict(item))
    return queue[:6]


def build_god_supervisor_decision(
    board: BigAwarenessBoard,
    consensus: TeamConsensusDecision,
    *,
    loop_decision: Mapping[str, Any] | None = None,
    evidence_ledger: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    loop_payload = dict(loop_decision or {})
    ledger_payload = dict(evidence_ledger or {})
    missing_evidence = list(consensus.missing_evidence)
    if loop_payload.get("required_evidence"):
        missing_evidence.extend(str(item) for item in loop_payload.get("required_evidence", []) or [])
    decision = {
        "decision": consensus.recommended_next_action or "request_more_evidence",
        "reason": (
            f"Big Awareness selected {consensus.recommended_next_action or 'request_more_evidence'} "
            f"with confidence {consensus.confidence:.2f}."
        ),
        "confidence": consensus.confidence,
        "fallback_used": consensus.fallback_used,
        "stage": board.stage,
        "recommended_next_action": consensus.recommended_next_action or "request_more_evidence",
        "blocked_actions": list(consensus.blocked_actions),
        "blocked_model_families": list(consensus.blocked_model_families),
        "dissent_summary": [item.get("claim", "") for item in consensus.dissenting_proposals[:3]],
        "missing_evidence": sorted(set(missing_evidence)),
        "loop_decision": loop_payload.get("decision", ""),
        "loop_reason": loop_payload.get("reason", ""),
        "evidence_ledger_status": ledger_payload.get("status", ""),
        "keeper_safety": {
            "promotion_rule": "BestModelKeeper only",
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_scores": False,
            "can_mutate_best_model_keeper": False,
        },
    }
    if "enter_stage3_without_gate" in decision["blocked_actions"]:
        decision["decision"] = "request_stage3_gate"
        decision["recommended_next_action"] = "request_stage3_gate"
        decision["reason"] = "Advanced actions are blocked until Stage 3 gate evidence exists."
    return sanitize_awareness_value(decision)


def build_stage3_action_plan(
    board: BigAwarenessBoard,
    consensus: TeamConsensusDecision,
) -> list[dict[str, Any]]:
    import os
    search_enabled = os.getenv("VIXANA_STAGE3_SEARCH_ENABLED", os.getenv("VIXANA_BRAIN_V2_SEARCH_ENABLED", "0")).strip().lower() in {"1", "true", "yes", "on"}
    stage3_available = bool(board.stage3_evidence.get("gate_unlocked", False))
    hpo_status = dict(board.hpo_status or {})
    status = str(hpo_status.get("status", "") or "")
    fallback_used = bool(hpo_status.get("fallback_used", False))
    repeated_families = {item.lower() for item in board.blocked_model_families}
    actions = [
        {
            "action": "stronger_hpo_retries",
            "selected": stage3_available and status not in {"timeout", "failed"} and not fallback_used,
            "priority": 0.94 if status in {"running", "completed"} else 0.61,
            "reason": "Use stronger HPO first when the search is still trustworthy.",
        },
        {
            "action": "stage3_hypothesis_retries",
            "selected": stage3_available,
            "priority": 0.92,
            "reason": "Tool and KB hypotheses stay ahead of heavier recovery moves.",
        },
        {
            "action": "physics_math_retry",
            "selected": stage3_available,
            "priority": 0.84,
            "reason": "Physics/domain retries are cheaper than neural or search escalation.",
        },
        {
            "action": "forced_neural",
            "selected": stage3_available and "neural" not in repeated_families,
            "priority": 0.58 if "neural" not in repeated_families else 0.18,
            "reason": "Neural fallback only runs after cheaper candidates and never repeats blindly.",
        },
        {
            "action": "ensemble",
            "selected": stage3_available,
            "priority": 0.56,
            "reason": "Blend only after strong single-model attempts are exhausted.",
        },
        {
            "action": "search",
            "selected": stage3_available and (not search_enabled or consensus.recommended_next_action in {"request_stage3_gate", "bounded_classical_search", "stage3_search"}),
            "priority": 0.42,
            "reason": "Search stays last and remains supervisor-gated.",
        },
    ]
    actions.sort(key=lambda item: float(item["priority"]), reverse=True)
    return actions


def build_coding_agent_status(
    *,
    run_dir: str | Path,
    repo_root: str | Path,
    patch_intents: list[Mapping[str, Any]] | None = None,
    test_commands: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    command_runner: Any = subprocess.run,
) -> CodingAgentStatus:
    environment = dict(os.environ)
    environment.update(dict(env or {}))
    dev_mode_enabled = str(environment.get("VIXANA_CODING_AGENT_DEV_MODE", "0")).strip().lower() in {"1", "true", "yes", "on"}
    report_path = Path(run_dir) / "coding_agent_patch_report.json"
    plan_path = Path(run_dir) / "coding_agent_plan.json"
    diff_path = Path(run_dir) / "coding_agent_patch.diff"
    worktree_path = Path(run_dir) / "coding_agent_dev_worktree"
    intents = [dict(item) for item in patch_intents or []]
    status = CodingAgentStatus(
        status="disabled",
        dev_mode_enabled=dev_mode_enabled,
        allowed=False,
        report_path=str(report_path),
        diff_path=str(diff_path),
        plan_path=str(plan_path),
        patch_intent_count=len(intents),
    )
    if not dev_mode_enabled:
        status.stop_reason = "dev_mode_disabled"
        _write_json(report_path, status.to_dict())
        return status
    status.allowed = True
    if not intents:
        status.status = "ready_no_patch_intents"
        status.stop_reason = "no_patch_intents"
        _write_json(report_path, status.to_dict())
        return status
    unsafe = _unsafe_patch_reason(intents)
    if unsafe:
        status.status = "blocked"
        status.allowed = False
        status.stop_reason = unsafe
        status.warnings.append("Unsafe patch intent blocked before any repo mutation.")
        _write_json(report_path, status.to_dict())
        return status

    worktree_ready = _prepare_isolated_worktree(Path(repo_root), worktree_path, command_runner)
    status.worktree_path = str(worktree_path)
    if not worktree_ready:
        status.status = "blocked"
        status.allowed = False
        status.stop_reason = "worktree_creation_failed"
        status.warnings.append("Unable to prepare isolated git worktree for coding-agent dev mode.")
        _write_json(report_path, status.to_dict())
        return status

    _write_json(plan_path, {"patch_intents": sanitize_awareness_value(intents), "test_commands": list(test_commands or [])})
    applied = _apply_patch_intents(worktree_path, intents, diff_path, command_runner)
    if not applied:
        status.status = "blocked"
        status.allowed = False
        status.stop_reason = "patch_apply_failed"
        status.warnings.append("Patch intents failed inside the isolated worktree.")
        _write_json(report_path, status.to_dict())
        return status

    test_results = _run_worktree_checks(worktree_path, test_commands or [], command_runner)
    status.executed_tests = test_results
    if any(result.get("returncode", 1) != 0 for result in test_results):
        status.status = "blocked"
        status.allowed = False
        status.stop_reason = "tests_failed"
        status.warnings.append("Coding-agent patch lane stopped because isolated checks failed.")
        _write_json(report_path, status.to_dict())
        return status

    status.status = "completed"
    status.stop_reason = "tests_passed_artifacts_only"
    _write_json(report_path, status.to_dict())
    return status


def _env_flag(name: str, *, runtime_default: bool) -> bool:
    value = str(os.environ.get(name, "1" if runtime_default else "0")).strip().lower()
    return value in {"1", "true", "yes", "on"}


def _unsafe_patch_reason(intents: list[Mapping[str, Any]]) -> str:
    for item in intents:
        text = json.dumps(item, sort_keys=True, default=str).lower()
        for marker in _FORBIDDEN_PATCH_MARKERS:
            if marker in text:
                return f"unsafe_patch_intent:{marker}"
    return ""


def _prepare_isolated_worktree(repo_root: Path, worktree_path: Path, command_runner: Any) -> bool:
    if worktree_path.exists():
        shutil.rmtree(worktree_path, ignore_errors=True)
    worktree_path.parent.mkdir(parents=True, exist_ok=True)
    git_dir = repo_root / ".git"
    if not git_dir.exists():
        worktree_path.mkdir(parents=True, exist_ok=True)
        return True
    remove_cmd = ["git", "worktree", "remove", "--force", str(worktree_path)]
    try:
        command_runner(remove_cmd, cwd=str(repo_root), capture_output=True, text=True, check=False)
    except Exception:
        pass
    add_cmd = ["git", "worktree", "add", "--detach", str(worktree_path), "HEAD"]
    completed = command_runner(add_cmd, cwd=str(repo_root), capture_output=True, text=True, check=False)
    return int(getattr(completed, "returncode", 1)) == 0


def _apply_patch_intents(worktree_path: Path, intents: list[Mapping[str, Any]], diff_path: Path, command_runner: Any) -> bool:
    patches: list[str] = []
    for item in intents:
        patch_text = str(item.get("patch", "") or "")
        if not patch_text.strip():
            continue
        patches.append(patch_text)
    if not patches:
        diff_path.write_text("", encoding="utf-8")
        return True
    diff_text = "\n".join(patches)
    diff_path.write_text(diff_text, encoding="utf-8")
    check_cmd = ["git", "apply", "--check", str(diff_path)]
    checked = command_runner(check_cmd, cwd=str(worktree_path), capture_output=True, text=True, check=False)
    if int(getattr(checked, "returncode", 1)) != 0:
        return False
    apply_cmd = ["git", "apply", str(diff_path)]
    applied = command_runner(apply_cmd, cwd=str(worktree_path), capture_output=True, text=True, check=False)
    return int(getattr(applied, "returncode", 1)) == 0


def _run_worktree_checks(worktree_path: Path, commands: list[str], command_runner: Any) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for command in commands:
        completed = command_runner(
            command,
            cwd=str(worktree_path),
            capture_output=True,
            text=True,
            check=False,
            shell=True,
        )
        results.append(
            {
                "command": command,
                "returncode": int(getattr(completed, "returncode", 1)),
                "stdout": str(getattr(completed, "stdout", "") or "")[:400],
                "stderr": str(getattr(completed, "stderr", "") or "")[:400],
            }
        )
    return results


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sanitize_awareness_value(dict(payload)), indent=2, default=str), encoding="utf-8")
