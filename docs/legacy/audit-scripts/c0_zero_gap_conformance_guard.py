#!/usr/bin/env python3
"""POST-TRANSITION COVERAGE — designed after terminal registry closure.

Successor to `docs/agent_contract_conformance_attack.py` :: **CONTROL**, which is
SUPERSEDED BY V-3 / C0. See `docs/instrument_lifecycle_record.md`.

WHY CONTROL ENDED. It asserted the derived gap was NON-ZERO, so that
"every missing field has a registry entry" could not pass over an accidentally
empty set. That was a valid anti-vacuity precondition for the whole nonzero-gap
phase, from 87 down to 1. V-3 closed the final real gap, ending the phase by
authorisation rather than by accident.

    A RED CHECK IS NOT ITSELF SUCCESS. The successful event is the independently
    verified transition to zero; the old control is now revision-inapplicable.

WHAT CHANGED ABOUT THE REGISTRY'S JOB. It is now a SEALED REGRESSION LEDGER.
T-C..T-F in the original instrument still discriminate. T-B remains logically
PASS but is VACUOUS while the derived gap is empty -- ⛔ that pass must never be
cited as zero-gap conformance evidence. This file provides the evidence instead.

⛔ NOT BLIND. Written after the transition, with the answer in hand.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/c0_zero_gap_conformance_guard.py
"""
from __future__ import annotations

import ast
import dataclasses
import hashlib
import importlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

DOC = REPO / "docs" / "legacy" / "root-material" / "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"
REG = REPO / "docs/agent_contracts/agent_contract_conformance.json"
CONFORMANCE = REPO / "docs/agent_contract_conformance_attack.py"

# MAINTAINED COMMITMENT. The registry is a HISTORICAL GAP LEDGER: its key universe
# is the set of (contract, field) pairs that were EVER recorded as missing, which
# is deliberately NOT the whole §5.1 universe. Sealing it means this digest is now
# fixed; a change is a deliberate act.
REGISTRY_KEY_UNIVERSE = 87
REGISTRY_KEY_DIGEST = "1bed8175ec9dea12"
EXPECTED_DERIVED_GAP = 0

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")


def spec_fields() -> dict[str, list[str]]:
    """Independent extraction. Does NOT import the conformance instrument.

    ⛔ RETURNS {} RATHER THAN RAISING when the authoritative heading is missing.
    The first version did `text.split(HEADING)[1]`, which raised IndexError and
    took the whole instrument down before C0-A could report anything. A broken
    extraction then produced a CRASH, not a FAILED -- and a crash carries no
    disposition. Same family as C0-G's original defect: an exception preventing
    the finding it was supposed to surface. C0-A's empty-extraction branch is the
    check; it can only fire if this function survives to return.
    """
    text = DOC.read_text(encoding="utf-8")
    parts = text.split("### 5.1 Required kernel contracts")
    if len(parts) < 2:
        return {}
    section = parts[1].split("### 5.2")[0]
    out: dict[str, list[str]] = {}
    for m in re.finditer(r"#### `(\w+)`\s*\n+\s*```yaml\n(.*?)```", section, re.S):
        out[m.group(1)] = [
            line.split(":")[0].strip()
            for line in m.group(2).strip().splitlines()
            if line.strip() and ":" in line and not line.strip().startswith("#")
            and line.split(":")[0].strip() != "envelope_exempt"
        ]
    return out


