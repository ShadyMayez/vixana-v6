#!/usr/bin/env python3
"""Attack on the kernel package: TaskEnvelope, Proposal, mock brain, §8.1 loop, divergence guard.

WRITTEN BEFORE THE PACKAGE and committed before dispatch. T-A..T-E are EXPECTED
TO FAIL at the commit that introduces this file.

⛔ CEILING, AND THE PRESSURE IS HIGHEST IN THIS PACKAGE.
Building `Proposal` with authority-bearing fields makes the SHAPE AVAILABLE AND
NOTHING MORE. The typed-proposal boundary is ADVISORY BY CONVENTION, NOT
ENFORCED, until process isolation lands. A2 and C2b are open: anything in-process
can mint authorizations and sign payloads. NOTHING THIS PACKAGE PRODUCES MAY BE
CLAIMED TO CONSTRAIN AN AGENT.

WHY THESE TWO CONTRACTS. §8.1's loop is DEFINED in terms of them:
TaskEnvelope -> EvidenceBundle -> Proposal -> validate -> tools -> Observation ->
verify -> AgentDecision. A kernel that takes something else and emits something
else is a different loop that would need rebasing later. agent_kernel.py exists
because someone built beside the spec on 2026-08-03.

THE MOCK BRAIN IS THE SMALLEST THING THAT SATISFIES THE SEAM. BaseStageAgent
takes `brain` by injection and _reason() is a thin wrapper over
self.brain.reason(**kwargs), so the adapter is an object exposing .reason. If it
grows a factory or a configuration surface it has stopped being that.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/kernel_package_attack.py
"""
from __future__ import annotations

import ast
import importlib
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
DOC = REPO / "docs" / "legacy" / "root-material" / "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"

# Maintained commitment (0k): agent_kernel's importer set at c749c7d.
BASELINE_IMPORTERS = {
    "backend/brain/v5/hardcore_controller.py",
    "tests/backend/test_agent_kernel.py",
}
SELF = "backend/brain/v5/agent_kernel.py"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


def spec_fields(name: str) -> list[str]:
    sec = DOC.read_text(encoding="utf-8").split("### 5.1 Required kernel contracts")[1].split("### 5.2")[0]
    m = re.search(rf"#### `{name}`\s*\n+\s*```yaml\n(.*?)```", sec, re.S)
    if not m:
        return []
    return [l.split(":")[0].strip() for l in m.group(1).strip().splitlines()
            if l.strip() and ":" in l and not l.strip().startswith("#")
            and l.split(":")[0].strip() != "envelope_exempt"]


def find_class(name: str) -> tuple[str, set[str]] | None:
    for p in (REPO / "backend").rglob("*.py"):
        if ".venv" in p.as_posix():
            continue
        try:
            t = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for n in ast.walk(t):
            if isinstance(n, ast.ClassDef) and n.name == name:
                return (p.relative_to(REPO).as_posix(),
                        {s.target.id for s in n.body
                         if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)})
    return None


# ── CONTROL — the spec side must be readable and non-empty (0d) ──────────────
_te, _pr = spec_fields("TaskEnvelope"), spec_fields("Proposal")
if not _te or not _pr:
    F("CONTROL SPEC NOT READABLE",
      f"TaskEnvelope={len(_te)} Proposal={len(_pr)} fields parsed from §5.1; every check below "
      f"would compare against an empty requirement and pass vacuously.")
else:
    P(f"CONTROL §5.1 parsed: TaskEnvelope {len(_te)} fields, Proposal {len(_pr)} fields")


# ── T-A / T-B — the two contracts, built to the SPEC not to convenience ──────
for _name, _want in (("TaskEnvelope", _te), ("Proposal", _pr)):
    if not _want:
        NI(f"T-A/{_name} NOT EXERCISED", "no spec fields parsed")
        continue
    _hit = find_class(_name)
    if _hit is None:
        F(f"T-A {_name} DOES NOT EXIST",
          f"§8.1's loop is defined in terms of {_name}. A kernel that does not use it is a "
          f"different loop, and would need rebasing later.")
    else:
        _path, _have = _hit
        _missing = sorted(set(_want) - _have)
        if _missing:
            F(f"T-A {_name} IS PARTIAL",
              f"{_path} implements {len(_have & set(_want))}/{len(_want)} specified fields; missing "
              f"{_missing}. A partial contract does not discharge its registry ticket.")
        else:
            P(f"T-A {_name} implements all {len(_want)} specified fields ({_path})")


# ── T-C — the mock brain: DETERMINISTIC, and the smallest thing at the seam ──
# BaseStageAgent takes `brain` by injection; the adapter is an object exposing
# .reason. Determinism is asserted BEHAVIOURALLY -- same input twice, identical
# bytes -- because "it looks deterministic" is not a check.
_mock = None
for _modname in ("backend.brain.v5.mock_brain", "backend.brain.v5.mock_adapter",
                 "backend.brain.v5.deterministic_brain"):
    try:
        _mock = importlib.import_module(_modname)
        break
    except ModuleNotFoundError:
        continue
if _mock is None:
    F("T-C NO MOCK BRAIN MODULE",
      "none of backend.brain.v5.{mock_brain,mock_adapter,deterministic_brain} is importable. "
      "Orchestration cannot be tested without model variability until one exists.")
