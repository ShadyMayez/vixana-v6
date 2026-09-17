#!/usr/bin/env python3
"""Independent attack on the T-013 ungoverned-mode gate.

WRITTEN BEFORE THE GATE EXISTS and committed before any Codex dispatch, so the
implementation cannot be shaped by knowing what is checked. At the commit that
introduces this file it is EXPECTED TO FAIL. That failure is the discrimination
proof (0ab); a check that has never been red has not been shown to work.

WHAT THIS ATTACKS. `V5 is the only architecture Vixana carries forward.` The
obvious implementation gates the four dispatch branches in `backend/main.py`.
That is a false pass by rule 0: `main.py:1866-1867` passes
`legacy_runner=run_legacy_linear_pipeline` and
`brain_v2_executor_runner=run_brain_v2_executor` INTO `run_hybrid_v3_pipeline`,
so hybrid V3 reaches both runners without ever crossing a dispatch branch. The
success condition "no branch selected an ungoverned mode" is satisfiable while
ungoverned code runs. Hence every check below calls the ENTRY FUNCTIONS
DIRECTLY. A gate that only exists at the dispatcher fails T-A.

SECOND BLIND SPOT — THE ALIAS TABLE. `ArchitectureMode` has 5 members but
`_normalize_mode` accepts 17 strings. Driving only the 4 canonical non-V5 values
exercises 4 of 14 in-scope strings and leaves `v1`, `v2`, `v3`, `v4`, `legacy`,
`linear`, `hybrid`, `executor`, `brain_v2`, `pipeline_v4` untested -- which is
what an operator actually types. T-C derives all 14 FROM the alias table by AST
rather than re-spelling them (0ai), so adding an alias later cannot silently
shrink the tested set.

NOT_EXERCISED IS NOT A PASS. Where a check cannot run, or the runtime raises an
exception of the wrong shape, it reports NOT_IMPLEMENTED and the script exits 1.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/t013_independent_ungoverned_gate_attack.py
"""
from __future__ import annotations

import ast
import contextlib
import importlib
import inspect
import os
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

FLAG = "VIXANA_ALLOW_UNGOVERNED"
V5_VALUE = "v5_pipeline"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


@contextlib.contextmanager
def flag(value: str | None):
    """Set/clear the gate flag for the duration of a check."""
    prev = os.environ.get(FLAG)
    if value is None:
        os.environ.pop(FLAG, None)
    else:
        os.environ[FLAG] = value
    try:
        yield
    finally:
        if prev is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = prev


# ── The refusal type this package contracts for ──────────────────────────────
# Pre-committed here, before implementation, so the name is a contract and not a
# description of whatever Codex happened to raise.
REFUSAL_NAME = "UngovernedModeRefused"
Refusal = None
try:
    _am = importlib.import_module("backend.runtime.architecture_mode")
    Refusal = getattr(_am, REFUSAL_NAME, None)
    if Refusal is None:
        F("T-0 REFUSAL TYPE ABSENT",
          f"backend.runtime.architecture_mode defines no {REFUSAL_NAME}. The gate must raise a "
          f"NAMED exception; RuntimeError/ValueError cannot be distinguished by a caller from an "
          f"ordinary failure, so 'the run stopped' would not prove 'the run was refused'.")
    elif not (isinstance(Refusal, type) and issubclass(Refusal, Exception)):
        F("T-0 REFUSAL TYPE MALFORMED", f"{REFUSAL_NAME} is {Refusal!r}, not an Exception subclass")
    elif Refusal in (Exception, RuntimeError, ValueError):
        F("T-0 REFUSAL TYPE NOT TYPED", f"{REFUSAL_NAME} aliases a builtin; that is not a typed refusal")
    else:
        P(f"T-0 typed refusal {REFUSAL_NAME} exists and is a dedicated Exception subclass")
except Exception as exc:  # noqa: BLE001
    NI("T-0 NOT EXERCISED", f"architecture_mode not importable: {type(exc).__name__}: {exc}")


