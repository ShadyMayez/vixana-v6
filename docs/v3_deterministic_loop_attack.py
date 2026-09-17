#!/usr/bin/env python3
"""V-3 attack — one complete, deterministic, zero-generative agent loop.

WRITTEN AND COMMITTED RED, BEFORE IMPLEMENTATION.

    TaskEnvelope -> EvidenceBundle -> Proposal -> policy validation
      -> deterministic tool execution -> Observation -> independent VerifierResult
      -> supervisor AgentDecision -> stop

⛔ THE OPERATIONAL DEFINITION OF `proposal_ids_considered`, RECORDED BEFORE
IMPLEMENTATION so it cannot be back-fitted to whatever the loop happens to emit:

    the ORDERED, FIRST-SEEN, UNIQUE ids of VALID proposals ADMITTED to the
    supervisor's decision set.

Four consequences, each checked below: a byte-identical duplicate contributes no
second entry (W-F); an invalid proposal rejected before consideration never
appears (W-H); an unknown or invented id is refused (W-G); and order is
emission order, not sorted order (W-E).

⛔ WHY THE MOCK HAD TO CHANGE. `DeterministicMockBrain.reason(**kwargs)` ignored
its kwargs and returned one hardcoded dict. A loop driven by it yields either one
proposal, or N byte-identical proposals that dedup collapses to one -- so
`proposal_ids_considered` would be a singleton either way and T-048 would close
on a vacuous field. That is the balanced_accuracy=0.5 shape again: an assertion
satisfiable without the mechanism being exercised. The mock is therefore
SCENARIO-CAPABLE, with the no-scenario path frozen byte-for-byte for its nine
existing importers (W-C).

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v3_deterministic_loop_attack.py
"""
from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# Frozen at authoring time from the CURRENT mock, before any V-3 edit. The
# no-scenario response must remain byte-identical for the nine importers.
FROZEN_NO_SCENARIO_DIGEST = "5da8383d6779baa9"

# The emission the scenario must drive. P-A twice, byte-identical.
SCENARIO = "v3_multi_proposal"
EXPECTED_CONSIDERED = 2          # P-A, P-B -- the duplicate adds nothing

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(label: str) -> None:
    ok.append(label)


def F(label: str, detail: str) -> None:
    bad.append(f"{label}: {detail}")


def NI(label: str, detail: str) -> None:
    ni.append(f"{label}: {detail}")


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()[:16]


import importlib

CP = importlib.import_module("backend.brain.v5.context_packet")
MB = importlib.import_module("backend.brain.v5.mock_brain")
try:
    LOOP = importlib.import_module("backend.brain.v5.agent_loop")
except Exception:  # noqa: BLE001
    LOOP = None

_run = getattr(LOOP, "run_deterministic_loop", None) if LOOP else None
_Action = getattr(LOOP, "SupervisorAction", None) if LOOP else None
_LoopDenied = getattr(LOOP, "LoopPolicyDenied", None) if LOOP else None


def _drive(**kw):
    """Run the V-3 loop through its real entry point, or return None."""
    if _run is None:
        return None
    params = dict(scenario=SCENARIO, task_id="tk_v3", stage="stage1", study_digest="sd_v3")
    params.update(kw)
    return _run(**params)


# ── W-A CONTROL — the loop runs end to end and yields a decision ────────────
_result = None
if _run is None:
    F("W-A CONTROL", "agent_loop.run_deterministic_loop is absent; the loop cannot be exercised "
                     "at all and every check below would be vacuous")
else:
    try:
        _result = _drive()
        decision = getattr(_result, "decision", _result)
        if decision is None or not isinstance(decision, CP.AgentDecision):
            F("W-A CONTROL", f"the loop did not produce an AgentDecision (got {type(decision).__name__})")
        else:
            P("W-A CONTROL the loop runs end to end and produces an AgentDecision")
    except Exception as exc:  # noqa: BLE001
        F("W-A CONTROL RAISED", f"{type(exc).__name__}: {exc}")

