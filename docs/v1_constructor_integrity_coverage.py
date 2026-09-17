#!/usr/bin/env python3
"""POST-IMPLEMENTATION COVERAGE — discovered during V-1 review.

⛔ THIS IS NOT A BLIND PRE-COMMITMENT AND MUST NEVER BE CITED AS ONE.

The blind instrument for V-1 is `docs/v1_agent_contracts_attack.py`, committed RED
at 4b2ca07 before any implementation existed. It is preserved BYTE-FOR-BYTE and is
not modified by this file. This file was written AFTER reading the implementation,
with the answer already in hand, and is therefore the weaker evidence of the two.
It records coverage of a known design, not a prediction.

    A frozen attack is a MINIMUM COMMITTED TEST SURFACE.
    It is not permission to accept defects outside it.

WHAT IT CAUGHT. V-1 passed the blind attack 10/10 while WEAKENING constructor
integrity. Adding nine defaulted fields to `AgentDecision` forced defaults onto the
fourteen that were previously required, because a dataclass cannot place a
non-defaulted field after a defaulted one. Result:

    BEFORE V-1:  AgentDecision()  ->  TypeError, 14 required positional arguments
    AFTER  V-1:  AgentDecision()  ->  decision_id='' decision='continue_local'

A semantically empty, structurally valid decision claiming `continue_local` with no
id and no evidence. `AgentDecision.fallback()` exists precisely so that malformed
agent output produces an EXPLICIT, TRACEABLE safe decision; that ceremony became
optional, and the unsafe path became cheaper than the safe one.

The blind attack could not see it: every check it makes is satisfiable by a class
that ACCEPTS everything and REQUIRES nothing. It was written entirely in positive
space. This file is the negative space.

    THE UNSAFE PATH MUST NEVER BE CHEAPER THAN THE SAFE PATH.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v1_constructor_integrity_coverage.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(label: str) -> None:
    ok.append(label)


def F(label: str, detail: str) -> None:
    bad.append(f"{label}: {detail}")


def NI(label: str, detail: str) -> None:
    ni.append(f"{label}: {detail}")


# ── The required-field matrix, DERIVED from §5.1 semantics and live callers ──
#
# Not "every field is mandatory". Identity, provenance, subject, role and
# verdict/action are semantically essential -- a record missing them cannot be
# audited, attributed or acted on. Enrichment fields keep safe defaults, and
# collections may be empty where the contract permits.
#
# Live-caller safety was DERIVED, not assumed: every construction of these four
# classes in backend/ and tests/ passes ZERO positional arguments
# (agent_kernel.py:135, agent_loop.py:78, base_agent.py:323,
# hardcore_controller.py:75, test_agent_kernel.py x5,
# test_multi_agent_search_allowlist.py:60). So keyword-only construction breaks
# nothing. The two low-arity test sites construct agent_kernel's classes, which
# are out of scope for V-1.
REQUIRED = {
    "AgentDecision":  ["decision_id", "packet_id", "agent_name", "stage", "decision"],
    "Observation":    ["observation_id", "evidence_id", "task_id", "outcome", "study_digest"],
    "VerifierResult": ["verifier_result_id", "verifier_id", "proposal_id", "verdict"],
    "AgentProfile":   ["agent_id", "role_version", "purpose", "authority_scope"],
}

# A minimal VALID construction per contract -- must succeed.
MINIMAL = {
    "AgentDecision":  dict(decision_id="ad_1", packet_id="cp_1", agent_name="Sherlock",
                           stage="stage1", decision="continue_local"),
    "Observation":    dict(observation_id="ob_1", evidence_id="ev_1", task_id="tk_1",
                           outcome="succeeded", study_digest="sd_1"),
    "VerifierResult": dict(verifier_result_id="vr_1", verifier_id="v_1", proposal_id="pr_1",
                           verdict="pass"),
    "AgentProfile":   dict(agent_id="ag_1", role_version="1.0.0", purpose="test",
                           authority_scope="advisory"),
}

try:
    from backend.brain.v5 import context_packet as CP
except Exception as exc:  # noqa: BLE001
    print(f"CONTROL FAILED: context_packet did not import -- {type(exc).__name__}: {exc}")
    print("Every check below would be NOT_EXERCISED. This is a failure, not a skip.")
    sys.exit(1)

# ── N-A CONTROL — the four classes exist and are importable ──────────────────
_classes = {name: getattr(CP, name, None) for name in REQUIRED}
_absent = [n for n, c in _classes.items() if c is None]
if _absent:
    F("N-A CONTROL", f"not importable from context_packet: {_absent}; nothing below is meaningful")
else:
    P(f"N-A CONTROL all four contracts importable: {sorted(_classes)}")

# ── N-B — zero-argument construction must be REFUSED for all four ────────────
_permissive = []
for name, cls in _classes.items():
    if cls is None:
        continue
    try:
        cls()
        _permissive.append(name)
    except (TypeError, ValueError):
        pass
if _permissive:
    F("N-B ZERO-ARG CONSTRUCTION PERMITTED",
      f"{_permissive} construct with no arguments. These are governance-boundary records; a "
      f"semantically empty object must not be mintable merely because it is structurally typed.")
elif not _classes or all(c is None for c in _classes.values()):
    NI("N-B NOT EXERCISED", "no classes to construct")
else:
    P(f"N-B zero-argument construction refused by all {len(_classes)} contracts")

# ── N-C — explicitly EMPTY required fields must be refused ───────────────────
# Keyword-only alone does not reject an explicitly supplied "". That needs
# __post_init__ validation, and this check is what makes the difference visible.
_accepted_empty = []
for name, cls in _classes.items():
    if cls is None:
        continue
    for field_name in REQUIRED[name]:
        payload = dict(MINIMAL[name])
        payload[field_name] = ""
        try:
            cls(**payload)
            _accepted_empty.append(f"{name}.{field_name}")
        except (TypeError, ValueError):
            pass
if _accepted_empty:
    F("N-C EMPTY REQUIRED FIELD ACCEPTED",
      f"{len(_accepted_empty)} accepted an explicit empty string: {_accepted_empty[:8]}"
      f"{' ...' if len(_accepted_empty) > 8 else ''}. Keyword-only fields do not reject a supplied "
      f"empty value; __post_init__ validation is required.")
else:
    P(f"N-C explicit empty values rejected for all "
      f"{sum(len(v) for v in REQUIRED.values())} required fields")

# ── N-D — a minimal VALID construction must SUCCEED (non-vacuity) ────────────
# Without this, N-B and N-C are satisfiable by a class that refuses everything.
_broken = []
for name, cls in _classes.items():
    if cls is None:
        continue
    try:
        cls(**MINIMAL[name])
    except Exception as exc:  # noqa: BLE001
        _broken.append(f"{name}: {type(exc).__name__}: {exc}")
if _broken:
    F("N-D MINIMAL VALID CONSTRUCTION REFUSED",
      f"{_broken}. Strictness that rejects legitimate construction is not governance, it is "
      f"breakage -- and it would make N-B and N-C pass vacuously.")
else:
    P(f"N-D minimal valid construction succeeds for all {len(_classes)} contracts")

# ── N-E — optional fields still default correctly ────────────────────────────
_OPTIONAL_EXPECTED = {
    "AgentDecision":  {"evidence_refs": [], "alternatives_considered": [], "requests_research": False,
                       "verifier_result_ids": [], "memory_candidates": [], "schema_version": "1.0.0"},
    "Observation":    {"immutable": True, "privacy_scope": "local", "schema_version": "1.0.0",
                       "parent_decision_id": None},
    "VerifierResult": {"evidence_ids": [], "findings": [], "schema_version": "1.0.0",
                       "parent_decision_id": None},
    "AgentProfile":   {"allowed_tools": [], "forbidden_tools": [], "verifiers": []},
}
_wrong = []
for name, expected in _OPTIONAL_EXPECTED.items():
    cls = _classes.get(name)
    if cls is None:
        continue
    try:
        instance = cls(**MINIMAL[name])
    except Exception:  # noqa: BLE001
        continue      # N-D already reports this
    for field_name, want in expected.items():
        got = getattr(instance, field_name, "<<absent>>")
        if got != want:
            _wrong.append(f"{name}.{field_name}: expected {want!r}, got {got!r}")
if _wrong:
    F("N-E OPTIONAL DEFAULTS CHANGED", f"{_wrong}")
else:
    P("N-E optional fields still default correctly across all four contracts")

# ── N-F — AgentDecision.decision must NOT silently default ───────────────────
_decision_cls = _classes.get("AgentDecision")
if _decision_cls is None:
    NI("N-F NOT EXERCISED", "AgentDecision absent")
else:
    payload = {k: v for k, v in MINIMAL["AgentDecision"].items() if k != "decision"}
    try:
        instance = _decision_cls(**payload)
        F("N-F `decision` SILENTLY DEFAULTS",
          f"constructed without an explicit action and got decision={getattr(instance,'decision',None)!r}. "
          f"A normal decision must state its action; malformed output must go through fallback(), "
          f"which produces a traceable id, reason and provenance. The unsafe path must never be "
          f"cheaper than the safe path.")
    except (TypeError, ValueError):
        P("N-F `decision` must be stated explicitly; it does not default")

# ── N-G — fallback() remains valid and TRACEABLE ─────────────────────────────
if _decision_cls is None or not hasattr(_decision_cls, "fallback"):
    F("N-G fallback() MISSING",
      "AgentDecision.fallback() is the sanctioned path for malformed agent output. Its absence "
      "would leave no traceable safe construction at all.")
else:
    try:
        fb = _decision_cls.fallback(agent_name="Sherlock", stage="stage1",
                                    packet_id="cp_1", reason="malformed_output")
        problems = []
        if not getattr(fb, "decision_id", ""):
            problems.append("no decision_id -- untraceable")
        if getattr(fb, "fallback_reason", None) != "malformed_output":
            problems.append(f"fallback_reason not recorded (got {getattr(fb,'fallback_reason',None)!r})")
        if getattr(fb, "decision", None) != "continue_local":
            problems.append(f"decision is {getattr(fb,'decision',None)!r}, expected continue_local")
        if getattr(fb, "packet_id", "") != "cp_1" or getattr(fb, "agent_name", "") != "Sherlock":
            problems.append("provenance (packet_id/agent_name) not carried")
        if problems:
            F("N-G fallback() NOT TRACEABLE", " | ".join(problems))
        else:
            P("N-G fallback() valid and traceable: id, reason, provenance and safe action all present")
    except Exception as exc:  # noqa: BLE001
        F("N-G fallback() RAISED", f"{type(exc).__name__}: {exc}")

# ── N-H — the production consumer's two reads survive byte-identically ───────
_STAGE1 = REPO / "backend/brain/v5/stage1_data_council.py"
_BASE_AGENT = REPO / "backend/brain/v5/base_agent.py"
if not (_STAGE1.exists() and _BASE_AGENT.exists()):
    NI("N-H NOT EXERCISED", "stage1_data_council.py or base_agent.py absent")
else:
    stage1_src = _STAGE1.read_text(encoding="utf-8")
    lost = [f for f in ("experiment_plan", "evidence_refs")
            if f"_sherlock_decision.{f}" not in stage1_src]
    if lost:
        F("N-H PRODUCTION READ LOST", f"{lost} no longer read from `_sherlock_decision`")
    else:
        # And the sole producer must still construct successfully.
        try:
            import ast as _ast

            tree = _ast.parse(_BASE_AGENT.read_text(encoding="utf-8"))
            call = next(
                n for n in _ast.walk(tree)
                if isinstance(n, _ast.Call)
                and isinstance(n.func, _ast.Name) and n.func.id == "AgentDecision"
            )
            supplied = {kw.arg for kw in call.keywords if kw.arg}
            missing = [f for f in REQUIRED["AgentDecision"] if f not in supplied]
            if missing:
                F("N-H SOLE PRODUCER WOULD FAIL",
                  f"base_agent.py:{call.lineno} does not supply required {missing}. It is the only "
                  f"producer of an AgentDecision in backend/.")
            else:
                P(f"N-H production intact: stage1's two reads present, and the sole producer at "
                  f"base_agent.py:{call.lineno} supplies all {len(REQUIRED['AgentDecision'])} required fields")
        except StopIteration:
            F("N-H SOLE PRODUCER NOT FOUND",
              "no AgentDecision construction located in base_agent.py; the producer moved or vanished")

# ── N-I — CORRECTED REACHABILITY ─────────────────────────────────────────────
#
#   POST-IMPLEMENTATION COVERAGE
#   Precommitted field set; corrected probe method designed after implementation review.
#
# Replaces V-G of docs/v1_agent_contracts_attack.py, which is INVALIDATED --
# see docs/v1_erratum_vg_invalidated.md. V-G constructed each contract with a
# SINGLE field supplied, which asserts "individually sufficient" while claiming
# to test "reachable". Those are different propositions and the second does not
# entail the first. Under required constructor integrity the single-field
# construction must fail, so V-G could only pass against a permissive class.
#
# The corrected method: build a MINIMAL VALID instance, override exactly ONE
# field with a type-appropriate distinguishing value, reconstruct, read it back.
#
# ⛔ Its score is NOT combined numerically with the blind checks.
import dataclasses
import typing


def _distinguishing_value(annotation: typing.Any, current: typing.Any) -> typing.Any | None:
    """A VALID value for this field that differs from what the minimal instance holds.

    An arbitrary string is wrong where the field carries an enum, a bool or a
    collection -- it would either raise or be indistinguishable from breakage.
    Returns None when no distinguishing value exists (a single-member Literal).
    """
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)

    if origin is typing.Literal:
        alternatives = [a for a in args if a != current]
        return alternatives[0] if alternatives else None
    if origin in (list, set, tuple):
        return ["__probe__"] if origin is list else origin(["__probe__"])
    if origin is dict:
        return {"__probe__": 1}
    # str | None and similar unions: recurse into the non-None member
    if origin is not None and type(None) in args:
        inner = next((a for a in args if a is not type(None)), str)
        return _distinguishing_value(inner, current)
    if annotation is bool or isinstance(current, bool):
        return not current
    if annotation is float or isinstance(current, float):
        return 0.4242
    if annotation is int or isinstance(current, int):
        return 4242
    return "__probe_value__"


_unreached: list[str] = []
_reached = 0
_skipped: list[str] = []
for _name, _cls in _classes.items():
    if _cls is None:
        continue
    try:
        _base = _cls(**MINIMAL[_name])
    except Exception as _exc:  # noqa: BLE001
        _unreached.append(f"{_name}: minimal instance would not build ({_exc})")
        continue
    _hints = typing.get_type_hints(_cls)
    for _f in dataclasses.fields(_cls):
        _current = getattr(_base, _f.name, None)
        _value = _distinguishing_value(_hints.get(_f.name, str), _current)
        if _value is None:
            _skipped.append(f"{_name}.{_f.name} (single-member Literal)")
            continue
        _payload = dict(MINIMAL[_name])
        _payload[_f.name] = _value
        try:
            _probe = _cls(**_payload)
        except Exception as _exc:  # noqa: BLE001
            _unreached.append(f"{_name}.{_f.name}: valid override rejected ({type(_exc).__name__}: {_exc})")
            continue
        if getattr(_probe, _f.name, None) != _value:
            _unreached.append(f"{_name}.{_f.name}: supplied value did not survive construction")
        else:
            _reached += 1

if _unreached:
    F("N-I CORRECTED REACHABILITY",
      f"{len(_unreached)} field(s) not reached from a valid base instance: {_unreached[:8]}"
      f"{' ...' if len(_unreached) > 8 else ''}")
elif _reached == 0:
    F("N-I CORRECTED REACHABILITY VACUOUS", "zero fields exercised; the check proves nothing")
else:
    P(f"N-I corrected reachability: {_reached} fields overridden on a valid base instance and read "
      f"back{f'; {len(_skipped)} skipped as single-member Literals: {_skipped}' if _skipped else ''}")

# ── report ───────────────────────────────────────────────────────────────────
print("=" * 78)
print("V-1 CONSTRUCTOR INTEGRITY — POST-IMPLEMENTATION COVERAGE (not blind)")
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
print("  Provenance: written AFTER reading the implementation. Coverage, not pre-commitment.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
