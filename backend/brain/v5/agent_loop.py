"""Deterministic, evidence-linked V5 agent handoff and supervisor loop.

The legacy ``run_agent_loop`` stays available for existing §8.1 callers.  The
new entry point is deliberately a closed, zero-generative state machine: its
brain adapter may propose content, but policy derives every authority-bearing
value itself.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from enum import Enum
from typing import Any, Callable, Iterable

from backend.brain.v5.context_packet import (
    AgentDecision,
    EvidenceBundle,
    Observation,
    Proposal,
    TaskEnvelope,
    VerifierResult,
    _canonical_json,
    _digest,
)
from backend.brain.v5.mock_brain import DeterministicMockBrain


class LoopPolicyDenied(ValueError):
    """A proposed transition or artifact is outside the deterministic policy."""


class SupervisorAction(str, Enum):
    """The complete finite vocabulary used by the new supervisor only."""

    STOP = "stop"
    ABSTAIN = "abstain"
    ESCALATE = "escalate"
    FALLBACK = "fallback"
    CANCEL = "cancel"
    TIMEOUT = "timeout"
    ORPHAN = "orphan"
    CONTINUE = "continue"


@dataclass(frozen=True)
class DeterministicControlArm:
    """Versioned control profile executed through the one typed loop gateway."""

    name: str
    version: str
    role: str

    def execute(self, **kwargs: Any) -> "DeterministicLoopResult":
        return run_deterministic_loop(arm=self, **kwargs)


ARM_A_DETERMINISTIC_POLICY = DeterministicControlArm(
    name="arm_a_deterministic_policy", version="v3.0.0", role="policy_specialist"
)
ARM_B_CONSOLIDATED_AGENT = DeterministicControlArm(
    name="arm_b_consolidated_agent", version="v3.0.0", role="consolidated_agent"
)


@dataclass
class DeterministicLoopResult:
    decision: AgentDecision
    proposals: list[Proposal]
    rejected: list[Proposal]
    verifier_results: list[VerifierResult]
    proposal_digests_before_verification: dict[str, str]
    critique_rounds: int
    repairs: int
    canonical_digest: str
    logical_clock: int
    replay_evidence: list[dict[str, Any]]


class _LogicalClock:
    """A run-local logical clock; it never reads the system clock."""

    def __init__(self) -> None:
        self.value = 0

    def tick(self, transition: str) -> dict[str, Any]:
        self.value += 1
        return {"logical_time": self.value, "transition": transition}


class _AttemptBudget:
    """Account for bounded critic and repair attempts within one loop run."""

    def __init__(self, maximum: int) -> None:
        self.maximum = maximum
        self.used = 0

    def admit(self) -> bool:
        if self.used >= self.maximum:
            return False
        self.used += 1
        return True


_BRAIN_AUTHORITY_FIELDS = frozenset({
    "proposal_ids_considered",
    "verifier_result_ids",
    "verifier_ids",
    "selected_action",
    "final_supervisor_action",
    "budget",
    "budget_accounting",
    "state_transition",
})
_ALLOWED_TOOLS = frozenset({"mock_noop"})


def _ledger_event(
    clock: _LogicalClock,
    replay_evidence: list[dict[str, Any]],
    event: str,
    **details: Any,
) -> None:
    """Append one named policy transition to the immutable replay ledger."""
    replay_evidence.append({**clock.tick(event), "event": event, **details})


def _ledger_count(replay_evidence: list[dict[str, Any]], *names: str) -> int:
    """Derive a transition count solely from appended ledger events."""
    accepted = set(names)
    return sum(
        1
        for entry in replay_evidence
        if str(entry.get("event", entry.get("kind", ""))) in accepted
    )


def _limit(policy_budget: dict[str, Any], name: str, default: int) -> int:
    """Read a non-negative policy cap from the public budget mapping."""
    value = int(policy_budget.get(name, default))
    if value < 0:
        raise LoopPolicyDenied(f"{name} must be non-negative")
    return value


def _deterministic_critic(
    proposals: list[Proposal], verifier_results: list[VerifierResult],
) -> dict[str, Any]:
    """Critique without generation or mutation; inputs remain supervisor-owned."""
    return {
        "proposal_count": len(proposals),
        "verifier_result_count": len(verifier_results),
        "verifier_ids": [result.verifier_result_id for result in verifier_results],
    }


def _proposal_lineage_digest(task: TaskEnvelope, proposals: list[Proposal]) -> str:
    """Identify proposal lineage independently of replaceable proposal ids."""
    lineage = []
    for proposal in proposals:
        content = asdict(proposal)
        content.pop("proposal_id", None)
        lineage.append(content)
    return _digest({
        "task_id": task.task_id,
        "study_digest": task.study_digest,
        "stage": task.stage,
        "proposals": lineage,
    })


def _evidence_digest(observations: list[Observation]) -> str:
    """Canonical evidence identity for repair-epoch admission."""
    return _digest([asdict(observation) for observation in observations])


def _new_evidence_observation(
    task: TaskEnvelope,
    lineage_digest: str,
    prior_evidence_digest: str,
) -> Observation:
    """Produce a separately admitted, valid observation for the controlled epoch path."""
    raw = {
        "observation_id": f"observation:{_digest({'lineage': lineage_digest, 'prior': prior_evidence_digest, 'kind': 'new'})}",
        "evidence_id": f"evidence:{_digest({'lineage': lineage_digest, 'prior': prior_evidence_digest, 'kind': 'new'})}",
        "tool_request_id": "mock-noop:new-evidence",
        "task_id": task.task_id,
        "payload_summary": "deterministic materially new tool evidence",
        "outcome": "succeeded",
        "study_digest": task.study_digest,
        "stage": task.stage,
        "parent_decision_id": task.parent_decision_id,
    }
    return _observation_from_raw(raw)


def _attempt_critique(
    *,
    max_critiques: int,
    attempt_budget: _AttemptBudget,
    proposals: list[Proposal],
    verifier_results: list[VerifierResult],
    clock: _LogicalClock,
    replay_evidence: list[dict[str, Any]],
) -> bool:
    """Check policy before critic execution and record either outcome."""
    invoked = _ledger_count(replay_evidence, "critic_invoked", "critique_invoked")
    if invoked >= max_critiques:
        _ledger_event(
            clock, replay_evidence, "critique_denied", reason="max_critiques",
            max_critiques=max_critiques,
        )
        return False
    if not attempt_budget.admit():
        _ledger_event(
            clock, replay_evidence, "critique_denied", reason="max_steps",
            max_steps=attempt_budget.maximum,
        )
        return False
    critique = _deterministic_critic(proposals, verifier_results)
    _ledger_event(clock, replay_evidence, "critic_invoked", **critique)
    return True


def _attempt_repair(
    *,
    max_repairs: int,
    attempt_budget: _AttemptBudget,
    lineage_digest: str,
    evidence_digest: str,
    repair_candidate_id: str,
    clock: _LogicalClock,
    replay_evidence: list[dict[str, Any]],
) -> bool:
    """Admit one repair only when its lineage-and-evidence epoch has capacity."""
    admitted_in_epoch = sum(
        1
        for entry in replay_evidence
        if entry.get("event") == "repair_admitted"
        and entry.get("proposal_lineage") == lineage_digest
        and entry.get("evidence_digest") == evidence_digest
    )
    if admitted_in_epoch >= max_repairs:
        _ledger_event(
            clock, replay_evidence, "repair_denied", reason="max_repairs",
            max_repairs=max_repairs, proposal_lineage=lineage_digest,
            evidence_digest=evidence_digest, repair_candidate_id=repair_candidate_id,
        )
        return False
    if not attempt_budget.admit():
        _ledger_event(
            clock, replay_evidence, "repair_denied", reason="max_steps",
            max_steps=attempt_budget.maximum, proposal_lineage=lineage_digest,
            evidence_digest=evidence_digest, repair_candidate_id=repair_candidate_id,
        )
        return False
    _ledger_event(
        clock, replay_evidence, "repair_admitted", proposal_lineage=lineage_digest,
        evidence_digest=evidence_digest, repair_candidate_id=repair_candidate_id,
    )
    return True


def _proposal_from_reasoning(task: TaskEnvelope, reasoning: dict[str, Any]) -> Proposal:
    """Create a proposal whose identifier is content-derived by loop policy."""
    proposal_content = {
        "task_id": task.task_id,
        "study_digest": task.study_digest,
        "stage": task.stage,
        "parent_decision_id": task.parent_decision_id,
        "schema_version": task.schema_version,
        "hypothesis": str(reasoning.get("hypothesis", "")),
        "rationale_claims": list(reasoning.get("rationale_claims", [])),
        "proposed_action": str(reasoning.get("proposed_action", "abstain")),
        "tool_requests": list(reasoning.get("tool_requests", [])),
        "expected_observation": str(reasoning.get("expected_observation", "")),
        "falsification_test": str(reasoning.get("falsification_test", "")),
        "estimated_cost": str(reasoning.get("estimated_cost", "")),
        "risk_flags": list(reasoning.get("risk_flags", [])),
        "stop_condition": str(reasoning.get("stop_condition", "")),
        "confidence": reasoning.get("confidence", 0.0),
    }
    return Proposal(proposal_id=f"proposal:{_digest(proposal_content)}", **{
        key: value for key, value in proposal_content.items() if key != "task_id"
    })


def _validate_proposal_schema(proposal: Proposal) -> None:
    """Reject an incomplete proposal before any requested tool is called."""
    if {item.name for item in fields(Proposal)} != set(proposal.__dict__):
        raise ValueError("proposal does not match the §5.1 schema")
    if not proposal.proposal_id or not proposal.study_digest or not proposal.stage:
        raise ValueError("proposal is missing required handoff identity")


def _validate_admission(task: TaskEnvelope, proposal: Proposal) -> None:
    try:
        _validate_proposal_schema(proposal)
    except (TypeError, ValueError) as exc:
        raise LoopPolicyDenied(str(exc)) from exc
    if proposal.study_digest != task.study_digest or proposal.stage != task.stage:
        raise LoopPolicyDenied("proposal identity does not match its task")
    if not isinstance(proposal.tool_requests, list) or not proposal.tool_requests:
        raise LoopPolicyDenied("proposal must carry a non-empty typed tool request list")
    for request in proposal.tool_requests:
        if not isinstance(request, dict) or request.get("tool") not in _ALLOWED_TOOLS:
            raise LoopPolicyDenied("proposal requested an illegal tool")


def _default_tool_call(task: TaskEnvelope, proposal: Proposal) -> list[dict[str, Any]]:
    return [
        {
            "observation_id": f"observation:{_digest({'proposal_id': proposal.proposal_id, 'index': index})}",
            "evidence_id": f"evidence:{_digest({'proposal_id': proposal.proposal_id, 'index': index})}",
            "tool_request_id": str(request.get("request_id", index)),
            "task_id": task.task_id,
            "payload_summary": "deterministic no-op tool result",
            "outcome": "succeeded",
            "study_digest": task.study_digest,
            "stage": task.stage,
            "parent_decision_id": task.parent_decision_id,
        }
        for index, request in enumerate(proposal.tool_requests)
    ]


def _legacy_default_tool_call(task: TaskEnvelope, proposal: Proposal) -> list[dict[str, Any]]:
    """The exact historical helper payload used by ``run_agent_loop`` callers."""
    return [
        {
            "observation_id": f"observation:{proposal.proposal_id}:{index}",
            "evidence_id": f"evidence:{proposal.proposal_id}:{index}",
            "tool_request_id": str(request.get("request_id", index)),
            "task_id": task.task_id,
            "payload_summary": "deterministic no-op tool result",
            "outcome": "succeeded",
        }
        for index, request in enumerate(proposal.tool_requests)
    ]


def _default_verifier(proposal: Proposal, observations: list[dict[str, Any]]) -> dict[str, Any]:
    evidence_ids = [str(item["evidence_id"]) for item in observations]
    verifier_id = "independent_deterministic_verifier:v1"
    return {
        "verifier_result_id": f"verifier:{_digest({'proposal_id': proposal.proposal_id, 'evidence_ids': evidence_ids, 'verifier_id': verifier_id})}",
        "verifier_id": verifier_id,
        "role_version": "v1",
        "proposal_id": proposal.proposal_id,
        "verdict": "pass" if observations else "inconclusive",
        "evidence_ids": evidence_ids,
        "findings": [{"checked": "observation_contract", "result": "pass"}],
        "uncertainty": "",
        "reason_code": "deterministic_observation_checked",
        "study_digest": proposal.study_digest,
        "stage": proposal.stage,
        "parent_decision_id": proposal.parent_decision_id,
    }


def _observation_from_raw(raw: Any) -> Observation:
    if not isinstance(raw, dict):
        raise LoopPolicyDenied("malformed observation")
    try:
        return Observation(**raw)
    except (TypeError, ValueError) as exc:
        raise LoopPolicyDenied("malformed observation") from exc


def _verifier_from_raw(raw: Any) -> VerifierResult:
    if not isinstance(raw, dict):
        raise LoopPolicyDenied("malformed verifier result")
    try:
        return VerifierResult(**raw)
    except (TypeError, ValueError) as exc:
        raise LoopPolicyDenied("malformed verifier result") from exc


def _rejection_placeholder(task: TaskEnvelope) -> Proposal:
    """A typed, deliberately invalid proposal retained only as rejection evidence."""
    return Proposal(
        proposal_id=f"rejected:{_digest({'task_id': task.task_id, 'kind': 'invalid'})}",
        study_digest="",
        stage=task.stage,
        proposed_action="invalid",
        tool_requests=[],
    )


def _scenario_identity(scenario: str | dict[str, Any]) -> tuple[str, str]:
    """Read explicit scenario identity only; never infer it from call history."""
    if isinstance(scenario, dict):
        return str(scenario.get("id", "scenario")), str(scenario.get("version", "1"))
    return str(scenario), "1"


def _canonical_result_payload(
    decision: AgentDecision,
    proposals: list[Proposal],
    rejected: list[Proposal],
    verifier_results: list[VerifierResult],
    replay_evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    decision_payload = asdict(decision)
    # Runtime-only V-3 evidence is intentionally preserved in replay material
    # while remaining outside the legacy shared dataclass surface.
    decision_payload["proposal_ids_considered"] = list(
        getattr(decision, "proposal_ids_considered", [])
    )
    return {
        "decision": decision_payload,
        "proposals": [asdict(item) for item in proposals],
        "rejected": [asdict(item) for item in rejected],
        "verifier_results": [asdict(item) for item in verifier_results],
        "critique_rounds": _ledger_count(replay_evidence, "critic_invoked", "critique_invoked"),
        "repairs": _ledger_count(replay_evidence, "repair_admitted"),
        "replay_evidence": replay_evidence,
    }


def run_deterministic_loop(
    *,
    scenario: str | dict[str, Any] | None,
    task_id: str,
    stage: str,
    study_digest: str,
    inject_unknown_proposal_id: str | None = None,
    inject_invalid_proposal: bool = False,
    inject_illegal_tool: bool = False,
    inject_malformed_observation: bool = False,
    inject_malformed_verifier: bool = False,
    budget: dict[str, Any] | None = None,
    transport_timestamp: str | None = None,
    force_second_critique: bool = False,
    force_repairs: int = 0,
    new_evidence: bool = False,
    rename_proposal_between_repairs: bool = False,
    arm: DeterministicControlArm = ARM_A_DETERMINISTIC_POLICY,
    brain: Any | None = None,
) -> DeterministicLoopResult:
    """Run the complete deterministic V-3 handoff through a single gateway.

    ``transport_timestamp`` is accepted for transport compatibility but is never
    included in logical state or canonical replay evidence.
    """
    del transport_timestamp
    if not scenario:
        raise LoopPolicyDenied("a versioned scenario is required for the deterministic loop")
    policy_budget = dict(budget or {})
    max_steps = int(policy_budget.get("max_steps", 8))
    if max_steps < 1:
        raise LoopPolicyDenied("max_steps must be positive")
    max_critiques = _limit(policy_budget, "max_critiques", 1)
    max_repairs = _limit(policy_budget, "max_repairs", 1)
    if force_repairs < 0:
        raise LoopPolicyDenied("force_repairs must be non-negative")
    task = TaskEnvelope(
        task_id=task_id, study_digest=study_digest, stage=stage,
        objective="deterministic scenario execution", allowed_actions=["mock_noop"],
        tool_budget={"max_steps": max_steps},
        reasoning_budget={"max_critiques": max_critiques, "max_repairs": max_repairs},
    )
    bundle = EvidenceBundle(
        bundle_id=f"bundle:{_digest({'task_id': task_id, 'study_digest': study_digest, 'stage': stage})}",
        study_digest=study_digest, stage=stage,
        current_state={"scenario": scenario, "arm": arm.name, "arm_version": arm.version},
    )
    clock = _LogicalClock()
    replay_evidence = [clock.tick("task_envelope_to_evidence_bundle")]
    if policy_budget.get("cancelled"):
        return _terminal_result(task, bundle, SupervisorAction.CANCEL, clock, replay_evidence)
    if policy_budget.get("orphaned"):
        return _terminal_result(task, bundle, SupervisorAction.ORPHAN, clock, replay_evidence)
    if policy_budget.get("timeout"):
        return _terminal_result(task, bundle, SupervisorAction.TIMEOUT, clock, replay_evidence)
    if policy_budget.get("fallback"):
        return _terminal_result(task, bundle, SupervisorAction.FALLBACK, clock, replay_evidence)
    attempt_budget = _AttemptBudget(max_steps)
    # A complete pass needs three proposal emissions plus independent
    # verification and a supervisor stop.  Insufficient budget fails honestly
    # before specialist or tool work begins.  A bounded critique is still a
    # real attempt and is therefore admitted or denied through the same budget.
    if max_steps < 5:
        critique_ok = _attempt_critique(
            max_critiques=max_critiques, attempt_budget=attempt_budget,
            proposals=[], verifier_results=[], clock=clock,
            replay_evidence=replay_evidence,
        )
        if critique_ok and force_second_critique:
            _attempt_critique(
                max_critiques=max_critiques, attempt_budget=attempt_budget,
                proposals=[], verifier_results=[], clock=clock,
                replay_evidence=replay_evidence,
            )
        return _complete_result(
            task, bundle, [], [], [], [], SupervisorAction.ABSTAIN,
            clock=clock, replay_evidence=replay_evidence,
        )

    adapter = brain or DeterministicMockBrain()
    emitted: list[Proposal] = []
    rejected: list[Proposal] = []
    admitted: list[Proposal] = []
    admitted_ids: set[str] = set()
    scenario_id, scenario_version = _scenario_identity(scenario)
    # P-A, P-B, P-A replayed with precisely the same canonical input.
    slots: Iterable[tuple[str, int]] = (("specialist_a", 0), ("specialist_b", 1), ("specialist_a", 0))
    for role, slot in slots:
        reasoning = adapter.reason(
            scenario=scenario, task_id=task_id, stage=stage, role=role, slot=slot,
            evidence_bundle=bundle, profile_id=arm.role,
        )
        if not isinstance(reasoning, dict):
            raise LoopPolicyDenied("brain proposal seed is malformed")
        reasoning = {key: value for key, value in reasoning.items() if key not in _BRAIN_AUTHORITY_FIELDS}
        proposal = _proposal_from_reasoning(task, reasoning)
        if inject_illegal_tool and not emitted:
            proposal.tool_requests[0]["tool"] = "illegal_tool"
        emitted.append(proposal)
        scenario_input_digest = _digest({
            "scenario_id": scenario_id,
            "scenario_version": scenario_version,
            "task_id": task_id,
            "stage": stage,
            "role": role,
            "profile_id": arm.role,
            "slot": slot,
        })
        replay_evidence.append({
            **clock.tick("proposal_emitted"),
            "scenario_id": scenario_id,
            "scenario_version": scenario_version,
            "input_digest": scenario_input_digest,
            "proposal_id": proposal.proposal_id,
        })
        try:
            _validate_admission(task, proposal)
        except LoopPolicyDenied:
            if inject_illegal_tool:
                raise
            rejected.append(proposal)
            continue
        if proposal.proposal_id not in admitted_ids:
            admitted_ids.add(proposal.proposal_id)
            admitted.append(proposal)
    if inject_invalid_proposal:
        invalid = _rejection_placeholder(task)
        emitted.append(invalid)
        try:
            _validate_admission(task, invalid)
        except LoopPolicyDenied:
            rejected.append(invalid)

    considered = [proposal.proposal_id for proposal in admitted]
    if inject_unknown_proposal_id is not None and inject_unknown_proposal_id not in admitted_ids:
        raise LoopPolicyDenied("unknown proposal id cannot enter the supervisor decision set")
    before_verification = {proposal.proposal_id: _digest(proposal.__dict__) for proposal in emitted}
    verifier_results: list[VerifierResult] = []
    admitted_observations: list[Observation] = []
    for proposal in admitted:
        raw_observations: list[Any] = _default_tool_call(task, proposal)
        if inject_malformed_observation:
            raw_observations = [{"not": "an observation"}]
        observations = [_observation_from_raw(item) for item in raw_observations]
        admitted_observations.extend(observations)
        raw_verifier: Any = _default_verifier(proposal, [asdict(item) for item in observations])
        if inject_malformed_verifier:
            raw_verifier = {"not": "a verifier result"}
        verifier_results.append(_verifier_from_raw(raw_verifier))
        replay_evidence.append({
            **clock.tick("independent_verifier_delivered_to_supervisor"),
            "proposal_id": proposal.proposal_id,
            "verifier_result_id": verifier_results[-1].verifier_result_id,
        })

    critique_ok = _attempt_critique(
        max_critiques=max_critiques, attempt_budget=attempt_budget,
        proposals=admitted, verifier_results=verifier_results, clock=clock,
        replay_evidence=replay_evidence,
    )
    safe_action = SupervisorAction.STOP if critique_ok else SupervisorAction.ABSTAIN
    if critique_ok and force_second_critique:
        if not _attempt_critique(
            max_critiques=max_critiques, attempt_budget=attempt_budget,
            proposals=admitted, verifier_results=verifier_results, clock=clock,
            replay_evidence=replay_evidence,
        ):
            safe_action = SupervisorAction.ABSTAIN

    lineage_digest = _proposal_lineage_digest(task, admitted)
    evidence_digest = _evidence_digest(admitted_observations)
    base_repair_candidate_id = admitted[0].proposal_id if admitted else "proposal:none"
    if critique_ok:
        for attempt in range(force_repairs):
            # This control gives each later repair request a fresh display id.
            # The allowance deliberately never reads that id; lineage is content-bound.
            repair_candidate_id = base_repair_candidate_id
            if rename_proposal_between_repairs and attempt:
                repair_candidate_id = f"{base_repair_candidate_id}:renamed:{attempt}"
            if not _attempt_repair(
                max_repairs=max_repairs, attempt_budget=attempt_budget,
                lineage_digest=lineage_digest, evidence_digest=evidence_digest,
                repair_candidate_id=repair_candidate_id,
                clock=clock, replay_evidence=replay_evidence,
            ):
                safe_action = SupervisorAction.ABSTAIN
                break
            if new_evidence and attempt == 0 and attempt + 1 < force_repairs:
                observation = _new_evidence_observation(task, lineage_digest, evidence_digest)
                admitted_observations.append(observation)
                next_evidence_digest = _evidence_digest(admitted_observations)
                if next_evidence_digest != evidence_digest:
                    _ledger_event(
                        clock, replay_evidence, "evidence_epoch_opened",
                        proposal_lineage=lineage_digest,
                        prior_evidence_digest=evidence_digest,
                        evidence_digest=next_evidence_digest,
                        observation_id=observation.observation_id,
                    )
                    evidence_digest = next_evidence_digest
    return _complete_result(
        task, bundle, emitted, rejected, verifier_results, considered, safe_action,
        clock=clock, replay_evidence=replay_evidence,
        before_verification=before_verification,
    )


def _terminal_result(
    task: TaskEnvelope, bundle: EvidenceBundle, action: SupervisorAction, clock: _LogicalClock,
    replay_evidence: list[dict[str, Any]],
) -> DeterministicLoopResult:
    return _complete_result(task, bundle, [], [], [], [], action, clock, replay_evidence)


def _complete_result(
    task: TaskEnvelope,
    bundle: EvidenceBundle,
    proposals: list[Proposal],
    rejected: list[Proposal],
    verifier_results: list[VerifierResult],
    considered: list[str],
    action: SupervisorAction,
    clock: _LogicalClock,
    replay_evidence: list[dict[str, Any]],
    before_verification: dict[str, str] | None = None,
) -> DeterministicLoopResult:
    replay_evidence.append(clock.tick("supervisor_stop"))
    verifier_ids = [item.verifier_result_id for item in verifier_results]
    primary = next((item for item in proposals if item.proposal_id in considered), None)
    decision = AgentDecision(
        decision_id=f"decision:{_digest({'task_id': task.task_id, 'considered': considered, 'action': action.value})}",
        study_digest=task.study_digest, stage=task.stage, packet_id=bundle.bundle_id,
        agent_name="deterministic_supervisor", decision="continue_local",
        selected_action=action.value, evidence_ids=[eid for item in verifier_results for eid in item.evidence_ids],
        verifier_result_ids=verifier_ids,
        evidence_refs=[eid for item in verifier_results for eid in item.evidence_ids],
        observed_gap="none", hypothesis=primary.hypothesis if primary else "none",
        alternatives_considered=[item.proposed_action for item in proposals if item.proposal_id in considered],
        confidence=0.0, uncertainty="deterministic supervisor stop", expected_generalization_benefit="none",
        leakage_assessment="none", fold_safety_confirmed=True,
        proposal_id=primary.proposal_id if primary else None,
        proposal_ids_considered=list(considered),
        experiment_plan=primary.expected_observation if primary else "",
        stop_condition=primary.stop_condition if primary else action.value,
    )
    critique_rounds = _ledger_count(replay_evidence, "critic_invoked", "critique_invoked")
    repairs = _ledger_count(replay_evidence, "repair_admitted")
    payload = _canonical_result_payload(
        decision, proposals, rejected, verifier_results, replay_evidence,
    )
    # The content is canonicalised by the shared §5.1 helper before it is
    # reduced to a replay digest by that same contract module.
    canonical_content = _canonical_json(payload)
    return DeterministicLoopResult(
        decision=decision, proposals=proposals, rejected=rejected, verifier_results=verifier_results,
        proposal_digests_before_verification=before_verification or {}, critique_rounds=critique_rounds,
        repairs=repairs, canonical_digest=_digest({"canonical_content": canonical_content}), logical_clock=clock.value,
        replay_evidence=replay_evidence,
    )


def run_agent_loop(
    task: TaskEnvelope,
    evidence_bundle: Any,
    brain: Any,
    tool_runner: Callable[[TaskEnvelope, Proposal], list[dict[str, Any]]] | None = None,
    verifier: Callable[[Proposal, list[dict[str, Any]]], dict[str, Any]] | None = None,
) -> AgentDecision:
    """Legacy §8.1 entry point retained for existing callers."""
    reasoning = brain.reason(max_tokens=1024, task=task, evidence_bundle=evidence_bundle)
    if not isinstance(reasoning, dict):
        raise TypeError("brain.reason must return a dictionary")

    # The legacy contract has stable, task-derived ids and intentionally does
    # not participate in the V-3 scenario supervisor semantics.
    proposal = Proposal(
        proposal_id=f"proposal:{task.task_id}", study_digest=task.study_digest, stage=task.stage,
        parent_decision_id=task.parent_decision_id, schema_version=task.schema_version,
        hypothesis=str(reasoning.get("hypothesis", "")), rationale_claims=list(reasoning.get("rationale_claims", [])),
        proposed_action=str(reasoning.get("proposed_action", "abstain")), tool_requests=list(reasoning.get("tool_requests", [])),
        expected_observation=str(reasoning.get("expected_observation", "")), falsification_test=str(reasoning.get("falsification_test", "")),
        estimated_cost=str(reasoning.get("estimated_cost", "")), risk_flags=list(reasoning.get("risk_flags", [])),
        stop_condition=str(reasoning.get("stop_condition", "")), confidence=reasoning.get("confidence", 0.0),
    )
    _validate_proposal_schema(proposal)
    observations = (tool_runner or _legacy_default_tool_call)(task, proposal)
    verifier_result = (verifier or _default_verifier)(proposal, observations)
    evidence_refs = [str(observation["evidence_id"]) for observation in observations if "evidence_id" in observation]
    return AgentDecision(
        decision_id=f"decision:{task.task_id}", packet_id=str(getattr(evidence_bundle, "bundle_id", "evidence-bundle")),
        agent_name="agent_loop", stage=task.stage,
        decision="continue_local" if verifier_result.get("verdict") == "pass" else "no_change_needed",
        evidence_refs=evidence_refs, observed_gap="none", hypothesis=proposal.hypothesis,
        alternatives_considered=[proposal.proposed_action], confidence=float(proposal.confidence)
        if isinstance(proposal.confidence, (int, float)) else 0.0, uncertainty="",
        expected_generalization_benefit="none", leakage_assessment="none", fold_safety_confirmed=True,
        proposal_id=proposal.proposal_id, experiment_plan=proposal.expected_observation,
        stop_condition=proposal.stop_condition,
    )
