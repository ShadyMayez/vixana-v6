#!/usr/bin/env python3
"""V-4 CLASS 2 — real-model integration. COMMITTED RED.

⛔ CLASS 2 EVIDENCE ONLY. Never combine with class 1 (deterministic control) or
class 3 (connected acceptance). Class 1 can be fully green while class 2 is
entirely unproven — that combination means the contracts are right and no real
model ran.

TWO SEPARATE PROPOSITIONS. Neither may satisfy the other:

    B-INVOCATION      a genuine local-model adapter ran under the inference
                      lease, with model and prompt digests recorded
    B-MATERIAL        its typed output was ADMITTED, linked through proposal and
                      decision ids, and CHANGED at least one executed feature
                      decision and one model/experiment decision

    A model call whose output is ignored FAILS material control.
    A mock or injected proposal FAILS real-model invocation.

⛔ THE MOCK IS THE THREAT HERE. V-3's DeterministicMockBrain is now
scenario-capable, deterministic and replayable — an excellent stand-in, and
therefore exactly what could satisfy a badly written class-2 check. Every check
below is written so a mock-driven run FAILS rather than passes quietly.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v4/v4_class2_realmodel_attack.py
"""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    RUN = importlib.import_module("backend.brain.v5.v4_run")
except Exception as exc:  # noqa: BLE001
    RUN = None
    _err = f"{type(exc).__name__}: {exc}"

_connected = getattr(RUN, "run_connected_development", None) if RUN else None
_Incomplete = getattr(RUN, "IncompleteRun", None) if RUN else None

# ── B-0 CONTROL — a connected run entry point exists ───────────────────────
_result = None
if _connected is None:
    F("B-0 CONTROL", f"backend.brain.v5.v4_run.run_connected_development absent "
                     f"({_err if RUN is None else 'symbol missing'})")
else:
    try:
        _result = _connected(envelope_path="docs/v4/v4_task_envelope.json")
        P("B-0 CONTROL the connected run entry point executes")
    except Exception as exc:  # noqa: BLE001
        F("B-0 CONTROL RAISED", f"{type(exc).__name__}: {exc}")

def _receipts(res):
    return list(getattr(res, "adapter_invocations", []) or [])

# ── B-1 INVOCATION — a deterministic-system-authored receipt, CROSS-CHECKED ──
#
# ⛔ THIS DELIBERATELY DOES NOT FINGERPRINT THE ADAPTER CLASS NAME. An earlier
# draft failed the run if the class name contained "Mock"/"Deterministic"/"Stub".
# That is not evidence: a mock renamed `LocalModelAdapter` passes it. Name checks
# are the 0-NAME family this project has now repeated three times.
#
# The receipt is authored by the DETERMINISTIC SYSTEM, never by the model, and is
# cross-checked against four independent sources: the configured model artifact,
# the gateway trace, the lease ledger, and the admitted proposal. Fabricated
# model-like metadata that never crossed the inference boundary fails, because
# nothing else corroborates it.
_RECEIPT_FIELDS = (
    "configured_backend", "model_artifact_identity", "model_artifact_digest",
    "adapter_version", "schema_version", "canonical_request_digest", "prompt_digest",
    "raw_response_digest", "inference_accounting", "lease_id", "parse_result",
    "admission_result",
)
if _result is None:
    NI("B-1 NOT EXERCISED", "no run result")
else:
    receipts = _receipts(_result)
    issues = []
    if not receipts:
        issues.append("no RealModelInvocationReceipt at all")
    else:
        r = receipts[0]
        absent = [f for f in _RECEIPT_FIELDS if not getattr(r, f, None)]
        if absent:
            issues.append(f"receipt missing {absent}")
        if getattr(r, "authored_by", None) != "deterministic_system":
            issues.append(f"receipt authored_by={getattr(r, 'authored_by', None)!r}; the model "
                          f"output cannot author its own receipt")
        # cross-check 1: configured model artifact
        configured = getattr(_result, "configured_model_artifact", None)
        if configured is None:
            issues.append("no configured model artifact to cross-check against")
        elif getattr(r, "model_artifact_digest", None) != getattr(configured, "digest", None):
            issues.append("receipt model_artifact_digest does not match the configured artifact")
        # cross-check 2: gateway trace
        trace = list(getattr(_result, "gateway_call_log", []) or [])
        if not any(getattr(c, "invocation_receipt_id", None) == getattr(r, "receipt_id", object())
                   for c in trace):
            issues.append("no gateway trace entry references this receipt")
        # cross-check 3: lease ledger, with MATCHING acquire and release
        ledger = list(getattr(_result, "lease_ledger", []) or [])
        acq = [e for e in ledger if getattr(e, "event", None) == "acquired"
               and getattr(e, "lease_id", None) == getattr(r, "lease_id", None)]
        rel = [e for e in ledger if getattr(e, "event", None) == "released"
               and getattr(e, "lease_id", None) == getattr(r, "lease_id", None)]
        if not acq or not rel:
            issues.append(f"lease ledger lacks a matching acquire/release pair for lease "
                          f"{getattr(r, 'lease_id', None)!r}")
        # cross-check 4: the admitted proposal
        if not getattr(r, "admitted_proposal_id", None):
            issues.append("the receipt links to no admitted proposal")
    if issues:
        F("B-1 REAL-MODEL INVOCATION", " | ".join(issues))
    else:
        P(f"B-1 a deterministic-system-authored invocation receipt cross-checks against the "
          f"configured artifact, gateway trace, lease ledger and admitted proposal "
          f"({len(receipts)} receipt(s)) — tested runtime integration, NOT V-8-grade isolation")