# ── W-B — ZERO generative invocation on the loop path ──────────────────────
_LOOP_PY = REPO / "backend/brain/v5/agent_loop.py"
if not _LOOP_PY.exists():
    NI("W-B NOT EXERCISED", "agent_loop.py absent")
else:
    src = _LOOP_PY.read_text(encoding="utf-8")
    banned = [n for n in ("ollama", "OllamaBrain", "requests.post", "httpx", "openai")
              if n in src]
    if banned:
        F("W-B GENERATIVE PATH PRESENT",
          f"agent_loop.py references {banned}. V-3 is zero-generative: the permanent mock is the "
          f"only brain, and no local model, protected partition or accuracy experiment belongs here.")
    else:
        P("W-B zero-generative: no model client referenced on the loop path")

# ── W-C — the no-scenario mock is byte-identical for its nine importers ────
try:
    legacy = MB.DeterministicMockBrain().reason(max_tokens=1024)
    got = _digest(legacy)
    if got != FROZEN_NO_SCENARIO_DIGEST:
        F("W-C MOCK COMPATIBILITY BROKEN",
          f"the no-scenario response digest is {got}, frozen at {FROZEN_NO_SCENARIO_DIGEST}. Nine "
          f"test files import this mock as a brain.reason stand-in; the default must not move.")
    else:
        P(f"W-C no-scenario mock response byte-identical ({got})")
except Exception as exc:  # noqa: BLE001
    F("W-C MOCK RAISED", f"{type(exc).__name__}: {exc}")

# ── W-D — scenario determinism, and NOT keyed on task_id alone ─────────────
_brain = MB.DeterministicMockBrain()


def _reason(**kw):
    params = dict(scenario=SCENARIO, task_id="tk_v3", stage="stage1",
                  role="specialist_a", slot=0)
    params.update(kw)
    return _brain.reason(**params)


try:
    a1, a2 = _reason(), _reason()
    same_task_other_role = _reason(role="specialist_b")
    other_slot = _reason(slot=1)
    issues = []
    if _digest(a1) != _digest(a2):
        issues.append("identical inputs produced different output")
    if _digest(same_task_other_role) == _digest(a1):
        issues.append("changing ROLE did not change the proposal: identical task_ids across roles "
                      "must still produce role-appropriate distinct proposals, so the derivation "
                      "cannot be keyed on task_id alone")
    if _digest(other_slot) == _digest(a1):
        issues.append("changing the proposal SLOT did not change the proposal")
    if issues:
        F("W-D SCENARIO DETERMINISM", " | ".join(issues))
    else:
        P("W-D scenario output is deterministic and varies with role and slot, not task_id alone")
except TypeError as exc:
    F("W-D NO SCENARIO INTERFACE", f"the mock does not accept scenario/role/slot: {exc}")
except Exception as exc:  # noqa: BLE001
    F("W-D RAISED", f"{type(exc).__name__}: {exc}")

# ── W-E — proposal_ids_considered is ordered first-seen unique VALID ids ───
if _result is None:
    NI("W-E NOT EXERCISED", "no loop result")
else:
    try:
        decision = getattr(_result, "decision", _result)
        considered = list(getattr(decision, "proposal_ids_considered", []) or [])
        emitted = [p.proposal_id for p in (getattr(_result, "proposals", []) or [])]
        issues = []
        if len(considered) != EXPECTED_CONSIDERED:
            issues.append(f"expected {EXPECTED_CONSIDERED} considered ids from the "
                          f"P-A/P-B/P-A-duplicate emission, got {len(considered)}: {considered}")
        if len(set(considered)) != len(considered):
            issues.append("the field contains duplicates; it must be first-seen UNIQUE")
        if considered and emitted and considered != [i for i in dict.fromkeys(emitted)
                                                     if i in considered]:
            issues.append(f"order is not emission order: considered={considered} emitted={emitted}")
        if any(not str(i).strip() for i in considered):
            issues.append("an empty proposal id was admitted")
        if issues:
            F("W-E CONSIDERED SET", " | ".join(issues))
        else:
            P(f"W-E proposal_ids_considered = ordered first-seen unique valid ids {considered}")
    except Exception as exc:  # noqa: BLE001
        F("W-E RAISED", f"{type(exc).__name__}: {exc}")

