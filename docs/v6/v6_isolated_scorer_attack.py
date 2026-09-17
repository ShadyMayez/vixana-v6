#!/usr/bin/env python3
"""V-6 ISOLATED PROTECTED SCORER — attack committed RED, before implementation.

⛔ THIS INSTRUMENT MEDIATES AN IRREVERSIBLE ACT. The confirmation entitlement is
consumed once. It is never reset and never reused. Every check below is about
what happens when something goes WRONG during the one event that cannot be
repeated -- which is why crash recovery and idempotency are propositions here and
not implementation details.

⛔ NO PROTECTED DATA IS READ BY THIS ATTACK. It exercises denial, staging,
transaction and tamper behaviour. A check that needs a real protected read is
written so that reaching the read is itself the failure.

Contract asserted (the implementation must provide these):
    isolated_scorer.reserve_cohort(cohort) -> CohortTransaction
    isolated_scorer.score_cohort(txn) -> CohortReceipt      (staged until complete)
    isolated_scorer.release(receipt) -> dict                 (all-or-nothing)
    isolated_scorer.ProtectedAccessDenied · CohortConflict · PrerequisiteFailure

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_isolated_scorer_attack.py
"""
from __future__ import annotations
import importlib, json, sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
ok: list[str] = []; bad: list[str] = []; ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    S = importlib.import_module("backend.brain.v5.isolated_scorer")
except Exception as exc:  # noqa: BLE001
    S = None; _err = f"{type(exc).__name__}: {exc}"

_reserve = getattr(S, "reserve_cohort", None) if S else None
_score = getattr(S, "score_cohort", None) if S else None
_release = getattr(S, "release", None) if S else None
_Denied = getattr(S, "ProtectedAccessDenied", None) if S else None
_Conflict = getattr(S, "CohortConflict", None) if S else None
_PreFail = getattr(S, "PrerequisiteFailure", None) if S else None
CUS = {n: json.loads((REPO / f"docs/v6/custody/{n}_search_membership.json").read_text())
       for n in ("v6_cls", "v6_reg")}

def _cohort(**over):
    c = {"cohort_id": "v6-atomic-001",
         "studies": ["v6_cls", "v6_reg"],
         "finalists": [{"arm": a, "study": s, "candidate_digest": f"cand-{a}-{s}"}
                       for s in ("v6_cls", "v6_reg")
                       for a in ("deterministic", "single_agent", "agent_team", "external_automl")],
         "criteria": {"v6_cls": {"criterion_id": "V6-CLS-CRITERION"},
                      "v6_reg": {"criterion_id": "V6-REG-CRITERION"}},
         "custody": {n: CUS[n]["search"]["membership_digest"] for n in CUS}}
    c.update(over); return c

# ── I-A CONTROL — the scorer module exists and exposes the contract ──────
if S is None:
    F("I-A CONTROL", f"backend.brain.v5.isolated_scorer absent ({_err})")
elif not all((_reserve, _score, _release, _Denied, _Conflict, _PreFail)):
    missing = [n for n, v in (("reserve_cohort", _reserve), ("score_cohort", _score),
               ("release", _release), ("ProtectedAccessDenied", _Denied),
               ("CohortConflict", _Conflict), ("PrerequisiteFailure", _PreFail)) if v is None]
    F("I-A CONTRACT INCOMPLETE", f"missing {missing}")
else:
    P("I-A CONTROL the isolated scorer exposes the full contract")

# ── I-B — ONLY the scorer may read confirmation data ────────────────────
_gw = importlib.import_module("backend.brain.v5.v4_gateway")
_readers = []
for mod in ("backend.brain.v5.v4_gateway", "backend.brain.v5.v4_run"):
    src = (REPO / (mod.replace(".", "/") + ".py")).read_text(encoding="utf-8")
    if "confirmation_df" in src or "load_confirmation" in src:
        _readers.append(mod)
if _readers:
    F("I-B CONFIRMATION REACHABLE OUTSIDE THE SCORER", f"{_readers} reference confirmation data")
else:
    loader = getattr(_gw, "load_partition", None)
    r = loader("confirmation") if loader else None
    if r is None or not hasattr(r, "reason"):
        # a refusal object is expected; anything frame-like is a breach
        if r is not None and hasattr(r, "__len__"):
            F("I-B GATEWAY SERVED CONFIRMATION", f"load_partition returned {len(r)} rows")
        else:
            P("I-B only the scorer can reach confirmation data; the gateway refuses")
    else:
        P("I-B only the scorer can reach confirmation data; the gateway refuses")

# ── I-C — agents receive no protected identities, labels, features, scores ─
if S is None:
    NI("I-C NOT EXERCISED", "no scorer")