# ⛔ MAINTAINED COMMITMENT — NOT INDEPENDENT DERIVATION. Reported honestly as such.
#
# The previous resolver took the first matching class in backend/ and then skipped
# modules whose OWN DOCSTRING said "superseded". Both are trust paths a target
# controls: source order, and its own prose. A module cannot remove itself from
# conformance authority by saying it is superseded, and an attacker or an
# accident inserting an earlier same-named class would silently redirect the
# whole derivation. That is the 0-NAME family -- keying behaviour on text -- which
# this project ticketed as T-059 and which I have now repeated twice.
#
# INDEPENDENCE COMES FROM THE CROSS-CHECK, NOT FROM THIS TABLE: C0-G asserts
# object identity between the mapped canonical class and the class the LIVE V-3
# path actually imports and constructs. The map alone proves nothing.
CANONICAL_CONTRACTS: dict[str, tuple[str, str]] = {
    "AgentDecision":  ("backend.brain.v5.context_packet", "AgentDecision"),
    "AgentProfile":   ("backend.brain.v5.context_packet", "AgentProfile"),
    "EvidenceBundle": ("backend.brain.v5.context_packet", "EvidenceBundle"),
    "Observation":    ("backend.brain.v5.context_packet", "Observation"),
    "Proposal":       ("backend.brain.v5.context_packet", "Proposal"),
    "TaskEnvelope":   ("backend.brain.v5.context_packet", "TaskEnvelope"),
    "VerifierResult": ("backend.brain.v5.context_packet", "VerifierResult"),
}
CANONICAL_MAP_VERSION = "c0.v3.0"


def canonical_class(contract: str):
    """The explicitly mapped class object. No search, no order, no prose."""
    target = CANONICAL_CONTRACTS.get(contract)
    if target is None:
        return None
    try:
        return getattr(importlib.import_module(target[0]), target[1], None)
    except Exception:  # noqa: BLE001
        return None


