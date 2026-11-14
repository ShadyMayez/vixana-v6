#!/usr/bin/env python3
"""Attack on V-1 — build Observation, VerifierResult, AgentProfile, AgentDecision to §5.1.

WRITTEN AND COMMITTED RED, BEFORE IMPLEMENTATION. At the commit that introduces
this file V-B..V-I are EXPECTED TO FAIL.

WHY THIS EXISTS SEPARATELY FROM docs/agent_contract_conformance_attack.py.
That instrument answers "does the registry match reality". This one answers "did
V-1 build the contracts". They must fail DIFFERENTLY, so this file DERIVES the
spec independently and NEVER reads the other's AUTHORITATIVE map or its
EXPECTED_MISSING counts. Two instruments sharing a lookup table share a failure
mode, and the whole point of a cross-check is that it fails differently.

    The two derivations are EXPECTED TO AGREE at a residual gap of 14.
    DISAGREEMENT IS A FINDING ABOUT THE INSTRUMENTS, NOT ABOUT THE PACKAGE.

BEFORE implementation the two deliberately DISAGREE, and the disagreement is
explainable rather than accidental: the conformance attack reads 59 because it
finds AgentProfile and VerifierResult in agent_kernel.py, where they exist today.
This file reads 62 because it requires them in context_packet.py, where the
ruling says they must land. Same spec, different premise about the authoritative
module. AFTER implementation both must read 14. That convergence is designed --
if they converge on any other number, or fail to converge, the instruments are
the finding.

THE OWNER-RULED SHAPE OF V-1 (2026-08-12), which this file encodes:
  * Observation, VerifierResult and AgentProfile land in context_packet.py,
    beside TaskEnvelope and Proposal. NOT in agent_kernel.py, which V-1 marks
    superseded -- building to a module one package after deprecating it is how
    the divergence started.
  * AgentDecision gets 9 of its 10 missing fields. `proposal_ids_considered`
    is DELIBERATELY NOT BUILT: the spec wants references and no Proposal ids are
    minted on that path, so implementing it would produce a green registry over
    an obligation that is not met. T-043 closes at 9 of 10.
  * `alternatives_considered` STAYS, carrying its free text. It is not a rename.
  * agent_kernel.AgentDecision is OUT OF SCOPE and must not change.

THE GATE IS 59 -> 14 BY DERIVATION, NOT BY COUNT. If it comes back 13, something
discharged that should not have.

REACHABILITY IS CHECKED, NOT ASSUMED (step 7a). A registry entry discharging is a
claim that a field EXISTS; that is not a claim that anything reaches it. Every
new field is constructed through its real constructor and read back.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v1_agent_contracts_attack.py
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent          # rule: address the tree we run in
DOC = REPO / "docs" / "legacy" / "root-material" / "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"
CONTEXT_PACKET = REPO / "backend/brain/v5/context_packet.py"
AGENT_KERNEL = REPO / "backend/brain/v5/agent_kernel.py"
BASE_AGENT = REPO / "backend/brain/v5/base_agent.py"
STAGE1 = REPO / "backend/brain/v5/stage1_data_council.py"

sys.path.insert(0, str(REPO))

TARGETS = ("Observation", "VerifierResult", "AgentProfile", "AgentDecision")

# The one field V-1 must NOT build, by ruling. Asserting an ABSENCE is unusual for
# an attack; it is the honest encoding of the ruling, because building it would be
# false conformance.
WITHHELD = ("AgentDecision", "proposal_ids_considered")

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(label: str) -> None:
    ok.append(label)


def F(label: str, detail: str) -> None:
    bad.append(f"{label}: {detail}")


def NI(label: str, detail: str) -> None:
    ni.append(f"{label}: {detail}")


def spec_fields() -> dict[str, list[str]]:
    """Derive §5.1's field sets from the plan at check time. Never transcribed (0ai)."""
    text = DOC.read_text(encoding="utf-8")
    section = text.split("### 5.1 Required kernel contracts")[1].split("### 5.2")[0]
    out: dict[str, list[str]] = {}
    for match in re.finditer(r"#### `(\w+)`\s*\n+\s*```yaml\n(.*?)```", section, re.S):
        out[match.group(1)] = [
            line.split(":")[0].strip()
            for line in match.group(2).strip().splitlines()
            if line.strip() and ":" in line and not line.strip().startswith("#")
            and line.split(":")[0].strip() != "envelope_exempt"      # a directive, not a field
        ]
    return out


def class_fields(path: Path, name: str) -> set[str] | None:
    """None means the class is absent from THIS module -- distinct from 'no fields'."""
    if not path.exists():
        return None
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ClassDef) and node.name == name:
            return {
                stmt.target.id for stmt in node.body
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
            }
    return None


SPEC = spec_fields()

# ── V-A CONTROL ───────────────────────────────────────────────────────────────
if not SPEC:
    F("V-A CONTROL §5.1 NOT PARSED",
      "no contracts extracted; every check below would pass or fail for the wrong reason")
