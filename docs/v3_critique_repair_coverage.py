#!/usr/bin/env python3
"""POST-IMPLEMENTATION COVERAGE — successor to V-3 / W-K, which is INVALIDATED.

⛔ NOT A BLIND PRE-COMMITMENT. `docs/v3_deterministic_loop_attack.py` is the blind
instrument, committed RED at c729970 and preserved byte-for-byte. This file was
written after reading the implementation and is the weaker evidence of the two.

WHY W-K COULD NOT LICENSE ITS PROPOSITION. It read `result.critique_rounds` and
`result.repairs`, which are HARDCODED LITERALS at both construction sites
(`critique_rounds=1, repairs=0`). Raising `max_critiques` to 3 and `max_repairs`
to 4 changed nothing: the check stayed green.

    A CHECK THAT READS A CONSTANT ASSERTS THE CONSTANT, NOT THE PROPERTY.

So this file never reads a returned count. Every number is DERIVED INDEPENDENTLY
by counting events in the loop's append-only ledger, and the returned fields are
then required to AGREE with that derivation (K-G). A returned field that
disagrees with the ledger is the defect; a returned field that cannot disagree
with anything is the defect W-K had.

SEMANTICS COMMITTED BEFORE DISPATCH:
  * `max_critiques` is checked BEFORE invoking the critic.
  * `max_repairs` is checked BEFORE admitting a repair.
  * Counts are derived from the append-only event ledger, never assigned.
  * A denied attempt emits an explicit policy-denial event and a safe stop/abstain.
  * "Materially new evidence" = a newly admitted VALID Observation whose canonical
    evidence digest CHANGED. Mock narration, metadata, a new timestamp or a
    renamed proposal do NOT reset the repair allowance.
  * The repair allowance is keyed to PROPOSAL LINEAGE + EVIDENCE DIGEST, so a
    fresh proposal id cannot buy a fresh allowance.
  * Every attempt remains subject to the total loop/tool budget.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v3_critique_repair_coverage.py
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

SCENARIO = "v3_multi_proposal"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(label: str) -> None:
    ok.append(label)


def F(label: str, detail: str) -> None:
    bad.append(f"{label}: {detail}")


def NI(label: str, detail: str) -> None:
    ni.append(f"{label}: {detail}")


LOOP = importlib.import_module("backend.brain.v5.agent_loop")
_run = getattr(LOOP, "run_deterministic_loop", None)
_Denied = getattr(LOOP, "LoopPolicyDenied", None)


def _drive(**kw):
    if _run is None:
        return None
    params = dict(scenario=SCENARIO, task_id="tk_kr", stage="stage1", study_digest="sd_kr")
    params.update(kw)
    return _run(**params)


def _ledger(result) -> list[dict]:
    """The append-only event ledger. This is the ONLY source of counts here."""
    for name in ("event_ledger", "events", "replay_evidence"):
        events = getattr(result, name, None)
        if isinstance(events, list):
            return [e for e in events if isinstance(e, dict)]
    return []


def _count(result, *event_names: str) -> int:
    names = set(event_names)
    return sum(1 for e in _ledger(result) if str(e.get("event", e.get("kind", ""))) in names)


# ── K-A CONTROL — a ledger exists and records events ────────────────────────
_base = None
if _run is None:
    F("K-A CONTROL", "run_deterministic_loop absent; nothing below is meaningful")
else:
    try:
        _base = _drive()
        events = _ledger(_base)
        if not events:
            F("K-A CONTROL NO LEDGER",
              "the loop exposes no append-only event ledger. Every count below would fall back to "
              "reading returned fields, which is exactly the unfalsifiable method W-K used.")
        else:
            P(f"K-A CONTROL append-only ledger present ({len(events)} events)")
    except Exception as exc:  # noqa: BLE001
        F("K-A CONTROL RAISED", f"{type(exc).__name__}: {exc}")

# ── K-B — one critic invocation SUCCEEDS ────────────────────────────────────
if _base is None:
    NI("K-B NOT EXERCISED", "no baseline run")
else:
    invoked = _count(_base, "critic_invoked", "critique_invoked")
    if invoked != 1:
        F("K-B CRITIC NOT INVOKED ONCE",
          f"the ledger records {invoked} critic invocations, expected exactly 1. The default is one "
          f"critique and it must actually happen, not be reported as having happened.")
    else:
        P("K-B exactly one critic invocation recorded in the ledger")

# ── K-C — a SECOND invocation is denied BEFORE the critic executes ─────────
if _run is None or _Denied is None:
    NI("K-C NOT EXERCISED", "no entry point or no LoopPolicyDenied")
else:
    try:
        r = _drive(force_second_critique=True)
        invoked = _count(r, "critic_invoked", "critique_invoked")
        denied = _count(r, "critique_denied", "policy_denied")
        if invoked > 1:
            F("K-C SECOND CRITIQUE EXECUTED",
              f"{invoked} critic invocations. `max_critiques` must be checked BEFORE invoking the "
              f"critic, not counted afterwards.")
        elif denied < 1:
            F("K-C NO DENIAL EVENT",
              "the second critique did not execute but no explicit policy-denial event was "
              "recorded. A denied attempt must be visible, not merely absent.")
        else:
            P("K-C the second critique is denied before the critic executes, with a denial event")
    except TypeError as exc:
        F("K-C NO INTERFACE", f"cannot drive a second critique: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("K-C RAISED", f"{type(exc).__name__}: {exc}")

# ── K-D — one repair under UNCHANGED evidence succeeds; a second is denied ──
if _run is None:
    NI("K-D NOT EXERCISED", "no entry point")
else:
    try:
        r = _drive(force_repairs=2)
        admitted = _count(r, "repair_admitted")
        denied = _count(r, "repair_denied", "policy_denied")
        if admitted != 1:
            F("K-D REPAIR ALLOWANCE WRONG",
              f"{admitted} repairs admitted under unchanged evidence, expected exactly 1")
        elif denied < 1:
            F("K-D NO REPAIR DENIAL EVENT",
              "the second repair was not admitted but no denial event was recorded")
        else:
            P("K-D one repair admitted under unchanged evidence; the second is denied and recorded")
    except TypeError as exc:
        F("K-D NO INTERFACE", f"cannot drive repeated repairs: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("K-D RAISED", f"{type(exc).__name__}: {exc}")

# ── K-E — genuinely new admitted evidence opens a NEW epoch ────────────────
if _run is None:
    NI("K-E NOT EXERCISED", "no entry point")
else:
    try:
        same = _drive(force_repairs=2, new_evidence=False)
        fresh = _drive(force_repairs=2, new_evidence=True)
        same_admitted = _count(same, "repair_admitted")
        fresh_admitted = _count(fresh, "repair_admitted")
        epochs = _count(fresh, "evidence_epoch_opened")
        issues = []
        if fresh_admitted <= same_admitted:
            issues.append(f"materially new evidence did not restore the allowance "
                          f"({fresh_admitted} vs {same_admitted})")
        if epochs < 1:
            issues.append("no evidence_epoch_opened event; the epoch must be explicit, since the "
                          "whole allowance is keyed to it")
        # Cosmetic change must NOT open an epoch.
        cosmetic = _drive(force_repairs=2, new_evidence=False, transport_timestamp="2001-01-01T00:00:00Z")
        if _count(cosmetic, "evidence_epoch_opened") > 0:
            issues.append("a transport timestamp change opened an evidence epoch; narration, "
                          "metadata and timestamps must not reset the repair allowance")
        if issues:
            F("K-E EVIDENCE EPOCH", " | ".join(issues))
        else:
            P("K-E a changed canonical evidence digest opens an epoch; cosmetic changes do not")
    except TypeError as exc:
        F("K-E NO INTERFACE", f"cannot drive the evidence-epoch path: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("K-E RAISED", f"{type(exc).__name__}: {exc}")

# ── K-F — a fresh proposal id cannot buy a fresh allowance ────────────────
if _run is None:
    NI("K-F NOT EXERCISED", "no entry point")
else:
    try:
        r = _drive(force_repairs=3, rename_proposal_between_repairs=True)
        admitted = _count(r, "repair_admitted")
        if admitted > 1:
            F("K-F LINEAGE BYPASS",
              f"{admitted} repairs admitted when the proposal was merely renamed between attempts. "
              f"The allowance is keyed to proposal LINEAGE plus evidence digest precisely so a new "
              f"proposal id cannot bypass the limit.")
        else:
            P("K-F renaming a proposal does not buy a fresh repair allowance")
    except TypeError as exc:
        F("K-F NO INTERFACE", f"cannot drive the rename path: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("K-F RAISED", f"{type(exc).__name__}: {exc}")

# ── K-G — returned counts must EQUAL the independently derived ledger counts
if _base is None:
    NI("K-G NOT EXERCISED", "no baseline run")
else:
    derived_critiques = _count(_base, "critic_invoked", "critique_invoked")
    derived_repairs = _count(_base, "repair_admitted")
    reported_critiques = getattr(_base, "critique_rounds", None)
    reported_repairs = getattr(_base, "repairs", None)
    mismatches = []
    if reported_critiques != derived_critiques:
        mismatches.append(f"critique_rounds reported {reported_critiques}, ledger says {derived_critiques}")
    if reported_repairs != derived_repairs:
        mismatches.append(f"repairs reported {reported_repairs}, ledger says {derived_repairs}")
    if mismatches:
        F("K-G REPORTED COUNTS DIVERGE FROM THE LEDGER",
          f"{mismatches}. The returned fields must be derived from the ledger, never assigned as "
          f"result literals — that assignment is what made W-K unfalsifiable.")
    else:
        P(f"K-G returned counts equal independently derived ledger counts "
          f"(critiques={derived_critiques}, repairs={derived_repairs})")

# ── K-H — lowering a limit predictably changes the path ───────────────────
if _run is None:
    NI("K-H NOT EXERCISED", "no entry point")
else:
    try:
        zero = _drive(budget={"max_steps": 8, "max_critiques": 0})
        invoked = _count(zero, "critic_invoked", "critique_invoked")
        denied = _count(zero, "critique_denied", "policy_denied")
        if invoked != 0:
            F("K-H LIMIT NOT HONOURED",
              f"max_critiques=0 still produced {invoked} critic invocations. This is the check that "
              f"W-K could not make: the limit must be consulted, not decorated.")
        elif denied < 1:
            F("K-H NO DENIAL RECORDED", "max_critiques=0 suppressed the critic silently")
        else:
            P("K-H lowering max_critiques to 0 suppresses the critic and records the denial")
    except TypeError as exc:
        F("K-H NO INTERFACE", f"cannot lower the critique limit: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("K-H RAISED", f"{type(exc).__name__}: {exc}")

print("=" * 78)
print("V-3 CRITIQUE / REPAIR — POST-IMPLEMENTATION COVERAGE (not blind)")
print("  successor to W-K, INVALIDATED — UNFALSIFIABLE METHOD")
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