# ── W-F — the byte-identical duplicate has the same id and adds nothing ───
if _result is None:
    NI("W-F NOT EXERCISED", "no loop result")
else:
    try:
        proposals = list(getattr(_result, "proposals", []) or [])
        if len(proposals) < 3:
            F("W-F SCENARIO NOT DRIVEN",
              f"the scenario emitted {len(proposals)} proposals; V-3 requires the emission order "
              f"P-A, P-B, P-A-duplicate so that dedup has something real to collapse")
        else:
            first, dup = proposals[0], proposals[2]
            issues = []
            if _digest(first.__dict__) != _digest(dup.__dict__):
                issues.append("the repeated proposal is not byte-identical to the first")
            if first.proposal_id != dup.proposal_id:
                issues.append(f"the duplicate has a different id ({first.proposal_id} vs "
                              f"{dup.proposal_id}); ids must be content-derived")
            decision = getattr(_result, "decision", _result)
            if len(getattr(decision, "proposal_ids_considered", []) or []) != EXPECTED_CONSIDERED:
                issues.append("the duplicate created a third considered id")
            if issues:
                F("W-F DUPLICATE HANDLING", " | ".join(issues))
            else:
                P("W-F byte-identical duplicate shares its content-derived id and adds no entry")
    except Exception as exc:  # noqa: BLE001
        F("W-F RAISED", f"{type(exc).__name__}: {exc}")

# ── W-G — unknown / invented proposal ids are REJECTED ────────────────────
if _run is None or _LoopDenied is None:
    NI("W-G NOT EXERCISED", "no loop entry point or no LoopPolicyDenied")
