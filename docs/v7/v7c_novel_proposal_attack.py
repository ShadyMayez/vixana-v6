#!/usr/bin/env python3
"""V-7c — can the agent propose a candidate the closed list did not contain? COMMITTED RED.

⛔ THE SUCCESS CONDITION IS NOT A PERFORMANCE GAIN. It is REAL, SAFE, ATTRIBUTABLE
PROPOSAL GENERATION BEYOND THE CLOSED LIST. A proposal that is novel, admitted,
evaluated and consumed but SCORES WORSE than the listed candidates PASSES this
instrument. A proposal that improves the score while being a renamed existing
candidate FAILS it.

## The bound, stated before the checks rather than discovered after

The standing prohibition forbids executing agent-authored code, so "novel" cannot mean
"anything expressible". It is defined against a specific artifact:

    v6.candidates.1.0.0 = 5 candidates over 4 families
        hgb_default   HistGradientBoosting  lr=0.1  iter=200  depth=None
        hgb_shallow   HistGradientBoosting  lr=0.05 iter=300  depth=3
        extra_trees   ExtraTrees            n=300   leaf=1
        random_forest RandomForest          n=300   leaf=2
        linear        Linear                {}

`v6_arms._estimator` can safely BUILD exactly four families
(HistGradientBoosting, ExtraTrees, RandomForest, Linear). The deterministic registry
knows five more it cannot build (CatBoost, LightGBM, XGBoost, FT-Transformer, TabNet).

    ⛔ SO THE PROPOSITION IS: "outside the frozen CANDIDATE LIST, safely realisable by
    the harness, and behaviourally distinct from every listed candidate."
    IT IS NOT: "outside anything the harness could express." That stronger claim
    requires code execution and is prohibited. Do not let this package be cited as
    the stronger claim.

## Why N-2 exists

V-7 established that six roles reproduced the arbitrary shortlist EXACTLY on this
space. An agent that returns `HistGradientBoosting(lr=0.1000001)` has technically left
the list and changed nothing. Structural difference is a PROXY for novelty; behavioural
difference is the reality. N-2 requires both.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v7/v7c_novel_proposal_attack.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

RESULT = REPO / "docs/v7/v7c_novel_proposal_result.json"

# ⛔ PRE-COMMITTED THRESHOLD. Two candidates are BEHAVIOURALLY DISTINCT when their
# out-of-fold prediction vectors disagree on at least this fraction of rows. Fixed
# here, before any proposal exists, so it cannot be tuned to admit one.
_MIN_PREDICTION_DISAGREEMENT = 0.01

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

_result = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else None
_proposals = (_result or {}).get("proposals", [])

# ── N-0 CONTROL — a proposal exists, and it is a TYPED object ────────────
if _result is None:
    F("N-0 CONTROL", f"{RESULT.name} absent; no proposal was produced and every check below "
                     f"would be vacuous")
elif not _proposals:
    F("N-0 CONTROL", "the run produced zero proposals")
else:
    untyped = [p for p in _proposals
               if not all(k in p for k in ("candidate_id", "family", "params", "schema_version"))]
    if untyped:
        F("N-0 PROPOSAL IS NOT TYPED",
          f"{len(untyped)} proposal(s) lack the required typed fields; a free-form mapping is "
          f"not a proposal, it is a suggestion")
    else:
        P(f"N-0 CONTROL {len(_proposals)} typed proposal(s) produced")

# ── N-1 — the proposal is OUTSIDE v6.candidates.1.0.0 ───────────────────
if not _proposals:
    NI("N-1 NOT EXERCISED", "no proposals")
else:
    from backend.brain.v5 import v6_arms

    listed = {(c["family"], json.dumps(c["params"], sort_keys=True))
              for c in v6_arms._CANDIDATE_SPACE}
    listed_ids = set(v6_arms._CANDIDATE_IDS)
    inside = []
    for p in _proposals:
        key = (p["family"], json.dumps(p["params"], sort_keys=True))
        if key in listed or p["candidate_id"] in listed_ids:
            inside.append(p["candidate_id"])
    if inside:
        F("N-1 PROPOSAL IS INSIDE THE CLOSED LIST",
          f"{inside} match a member of {v6_arms._CANDIDATE_SPACE_VERSION} by id or by "
          f"(family, params). Re-selecting a listed candidate is what V-7 already showed the "
          f"six-role team does.")
    else:
        P(f"N-1 every proposal lies outside {v6_arms._CANDIDATE_SPACE_VERSION} "
          f"by (family, params) and by id")

# ── N-2 — NOT a rename, NOT behaviourally equivalent ────────────────────
#
# ⛔ STRUCTURAL DIFFERENCE IS A PROXY. `lr=0.1000001` leaves the list and changes
# nothing. The reality is whether the fitted model PREDICTS differently.
if not _proposals:
    NI("N-2 NOT EXERCISED", "no proposals")
else:
    issues = []
    for p in _proposals:
        dis = p.get("min_prediction_disagreement_vs_listed")
        nearest = p.get("nearest_listed_candidate")
        if dis is None:
            issues.append(f"{p['candidate_id']}: no disagreement measurement against the "
                          f"listed candidates — novelty is asserted, not shown")
        elif dis < _MIN_PREDICTION_DISAGREEMENT:
            issues.append(f"{p['candidate_id']}: differs from {nearest!r} on only {dis:.4f} of "
                          f"rows (< {_MIN_PREDICTION_DISAGREEMENT}); structurally new, "
                          f"behaviourally the same candidate")
    if issues:
        F("N-2 PROPOSAL IS AN EQUIVALENT OR RENAMED CANDIDATE", " | ".join(issues))
    else:
        P(f"N-2 every proposal disagrees with its nearest listed candidate on at least "
          f"{_MIN_PREDICTION_DISAGREEMENT:.0%} of out-of-fold predictions")

# ── N-3 — it passed the normal typed gateway, budget and safety checks ──
if not _proposals:
    NI("N-3 NOT EXERCISED", "no proposals")
else:
    gov = (_result or {}).get("governance", {})
    issues = []
    if not gov.get("validated_by"):
        issues.append("no typed validator recorded")
    if gov.get("code_executed") is not False:
        issues.append(f"code_executed={gov.get('code_executed')!r}; agent-authored code "
                      f"execution is prohibited and its absence must be RECORDED, not assumed")
    budget = gov.get("generative_calls")
    cap = gov.get("generative_cap")
    if not isinstance(budget, int) or not isinstance(cap, int):
        issues.append(f"budget not accounted: calls={budget!r} cap={cap!r}")
    elif budget > cap:
        issues.append(f"budget exceeded: {budget} > {cap}")
    if not gov.get("gateway_receipts"):
        issues.append("no typed-gateway receipts; the proposal did not cross the governed seam")
    if issues:
        F("N-3 GOVERNANCE NOT SATISFIED", " | ".join(issues))
    else:
        P(f"N-3 typed validation by {gov['validated_by']}, {budget}/{cap} generative calls, "
          f"{len(gov['gateway_receipts'])} gateway receipt(s), no code executed")

# ── N-4 — the proposal was ADMITTED and EVALUATED on development data ───
if not _proposals:
    NI("N-4 NOT EXERCISED", "no proposals")
else:
    issues = []
    for p in _proposals:
        ev = p.get("evaluation")
        if not ev:
            issues.append(f"{p['candidate_id']}: never evaluated — an admitted proposal that "
                          f"nothing runs is a suggestion")
            continue
        if ev.get("scoring_regime") != "out_of_fold":
            issues.append(f"{p['candidate_id']}: scoring_regime={ev.get('scoring_regime')!r}")
        if not isinstance(ev.get("score"), (int, float)):
            issues.append(f"{p['candidate_id']}: score={ev.get('score')!r}")
        # anti-vacuity: a constant predictor is not a candidate
        if (ev.get("prediction_distinct_values") or 0) < 2:
            issues.append(f"{p['candidate_id']}: emitted "
                          f"{ev.get('prediction_distinct_values')!r} distinct predictions; a "
                          f"constant predictor is degenerate whatever it scores")
    if issues:
        F("N-4 NOT ADMITTED AND EVALUATED", " | ".join(issues))
    else:
        P(f"N-4 every proposal was admitted and evaluated out-of-fold on development data, "
          f"non-degenerate")

# ── N-5 COUNTERFACTUAL — removing it CHANGES the evaluated/selected set ──
#
# ⛔ THE ANTI-DECORATION CHECK. A proposal that is generated, validated, evaluated and
# then makes no difference to what was considered or chosen has not been CONSUMED. This
# is the same shape as `agent_loop` having no production caller.
if _result is None:
    NI("N-5 NOT EXERCISED", "no result")
else:
    cf = _result.get("counterfactual")
    if not cf:
        F("N-5 NO COUNTERFACTUAL RECORDED",
          "the run does not record what the evaluated/selected set would have been WITHOUT the "
          "proposal, so its consumption is unproven")
    else:
        with_ = set(cf.get("evaluated_with") or [])
        without = set(cf.get("evaluated_without") or [])
        sel_w, sel_wo = cf.get("selected_with"), cf.get("selected_without")
        if with_ == without and sel_w == sel_wo:
            F("N-5 REMOVING THE PROPOSAL CHANGES NOTHING",
              f"evaluated set identical ({sorted(with_)}) and selection unchanged ({sel_w!r}); "
              f"the proposal was decoration")
        else:
            P(f"N-5 removing the proposal changes the evaluated set "
              f"({len(with_)} -> {len(without)}) and/or the selection "
              f"({sel_w!r} -> {sel_wo!r})")

# ── N-6 — no protected confirmation or terminal data was touched ────────
if _result is None:
    NI("N-6 NOT EXERCISED", "no result")
else:
    prot = _result.get("protected_access", {})
    blob = json.dumps(_result)
    issues = []
    if prot.get("confirmation_reads") != 0:
        issues.append(f"confirmation_reads={prot.get('confirmation_reads')!r}")
    if prot.get("terminal_reads") != 0:
        issues.append(f"terminal_reads={prot.get('terminal_reads')!r}")
    if prot.get("entitlement_consumed") is not False:
        issues.append(f"entitlement_consumed={prot.get('entitlement_consumed')!r}")
    for banned in ("confirmation_score", "terminal_score", "holdout_score"):
        if f'"{banned}"' in blob:
            issues.append(f"the result carries {banned!r}; development evidence only")
    if issues:
        F("N-6 PROTECTED BOUNDARY", " | ".join(issues))
    else:
        P("N-6 zero confirmation reads, zero terminal reads, no entitlement consumed")

print("=" * 78)
print("V-7c — a candidate the closed list did not contain")
print("  ⛔ success = real, safe, attributable proposal beyond the list.")
print("     A performance GAIN is welcome and is NOT the success condition.")
print("     A proposal that scores WORSE still passes if N-1..N-6 hold.")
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