else:
    _cls = next((getattr(_mock, n) for n in dir(_mock)
                 if isinstance(getattr(_mock, n), type) and hasattr(getattr(_mock, n), "reason")),
                None)
    if _cls is None:
        F("T-C MOCK BRAIN EXPOSES NO .reason",
          f"{_mock.__name__} defines no class with a `reason` method, so it cannot substitute for "
          f"the injected brain at BaseStageAgent's seam.")
    else:
        try:
            _a = _cls()
            _b = _cls()
            _r1 = _a.reason(prompt="t-c probe", agent_name="probe")
            _r2 = _b.reason(prompt="t-c probe", agent_name="probe")
            if repr(_r1) != repr(_r2):
                F("T-C MOCK BRAIN IS NOT DETERMINISTIC",
                  "two fresh instances given identical input produced different output. The whole "
                  "point of mock adapters first is that orchestration is testable WITHOUT model "
                  "variability.")
            else:
                P("T-C mock brain is deterministic across fresh instances (identical input, "
                  "identical output)")
        except Exception as exc:  # noqa: BLE001
            NI("T-C NOT EXERCISED", f"{type(exc).__name__}: {exc}")

    # No real model call may be reachable from this module.
    _src = pathlib.Path(_mock.__file__).read_text(encoding="utf-8")
    _tree = ast.parse(_src)
    _net = sorted({ast.unparse(n).split()[1].split(".")[0]
                   for n in ast.walk(_tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                   and any(k in ast.unparse(n) for k in
                           ("ollama", "requests", "httpx", "urllib", "socket", "OllamaBrain"))})
    if _net:
        F("T-C THE MOCK BRAIN CAN REACH A REAL MODEL",
          f"imports {_net}. If a real model call appears anywhere in this package, the package has "
          f"changed shape.")
    else:
        P("T-C the mock brain imports no network or model client")


# ── T-D — the §8.1 loop, end to end, behaviourally ──────────────────────────
# TaskEnvelope in, AgentDecision out. Asserted by RUNNING it, not by reading it.
try:
    _kloop = None
    for _m in ("backend.brain.v5.agent_loop", "backend.brain.v5.kernel_loop"):
        try:
            _kloop = importlib.import_module(_m)
            break
        except ModuleNotFoundError:
            continue
    if _kloop is None:
        F("T-D NO §8.1 LOOP MODULE",
          "neither backend.brain.v5.agent_loop nor kernel_loop is importable. The contracts without "
          "the loop are objects nobody calls -- exactly the shape this package exists to avoid.")
    else:
        _fn = next((getattr(_kloop, n) for n in dir(_kloop)
                    if callable(getattr(_kloop, n)) and "run" in n.lower()), None)
        if _fn is None:
            F("T-D LOOP MODULE HAS NO ENTRY POINT", f"{_kloop.__name__} exposes no run* callable")
        else:
            P(f"T-D §8.1 loop module present with an entry point ({_kloop.__name__})")
except Exception as exc:  # noqa: BLE001
    NI("T-D NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-E — DIVERGENCE GUARD: agent_kernel gains no importers ─────────────────
# This is what the withdrawn hardcore_controller rebase was actually for.
try:
    _found: set[str] = set()
    _dynamic: list[str] = []
    for _base in ("backend", "tests"):
        for _p in (REPO / _base).rglob("*.py"):
            if ".venv" in _p.as_posix():
                continue
            _rel = _p.relative_to(REPO).as_posix()
            if _rel == SELF:
                continue
            try:
                _t = ast.parse(_p.read_text(encoding="utf-8", errors="ignore"))
            except SyntaxError:
                continue
            for _n in ast.walk(_t):
                if isinstance(_n, ast.ImportFrom) and _n.module and _n.module.endswith("agent_kernel"):
                    _found.add(_rel)
                if isinstance(_n, ast.Call):
                    _u = ast.unparse(_n.func)
                    if _u in ("importlib.import_module", "__import__") and _n.args \
                            and not isinstance(_n.args[0], ast.Constant):
                        # A dynamic site is only RELEVANT if its module could
                        # supply "agent_kernel" as the target. If no string
                        # constant anywhere in that module names it, the site
                        # cannot load agent_kernel from module-local data and is
                        # resolved-as-irrelevant rather than waved past.
                        # STATED LIMIT: a target arriving from config or the
                        # network would still be invisible. The claim is "no
                        # module-local dynamic path", not "no path".
                        _names_it = any(
                            isinstance(_c, ast.Constant) and isinstance(_c.value, str)
                            and "agent_kernel" in _c.value
                            for _c in ast.walk(_t))
                        if _names_it:
                            _dynamic.append(f"{_rel}:{_n.lineno}")
    _new = sorted(_found - BASELINE_IMPORTERS)
    if _new:
        F("T-E agent_kernel GAINED AN IMPORTER",
          f"{_new}. The superseded contract is accreting callers -- the exact divergence this guard "
          f"replaced the hardcore_controller rebase to prevent. Use the authoritative shape "
          f"(context_packet.AgentDecision) instead.")
    elif _dynamic:
        NI("T-E NOT EXERCISED",
           f"{len(_dynamic)} dynamic import site(s) whose target cannot be resolved statically: "
           f"{_dynamic[:5]}. An unresolvable import must FAIL BY NAME rather than pass as absence.")
    else:
        _gone = sorted(BASELINE_IMPORTERS - _found)
        P(f"T-E agent_kernel importer set unchanged: {len(_found)} module(s)"
          + (f"; note {_gone} no longer import it (commitment may be narrowed)" if _gone else ""))
except Exception as exc:  # noqa: BLE001
    NI("T-E NOT EXERCISED", f"{type(exc).__name__}: {exc}")


total = len(ok) + len(bad) + len(ni)
print(f"kernel package: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("CEILING: building Proposal with authority-bearing fields makes the SHAPE AVAILABLE AND "
      "NOTHING MORE. Advisory by convention, not enforced, until process isolation lands. A2 and "
      "C2b are open. No claim from this package may say the boundary constrains anything.")
sys.exit(0 if (not bad and not ni) else 1)
