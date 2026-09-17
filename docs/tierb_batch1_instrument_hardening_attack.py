#!/usr/bin/env python3
"""Tier B batch 1 — one attack covering three instrument fixes.

WRITTEN BEFORE THE FIXES and committed before dispatch. At the commit that
introduces this file T-1, T-2 and T-3 are EXPECTED TO FAIL.

FIRST APPLICATION OF RULE 0ar. One pre-commitment, one attack, one dispatch, one
gate -- for the whole batch. Four attacks in one package is the instrument
elaboration this tiering exists to stop paying for.

⛔ THE BOUND, AND NO CLOSING CLAIM MAY OVERSTATE IT.
T-038 and T-041 BOTH FAIL CLOSED TODAY. NEITHER HAS PRODUCED A FALSE GREEN. The
exposure is an INSTRUMENT going green over a hollow control -- not a hollow
control. The controls themselves are AST-derived and were proved behaviourally by
the D1-D3 mutations at 1dd75b0.

THE THREE ITEMS
  1  T-039's t032 half: two substring predicates that a COMMENT satisfies
     (0-NAME). Narrowing T-B from two markers to three raised the DIFFICULTY of
     an accidental match, not its KIND.
  2  T-038: the V5 control wraps its call in pytest.raises(Exception), asserting
     "V5 raises, and not the refusal" when its proposition is only "V5 is not
     refused".
  3  T-041: enforcement asserted as an ast.Name REFERENCE rather than an ast.Call
     INVOCATION. `_ = can_resume_to_search` would satisfy it.

WHY 3 IS THE ONE THAT MATTERS. After b2b29cf the ATTACK is stricter than the
GATE-RESIDENT CONTROL it mirrors -- and the gate is what runs on every change.
The stronger instrument runs rarely; the weaker one runs always. That asymmetry
is worse than either predicate alone.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/tierb_batch1_instrument_hardening_attack.py
"""
from __future__ import annotations

import ast
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
T032 = REPO / "docs/t032_t035_independent_gate_resident_controls_attack.py"
CONTROLS = REPO / "tests/backend/test_gate_resident_controls.py"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


# ── CONTROL — both instruments must exist and parse ──────────────────────────
# 0d: if either were missing or unparseable, every check below would report
# "no offending pattern found" and pass without inspecting anything.
TREES: dict[str, ast.AST] = {}
for _p in (T032, CONTROLS):
    try:
        TREES[_p.name] = ast.parse(_p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        F("CONTROL INSTRUMENT UNREADABLE", f"{_p.name}: {type(exc).__name__}: {exc}")
if len(TREES) == 2:
    P(f"CONTROL both instruments parse ({', '.join(sorted(TREES))})")


def source_text_vars(tree: ast.AST) -> set[str]:
    """Names bound to SOURCE TEXT — i.e. iterated out of the SRC mapping.

    Derived from the file's own structure rather than guessed from naming
    conventions, which would be 0-NAME applied to variable names.
    """
    names: set[str] = set()
    for n in ast.walk(tree):
        # `for k, v in SRC.items()` / `{... for k, v in SRC.items()}`
        gens = []
        if isinstance(n, (ast.For, ast.comprehension)):
            gens = [n]
        elif isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            gens = list(n.generators)
        for g in gens:
            it = getattr(g, "iter", None)
            if it is None or "SRC" not in ast.unparse(it):
                continue
            tgt = getattr(g, "target", None)
            if isinstance(tgt, ast.Tuple):
                for i, el in enumerate(tgt.elts):
                    if isinstance(el, ast.Name) and i == 1:   # (path, source)
                        names.add(el.id)
            elif isinstance(tgt, ast.Name):
                names.add(tgt.id)
        # `for s in _asserting.values()` where the dict holds sources
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for g in n.generators:
                if ".values()" in ast.unparse(g.iter) and isinstance(g.target, ast.Name):
                    names.add(g.target.id)
    return names


def string_containment_asserts(tree: ast.AST) -> list[tuple[int, str]]:
    """`<anything> in <source-text variable>` — the 0-NAME shape.

    FIRST VERSION OF THIS PREDICATE WAS TOO NARROW: it required a string LITERAL
    on the left, so it flagged T-C's `'docs/' in _s` pre-filter and MISSED the
    two predicates this batch exists to fix -- T-A's `_refusal in s` and T-B's
    `v in _s`, both of which put a NAME on the left. A check narrower than the
    condition it names is the same error one level up.
    """
    sources_ = source_text_vars(tree)
    out = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Compare) or len(n.ops) != 1:
            continue
        if not isinstance(n.ops[0], ast.In):
            continue
        rhs = n.comparators[0]
        if not (isinstance(rhs, ast.Name) and rhs.id in sources_):
            continue
        out.append((n.lineno, ast.unparse(n)[:90]))
    return out