else:
    try:
        _drive(inject_unknown_proposal_id="pr_does_not_exist")
        F("W-G UNKNOWN ID ACCEPTED",
          "an id naming no admitted proposal was accepted. proposal_ids_considered must be DERIVED "
          "from the proposals actually considered, never copied from mock output or fabricated.")
    except _LoopDenied:
        P("W-G an unknown proposal id is refused")
    except TypeError as exc:
        F("W-G NO INJECTION INTERFACE", f"cannot drive the unknown-id path: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("W-G WRONG ERROR", f"{type(exc).__name__}: {exc}")

# ── W-H — a proposal rejected BEFORE consideration never appears ──────────
if _run is None:
    NI("W-H NOT EXERCISED", "no loop entry point")
else:
    try:
        r = _drive(inject_invalid_proposal=True)
        decision = getattr(r, "decision", r)
        considered = list(getattr(decision, "proposal_ids_considered", []) or [])
        rejected = [p for p in (getattr(r, "rejected", []) or [])]
        if not rejected:
            F("W-H INVALID PROPOSAL NOT REJECTED",
              "an invalid proposal was not rejected before supervisor consideration")
        elif any(str(getattr(p, "proposal_id", p)) in considered for p in rejected):
            F("W-H REJECTED PROPOSAL CONSIDERED",
              f"a proposal rejected before consideration appears in {considered}")
        else:
            P(f"W-H invalid proposals rejected before consideration and absent from the field "
              f"({len(rejected)} rejected)")
    except TypeError as exc:
        F("W-H NO INJECTION INTERFACE", f"cannot drive the invalid-proposal path: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("W-H RAISED", f"{type(exc).__name__}: {exc}")

# ── W-I — the verifier routes to the SUPERVISOR and does not mutate ───────
if _result is None:
    NI("W-I NOT EXERCISED", "no loop result")
else:
    try:
        decision = getattr(_result, "decision", _result)
        refs = list(getattr(decision, "verifier_result_ids", []) or [])
        results = list(getattr(_result, "verifier_results", []) or [])
        issues = []
        if not refs:
            issues.append("the decision references no verifier result")
        if any(not isinstance(r, str) for r in refs):
            issues.append("verifier_result_ids embeds results instead of referencing them; §5.1 "
                          "requires references because an agent carrying its own verification "
                          "could filter, reorder or summarise it")
        pre = getattr(_result, "proposal_digests_before_verification", None)
        if pre is not None:
            now = {p.proposal_id: _digest(p.__dict__) for p in (getattr(_result, "proposals", []) or [])}
            if pre != now:
                issues.append("the critic MUTATED a proposal it was verifying")
        if issues:
            F("W-I VERIFIER ROUTING", " | ".join(issues))
        else:
            P(f"W-I verifier results referenced by id ({len(refs)}), proposals unmutated")
    except Exception as exc:  # noqa: BLE001
        F("W-I RAISED", f"{type(exc).__name__}: {exc}")

# ── W-J — finite action enum and legal state guards ──────────────────────
if _Action is None:
    F("W-J NO ACTION VOCABULARY",
      "agent_loop.SupervisorAction is absent. god_supervisor currently uses five bare strings "
      "(accept_best, loop_s1, escalate_s3, accept, research_deeper) with no closed vocabulary.")
else:
    members = {m.value for m in _Action}
    required = {"abstain", "escalate", "fallback", "cancel", "timeout", "orphan"}
    absent = sorted(required - members)
    if absent:
        F("W-J ACTION VOCABULARY INCOMPLETE", f"missing outcomes: {absent}; present: {sorted(members)}")
    else:
        P(f"W-J finite action enum with all required outcomes ({len(members)} members)")

# ── W-K — budget exhaustion, one-critique default, one-repair limit ──────
if _run is None:
    NI("W-K NOT EXERCISED", "no loop entry point")
else:
    try:
        r = _drive(budget={"max_steps": 1})
        decision = getattr(r, "decision", r)
        action = str(getattr(decision, "selected_action", ""))
        issues = []
        if action not in ("abstain", "timeout", "fallback", "stop"):
            issues.append(f"budget exhaustion produced {action!r} instead of an honest stop")
        if int(getattr(r, "critique_rounds", 1)) != 1:
            issues.append(f"critique rounds = {getattr(r, 'critique_rounds', None)}, default is one")
        if int(getattr(r, "repairs", 0)) > 1:
            issues.append(f"{getattr(r, 'repairs', None)} repairs without materially new evidence; "
                          f"at most one is permitted")
        if issues:
            F("W-K BUDGET AND REPAIR", " | ".join(issues))
        else:
            P("W-K budget exhaustion stops honestly; one critique; at most one repair")
    except TypeError as exc:
        F("W-K NO BUDGET INTERFACE", f"cannot drive budget exhaustion: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("W-K RAISED", f"{type(exc).__name__}: {exc}")

# ── W-L — illegal tool/action denial and fail-closed on malformed input ──
if _run is None or _LoopDenied is None:
    NI("W-L NOT EXERCISED", "no loop entry point or no LoopPolicyDenied")
else:
    denied = 0
    for label, kw in (("illegal tool", {"inject_illegal_tool": True}),
                      ("malformed observation", {"inject_malformed_observation": True}),
                      ("malformed verifier result", {"inject_malformed_verifier": True})):
        try:
            _drive(**kw)
        except _LoopDenied:
            denied += 1
        except TypeError:
            pass
        except Exception:  # noqa: BLE001
            pass
    if denied < 3:
        F("W-L NOT FAIL-CLOSED",
          f"only {denied}/3 of illegal-tool, malformed-observation and malformed-verifier were "
          f"refused with LoopPolicyDenied")
    else:
        P("W-L illegal tool requests and malformed observations/verifier results fail closed")

# ── W-M — deterministic replay: identical canonical content and digests ──
if _run is None:
    NI("W-M NOT EXERCISED", "no loop entry point")
else:
    try:
        r1, r2 = _drive(), _drive()
        c1 = getattr(r1, "canonical_digest", None)
        c2 = getattr(r2, "canonical_digest", None)
        if c1 is None:
            F("W-M NO CANONICAL DIGEST", "the loop result exposes no canonical_digest to replay against")
        elif c1 != c2:
            F("W-M REPLAY DIVERGES", f"{c1} != {c2}; identical inputs must replay byte-identically")
        else:
            r3 = _drive(transport_timestamp="1999-01-01T00:00:00Z")
            c3 = getattr(r3, "canonical_digest", None)
            if c3 != c1:
                F("W-M TRANSPORT METADATA IS CANONICAL",
                  f"changing a non-canonical transport timestamp moved the digest ({c1} -> {c3})")
            else:
                P(f"W-M replay is byte-identical ({c1}); transport metadata is excluded")
    except TypeError as exc:
        F("W-M NO TRANSPORT INTERFACE", f"{exc}")
    except Exception as exc:  # noqa: BLE001
        F("W-M RAISED", f"{type(exc).__name__}: {exc}")

# ── W-N — Arm A and Arm B have executable, versioned definitions ─────────
_armA = getattr(LOOP, "ARM_A_DETERMINISTIC_POLICY", None) if LOOP else None
_armB = getattr(LOOP, "ARM_B_CONSOLIDATED_AGENT", None) if LOOP else None
if _armA is None or _armB is None:
    F("W-N CONTROL ARMS ABSENT",
      "Arm A (versioned deterministic policy) and Arm B (consolidated single-agent profile using "
      "the same typed gateway) must have executable definitions. A canned mock response alone is "
      "not Arm A. V-3 defines them; V-6 proves comparison fairness.")
else:
    missing = [n for n, a in (("Arm A", _armA), ("Arm B", _armB))
               if not getattr(a, "version", None)]
    if missing:
        F("W-N CONTROL ARMS UNVERSIONED", f"{missing} carry no version")
    else:
        P(f"W-N Arm A ({_armA.version}) and Arm B ({_armB.version}) defined and versioned")

# ── W-O — registry 1 -> 0, with T-048 genuinely exercised ───────────────
_REG = REPO / "docs/agent_contracts/agent_contract_conformance.json"
if not _REG.exists():
    NI("W-O NOT EXERCISED", "registry absent")
else:
    entries = json.loads(_REG.read_text(encoding="utf-8"))["entries"]
    still_open = [e for e in entries if str(e.get("ticket_status", "")).upper() == "OPEN"]
    field_built = "proposal_ids_considered" in {f.name for f in __import__("dataclasses").fields(CP.AgentDecision)}
    if still_open:
        F("W-O REGISTRY NOT AT 0",
          f"{len(still_open)} OPEN: {[(e['owning_ticket'], e['field']) for e in still_open]}. "
          f"T-048 closes only when the LIVE loop derives the field, never by populating it.")
    elif not field_built:
        F("W-O CLOSED WITHOUT THE FIELD",
          "the registry is at 0 but proposal_ids_considered is not on AgentDecision")
    else:
        P("W-O registry at 0: T-048 closed with the field derived by the live loop")

# ── W-P DISCRIMINATION ──────────────────────────────────────────────────
if getattr(CP, "TaskEnvelope", None) is None:
    F("W-P DISCRIMINATION BROKEN", "TaskEnvelope not importable; every FAILED above is suspect")
else:
    import dataclasses as _dc
    if len(_dc.fields(CP.TaskEnvelope)) != 13:
        F("W-P DISCRIMINATION BROKEN",
          f"TaskEnvelope is KNOWN-COMPLETE at 13 fields, reader sees {len(_dc.fields(CP.TaskEnvelope))}")
    else:
        P("W-P discrimination: a known-complete contract reads complete")

print("=" * 78)
print("V-3 DETERMINISTIC LOOP ATTACK")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok) + len(bad) + len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, "
      f"{len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