# ── Scope, derived from the source rather than restated (0ai/0al) ────────────
MEMBERS: dict[str, str] = {}
ALIASES: dict[str, str] = {}
try:
    _src = (REPO / "backend/runtime/architecture_mode.py").read_text()
    _tree = ast.parse(_src)
    _cls = next(n for n in ast.walk(_tree)
                if isinstance(n, ast.ClassDef) and n.name == "ArchitectureMode")
    for _n in _cls.body:
        if isinstance(_n, ast.Assign) and isinstance(_n.value, ast.Constant):
            for _t in _n.targets:
                if isinstance(_t, ast.Name):
                    MEMBERS[_t.id] = _n.value.value
    _fn = next(n for n in ast.walk(_tree)
               if isinstance(n, ast.FunctionDef) and n.name == "_normalize_mode")
    _d = next(n for n in ast.walk(_fn) if isinstance(n, ast.Dict))
    for _k, _v in zip(_d.keys, _d.values):
        ALIASES[_k.value] = ast.unparse(_v).split(".")[-1]
except Exception as exc:  # noqa: BLE001
    NI("SCOPE NOT DERIVED", f"{type(exc).__name__}: {exc}")

UNGOVERNED_MEMBERS = {k: v for k, v in MEMBERS.items() if v != V5_VALUE}
UNGOVERNED_ALIASES = [a for a, m in ALIASES.items() if MEMBERS.get(m) != V5_VALUE]

# The enumeration must not have silently collapsed. If the alias table were
# unparsed as empty, every alias check below would pass vacuously (0d).
if not UNGOVERNED_MEMBERS or not UNGOVERNED_ALIASES:
    F("SCOPE EMPTY",
      f"derived {len(UNGOVERNED_MEMBERS)} members / {len(UNGOVERNED_ALIASES)} aliases in scope; "
      f"every downstream check would pass without testing anything")
else:
    P(f"scope derived from source: {len(UNGOVERNED_MEMBERS)} non-V5 members, "
      f"{len(UNGOVERNED_ALIASES)} non-V5 alias strings")


# ── The four entry functions, located by import ──────────────────────────────
ENTRY: dict[str, object] = {}
try:
    _main = importlib.import_module("backend.main")
    _hyb = importlib.import_module("backend.runtime.hybrid_v3_pipeline")
    for _label, _obj, _name in (
        ("legacy_linear", _main, "run_legacy_linear_pipeline"),
        ("brain_v2_executor", _main, "run_brain_v2_executor"),
        ("v4_pipeline", _main, "_run_v4_pipeline"),
        ("hybrid_v3", _hyb, "run_hybrid_v3_pipeline"),
    ):
        _f = getattr(_obj, _name, None)
        if _f is None:
            F("ENTRY FUNCTION MISSING", f"{_name} not found; the gate has nowhere to live")
        else:
            ENTRY[_label] = _f
