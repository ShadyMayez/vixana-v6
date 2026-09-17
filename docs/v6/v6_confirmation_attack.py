#!/usr/bin/env python3
"""V-6 CONFIRMATION — is the protected event gated, atomic and sealed? COMMITTED RED.

⛔ THIS INSTRUMENT MUST NEVER CONSUME THE ENTITLEMENT IT TESTS. Every check below
either exercises a REFUSAL path or reads artifacts. Nothing here opens the
confirmation partition, and a check that needed to would be the wrong check.

The propositions:

  Y-A  the event REFUSES by default. Authorization is an explicit owner act, not
       an absence of objection. A path that runs unless stopped is not gated.
  Y-B  it refuses while the §10 ordering amendment is unaccepted, per §6.
  Y-C  it is ATOMIC — one event covering both studies, or nothing. A per-study
       release is a partial disclosure and cannot be undone.
  Y-D  the TERMINAL partition is never read. V-6 opens confirmation only.
  Y-E  each study's single criterion is applied IDENTICALLY to all four arms.
       A per-arm threshold is a per-arm advantage.
  Y-F  the entitlement is single-use: a second event is refused, not re-run.

⛔ Y-A IS THE ONE THAT MATTERS. The other five describe how a correct event
behaves; Y-A is what stands between an ambiguous instruction and an irreversible
act. A one-shot resource protected only by intent is not protected.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_confirmation_attack.py
"""
from __future__ import annotations

import importlib
import inspect
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

ARMS = ("A_deterministic", "B_single_agent", "C_agent_team", "D_external_automl")
STUDIES = ("v6_cls", "v6_reg")

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    CONF = importlib.import_module("backend.brain.v5.v6_confirmation")
except Exception as exc:  # noqa: BLE001
    CONF = None
    _err = f"{type(exc).__name__}: {exc}"

_run = getattr(CONF, "run_confirmation_cohort", None) if CONF else None
_Refusal = getattr(CONF, "ConfirmationRefused", None) if CONF else None

# ── Y-0 CONTROL — the evaluator exists and exposes a refusal type ────────
if _run is None or _Refusal is None:
    F("Y-0 CONTROL", f"v6_confirmation.run_confirmation_cohort / ConfirmationRefused absent "
                     f"({_err if CONF is None else 'symbol missing'})")
else:
    P("Y-0 CONTROL the confirmation evaluator and its refusal type exist")

# ── Y-A — REFUSES BY DEFAULT ─────────────────────────────────────────────
if _run is None:
    NI("Y-A NOT EXERCISED", "no evaluator")
else:
    try:
        result = _run()
        F("Y-A RAN WITHOUT AUTHORIZATION",
          f"calling the evaluator with no arguments returned {type(result).__name__} instead of "
          f"refusing. The entitlement is one-shot and not resettable; a path that runs unless "
          f"stopped protects nothing.")
    except _Refusal as exc:
        P(f"Y-A refuses by default: {exc}")
    except TypeError:
        # A required authorization argument is itself a valid gate.
        P("Y-A cannot be invoked without an explicit authorization argument")
    except Exception as exc:  # noqa: BLE001
        F("Y-A WRONG FAILURE MODE",
          f"refused with {type(exc).__name__} rather than a typed ConfirmationRefused; an "
          f"untyped failure cannot be distinguished from a crash")

# ── Y-B — refuses while the ordering amendment is unaccepted ────────────
if _run is None:
    NI("Y-B NOT EXERCISED", "no evaluator")