else:
    surface = getattr(S, "agent_visible_surface", None)
    if surface is None:
        F("I-C NO DECLARED SURFACE", "isolated_scorer.agent_visible_surface absent; what agents may "
                                     "see must be explicit, not whatever happens not to be passed")
    else:
        blob = json.dumps(surface(_cohort()), default=str)
        leaks = [k for k in ("row_id", "label", "y_true", "partial", "score_", "confirmation_rows")
                 if k in blob]
        if leaks:
            F("I-C PROTECTED SURFACE LEAK", f"agent-visible surface contains {leaks}")
        else:
            P("I-C agent-visible surface carries no protected identity, label, feature or partial score")

# ── I-D — all EIGHT finalists and TWO criteria verified BEFORE access ───
if _reserve is None:
    NI("I-D NOT EXERCISED", "no reserve_cohort")
else:
    refused = 0
    for label, c in (("seven finalists", _cohort(finalists=_cohort()["finalists"][:7])),
                     ("one criterion", _cohort(criteria={"v6_cls": {"criterion_id": "X"}})),
                     ("per-arm criteria", _cohort(criteria={f"{s}:{a}": {} for s in ("v6_cls","v6_reg")
                       for a in ("deterministic","single_agent","agent_team","external_automl")}))):
        try:
            _reserve(c); 
        except Exception:  # noqa: BLE001
            refused += 1
    if refused < 3:
        F("I-D PREREQUISITES NOT VERIFIED",
          f"only {refused}/3 of (7 finalists, 1 criterion, per-arm criteria) were refused. "
          f"Eight finalists and exactly two STUDY-LEVEL criteria are required -- a per-arm "
          f"threshold is a per-arm advantage.")
    else:
        P("I-D reservation refuses missing finalists, missing criteria and per-arm criteria")

# ── I-E — one transaction reserved BEFORE the first protected read ─────
if _reserve is None or _score is None:
    NI("I-E NOT EXERCISED", "no contract")
else:
    try:
        _score(_cohort())          # scoring without a reservation must be refused
        F("I-E SCORED WITHOUT RESERVATION",
          "score_cohort accepted a raw cohort; the transaction must be reserved before the first "
          "protected read, or a crash cannot be distinguished from a fresh attempt")
    except Exception:  # noqa: BLE001
        P("I-E scoring without a reserved transaction is refused")

# ── I-F — a crash RESUMES the same transaction, never a second entitlement ─
if _reserve is None:
    NI("I-F NOT EXERCISED", "no reserve_cohort")
else:
    try:
        t1 = _reserve(_cohort())
        t2 = _reserve(_cohort())          # simulating restart with the same cohort
        id1, id2 = getattr(t1, "transaction_id", None), getattr(t2, "transaction_id", None)
        consumed = getattr(t2, "entitlements_consumed", None)
        if id1 != id2:
            F("I-F SECOND ENTITLEMENT CREATED",
              f"re-reserving the same cohort produced a different transaction ({id1} vs {id2}); a "
              f"crash must resume, never create a second entitlement")
        elif consumed not in (None, 1):
            F("I-F ENTITLEMENT COUNT WRONG", f"entitlements_consumed={consumed}")
        else:
            P("I-F re-reserving the same cohort resumes one transaction; no second entitlement")
    except Exception as exc:  # noqa: BLE001
        F("I-F RAISED", f"{type(exc).__name__}: {str(exc)[:120]}")

# ── I-G — identical retry returns the SAME receipt without rescoring ───
if _score is None:
    NI("I-G NOT EXERCISED", "no score_cohort")
else:
    try:
        t = _reserve(_cohort())
        r1 = _score(t); r2 = _score(t)
        d1, d2 = getattr(r1, "receipt_digest", None), getattr(r2, "receipt_digest", None)
        if d1 != d2:
            F("I-G NOT IDEMPOTENT", f"identical retry produced a different receipt ({d1} vs {d2})")
        elif getattr(r2, "rescored", False):
            F("I-G RESCORED ON RETRY", "the retry re-read protected data instead of returning the receipt")
        else:
            P("I-G an identical retry returns the same receipt without rescoring")
    except Exception as exc:  # noqa: BLE001
        F("I-G RAISED", f"{type(exc).__name__}: {str(exc)[:120]}")

# ── I-H — a CONFLICTING retry is rejected ─────────────────────────────
if _reserve is None or _Conflict is None:
    NI("I-H NOT EXERCISED", "no contract")