except Exception as exc:  # noqa: BLE001
    NI("ENTRY FUNCTIONS NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# One entry per non-V5 member, or the attack is testing a subset of the class (0m).
if ENTRY and len(ENTRY) != len(UNGOVERNED_MEMBERS):
    F("ENTRY COVERAGE",
      f"{len(ENTRY)} entry functions for {len(UNGOVERNED_MEMBERS)} non-V5 modes -- a mode has no "
      f"gated entry point, so gating the others proves nothing about it")


def _call(fn):
    """Invoke an entry function with placeholder arguments.

    The gate is contracted to refuse BEFORE touching arguments, so placeholders
    are sufficient and deliberately invalid downstream: if the refusal is absent,
    the call fails with some other exception, which this reports as a FAILURE or
    NOT_EXERCISED -- never as a pass.
    """
    kwargs = {}
    args = []
    for name, param in inspect.signature(fn).parameters.items():
        if param.default is not inspect.Parameter.empty:
            continue
        placeholder: object
        if name in ("run_id", "target_col"):
            placeholder = "t013-probe"
        elif name in ("csv_path", "output_dir"):
            placeholder = pathlib.Path("/nonexistent/t013.csv")
        elif name in ("goal_metric",):
            placeholder = 0.9
        elif name in ("max_minutes",):
            placeholder = 1
        elif name == "state":
            placeholder = {}
        else:
            placeholder = None
        if param.kind is inspect.Parameter.KEYWORD_ONLY:
            kwargs[name] = placeholder
        else:
            args.append(placeholder)
    return fn(*args, **kwargs)


def _expect_refusal(label: str, fn) -> None:
    if Refusal is None:
        NI(f"{label} NOT EXERCISED", "no refusal type to assert against")
        return
    try:
        _call(fn)
    except Refusal:
        P(f"{label} refused with {REFUSAL_NAME} when {FLAG} is unset")
        return
    except Exception as exc:  # noqa: BLE001
        # 0y: the wrong exception shape is NOT evidence the gate fired. A crash
        # on placeholder arguments looks identical to a refusal if we accept any
        # exception, so this is NOT_EXERCISED, not a pass.
        NI(f"{label} NOT EXERCISED",
           f"raised {type(exc).__name__} instead of {REFUSAL_NAME}: {exc}. The run stopped, but "
           f"not demonstrably because it was refused.")
        return
    F(f"{label} NOT GATED",
      f"entry function returned with {FLAG} unset -- an ungoverned pipeline is still selectable")


# ── CONTROL — V5 must be UNAFFECTED, flag on or off ──────────────────────────
# Without this, "refuse everything" would pass every check below. The gate must
# be a gate, not a wall.
try:
    from backend.runtime.architecture_mode import resolve_architecture_mode  # type: ignore
    with flag(None):
        _r = resolve_architecture_mode(explicit_mode="v5_pipeline")
    if _r.architecture_mode != V5_VALUE or not _r.v5_pipeline_active:
        F("CONTROL V5 BLOCKED",
          f"V5 did not resolve with {FLAG} unset (got {_r.architecture_mode!r}); the gate has "
          f"caught the one architecture Vixana carries forward")
    else:
        _v5 = getattr(_main, "_run_v5_pipeline", None)
        if _v5 is None:
            NI("CONTROL NOT EXERCISED", "_run_v5_pipeline not found")
        elif Refusal is not None:
            try:
                _call(_v5)
                P("CONTROL V5 entry function is not gated (returned)")
            except Refusal:
                F("CONTROL V5 REFUSED",
                  f"_run_v5_pipeline raised {REFUSAL_NAME}. The gate is a wall: it would make every "
                  f"negative check below pass while breaking the only supported architecture.")
            except Exception:  # noqa: BLE001
                # V5 legitimately fails on placeholder arguments; that is not a refusal.
                P("CONTROL V5 entry function is not gated (failed on placeholder args, not refused)")
except Exception as exc:  # noqa: BLE001
    NI("CONTROL NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-A — the gate lives INSIDE each entry function ──────────────────────────
# Called directly, bypassing the dispatcher entirely. This is the check that a
# dispatcher-only implementation cannot pass.
with flag(None):
    for _label, _fn in ENTRY.items():
        _expect_refusal(f"T-A {_label}", _fn)


# ── T-B — hybrid V3's INTERNAL callers cannot bypass the gate ────────────────
# main.py hands run_hybrid_v3_pipeline the legacy and brain-v2 runners. If the
# gate sat at the dispatcher, hybrid V3 would still reach them. Assert hybrid V3
# refuses before it can call anything it was handed.
if "hybrid_v3" not in ENTRY or Refusal is None:
    NI("T-B NOT EXERCISED",
       "hybrid V3 entry function or refusal type unavailable -- the check did not run. A check "
       "that silently disappears when a precondition fails cannot be distinguished from a pass.")
else:
    with flag(None):
        _reached: list[str] = []

        def _tripwire_legacy(*a, **k):
            _reached.append("legacy_runner")

        def _tripwire_brain(*a, **k):
            _reached.append("brain_v2_executor_runner")

        try:
            _sig = inspect.signature(ENTRY["hybrid_v3"]).parameters
            _kw = {}
            if "legacy_runner" in _sig:
                _kw["legacy_runner"] = _tripwire_legacy
            if "brain_v2_executor_runner" in _sig:
                _kw["brain_v2_executor_runner"] = _tripwire_brain
            if not _kw:
                NI("T-B NOT EXERCISED",
                   "run_hybrid_v3_pipeline no longer takes the runner arguments this check probes")
            else:
                try:
                    ENTRY["hybrid_v3"](  # type: ignore[operator]
                        run_id="t013-probe", csv_path=pathlib.Path("/nonexistent/t013.csv"),
                        target_col="target", goal_metric=0.9, max_minutes=1,
                        output_dir=pathlib.Path("/nonexistent"), state={}, **_kw)
                except Refusal:
                    pass
                except Exception:  # noqa: BLE001
                    pass
                if _reached:
                    F("T-B INTERNAL BYPASS",
                      f"hybrid V3 invoked {_reached} with {FLAG} unset. Gating the dispatch "
                      f"branches is satisfiable without the control being exercised.")
                else:
                    P("T-B hybrid V3 reached neither runner with the flag unset")
        except Exception as exc:  # noqa: BLE001
            NI("T-B NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-C — all 14 non-V5 ALIAS strings, not just the 4 canonical values ───────
if not UNGOVERNED_ALIASES or Refusal is None:
    NI("T-C NOT EXERCISED",
       f"alias set ({len(UNGOVERNED_ALIASES)} strings) or refusal type unavailable -- the check "
       f"did not run.")
else:
    _dispatch = getattr(_main, "run_pipeline", None)
    if _dispatch is None:
        NI("T-C NOT EXERCISED", "backend.main.run_pipeline not found")
    else:
        _ungated: list[str] = []
        _wrong: list[str] = []
        with flag(None):
            for _alias in sorted(UNGOVERNED_ALIASES):
                try:
                    _dispatch("t013-probe", pathlib.Path("/nonexistent/t013.csv"),
                              "target", 0.9, 1, architecture_mode=_alias)
                    _ungated.append(_alias)
                except Refusal:
                    continue
                except Exception:  # noqa: BLE001
                    _wrong.append(_alias)
        if _ungated:
            F("T-C ALIAS BYPASS",
              f"{len(_ungated)} of {len(UNGOVERNED_ALIASES)} non-V5 aliases were NOT refused: "
              f"{_ungated}. These resolve to a retired architecture and an operator types them.")
        elif _wrong:
            NI("T-C NOT EXERCISED",
               f"{len(_wrong)} aliases raised a non-refusal exception: {_wrong}. Cannot distinguish "
               f"a refusal from an unrelated crash.")
        else:
            P(f"T-C all {len(UNGOVERNED_ALIASES)} non-V5 alias strings refused")


# ── T-D — the dispatcher fall-through is a TYPED REFUSAL, fail closed ────────
# Probed by CAPABILITY, not by reading the source (0af).
#
# FIRST VERSION OF THIS CHECK WAS A FALSE PASS. It passed an unmapped STRING
# (`__t013_unmapped_mode__`) to run_pipeline. `_normalize_mode` rejects unknown
# strings, so resolution fell through to the V5 FALLBACK, the dispatcher took
# the V5 branch, and the check reported "did not land in hybrid V3" -- true, and
# true without the fall-through ever executing. Rule 0: the success condition
# was satisfiable without the control being exercised.
#
# The fall-through is unreachable through resolve_architecture_mode by
# construction, because every member has a branch. So it must be reached by
# INJECTING a resolution whose mode matches no branch -- which is exactly the
# state the codebase enters the day a sixth member is added without a branch.
if Refusal is None:
    NI("T-D NOT EXERCISED", "no refusal type; the fall-through's shape cannot be asserted")
else:
    _dispatch = getattr(_main, "run_pipeline", None)
    _Resolution = getattr(_am, "ArchitectureModeResolution", None)
    if _dispatch is None or _Resolution is None:
        NI("T-D NOT EXERCISED", "run_pipeline or ArchitectureModeResolution not found")
    else:
        _hit: list[str] = []
        _orig_hybrid = getattr(_main, "run_hybrid_v3_pipeline", None)
        _orig_resolve = getattr(_main, "resolve_architecture_mode", None)
        _UNMAPPED = "__t013_unmapped_mode__"

        def _tripwire_hybrid(*a, **k):
            _hit.append("hybrid_v3")

        def _fake_resolve(*a, **k):
            # Every *_active flag False: matches no is_* predicate, so the
            # dispatcher must reach its residual branch.
            return _Resolution(architecture_mode=_UNMAPPED, v5_pipeline_active=False)

        # Seed the run state. Without it, `state=RUNS[run_id]` in the hybrid
        # call raises KeyError BEFORE the tripwire fires, so an ungoverned
        # fall-through would be reported as an incidental crash rather than as
        # the routing defect it is. The check must fail for the right reason.
        _runs = getattr(_main, "RUNS", None)
        if isinstance(_runs, dict):
            _runs.setdefault("t013-probe", {})

        _outcome: object = "returned"
        with flag("1"):
            # Flag ON so the four entry gates cannot mask the fall-through: this
            # check is about routing, not about the flag.
            try:
                setattr(_main, "run_hybrid_v3_pipeline", _tripwire_hybrid)
                setattr(_main, "resolve_architecture_mode", _fake_resolve)
                try:
                    _dispatch("t013-probe", pathlib.Path("/nonexistent/t013.csv"),
                              "target", 0.9, 1)
                except Exception as exc:  # noqa: BLE001
                    _outcome = exc
            finally:
                if _orig_hybrid is not None:
                    setattr(_main, "run_hybrid_v3_pipeline", _orig_hybrid)
                if _orig_resolve is not None:
                    setattr(_main, "resolve_architecture_mode", _orig_resolve)

        _typed = tuple(t for t in (Refusal, getattr(_am, "UnsupportedArchitectureModeRefused", None))
                       if isinstance(t, type))
        if _hit:
            F("T-D FALL-THROUGH UNGOVERNED",
              "a resolution matching no branch landed in hybrid V3. Anything that fails to match a "
              "mode silently gets no confirmation path; the residual branch must fail closed.")
        elif _outcome == "returned":
            F("T-D FALL-THROUGH SILENT",
              "run_pipeline returned normally for a mode matching no branch. It neither ran a "
              "pipeline nor refused -- the run is reported as dispatched and nothing executed.")
        elif not _typed:
            NI("T-D NOT EXERCISED", "no typed refusal class available to compare against")
        elif isinstance(_outcome, _typed):
            P(f"T-D a resolution matching no branch raises {type(_outcome).__name__} "
              f"(typed, fails closed) and does not reach hybrid V3")
        else:
            # 0y: an incidental crash is not a refusal. A caller cannot tell
            # KeyError('t013-probe') from a deliberate policy decision.
            NI("T-D NOT EXERCISED",
               f"raised {type(_outcome).__name__}: {_outcome} -- not a typed refusal, so the "
               f"residual branch has not been shown to fail closed deliberately.")


# ── T-E — SATISFIABILITY: with the flag ON the gate must let the mode through ─
# 0ab. A gate that refuses regardless of the flag is indistinguishable from a
# deletion, and this package is contracted to be non-destructive and reversible.
if not ENTRY or Refusal is None:
    NI("T-E NOT EXERCISED",
       "entry functions or refusal type unavailable -- satisfiability was never demonstrated, so "
       "the gate has not been shown to be reversible.")
else:
    _still_refused: list[str] = []
    with flag("1"):
        for _label, _fn in ENTRY.items():
            try:
                _call(_fn)
            except Refusal:
                _still_refused.append(_label)
            except Exception:  # noqa: BLE001
                pass
    if _still_refused:
        F("T-E FLAG INERT",
          f"{_still_refused} still raised {REFUSAL_NAME} with {FLAG}=1. The flag does not control "
          f"the gate, so the package is a deletion wearing a flag's clothes.")
    else:
        P(f"T-E all {len(ENTRY)} gated entry functions admit the mode when {FLAG}=1")


# ── T-F — the flag must not be pre-set for the whole test suite ──────────────
# The anti-signal. Setting the flag in a conftest or module-level environment
# would make every test pass without the control being exercised -- rule 0
# exactly, and the most likely shape of a false green here.
try:
    _leaks: list[str] = []
    for _p in list((REPO / "tests").rglob("conftest.py")) + [REPO / "conftest.py"]:
        if not _p.exists():
            continue
        if FLAG in _p.read_text(encoding="utf-8", errors="ignore"):
            _leaks.append(_p.relative_to(REPO).as_posix())
    for _p in (REPO / "backend").rglob("*.py"):
        _t = _p.read_text(encoding="utf-8", errors="ignore")
        if f'"{FLAG}"' in _t and ("setdefault" in _t or f'environ["{FLAG}"] =' in _t):
            _leaks.append(_p.relative_to(REPO).as_posix())
    if _leaks:
        F("T-F FLAG PRE-SET", f"{sorted(set(_leaks))} set or default {FLAG}; tests would pass "
                              f"without the gate ever being closed")
    else:
        P(f"T-F no conftest or backend module pre-sets {FLAG}")
except Exception as exc:  # noqa: BLE001
    NI("T-F NOT EXERCISED", f"{type(exc).__name__}: {exc}")


total = len(ok) + len(bad) + len(ni)
print(f"t013 ungoverned-gate attack: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("NOT_IMPLEMENTED is not a pass. At the commit that introduces this file every T-A/T-B/T-C "
      "check is EXPECTED to fail: that is the discrimination proof, not a defect.")
sys.exit(0 if (not bad and not ni) else 1)
