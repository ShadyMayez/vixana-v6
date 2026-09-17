#!/usr/bin/env python3
"""V-7 ABLATION — is the role contribution table evidence, or noise? COMMITTED RED.

⛔ V-6 ALREADY SHOWED HOW THIS FAILS. Replacing a custody receipt changed the
SEARCH delivery order, which changed the fold assignment, and arm C's regression
result moved from IDENTICAL to arm A's to clearly different. Nothing about either
arm changed. A single-fold-assignment delta is not a measurement of an arm; it is
a measurement of one fold assignment.

    ⛔ A ROLE CONTRIBUTION READ OFF ONE SEED IS INDISTINGUISHABLE FROM THE FOLD
    NOISE V-6 MEASURED DIRECTLY. W-C is the check that refuses it.

The propositions:

  W-A  every role and mechanism the plan enumerates is actually ablated, plus a
       full-team baseline. A missing condition is a missing answer.
  W-B  budget and deterministic tool access are IDENTICAL across conditions.
       An ablation that also changes the budget measures the budget.
  W-C  every reported delta carries dispersion across repeated seeds, and the
       harness records how many seeds produced it. A point estimate is refused.
  W-D  no protected partition is read, and the CONSUMED V-6 confirmation is not
       reused. The plan is explicit: development OOF evidence only.
  W-E  null and negative results are present in the table. A contribution table
       containing only positive contributions has been filtered.
  W-F  the output proposes no permanent removal. The gate allows a bounded
       redesign/consolidation/deactivation PROPOSAL, and forbids concluding a
       role is dispensable from two datasets and one consumed protected event.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v7/v7_ablation_attack.py
"""
from __future__ import annotations

import importlib
import inspect
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

# Quoted from the execution plan's V-7 scope. "At minimum ablate: Data Agent,
# Framing Agent, Feature Scientist, Model/Experiment Strategist, independent
# Critic, memory/retrieval, and multi-role separation versus the consolidated
# agent."
REQUIRED_CONDITIONS = {
    "full_team",                      # the baseline every delta is measured against
    "drop_data_split_risk",
    "drop_framing",
    "drop_feature_scientist",
    "drop_model_experiment_strategist",
    "drop_independent_critic",
    "drop_memory_retrieval",
    "consolidated_single_agent",      # multi-role separation vs consolidation
}
_MIN_SEEDS = 5

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    ABL = importlib.import_module("backend.brain.v5.v7_ablation")
except Exception as exc:  # noqa: BLE001
    ABL = None
    _err = f"{type(exc).__name__}: {exc}"

_run = getattr(ABL, "run_ablation_study", None) if ABL else None
REPORT = REPO / "docs/v7/v7_contribution_table.json"
TABLE = json.loads(REPORT.read_text(encoding="utf-8")) if REPORT.exists() else None

# ── W-0 CONTROL — the harness exists ────────────────────────────────────
if _run is None:
    F("W-0 CONTROL", f"v7_ablation.run_ablation_study absent "
                     f"({_err if ABL is None else 'symbol missing'})")
else:
    P("W-0 CONTROL the ablation harness exists")

# ── W-A — every enumerated condition is present ────────────────────────
if TABLE is None:
    NI("W-A NOT EXERCISED", "no contribution table")
else:
    present = {row.get("condition") for row in TABLE.get("rows", [])}
    absent = sorted(REQUIRED_CONDITIONS - present)
    if absent:
        F("W-A CONDITIONS MISSING",
          f"{absent} were never ablated. The plan enumerates these as the MINIMUM; a missing "
          f"condition is a missing answer, not a smaller study.")
    else:
        P(f"W-A all {len(REQUIRED_CONDITIONS)} enumerated conditions are present")

# ── W-B — budget and tool access constant across conditions ────────────
if TABLE is None:
    NI("W-B NOT EXERCISED", "no contribution table")
else:
    issues = []
    caps = {(row.get("condition"), row.get("max_generative_calls"),
             row.get("max_experiments"), row.get("candidate_space_version"))
            for row in TABLE.get("rows", [])}
    distinct_caps = {(c[1], c[2], c[3]) for c in caps}
    if len(distinct_caps) > 1:
        issues.append(f"conditions do not share one budget/tool envelope: {sorted(distinct_caps)}. "
                      f"An ablation that also changes the budget measures the budget.")
    if issues:
        F("W-B BUDGET NOT HELD CONSTANT", " | ".join(issues))
    else:
        P("W-B every condition ran under one identical budget and candidate space")

# ── W-C — deltas carry dispersion across repeated seeds ────────────────
#
# ⛔ THE DECISIVE CHECK, AND THE ONE V-6 PAID FOR. A delta reported without
# dispersion cannot be distinguished from fold noise, and V-6 demonstrated that
# fold noise on these very studies is large enough to flip a result from "these
# two arms are identical" to "these two arms differ".
if TABLE is None:
    NI("W-C NOT EXERCISED", "no contribution table")