elif not all(t in SPEC for t in TARGETS):
    F("V-A CONTROL TARGET MISSING FROM SPEC",
      f"expected all of {TARGETS}, parsed {sorted(SPEC)}")
else:
    P(f"V-A CONTROL §5.1 parsed: {len(SPEC)} contracts; "
      + ", ".join(f"{t}={len(SPEC[t])}" for t in TARGETS))

# ── V-B/V-C/V-D — the three that land in context_packet.py ────────────────────
for label, contract in (("V-B", "Observation"), ("V-C", "VerifierResult"), ("V-D", "AgentProfile")):
    if contract not in SPEC:
        NI(f"{label} {contract} NOT EXERCISED", "contract absent from the parsed spec")
        continue
    built = class_fields(CONTEXT_PACKET, contract)
    if built is None:
        F(f"{label} {contract} ABSENT from context_packet.py",
          f"§5.1 specifies {len(SPEC[contract])} fields; the class does not exist in the "
          f"authoritative module. (agent_kernel.py is superseded and is not where this lands.)")
        continue
    missing = [f for f in SPEC[contract] if f not in built]
    if missing:
        F(f"{label} {contract} INCOMPLETE", f"missing {len(missing)}/{len(SPEC[contract])}: {missing}")
    else:
        P(f"{label} {contract} complete: {len(SPEC[contract])}/{len(SPEC[contract])} fields "
          f"in context_packet.py")

# ── V-E — AgentDecision: 9 of 10, and the tenth must NOT be there ─────────────
_ad_spec = SPEC.get("AgentDecision")
_ad_built = class_fields(CONTEXT_PACKET, "AgentDecision")
if _ad_spec is None or _ad_built is None:
    NI("V-E NOT EXERCISED", "AgentDecision absent from the spec or from context_packet.py")
else:
    withheld_field = WITHHELD[1]
    expected_present = [f for f in _ad_spec if f != withheld_field]
    still_missing = [f for f in expected_present if f not in _ad_built]
    problems = []
    if still_missing:
        problems.append(f"missing {len(still_missing)}: {still_missing}")
    if withheld_field in _ad_built:
        problems.append(
            f"`{withheld_field}` IS PRESENT and must not be. The spec wants references and no "
            f"Proposal ids are minted on that path, so building it produces a green registry over "
            f"an obligation that is not met. T-043 closes at 9 of 10, by ruling.")
    if "alternatives_considered" not in _ad_built:
        problems.append(
            "`alternatives_considered` was REMOVED. It is not a rename of "
            "`proposal_ids_considered` -- one carries free text, the other carries ids.")
    if problems:
        F("V-E AgentDecision", " | ".join(problems))
    else:
        P(f"V-E AgentDecision: {len(expected_present)}/{len(_ad_spec)} specified fields present, "
          f"`{withheld_field}` correctly withheld, `alternatives_considered` retained")

# ── V-F REGRESSION — stage1's two reads must survive byte-identical ───────────
_READS = ("experiment_plan", "evidence_refs")
if not (BASE_AGENT.exists() and STAGE1.exists()):
    NI("V-F NOT EXERCISED", "base_agent.py or stage1_data_council.py absent")
else:
    stage1_src = STAGE1.read_text(encoding="utf-8")
    lost = [
        field for field in _READS
        if f"_sherlock_decision.{field}" not in stage1_src
    ]
    if lost:
        F("V-F STAGE1 READ SITE LOST",
          f"{lost} no longer read from `_sherlock_decision`. These are the ONLY production reads "
          f"of an AgentDecision; base_agent.py:323 is the only producer. Renaming a field out from "
          f"under them is the one way V-1 can break production.")
    else:
        P(f"V-F stage1's production reads intact: {list(_READS)}")

# ── V-G REACHABILITY (step 7a) — built fields must be REACHED, not just declared
try:
    import importlib

    module = importlib.import_module("backend.brain.v5.context_packet")
    unreached: list[str] = []
    checked = 0
    for contract in TARGETS:
        cls = getattr(module, contract, None)
        if cls is None:
            unreached.append(f"{contract}: class not importable")
            continue
        for field in SPEC.get(contract, []):
            if contract == WITHHELD[0] and field == WITHHELD[1]:
                continue
            sentinel = f"__v1_probe_{field}__"
            try:
                instance = cls(**{field: sentinel})
            except TypeError:
                unreached.append(f"{contract}.{field}: not accepted by the constructor")
                continue
            if getattr(instance, field, None) != sentinel:
                unreached.append(f"{contract}.{field}: constructed value did not survive")
            checked += 1
    if unreached:
        F("V-G REACHABILITY", f"{len(unreached)} field(s) declared but not reached: {unreached[:10]}"
                              f"{' ...' if len(unreached) > 10 else ''}")
    elif checked == 0:
        F("V-G REACHABILITY VACUOUS", "zero fields were exercised; the check proves nothing")
    else:
        P(f"V-G reachability: {checked} fields constructed and read back through the real constructor")