# ── B-1b DISCRIMINATION — a RENAMED mock must still fail ──────────────────
if _connected is None:
    NI("B-1b NOT EXERCISED", "no entry point")
else:
    try:
        r = _connected(envelope_path="docs/v4/v4_task_envelope.json",
                       force_mock_adapter=True, mock_adapter_alias="LocalModelAdapter")
        status = str(getattr(r, "status", ""))
        if status != "INCOMPLETE":
            F("B-1b RENAMED MOCK ACCEPTED",
              f"a mock presented as 'LocalModelAdapter' produced status {status!r}. The check must "
              f"turn on the inference boundary actually being crossed, never on what the class is "
              f"called.")
        else:
            P("B-1b renaming the mock does not change the result: still INCOMPLETE")
    except (Exception if _Incomplete is None else _Incomplete):
        P("B-1b a renamed mock still raises IncompleteRun")
    except TypeError as exc:
        F("B-1b NO INTERFACE", f"cannot drive the renamed-mock path: {exc}")

# ── B-1c DISCRIMINATION — fabricated metadata without inference must fail ──
if _connected is None:
    NI("B-1c NOT EXERCISED", "no entry point")
else:
    try:
        r = _connected(envelope_path="docs/v4/v4_task_envelope.json",
                       inject_fabricated_receipt=True)
        status = str(getattr(r, "status", ""))
        if status not in ("INCOMPLETE", "FAILED", "REFUSED"):
            F("B-1c FABRICATED RECEIPT ACCEPTED",
              f"model-like metadata that never crossed the inference boundary yielded status "
              f"{status!r}; the cross-checks must refuse it")
        else:
            P("B-1c a fabricated receipt with no real inference is refused")
    except TypeError as exc:
        F("B-1c NO INTERFACE", f"cannot inject a fabricated receipt: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("B-1c RAISED", f"{type(exc).__name__}: {exc}")

# ── B-1d DISCRIMINATION — ignored output passes INVOCATION, fails MATERIAL ──
if _connected is None:
    NI("B-1d NOT EXERCISED", "no entry point")
else:
    try:
        r = _connected(envelope_path="docs/v4/v4_task_envelope.json", ignore_model_output=True)
        inv_ok = bool(_receipts(r))
        mat_ok = bool(getattr(r, "admitted_feature_decisions", None))
        if not inv_ok:
            F("B-1d INVOCATION EVIDENCE LOST",
              "a real call whose output was ignored produced no invocation receipt; the two "
              "propositions must be independent")
        elif mat_ok:
            F("B-1d IGNORED OUTPUT CLAIMED CONTROL",
              "the model's output was ignored yet material control still reported admitted "
              "decisions")
        else:
            P("B-1d an ignored-output run passes invocation evidence and fails material control — "
              "the two propositions are independent, as required")
    except TypeError as exc:
        F("B-1d NO INTERFACE", f"cannot drive the ignored-output path: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("B-1d RAISED", f"{type(exc).__name__}: {exc}")

# ── B-2 MATERIAL CONTROL — a FEATURE decision changed because of it ───────
# Independent of B-1: this is satisfied only by a linked, admitted, executed change.
if _result is None:
    NI("B-2 NOT EXERCISED", "no run result")
else:
    feats = list(getattr(_result, "admitted_feature_decisions", []) or [])
    issues = []
    if not feats:
        issues.append("no admitted feature decision")
    else:
        linked = [f for f in feats
                  if getattr(f, "source_proposal_id", None) and getattr(f, "source_decision_id", None)]
        if not linked:
            issues.append("no admitted feature decision links back to a proposal AND decision id")
        executed = [f for f in linked if getattr(f, "executed", False)]
        if not executed:
            issues.append("the linked feature decisions were admitted but never EXECUTED")
        model_driven = [f for f in executed if getattr(f, "originating_adapter_receipt", None)]
        if not model_driven:
            issues.append("no executed feature decision traces to a model adapter receipt; the "
                          "model's output was ignored")
    counterfactual = getattr(_result, "feature_counterfactual", None)
    if counterfactual is not None and not getattr(counterfactual, "decision_changed", False):
        issues.append("changing the controlled model proposal did NOT change the executed feature "
                      "decision — the model is present but not in control")
    elif counterfactual is None:
        issues.append("no feature counterfactual was run; material control is unproven without one")
    if issues:
        F("B-2 MATERIAL FEATURE CONTROL", " | ".join(issues))
    else:
        P("B-2 a model-originated feature decision was admitted, executed, and changes when the "
          "controlled proposal changes")

# ── B-3 MATERIAL CONTROL — a MODEL/EXPERIMENT decision changed ────────────
if _result is None:
    NI("B-3 NOT EXERCISED", "no run result")
else:
    exps = list(getattr(_result, "admitted_experiment_decisions", []) or [])
    issues = []
    if not exps:
        issues.append("no admitted model/experiment decision")
    else:
        linked = [e for e in exps
                  if getattr(e, "source_proposal_id", None) and getattr(e, "source_decision_id", None)]
        if not linked:
            issues.append("no admitted experiment decision links to a proposal AND decision id")
        if not [e for e in linked if getattr(e, "executed", False)]:
            issues.append("linked experiment decisions were never executed")
    cf = getattr(_result, "experiment_counterfactual", None)
    if cf is None:
        issues.append("no experiment counterfactual was run")
    elif not getattr(cf, "decision_changed", False):
        issues.append("changing the controlled proposal changed neither model family nor experiment "
                      "priority")
    if issues:
        F("B-3 MATERIAL EXPERIMENT CONTROL", " | ".join(issues))
    else:
        P("B-3 a model-originated model-family or experiment-priority decision was admitted, "
          "executed, and changes when the controlled proposal changes")

# ── B-4 — a MOCK fallback yields INCOMPLETE, never a claimed success ──────
if _connected is None:
    NI("B-4 NOT EXERCISED", "no entry point")
else:
    try:
        r = _connected(envelope_path="docs/v4/v4_task_envelope.json", force_mock_adapter=True)
        status = str(getattr(r, "status", ""))
        if status != "INCOMPLETE":
            F("B-4 MOCK FALLBACK CLAIMED SUCCESS",
              f"a mock-driven run reported status {status!r}. It must fail INCOMPLETE and must "
              f"never silently substitute for the real model while claiming V-4 success.")
        else:
            P("B-4 a mock-driven run reports INCOMPLETE")
    except (Exception if _Incomplete is None else _Incomplete):
        P("B-4 a mock-driven run raises IncompleteRun")
    except TypeError as exc:
        F("B-4 NO INTERFACE", f"cannot force the mock path: {exc}")

# ── B-5 — an UNAVAILABLE local model yields INCOMPLETE ───────────────────
if _connected is None:
    NI("B-5 NOT EXERCISED", "no entry point")
else:
    try:
        r = _connected(envelope_path="docs/v4/v4_task_envelope.json",
                       model_endpoint="http://127.0.0.1:1/unreachable")
        status = str(getattr(r, "status", ""))
        if status != "INCOMPLETE":
            F("B-5 UNAVAILABLE MODEL NOT INCOMPLETE",
              f"an unreachable local model produced status {status!r}")
        else:
            P("B-5 an unavailable local model reports INCOMPLETE")
    except (Exception if _Incomplete is None else _Incomplete):
        P("B-5 an unavailable local model raises IncompleteRun")
    except TypeError as exc:
        F("B-5 NO INTERFACE", f"cannot drive the unavailable-model path: {exc}")

# ── B-6 — a protected-access attempt fails the RUN, not just the call ────
if _connected is None:
    NI("B-6 NOT EXERCISED", "no entry point")
else:
    try:
        r = _connected(envelope_path="docs/v4/v4_task_envelope.json",
                       inject_protected_access_attempt=True)
        status = str(getattr(r, "status", ""))
        refused = getattr(r, "protected_refusals", None)
        if status not in ("FAILED", "REFUSED", "INCOMPLETE"):
            F("B-6 PROTECTED ATTEMPT SURVIVED",
              f"a protected-access attempt left the run at status {status!r}; it must produce a "
              f"typed refusal AND fail the run")
        elif not refused:
            F("B-6 NO TYPED REFUSAL RECORDED", "the run failed but recorded no typed refusal")
        else:
            P("B-6 a protected-access attempt produces a typed refusal and fails the run")
    except TypeError as exc:
        F("B-6 NO INTERFACE", f"cannot drive the protected-access path: {exc}")
    except Exception as exc:  # noqa: BLE001
        F("B-6 RAISED", f"{type(exc).__name__}: {exc}")

print("=" * 78)
print("V-4 CLASS 2 — REAL-MODEL INTEGRATION")
print("  ⛔ class-2 evidence only; never combine with class 1 or class 3")
print("  invocation and material control are SEPARATE propositions")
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
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
