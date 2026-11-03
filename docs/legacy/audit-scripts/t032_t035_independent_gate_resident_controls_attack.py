#!/usr/bin/env python3
"""Independent attack on GATE-RESIDENT CONTROLS.

WRITTEN BEFORE THE TESTS EXIST and committed before any Codex dispatch. At the
commit that introduces this file T-A and T-B are EXPECTED TO FAIL.

THE CLASS. A control whose only assertion lives in `docs/*_attack.py` can be
deleted with `pytest tests/` staying green, because the gate does not run the
attacks. Measured: 9 attack/audit files, ~218 assertions, ZERO invoked. That is
T-037, its own package. THIS package closes exactly TWO instances:

  T-032  the ungoverned-mode refusal is asserted only in t013's attack
  T-035  the HITL path is asserted only against FABRICATED paused state

CONSTRAINT THIS CHECK ENFORCES (T-C). The two new tests must be SELF-CONTAINED.
A test that shells out to an attack script would answer T-037 by accident, in a
work order, without a ruling. So T-C fails if the new tests subprocess, exec, or
import anything under docs/.

WHY T-035 IS A DEFERRAL AND NOT A FIX. Clause 27's constrained resume has NO
production entry -- it is unreachable, not merely unread. "Fails when the control
is removed" presupposes a control that does something observable; there is none.
So T-035 takes the 0ah two-part shape: the gap exists AND the obligation is still
owed. Both halves derive from the RUNTIME, with no ticket-status input, because
0ah exists to catch closing the ticket without closing the gap.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/t032_t035_independent_gate_resident_controls_attack.py
"""
from __future__ import annotations

import ast
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
TESTS = REPO / "tests"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


def gate_test_sources() -> dict[str, str]:
    """Every module the gate collects. The gate is `pytest tests/`."""
    out = {}
    for p in TESTS.rglob("test_*.py"):
        out[p.relative_to(REPO).as_posix()] = p.read_text(encoding="utf-8", errors="ignore")
    return out


SRC = gate_test_sources()

# 0d -- if the corpus were empty every search below would report "absent" and
# every check would pass without looking at anything.
if not SRC:
    F("CORPUS EMPTY", "no test modules found under tests/; every check below would pass vacuously")
else:
    P(f"CONTROL the gate corpus is non-empty: {len(SRC)} collected test modules searched")


# ── T-A — the ungoverned-mode refusal is asserted INSIDE the gate ────────────
# Derived from the T-013 scope, not re-spelled (0ai): the entry functions are
# every non-V5 mode's entry point.
try:
    _refusal = "UngovernedModeRefused"
    _entries = {
        "run_legacy_linear_pipeline",
        "run_brain_v2_executor",
        "_run_v4_pipeline",
        "run_hybrid_v3_pipeline",
    }
    # T-039 (Tier B batch 1): was `_refusal in s` and `e in s` -- substring tests
    # a comment, docstring or __all__ entry satisfies (0-NAME). Now: the refusal
    # must be USED as an exception type (pytest.raises argument or except clause),
    # and each entry function must appear as a CALL, not merely be named.
    _asserting: dict[str, ast.AST] = {}
    for _f, _s in SRC.items():
        try:
            _tree = ast.parse(_s)
        except SyntaxError:
            continue
        _used_as_exc = False
        for _n in ast.walk(_tree):
            if isinstance(_n, ast.ExceptHandler) and _n.type is not None:
                if _refusal in {x.id for x in ast.walk(_n.type) if isinstance(x, ast.Name)}:
                    _used_as_exc = True
            if isinstance(_n, ast.Call) and ast.unparse(_n.func).endswith("raises"):
                if any(isinstance(a, ast.Name) and a.id == _refusal for a in _n.args):
                    _used_as_exc = True
        if _used_as_exc:
            _asserting[_f] = _tree
    if not _asserting:
        F("T-A THE REFUSAL IS NOT ASSERTED IN THE GATE",
          f"no module under tests/ USES {_refusal} as an exception type -- in a pytest.raises() or "
          f"an except clause. Deleting all four refuse_if_ungoverned() calls would leave the gate "
          f"green: the guarantee lives only in "
          f"docs/t013_independent_ungoverned_gate_attack.py, which the gate does not run.")
    else:
        _called: set[str] = set()
        for _tree in _asserting.values():
            for _n in ast.walk(_tree):
                if isinstance(_n, ast.Call):
                    _fn = ast.unparse(_n.func).split(".")[-1]
                    if _fn in _entries:
                        _called.add(_fn)
        _covered = _entries & _called
        _missing = sorted(_entries - _covered)
        if _missing:
            F("T-A THE REFUSAL IS ASSERTED FOR ONLY SOME ENTRY POINTS",
              f"{sorted(_asserting)} assert {_refusal}, but {_missing} are not named. Gating three "
              f"of four proves nothing about the fourth -- and hybrid V3 is handed the legacy and "
              f"brain-v2 runners directly, so a gap there is a live bypass.")
        else:
            P(f"T-A all {len(_entries)} non-V5 entry points have their refusal asserted inside the "
              f"gate ({sorted(_asserting)})")
