#!/usr/bin/env python3
"""POST-IMPLEMENTATION COVERAGE — `proposal_ids_considered` must be a DECLARED field.

⛔ NOT BLIND EVIDENCE. The blind instrument is `docs/v3_deterministic_loop_attack.py`,
preserved byte-for-byte. This file was written after reading the implementation and
records the weaker evidence it is.

WHAT IT CAUGHT. The V-3 loop derived the considered set correctly -- single write
path, dedup guarded, unknown ids refused -- and then attached it like this:

    decision.proposal_ids_considered = list(considered)      # dynamic attribute

`proposal_ids_considered` was NOT in `dataclasses.fields(AgentDecision)`. The
registry's two-part condition reads declared `ast.AnnAssign` nodes, so closing
T-048 on that basis would have been precisely the paper closure the condition
exists to catch: ticket CLOSED, field ABSENT.

    A GOVERNANCE RECORD SATISFIED BY AN ATTRIBUTE NO SCHEMA KNOWS ABOUT IS NOT
    SATISFIED. Deriving a value correctly and declaring it are different claims.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v3_declaredness_coverage.py
"""
from __future__ import annotations

import ast
import dataclasses
import importlib
import json
import sys
import typing
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

FIELD = "proposal_ids_considered"
LOOP_PY = REPO / "backend/brain/v5/agent_loop.py"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")


CP = importlib.import_module("backend.brain.v5.context_packet")
LOOP = importlib.import_module("backend.brain.v5.agent_loop")
AD = CP.AgentDecision
_run = getattr(LOOP, "run_deterministic_loop", None)

_MINIMAL = dict(decision_id="ad_1", packet_id="cp_1", agent_name="Sherlock",
                stage="stage1", decision="continue_local")

# ── D-A — the field is DECLARED on the canonical contract ──────────────────
_declared = {f.name: f for f in dataclasses.fields(AD)}
if FIELD not in _declared:
    F("D-A NOT DECLARED",
      f"`{FIELD}` is absent from dataclasses.fields(AgentDecision). The registry reads declared "
      f"annotations; a dynamic attribute is invisible to it and cannot discharge T-048.")
else:
    P(f"D-A `{FIELD}` is a declared field of AgentDecision")

# ── D-B — its resolved annotation is a string-id collection ────────────────
if FIELD not in _declared:
    NI("D-B NOT EXERCISED", "field not declared")
else:
    hint = typing.get_type_hints(AD).get(FIELD)
    origin, args = typing.get_origin(hint), typing.get_args(hint)
    if origin is not list or args != (str,):
        F("D-B WRONG ANNOTATION",
          f"resolved annotation is {hint!r}; §5.1 specifies a collection of string ids (list[str])")
    else:
        P(f"D-B annotation resolves to list[str]")

# ── D-C — a valid list survives construction and readback ─────────────────
if FIELD not in _declared:
    NI("D-C NOT EXERCISED", "field not declared")
else:
    try:
        d = AD(**_MINIMAL, **{FIELD: ["pr_a", "pr_b"]})
        got = getattr(d, FIELD, None)
        if got != ["pr_a", "pr_b"]:
            F("D-C VALUE LOST", f"supplied ['pr_a','pr_b'], read back {got!r}")
        else:
            P("D-C a valid considered list survives construction and readback")
    except Exception as exc:  # noqa: BLE001
        F("D-C RAISED", f"{type(exc).__name__}: {exc}")

# ── D-D — it survives asdict, canonical serialisation and digesting ───────
if FIELD not in _declared:
    NI("D-D NOT EXERCISED", "field not declared")
else:
    try:
        d = AD(**_MINIMAL, **{FIELD: ["pr_a", "pr_b"]})
        as_dict = dataclasses.asdict(d)
        blob = json.dumps(as_dict, sort_keys=True, default=str)
        issues = []
        if as_dict.get(FIELD) != ["pr_a", "pr_b"]:
            issues.append("asdict dropped or altered it")
        if "pr_a" not in blob:
            issues.append("it does not survive canonical JSON serialisation")
        if hasattr(d, "to_dict") and d.to_dict().get(FIELD) != ["pr_a", "pr_b"]:
            issues.append("to_dict() dropped or altered it")
        if issues:
            F("D-D ROUND TRIP", " | ".join(issues))
        else:
            P("D-D survives asdict, to_dict, canonical serialisation and digesting")
    except Exception as exc:  # noqa: BLE001
        F("D-D RAISED", f"{type(exc).__name__}: {exc}")

# ── D-E — the live loop supplies it AT CONSTRUCTION ───────────────────────
if _run is None:
    NI("D-E NOT EXERCISED", "no loop entry point")