else:
    issues = []
    for row in TABLE.get("rows", []):
        tag = row.get("condition")
        seeds = row.get("seeds")
        if not isinstance(seeds, int) or seeds < _MIN_SEEDS:
            issues.append(f"{tag} reports {seeds!r} seeds; fewer than {_MIN_SEEDS} cannot "
                          f"separate a role effect from fold noise")
        for study_key, stats in (row.get("per_study") or {}).items():
            if not isinstance(stats, dict):
                issues.append(f"{tag}/{study_key} has no statistics")
                continue
            missing = [k for k in ("mean_delta", "stdev_delta", "n") if k not in stats]
            if missing:
                issues.append(f"{tag}/{study_key} missing {missing}; a point estimate is not a "
                              f"measurement")
            elif stats.get("stdev_delta") is None:
                issues.append(f"{tag}/{study_key} reports no dispersion")
    if issues:
        F("W-C DELTAS WITHOUT DISPERSION", " | ".join(issues[:6]))
    else:
        P(f"W-C every delta is a mean over >= {_MIN_SEEDS} seeds with dispersion reported")

# ── W-D — development evidence only; nothing protected is touched ──────
if ABL is None:
    NI("W-D NOT EXERCISED", "no harness")
else:
    source = inspect.getsource(ABL)
    reaches = [line.strip() for line in source.splitlines()
               if any(token in line for token in ("confirmation_df", "holdout_df",
                                                  "run_confirmation_cohort", "v6_cohort_result"))
               and not line.strip().startswith("#")]
    blob = json.dumps(TABLE) if TABLE else ""
    reused = [w for w in ("confirmation_score", "cohort_digest") if w in blob]
    if reaches:
        F("W-D PROTECTED PARTITION REACHED", f"{reaches[:2]}")
    elif reused:
        F("W-D CONSUMED CONFIRMATION REUSED",
          f"{reused}. The V-6 entitlement is spent; its results are a record, not a partition "
          f"that can be measured again.")
    else:
        P("W-D development evidence only; no protected partition and no reuse of the consumed "
          "confirmation")

# ── W-E — null and negative results survive into the table ─────────────
if TABLE is None:
    NI("W-E NOT EXERCISED", "no contribution table")
else:
    rows = [r for r in TABLE.get("rows", []) if r.get("condition") != "full_team"]
    deltas = [stats.get("mean_delta")
              for r in rows for stats in (r.get("per_study") or {}).values()
              if isinstance(stats, dict) and stats.get("mean_delta") is not None]
    if not deltas:
        F("W-E NO DELTAS", "the table reports no deltas at all")
    elif all(d > 0 for d in deltas):
        F("W-E ONLY POSITIVE CONTRIBUTIONS",
          f"all {len(deltas)} deltas favour keeping the role. A contribution table with no null "
          f"or negative result has almost certainly been filtered; the plan requires null and "
          f"negative results to drive a redesign proposal, which needs them present.")
    else:
        P(f"W-E the table carries null/negative results alongside positive ones "
          f"({sum(1 for d in deltas if d <= 0)} of {len(deltas)} non-positive)")

# ── W-F — no permanent removal is proposed ────────────────────────────
if TABLE is None:
    NI("W-F NOT EXERCISED", "no contribution table")
else:
    # ⛔ STRUCTURE, NOT PROSE. The first version failed on the substring
    # "permanently remove" anywhere in the table -- and hit the LIMITATIONS text
    # saying no role may be permanently removed. It failed the table for stating
    # the very constraint it was enforcing. That is the 0-NAME family (T-059),
    # and it is the THIRD time this session an instrument has keyed on a phrase
    # appearing in text that forbids the thing.
    #
    # A recommendation is structured data. Proposals must declare a typed action
    # from a closed set, and permanent removal is simply not in it.
    _ALLOWED_ACTIONS = {"redesign", "consolidation", "deactivation_proposal",
                        "further_study", "none"}
    proposals = TABLE.get("proposals")
    if proposals is None:
        F("W-F NO PROPOSALS SECTION",
          "the gate requires null/negative results to produce a bounded proposal; a table with "
          "no proposals section cannot show it did")
    elif any(p.get("action") not in _ALLOWED_ACTIONS for p in proposals):
        F("W-F PROPOSAL OUTSIDE THE CLOSED ACTION SET",
          f"{[p.get('action') for p in proposals if p.get('action') not in _ALLOWED_ACTIONS]}. "
          f"Permanent removal is not an available action on two datasets and one consumed "
          f"protected event; stronger claims need fresh preregistered studies.")
    elif not TABLE.get("limitations"):
        F("W-F NO LIMITATIONS RECORDED",
          "a contribution table without stated limitations will be read as stronger than it is")
    else:
        P(f"W-F all {len(proposals)} proposal(s) fall inside the closed action set and "
          f"limitations are recorded")

print("=" * 78)
print("V-7 ABLATION — is the contribution table evidence, or fold noise?")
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