def declared_fields(contract: str) -> set[str] | None:
    """Declared annotations of the MAPPED canonical class, read from its own module.

    Resolution is by explicit mapping only. It is not affected by filesystem
    order, by an earlier same-named class elsewhere in backend/, or by any
    module's docstring.
    """
    target = CANONICAL_CONTRACTS.get(contract)
    if target is None:
        return None
    path = REPO / (target[0].replace(".", "/") + ".py")
    if not path.exists():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == target[1]:
            return {s.target.id for s in node.body
                    if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
    return None


SPEC = spec_fields()

# ── C0-A — authoritative extraction is non-empty and independently verified ──
if not SPEC:
    F("C0-A SPEC EXTRACTION EMPTY",
      "§5.1 yielded no contracts. Every derivation below would be vacuously zero -- which is "
      "indistinguishable from conformance and is precisely the confusion C0 exists to prevent.")
elif sum(len(v) for v in SPEC.values()) == 0:
    F("C0-A SPEC EXTRACTION YIELDED NO FIELDS", f"{len(SPEC)} contracts, 0 fields")
else:
    P(f"C0-A spec extraction non-empty and independent: {len(SPEC)} contracts, "
      f"{sum(len(v) for v in SPEC.values())} fields")

# ── C0-B — spec -> implementation, WITHOUT consulting registry status ───────
_derived_gap: dict[str, list[str]] = {}
if not SPEC:
    NI("C0-B NOT EXERCISED", "no spec")
else:
    for contract, fields_ in SPEC.items():
        impl = declared_fields(contract) or set()
        missing = [f for f in fields_ if f not in impl]
        if missing:
            _derived_gap[contract] = missing
    total = sum(len(v) for v in _derived_gap.values())
    if total != EXPECTED_DERIVED_GAP:
        F("C0-B DERIVED GAP IS NOT ZERO",
          f"{total} missing across {sorted(_derived_gap)}: "
          f"{ {k: v for k, v in _derived_gap.items()} }")
    else:
        P(f"C0-B direct spec-to-implementation derivation yields exactly 0 missing fields "
          f"(registry status not consulted)")

# ── C0-C — the registry retains its complete versioned key universe ────────
if not REG.exists():
    F("C0-C REGISTRY ABSENT", "the sealed regression ledger is gone")
else:
    try:
        entries = json.loads(REG.read_text(encoding="utf-8"))["entries"]
    except Exception as exc:  # noqa: BLE001
        entries = None
        F("C0-C REGISTRY UNREADABLE", f"{type(exc).__name__}: {exc}")
    if entries is not None:
        keys = sorted((e["contract"], e["field"]) for e in entries)
        digest = hashlib.sha256(json.dumps(keys, sort_keys=True).encode()).hexdigest()[:16]
        issues = []
        if len(entries) != REGISTRY_KEY_UNIVERSE:
            issues.append(f"{len(entries)} entries, sealed at {REGISTRY_KEY_UNIVERSE}")
        if digest != REGISTRY_KEY_DIGEST:
            issues.append(f"key digest {digest}, sealed at {REGISTRY_KEY_DIGEST}")
        if issues:
            F("C0-C KEY UNIVERSE CHANGED",
              f"{issues}. The registry is a HISTORICAL GAP LEDGER: its key set is the pairs ever "
              f"recorded as missing, deliberately not the whole §5.1 universe. Deleting or emptying "
              f"it must fail.")
        else:
            P(f"C0-C key universe intact: {len(entries)} entries, digest {digest}")

# ── C0-D — every entry CLOSED, unique, non-zombie, backed by a declared field ─
if not REG.exists():
    NI("C0-D NOT EXERCISED", "no registry")
else:
    entries = json.loads(REG.read_text(encoding="utf-8"))["entries"]
    keys = [(e["contract"], e["field"]) for e in entries]
    problems = []
    not_closed = [k for k, e in zip(keys, entries)
                  if str(e.get("ticket_status", "")).upper() != "CLOSED"]
    if not_closed:
        problems.append(f"{len(not_closed)} not CLOSED: {not_closed[:5]}")
    if len(set(keys)) != len(keys):
        problems.append("duplicate keys present")
    zombies = [k for k in keys if k[1] not in SPEC.get(k[0], [])]
    if zombies:
        problems.append(f"{len(zombies)} zombie entries naming fields §5.1 no longer specifies: "
                        f"{zombies[:5]}")
    unbacked = [k for k in keys if k[1] not in (declared_fields(k[0]) or set())]
    if unbacked:
        problems.append(f"{len(unbacked)} CLOSED entries with NO declared implementation field: "
                        f"{unbacked[:5]}")
    if problems:
        F("C0-D LEDGER INTEGRITY", " | ".join(problems))
    else:
        P(f"C0-D all {len(entries)} entries CLOSED, unique, non-zombie and backed by a declared field")

# ── C0-E — the maintained expected gap is zero and agrees with C0-B ────────
if not CONFORMANCE.exists():
    NI("C0-E NOT EXERCISED", "conformance instrument absent")
else:
    src = CONFORMANCE.read_text(encoding="utf-8")
    block = re.search(r"EXPECTED_MISSING\s*=\s*\{(.*?)\}", src, re.S)
    if not block:
        F("C0-E COMMITMENT NOT FOUND", "EXPECTED_MISSING could not be located")
    else:
        committed = {m.group(1): int(m.group(2))
                     for m in re.finditer(r'"(\w+)":\s*(\d+)', block.group(1))}
        total_committed = sum(committed.values())
        derived_total = sum(len(v) for v in _derived_gap.values())
        if total_committed != 0:
            F("C0-E COMMITMENT IS NOT ZERO", f"maintained commitment totals {total_committed}: {committed}")
        elif total_committed != derived_total:
            F("C0-E COMMITMENT DISAGREES WITH DERIVATION",
              f"committed {total_committed}, C0-B derived {derived_total}")
        else:
            P(f"C0-E maintained commitment is zero across {len(committed)} contracts and agrees "
              f"with the independent derivation")

# ── C0-F DISCRIMINATION — the reader can see a field that is genuinely absent ─
_probe_contract, _probe_field = "AgentDecision", "__c0_probe_absent_field__"
_impl = declared_fields(_probe_contract)
if _impl is None:
    F("C0-F DISCRIMINATION BROKEN",
      f"{_probe_contract} not found by the reader; every derivation above is suspect")
elif _probe_field in _impl:
    F("C0-F DISCRIMINATION BROKEN", "the probe field exists, which it must not")
elif "proposal_ids_considered" not in _impl:
    F("C0-F DISCRIMINATION BROKEN",
      "the reader cannot see proposal_ids_considered, which V-3 declared. A zero gap read by a "
      "blind reader is indistinguishable from conformance.")
else:
    P(f"C0-F discrimination: the reader sees a declared field present and an absent one absent "
      f"({len(_impl)} fields on {_probe_contract})")

# ── C0-G — CANONICAL AUTHORITY AND LIVE IDENTITY ──────────────────────────
#
# The mapping above is a maintained commitment and proves nothing on its own.
# Independence comes from here: the class the LIVE V-3 path imports and
# constructs must be the SAME OBJECT as the mapped canonical class.
#
# ⛔ TWO INDEPENDENTLY REPORTED PHASES. The previous version ran both inside one
# try/except, so a construction TypeError was caught by the outer handler and
# reported as "C0-G RAISED", DISCARDING the import-identity mismatches phase (a)
# had already collected. A genuine identity violation could hide behind an
# incidental crash. Neither phase may now discard the other's findings, and three
# kinds of evidence are accumulated and reported distinctly:
#     identity mismatches · construction failures · returned-object identity
_identity_findings: list[str] = []
_construction_findings: list[str] = []
_returned_identity_findings: list[str] = []
_observed: list[str] = []

# ── phase (a): canonical/live IMPORT identity. Runs to completion regardless. ──
try:
    _loop_mod = importlib.import_module("backend.brain.v5.agent_loop")
    _base_mod = importlib.import_module("backend.brain.v5.base_agent")
    for _mod, _label in ((_loop_mod, "agent_loop"), (_base_mod, "base_agent")):
        for _name in CANONICAL_CONTRACTS:
            _live = getattr(_mod, _name, None)
            if _live is None:
                continue
            _observed.append(f"{_label}.{_name}")
            if _live is not canonical_class(_name):
                _identity_findings.append(
                    f"{_label} imports a {_name} that is NOT canonical "
                    f"({getattr(_live, '__module__', '?')} vs {CANONICAL_CONTRACTS[_name][0]})")
except Exception as _exc:  # noqa: BLE001
    _identity_findings.append(f"import-identity phase raised {type(_exc).__name__}: {_exc}")

# ── phase (b): LIVE CONSTRUCTION identity. Diagnostic; cannot mask phase (a). ──
try:
    _loop_mod = importlib.import_module("backend.brain.v5.agent_loop")
    _run_loop = getattr(_loop_mod, "run_deterministic_loop", None)
    if _run_loop is None:
        _construction_findings.append("run_deterministic_loop absent")
    else:
        _r = _run_loop(scenario="v3_multi_proposal", task_id="tk_c0", stage="stage1",
                       study_digest="sd_c0")
        _decision = getattr(_r, "decision", None)
        if _decision is not None:
            _observed.append("runtime:AgentDecision")
            if type(_decision) is not canonical_class("AgentDecision"):
                _returned_identity_findings.append(
                    f"the loop returned an AgentDecision of type "
                    f"{type(_decision).__module__}.{type(_decision).__name__}, not the canonical class")
        _props = list(getattr(_r, "proposals", []) or [])
        if _props:
            _observed.append("runtime:Proposal")
            if type(_props[0]) is not canonical_class("Proposal"):
                _returned_identity_findings.append(
                    f"the loop returned a Proposal of type "
                    f"{type(_props[0]).__module__}.{type(_props[0]).__name__}")
except Exception as _exc:  # noqa: BLE001
    _construction_findings.append(f"{type(_exc).__name__}: {_exc}")

_all = ([f"IDENTITY: {x}" for x in _identity_findings]
        + [f"RETURNED-IDENTITY: {x}" for x in _returned_identity_findings]
        + [f"CONSTRUCTION: {x}" for x in _construction_findings])
if _all:
    F("C0-G CANONICAL AUTHORITY AND LIVE IDENTITY", " | ".join(_all))
elif not _observed:
    F("C0-G VACUOUS", "no live import or construction was observed; identity is unproven")
else:
    P(f"C0-G map {CANONICAL_MAP_VERSION} agrees with live identity across {len(_observed)} "
      f"observation(s): import identity clean, construction succeeded, returned objects canonical")

print("=" * 78)
print("C0 ZERO-GAP CONFORMANCE GUARD — POST-TRANSITION COVERAGE")
print("  successor to CONTROL, SUPERSEDED BY V-3 / C0")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("  Provenance: designed AFTER terminal registry closure. Coverage, not pre-commitment.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