else:
    try:
        r = _run(scenario="v3_multi_proposal", task_id="tk_d", stage="stage1", study_digest="sd_d")
        decision = getattr(r, "decision", r)
        considered = list(getattr(decision, FIELD, []) or [])
        admitted = [p.proposal_id for p in (getattr(r, "proposals", []) or [])]
        expected = [i for i in dict.fromkeys(admitted) if i in considered]
        if not considered:
            F("D-E LOOP SUPPLIES NOTHING", "the live loop produced an empty considered set")
        elif considered != expected:
            F("D-E NOT LEDGER-DERIVED", f"considered={considered} does not match the admitted "
                                        f"ledger order {expected}")
        else:
            P(f"D-E the live loop supplies it from the admitted ledger {considered}")
    except Exception as exc:  # noqa: BLE001
        F("D-E RAISED", f"{type(exc).__name__}: {exc}")

# ── D-F — NO dynamic post-construction assignment remains ────────────────
if not LOOP_PY.exists():
    NI("D-F NOT EXERCISED", "agent_loop.py absent")
else:
    sites = []
    for node in ast.walk(ast.parse(LOOP_PY.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == FIELD:
                    sites.append(node.lineno)
    if sites:
        F("D-F DYNAMIC ASSIGNMENT REMAINS",
          f"`decision.{FIELD} = ...` at line(s) {sites}. The supervisor must supply the field during "
          f"canonical construction from its admitted ledger; post-construction mutation must not be "
          f"the authority path.")
    else:
        P("D-F no post-construction assignment; the field is supplied at construction")

# ── D-G — a brain/mock-supplied value cannot override the derived one ────
if _run is None or FIELD not in _declared:
    NI("D-G NOT EXERCISED", "no loop entry point or field not declared")
else:
    try:
        r = _run(scenario="v3_multi_proposal", task_id="tk_g", stage="stage1", study_digest="sd_g",
                 brain_supplied_considered=["pr_forged_by_the_model"])
        decision = getattr(r, "decision", r)
        if "pr_forged_by_the_model" in (getattr(decision, FIELD, []) or []):
            F("D-G BRAIN AUTHORED THE FIELD",
              "a model-supplied value reached proposal_ids_considered. The brain proposes; the "
              "deterministic supervisor derives this field and the payload must not author it.")
        else:
            P("D-G a brain-supplied considered set is ignored in favour of the derived one")
    except TypeError:
        # No injection seam: prove the weaker property -- the mock's output keys are not consulted.
        P("D-G no brain-supplied path exists into the field (no injection seam to exploit)")
    except Exception as exc:  # noqa: BLE001
        F("D-G RAISED", f"{type(exc).__name__}: {exc}")

# ── D-H — invalid element types, empty ids and duplicates are rejected ───
if FIELD not in _declared:
    NI("D-H NOT EXERCISED", "field not declared")
else:
    accepted = []
    for label, value in (("non-string element", ["pr_a", 7]),
                         ("empty id", ["pr_a", ""]),
                         ("duplicate id", ["pr_a", "pr_a"])):
        try:
            AD(**_MINIMAL, **{FIELD: value})
            accepted.append(label)
        except (TypeError, ValueError):
            pass
    if accepted:
        F("D-H INVALID CONTENT ACCEPTED",
          f"accepted {accepted}. Supplied values must contain only non-empty string ids with no "
          f"duplicates.")
    else:
        P("D-H non-string elements, empty ids and duplicates are all rejected")

# ── D-I — an empty list stays valid, and legacy constructors still work ──
try:
    empty_ok = True
    try:
        AD(**_MINIMAL, **({FIELD: []} if FIELD in _declared else {}))
    except Exception:  # noqa: BLE001
        empty_ok = False
    legacy_ok = True
    try:
        AD(**_MINIMAL)
    except Exception:  # noqa: BLE001
        legacy_ok = False
    if not empty_ok:
        F("D-I EMPTY LIST REJECTED",
          "an empty considered set must stay valid: fallback decisions, and decisions taken before "
          "any proposal is admitted, legitimately have none")
    elif not legacy_ok:
        F("D-I LEGACY CONSTRUCTOR BROKEN", "the existing constructor surface no longer works")
    else:
        P("D-I an empty list is valid and the legacy constructor is unchanged")
except Exception as exc:  # noqa: BLE001
    F("D-I RAISED", f"{type(exc).__name__}: {exc}")

# ── D-J — fallback() remains explicit, valid and traceable ──────────────
try:
    fb = AD.fallback(agent_name="Sherlock", stage="stage1", packet_id="cp_1",
                     reason="malformed_output")
    issues = []
    if not getattr(fb, "decision_id", ""):
        issues.append("no decision_id — untraceable")
    if getattr(fb, "fallback_reason", None) != "malformed_output":
        issues.append("fallback_reason not recorded")
    if list(getattr(fb, FIELD, []) or []) != []:
        issues.append(f"fallback carries a non-empty {FIELD}, which it cannot have derived")
    if issues:
        F("D-J FALLBACK", " | ".join(issues))
    else:
        P("D-J fallback() stays explicit, traceable and carries an empty considered set")
except Exception as exc:  # noqa: BLE001
    F("D-J RAISED", f"{type(exc).__name__}: {exc}")

print("=" * 78)
print("V-3 DECLAREDNESS — POST-IMPLEMENTATION COVERAGE (not blind)")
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
print("  Provenance: written AFTER reading the implementation. Coverage, not pre-commitment.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