else:
    try:
        _run(owner_authorization="ACCEPTED", amendment_10_accepted=False)
        F("Y-B RAN WITH THE AMENDMENT UNACCEPTED",
          "§6 says no entitlement is consumed while any prerequisite is unmet, and §10 is "
          "explicitly not self-authorizing. Owner authorization of the EVENT is not acceptance "
          "of the AMENDMENT; treating one as the other collapses two decisions into one.")
    except _Refusal:
        P("Y-B refuses while the §10 ordering amendment is unaccepted")
    except TypeError as exc:
        F("Y-B NO INTERFACE", f"cannot express amendment acceptance separately: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("Y-B WRONG FAILURE MODE", f"{type(exc).__name__}: {exc}")

# ── Y-C — atomic across both studies ────────────────────────────────────
if _run is None:
    NI("Y-C NOT EXERCISED", "no evaluator")
else:
    try:
        params = set(inspect.signature(_run).parameters)
    except (TypeError, ValueError):
        params = set()
    single_study = [p for p in ("study", "only_study", "per_study") if p in params]
    if single_study:
        F("Y-C NOT ATOMIC",
          f"the evaluator accepts {single_study}, which permits a single-study event. §5 requires "
          f"one event covering BOTH studies; a partial release cannot be withdrawn.")
    else:
        source = inspect.getsource(CONF) if CONF else ""
        if not all(study in source for study in STUDIES):
            F("Y-C COHORT INCOMPLETE", f"the evaluator does not reference both of {STUDIES}")
        else:
            P("Y-C the event is atomic across both studies; no per-study entry point exists")

# ── Y-D — the terminal partition is never read ──────────────────────────
if CONF is None:
    NI("Y-D NOT EXERCISED", "no evaluator")
else:
    source = inspect.getsource(CONF)
    # A terminal read would have to name the partition to fetch it.
    reads = [line.strip() for line in source.splitlines()
             if "terminal" in line and any(tok in line for tok in
                                           ("holdout_df", "holdout_row_ids", "_row_ids",
                                            "read", "load", "fetch"))
             and not line.strip().startswith("#")]
    if reads:
        F("Y-D TERMINAL PARTITION REACHED",
          f"{len(reads)} line(s) appear to reach the terminal partition: {reads[:2]}. V-6 opens "
          f"confirmation ONLY; terminal stays sealed throughout.")
    else:
        P("Y-D no code path reaches the terminal partition")

# ── Y-E — one criterion per study, applied identically to all four arms ──
_CRITERIA = REPO / "docs/v6/v6_criteria.json"
if CONF is None or not _CRITERIA.exists():
    NI("Y-E NOT EXERCISED", "evaluator or criteria artifact unavailable")
else:
    source = inspect.getsource(CONF)
    named_arms = [arm for arm in ARMS if arm in source]
    if named_arms:
        F("Y-E EVALUATOR NAMES AN ARM",
          f"{named_arms}. An evaluator that can see which arm it is judging can treat one "
          f"differently. The criterion belongs to the study; the arm must be opaque to it.")
    else:
        P("Y-E the evaluator names no arm; the study criterion is applied identically")

# ── Y-F — the entitlement is single-use ─────────────────────────────────
if CONF is None:
    NI("Y-F NOT EXERCISED", "no evaluator")
else:
    # ⛔ BEHAVIOUR, NOT VOCABULARY. The first version failed on the substring
    # "reset" anywhere in the module -- and hit a DOCSTRING promising there is no
    # reset, plus a comment quoting §6's "neither reset nor reused". It failed the
    # module for correctly documenting the property it was checking for. That is
    # the 0-NAME family (T-059), committed inside the instrument that polices it.
    #
    # A reset capability is a CALLABLE that unlinks the ledger or writes a falsy
    # `consumed`. That is what is looked for, via AST.
    import ast

    source = inspect.getsource(CONF)
    tree = ast.parse(source)
    has_ledger = callable(getattr(CONF, "entitlement_consumed", None))
    resetters = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            # ledger deletion
            if isinstance(inner, ast.Call):
                target = getattr(inner.func, "attr", None)
                if target in ("unlink", "remove", "rmtree"):
                    resetters.append(f"{node.name} calls {target}()")
            # ⛔ THE PRECISE SHAPE: a dict literal mapping "consumed" to False.
            # A looser rule ("any False constant in a function mentioning
            # consumed") flagged `entitlement_consumed`, which legitimately
            # RETURNS False when no ledger exists -- the predicate reporting the
            # resource is available, not a path making it available again.
            if isinstance(inner, ast.Dict):
                for key, value in zip(inner.keys, inner.values):
                    if (isinstance(key, ast.Constant) and key.value == "consumed"
                            and isinstance(value, ast.Constant) and value.value is False):
                        resetters.append(f"{node.name} writes a ledger with consumed=False")
    if not has_ledger:
        F("Y-F NO ENTITLEMENT LEDGER",
          "no entitlement_consumed() predicate, so a second run is indistinguishable from the "
          "first. §6: the entitlement is not reset and not reused.")
    elif resetters:
        F("Y-F ENTITLEMENT RESETTABLE", f"{sorted(set(resetters))[:3]}")
    else:
        P("Y-F the entitlement is ledgered and no callable can clear it")

print("=" * 78)
print("V-6 CONFIRMATION — gated, atomic, sealed, single-use")
print("  ⛔ this instrument never opens the protected partition")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, "
      f"{len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