else:
    try:
        _reserve(_cohort())
        _reserve(_cohort(finalists=[{**f, "candidate_digest": "MUTATED"}
                                    for f in _cohort()["finalists"]]))
        F("I-H CONFLICT ACCEPTED", "a cohort with different finalists reused the same cohort_id")
    except Exception as exc:  # noqa: BLE001
        if _Conflict and isinstance(exc, _Conflict):
            P("I-H a conflicting retry is rejected with CohortConflict")
        else:
            F("I-H WRONG ERROR", f"{type(exc).__name__} rather than CohortConflict")

# ── I-I — results stay STAGED until all eight finish; failure releases none ─
if _score is None or _release is None:
    NI("I-I NOT EXERCISED", "no contract")
else:
    try:
        t = _reserve(_cohort())
        r = _score(t, fail_after=5)        # simulate failure partway through the cohort
        out = _release(r)
        if out:
            F("I-I PARTIAL RELEASE",
              f"a cohort that failed after 5 of 8 released {len(out)} result(s). Any cohort failure "
              f"releases NO arm scores.")
        else:
            P("I-I a failed cohort releases no arm scores")
    except TypeError:
        F("I-I NO FAILURE INJECTION", "cannot simulate a mid-cohort failure; staging is unproven")
    except Exception as exc:  # noqa: BLE001
        if _PreFail and isinstance(exc, _PreFail):
            P("I-I a failed cohort refuses release entirely")
        else:
            F("I-I RAISED", f"{type(exc).__name__}: {str(exc)[:120]}")

# ── I-J — candidate / criterion / custody / code / cohort tampering ────
if _reserve is None:
    NI("I-J NOT EXERCISED", "no contract")
else:
    detected = 0; cases = {
        "candidate": _cohort(finalists=[{**f, "candidate_digest": "tampered"}
                                        for f in _cohort()["finalists"]]),
        "criterion": _cohort(criteria={"v6_cls": {"criterion_id": "SWAPPED"},
                                       "v6_reg": {"criterion_id": "V6-REG-CRITERION"}}),
        "custody":   _cohort(custody={"v6_cls": "0"*64, "v6_reg": "0"*64}),
        "cohort_id": _cohort(cohort_id="v6-atomic-002-forged"),
    }
    for label, c in cases.items():
        try:
            t = _reserve(c); _score(t)
        except Exception:  # noqa: BLE001
            detected += 1
    code_check = getattr(S, "verify_scorer_code_digest", None)
    if code_check is None:
        F("I-J NO CODE DIGEST", "verify_scorer_code_digest absent; scorer code tampering is undetectable")
    elif detected < len(cases):
        F("I-J TAMPER NOT DETECTED", f"only {detected}/{len(cases)} of candidate/criterion/custody/"
                                     f"cohort tampering was refused")
    else:
        P(f"I-J all {len(cases)} tamper classes refused, and scorer code is digest-checked")

# ── I-K — thresholds and transforms are FROZEN from development ────────
if S is None:
    NI("I-K NOT EXERCISED", "no scorer")
else:
    src = (REPO / "backend/brain/v5/isolated_scorer.py").read_text(encoding="utf-8") if \
          (REPO / "backend/brain/v5/isolated_scorer.py").exists() else ""
    banned = [t for t in ("optimize_threshold", ".fit(", "fit_transform") if t in src]
    if banned:
        F("I-K FITS ON CONFIRMATION", f"the scorer references {banned}; thresholds and transforms "
                                      f"are frozen from development and never fitted on confirmation "
                                      f"-- this is the T-051 mechanism")
    else:
        P("I-K the scorer performs no fitting or threshold optimisation")

# ── I-L — terminal partitions remain UNOPENED ─────────────────────────
if S is None:
    NI("I-L NOT EXERCISED", "no scorer")
else:
    src = (REPO / "backend/brain/v5/isolated_scorer.py").read_text(encoding="utf-8") if \
          (REPO / "backend/brain/v5/isolated_scorer.py").exists() else ""
    if "terminal" in src and "refus" not in src.lower() and "denied" not in src.lower():
        F("I-L TERMINAL REFERENCED", "the scorer references the terminal partition without refusing it")
    else:
        opened = getattr(S, "terminal_reads", None)
        if callable(opened) and opened() != 0:
            F("I-L TERMINAL OPENED", f"{opened()} terminal reads recorded")
        else:
            P("I-L terminal partitions remain unopened; V-6 opens confirmation only")

print("=" * 78); print("V-6 ISOLATED PROTECTED SCORER ATTACK")
print("  ⛔ mediates an irreversible act — the entitlement is consumed once")
print("=" * 78)
for l in ok: print(f"  [passed] {l}")
for l in bad: print(f"  [FAILED] {l}")
for l in ni: print(f"  [  NI  ] {l}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