# ── T-1 — t032's predicates must not assert by string containment ────────────
try:
    _t = TREES.get(T032.name)
    if _t is None:
        NI("T-1 NOT EXERCISED", "t032 attack did not parse")
    else:
        _hits = string_containment_asserts(_t)
        if _hits:
            F("T-1 t032 STILL ASSERTS BY STRING CONTAINMENT",
              f"{_hits}. A comment, docstring or __all__ entry bearing the name satisfies these "
              f"(0-NAME). T-A searches every test module for the refusal name; T-B's marker loop "
              f"does the same for three names. Neither can tell 'mentions the symbol' from "
              f"'asserts the condition'.")
        else:
            P("T-1 t032 asserts structurally — no string-containment predicate remains")
except Exception as exc:  # noqa: BLE001
    NI("T-1 NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-2 (T-038) — the V5 control must not require V5 to raise ────────────────
try:
    _t = TREES.get(CONTROLS.name)
    if _t is None:
        NI("T-2 NOT EXERCISED", "gate-resident controls did not parse")
    else:
        _broad = []
        for _n in ast.walk(_t):
            if not isinstance(_n, ast.With):
                continue
            for _item in _n.items:
                _c = _item.context_expr
                if (isinstance(_c, ast.Call)
                        and ast.unparse(_c.func).endswith("raises")
                        and _c.args
                        and isinstance(_c.args[0], ast.Name)
                        and _c.args[0].id in {"Exception", "BaseException"}):
                    _broad.append(_n.lineno)
        if _broad:
            F("T-2 THE V5 CONTROL REQUIRES V5 TO RAISE",
              f"pytest.raises(Exception) at line(s) {_broad}. The proposition is 'V5 is NOT "
              f"refused'; this asserts the strictly stronger 'V5 raises, and not the refusal'. If "
              f"V5 ever returned early the control would go red for a reason unrelated to what it "
              f"asserts. Fails closed, so it has produced no false green — but it couples the "
              f"control to an incidental behaviour.")
        else:
            P("T-2 the V5 control asserts only that V5 is not refused")
except Exception as exc:  # noqa: BLE001
    NI("T-2 NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-3 (T-041) — enforcement must be an INVOCATION, not a reference ─────────
# Probed by asking what the control's own predicate MATCHES: an isinstance test
# against ast.Name means "the name appears"; against ast.Call means "it is
# called". This is the one item where the attack currently outranks the gate.
try:
    _t = TREES.get(CONTROLS.name)
    if _t is None:
        NI("T-3 NOT EXERCISED", "gate-resident controls did not parse")
    else:
        _name_only = []
        for _n in ast.walk(_t):
            if not isinstance(_n, ast.Call):
                continue
            if ast.unparse(_n.func) != "isinstance" or len(_n.args) != 2:
                continue
            if ast.unparse(_n.args[1]) != "ast.Name":
                continue
            # Does this isinstance(..., ast.Name) sit in a comparison against the
            # guard's name? If so the control accepts a bare reference.
            _line = _n.lineno
            _ctx = [c for c in ast.walk(_t)
                    if isinstance(c, ast.Compare) and c.lineno == _line
                    and any(isinstance(cm, ast.Constant) and cm.value == "can_resume_to_search"
                            for cm in c.comparators)]
            if _ctx:
                _name_only.append(_line)
        if _name_only:
            F("T-3 ENFORCEMENT ACCEPTS A REFERENCE, NOT AN INVOCATION",
              f"line(s) {_name_only} match isinstance(node, ast.Name) for 'can_resume_to_search'. "
              f"`_ = can_resume_to_search` inside transition() would satisfy that. A reference is "
              f"not an invocation. Since b2b29cf the ATTACK requires an ast.Call while this "
              f"GATE-RESIDENT control does not -- the stronger instrument runs rarely and the "
              f"weaker one runs on every change.")
        else:
            P("T-3 enforcement requires an invocation (ast.Call), matching the attack's strictness")
except Exception as exc:  # noqa: BLE001
    NI("T-3 NOT EXERCISED", f"{type(exc).__name__}: {exc}")


total = len(ok) + len(bad) + len(ni)
print(f"tier-B batch 1 instrument hardening: {total} checks · {len(ok)} passed · {len(bad)} FAILED "
      f"· {len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("BOUND: T-038 and T-041 both FAIL CLOSED today. Neither has produced a false green. The "
      "exposure is an instrument going green over a hollow control, not a hollow control.")
sys.exit(0 if (not bad and not ni) else 1)