except Exception as exc:  # noqa: BLE001 - an import failure is a result, not a crash
    F("V-G REACHABILITY NOT ESTABLISHED", f"{type(exc).__name__}: {exc}")

# ── V-H — the residual gap is 14, derived here independently ─────────────────
_AUTH = {
    "AgentProfile": CONTEXT_PACKET, "EvidenceBundle": AGENT_KERNEL,
    "VerifierResult": CONTEXT_PACKET, "AgentDecision": CONTEXT_PACKET,
    "TaskEnvelope": CONTEXT_PACKET, "Proposal": CONTEXT_PACKET,
    "Observation": CONTEXT_PACKET,
}
if not SPEC:
    NI("V-H NOT EXERCISED", "spec did not parse")
else:
    residual: dict[str, list[str]] = {}
    for contract, fields in SPEC.items():
        built = class_fields(_AUTH.get(contract, CONTEXT_PACKET), contract) or set()
        gap = [f for f in fields if f not in built]
        if gap:
            residual[contract] = gap
    total = sum(len(v) for v in residual.values())
    expected_residual = {"EvidenceBundle": 13, "AgentDecision": 1}
    shape = {c: len(v) for c, v in sorted(residual.items())}
    if total != 14:
        F("V-H RESIDUAL GAP IS NOT 14",
          f"derived {total}, shape {shape}. Expected exactly EvidenceBundle 13 + AgentDecision 1 "
          f"(`proposal_ids_considered`). A residual of 13 means the withheld field was built.")
    elif shape != expected_residual:
        F("V-H RESIDUAL GAP HAS THE WRONG SHAPE",
          f"total is 14 but the composition is {shape}, expected {expected_residual}")
    else:
        P("V-H residual gap = 14, derived independently: EvidenceBundle 13 + AgentDecision 1")

# ── V-I — agent_kernel.py is marked superseded and is otherwise UNTOUCHED ─────
if not AGENT_KERNEL.exists():
    NI("V-I NOT EXERCISED", "agent_kernel.py absent")
else:
    kernel_src = AGENT_KERNEL.read_text(encoding="utf-8")
    kernel_doc = ast.get_docstring(ast.parse(kernel_src)) or ""
    problems = []
    if "supersede" not in kernel_doc.lower():
        problems.append("module docstring does not mark it superseded")
    if "context_packet" not in kernel_doc:
        problems.append("module docstring does not name the authoritative module")
    kernel_decision = class_fields(AGENT_KERNEL, "AgentDecision") or set()
    # MAINTAINED COMMITMENT (0k) — snapshot of the CLASS as it stands before V-1,
    # read from agent_kernel.py at authoring time. My first version of this set
    # was transcribed from the CONSTRUCTION SITE's kwargs at agent_kernel.py:132,
    # which passes 7 of the 8 fields; `validation_error` has a default and is not
    # passed. That produced a FAILED that was about my reader, not the code --
    # a false red, which is as much a defect as a false green. Derived now.
    expected_kernel = {"action", "claims", "falsification_test", "is_valid",
                       "raw_payload", "stop_condition", "uncertainty", "validation_error"}
    if kernel_decision != expected_kernel:
        problems.append(
            f"agent_kernel.AgentDecision CHANGED: {sorted(kernel_decision ^ expected_kernel)}. "
            f"It is out of scope for V-1; conforming it would make two live classes of the same "
            f"name both look authoritative.")
    if problems:
        F("V-I agent_kernel.py", " | ".join(problems))
    else:
        P("V-I agent_kernel.py marked superseded, names context_packet, its AgentDecision unchanged")

# ── V-J DISCRIMINATION — the instrument can distinguish built from unbuilt ────
_probe = class_fields(CONTEXT_PACKET, "TaskEnvelope")
if _probe is None:
    F("V-J DISCRIMINATION BROKEN",
      "TaskEnvelope is absent from context_packet.py, so class_fields() cannot see a class that "
      "is known to exist. Every FAILED above may be an artefact of the reader, not the code.")
elif not _probe:
    F("V-J DISCRIMINATION BROKEN", "TaskEnvelope parsed with zero fields; the reader is broken")
else:
    _te_spec = SPEC.get("TaskEnvelope", [])
    _te_missing = [f for f in _te_spec if f not in _probe]
    if _te_missing:
        F("V-J DISCRIMINATION BROKEN",
          f"TaskEnvelope is a KNOWN-COMPLETE contract (discharged at 2597566) yet reads as missing "
          f"{_te_missing}. The reader disagrees with established fact.")
    else:
        P(f"V-J discrimination: the reader sees TaskEnvelope complete ({len(_probe)} fields), "
          f"so a FAILED above is about the code, not the reader")

# ── report ───────────────────────────────────────────────────────────────────
print("=" * 78)
print("V-1 AGENT CONTRACTS ATTACK")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
total_checks = len(ok) + len(bad) + len(ni)
print("-" * 78)
print(f"  {total_checks} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if (bad or ni) == [] else 1)