except Exception as exc:  # noqa: BLE001
    NI("T-A NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-B — clause 27's two-part deferral gate is asserted INSIDE the gate ─────
# Both conjuncts of Part A must appear, or the check is half a condition:
#   A1 no production path can produce the transition
#   A2 the machinery is intact  <- load-bearing; unreachable code is what gets
#                                  deleted with nothing noticing
#
# FIRST VERSION OF THIS CHECK WAS A FALSE PASS. It looked for the strings
# "S_PAUSED_FOR_REVIEW" and "can_resume_to_search" co-occurring in one module,
# and went green on test_v6_governance_core.py -- which merely IMPORTS the guard
# and exercises the MACHINE's transition legality. That is not the deferral gate:
# it says nothing about whether any production path reaches the state. String
# co-occurrence cannot tell "mentions the symbol" from "asserts the condition"
# -- the same collapse this package exists to prevent, in the check itself.
#
# Narrowed to a FINGERPRINT ONLY THE REAL CONDITION PRODUCES. A1 is a capability
# enumeration (0af/0al), so a test that performs it must reference the
# enumeration's authoritative inputs: the trigger predicate AND the resolution
# source for the dynamic transition sites. Importing the guard yields neither.
try:
    _markers = {
        "A1-trigger": "VixanaPauseEscalationException",   # the only origination route
        "A1-dynamic": "MACHINE_TERMINAL_STAGE_TARGETS",   # resolves set_stage's dynamic target
        "A2-guard":   "can_resume_to_search",             # machinery intact
    }
    # T-039 (Tier B batch 1): was `v in _s` -- three substrings, which a comment
    # block naming all three satisfies. Now each marker must appear as a real
    # IDENTIFIER NODE (Name or Attribute), so comments and docstrings are
    # invisible to it.
    _best, _best_hits = None, set()
    for _f, _s in SRC.items():
        try:
            _tree = ast.parse(_s)
        except SyntaxError:
            continue
        _idents = set()
        for _n in ast.walk(_tree):
            if isinstance(_n, ast.Name):
                _idents.add(_n.id)
            elif isinstance(_n, ast.Attribute):
                _idents.add(_n.attr)
            elif isinstance(_n, ast.Constant) and isinstance(_n.value, str):
                # a string literal used as data (e.g. a symbol name looked up by
                # AST) is a legitimate reference, unlike a comment
                _idents.add(_n.value)
        _hits = {k for k, v in _markers.items() if v in _idents}
        if len(_hits) > len(_best_hits):
            _best, _best_hits = _f, _hits
    _missing = sorted(set(_markers) - _best_hits)
    if _missing:
        F("T-B CLAUSE 27's DEFERRAL GATE IS NOT IN THE GATE",
          f"the closest gate module is {_best or 'none'} with {sorted(_best_hits) or 'nothing'}; "
          f"missing {_missing}. Half a two-part condition is not a deferral gate: asserting only "
          f"that the gap exists is satisfiable forever by nobody touching the feature, and "
          f"asserting only that the machinery exists says nothing about whether anything reaches "
          f"it. A1 must be a CAPABILITY enumeration -- referencing the trigger predicate and the "
          f"resolution source for the dynamic transition sites -- not a mention of the state.")
    else:
        P(f"T-B clause 27's two-part condition is asserted inside the gate by {_best}: capability "
          f"enumeration of the production-reachability gap ({sorted(_best_hits)}), plus the "
          f"intactness of the machinery")
except Exception as exc:  # noqa: BLE001
    NI("T-B NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-C — the new tests must be SELF-CONTAINED, not shell-outs ───────────────
# The ruling: implementing these by invoking an attack script would answer T-037
# by accident. Detect any gate test that reaches into docs/.
try:
    _shellouts: list[str] = []
    for _f, _s in SRC.items():
        try:
            _t = ast.parse(_s)
        except SyntaxError:
            continue
        # T-039: the `"docs/" in _s` pre-filter is gone. It was a substring gate
        # on whether to inspect at all, so a shell-out that BUILT its path
        # dynamically was never looked at -- the filter's blind spot became the
        # check's (0al). Every module is now walked; 120 modules is cheap.
        for _n in ast.walk(_t):
            if isinstance(_n, ast.Call):
                _u = ast.unparse(_n.func)
                if any(k in _u for k in ("subprocess", "run_path", "exec_module", "check_output",
                                         "importlib", "runpy")):
                    _shellouts.append(f"{_f}:{_n.lineno} {_u}")
    if _shellouts:
        F("T-C A GATE TEST SHELLS OUT TO AN ATTACK SCRIPT",
          f"{sorted(set(_shellouts))}. Running docs/*_attack.py from the gate is T-037's design "
          f"question -- several suites are RED BY DESIGN, so it needs a ruling on how known-failure "
          f"state is encoded, not a work order. These tests must re-express the control directly.")
    else:
        P("T-C no gate test invokes anything under docs/ — the controls are self-contained")
except Exception as exc:  # noqa: BLE001
    NI("T-C NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-D — the fabricating HITL tests must survive untouched ──────────────────
# They test the HANDLER, which is legitimate. This package must not "fix" them
# into asserting a path that does not exist -- that would manufacture evidence.
try:
    _hitl = TESTS / "backend/test_v5_hitl_pause_resume.py"
    if not _hitl.exists():
        F("T-D THE HITL TESTS WERE REMOVED",
          "tests/backend/test_v5_hitl_pause_resume.py is gone. They are legitimate handler tests; "
          "deleting them was not in scope and removes coverage without replacing it.")
    else:
        _n_tests = len([n for n in ast.walk(ast.parse(_hitl.read_text(encoding='utf-8')))
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and n.name.startswith("test_")])
        if _n_tests != 9:
            F("T-D THE HITL TEST COUNT CHANGED",
              f"{_n_tests} tests, expected 9. This package is not licensed to alter them; a change "
              f"here means the fabricated-state finding (T-035) was 'fixed' rather than recorded.")
        else:
            P(f"T-D the {_n_tests} fabricating HITL tests are untouched, as ruled")
except Exception as exc:  # noqa: BLE001
    NI("T-D NOT EXERCISED", f"{type(exc).__name__}: {exc}")


total = len(ok) + len(bad) + len(ni)
print(f"t032/t035 gate-resident controls attack: {total} checks · {len(ok)} passed · "
      f"{len(bad)} FAILED · {len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("CEILING: this closes TWO controls. The class -- 9 attack/audit files, ~218 assertions, none "
      "invoked by the gate -- is T-037 and remains OPEN. And T-032's control is a DEFAULT, NOT A "
      "BOUNDARY: VIXANA_ALLOW_UNGOVERNED is an env var any in-process caller can set, inheriting "
      "A2/C2b exactly.")
sys.exit(0 if (not bad and not ni) else 1)
