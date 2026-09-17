#!/usr/bin/env python3
"""V-7 SCOPING — was V-6 arm C's win search breadth, not deliberation? COMMITTED RED.

⛔ THIS VERIFIES A CLAIM THIS PROJECT HAS ALREADY MADE, AND THE CLAIM COULD BE WRONG.
V-7 (`e1fdbfd`) found an arbitrary three-candidate shortlist chosen with ZERO model
calls matched the six-role team. V-7b (`2fbe2fb`) later found deliberation DOES help
on regression. If those two are read as one result, the conclusion is incoherent.

They are not contradictory; they are scoped to DIFFERENT CANDIDATE SPACES, and the
whole question is which space V-6's arm C actually ran on.

    V-6 arm C   v6.candidates.1.0.0   (5 candidates, 3 evaluated -> 60% coverage)
    V-7         v6.candidates.1.0.0   SAME SPACE
    V-7b        v7b.candidates.1.0.0  (20 candidates, 3 evaluated -> 15% coverage)

⛔ SO V-7b CANNOT RESCUE V-6 ARM C. Arm C never ran on the 20-candidate space. Citing
V-7b's positive regression result as support for V-6's arm C verdict would be
transferring a finding across the exact boundary that produced it.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v7/v7_scope_arm_c_attack.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

FINALISTS = REPO / "docs/v6/v6_finalists.json"
V7B_RESULT = REPO / "docs/v7/v7b_deliberation_result.json"
MEASUREMENT = REPO / "docs/v7/v7_arm_c_arbitrary_equivalence.json"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

_arm_c = []
if FINALISTS.exists():
    _arm_c = [e for e in json.loads(FINALISTS.read_text())["finalists"]
              if e["arm"] == "C_agent_team"]

# ── S-0 CONTROL — V-6 arm C's frozen finalists are readable ──────────────
if not _arm_c:
    F("S-0 CONTROL", "no frozen arm C finalists; the claim has no subject")
else:
    P(f"S-0 CONTROL {len(_arm_c)} frozen arm C finalists, spaces "
      f"{sorted({e['candidate_space_version'] for e in _arm_c})}")

# ── S-1 — arm C ran on the SAME space V-7's arbitrary-3 finding used ─────
if not _arm_c:
    NI("S-1 NOT EXERCISED", "no finalists")
else:
    from backend.brain.v5 import v6_arms

    spaces = {e["candidate_space_version"] for e in _arm_c}
    if spaces != {v6_arms._CANDIDATE_SPACE_VERSION}:
        F("S-1 SPACE MISMATCH",
          f"arm C finalists carry {sorted(spaces)} but v6_arms defines "
          f"{v6_arms._CANDIDATE_SPACE_VERSION}; the V-7 finding cannot be applied without "
          f"establishing they are the same space")
    else:
        P(f"S-1 arm C ran on {v6_arms._CANDIDATE_SPACE_VERSION}, the space V-7 measured "
          f"({len(v6_arms._CANDIDATE_IDS)} candidates, shortlist 3)")

# ── S-2 — V-7b's positive result is on a DIFFERENT space and must not transfer ──
if not V7B_RESULT.exists():
    NI("S-2 NOT EXERCISED", "no V-7b result")
else:
    v7b = json.loads(V7B_RESULT.read_text())
    from backend.brain.v5 import v6_arms

    if v7b["candidate_space_version"] == v6_arms._CANDIDATE_SPACE_VERSION:
        F("S-2 SPACES COLLIDE",
          "V-7b reports the same space version as V-6 arm C; the scoping argument collapses "
          "and the two findings would genuinely contradict")
    else:
        P(f"S-2 V-7b ran on {v7b['candidate_space_version']} "
          f"({v7b['candidate_space_size']} candidates) — a DIFFERENT space, so its positive "
          f"regression result does NOT transfer to V-6 arm C")

# ── S-3 — an arbitrary shortlist reaches arm C's own chosen candidate ────
#
# ⛔ THE MEASUREMENT, AND THE ONE THAT CAN FALSIFY THE CLAIM. If the arbitrary
# three-candidate shortlist on this space does NOT contain what arm C chose, then arm C's
# deliberation reached something blind search would not have, and "search not deliberation"
# is wrong for V-6.
if not MEASUREMENT.exists():
    F("S-3 NO EQUIVALENCE MEASUREMENT",
      f"{MEASUREMENT.name} absent. The claim that arm C's win is search breadth is asserted "
      f"and not measured against arm C's OWN frozen choice.")
else:
    m = json.loads(MEASUREMENT.read_text())
    issues = []
    for row in m.get("studies", []):
        if not row.get("arbitrary_shortlist_contains_arm_c_choice"):
            issues.append(f"{row['study']}: arbitrary shortlist {row['arbitrary_shortlist']} "
                          f"does NOT contain arm C's choice {row['arm_c_choice']!r} — "
                          f"deliberation reached something blind search did not")
    if issues:
        F("S-3 ARBITRARY SHORTLIST DOES NOT REACH ARM C'S CHOICE", " | ".join(issues))
    else:
        P("S-3 on every study, the zero-model-call arbitrary shortlist already contains the "
          "candidate arm C selected after six generative calls")

# ── S-4 — arm C spent a generative budget that changed nothing ──────────
if not _arm_c:
    NI("S-4 NOT EXERCISED", "no finalists")
elif not MEASUREMENT.exists():
    NI("S-4 NOT EXERCISED", "no measurement")
else:
    calls = {e["study"]: e["generative_invocations"] for e in _arm_c}
    if not all(v > 0 for v in calls.values()):
        F("S-4 ARM C MADE NO GENERATIVE CALLS", f"{calls}; there is no deliberation to scope")
    else:
        P(f"S-4 arm C spent {calls} generative calls to reach a shortlist blind search "
          f"already contained — the cost is real and the effect is not")

# ── S-5 — the bounded reading is recorded where V-6 is read ─────────────
_closed = REPO / "docs/v6/V6-CLOSED.md"
if not _closed.exists():
    F("S-5 NO BOUNDED READING RECORDED", "docs/v6/V6-CLOSED.md absent")
else:
    # ⛔ WHITESPACE-NORMALISED. The first version matched a raw substring and failed
    # because markdown had wrapped the sentence across a line break — it was measuring
    # TEXT LAYOUT, not content. That is the 0-NAME family inside the instrument again.
    # Normalising is not weakening: the proposition is "is this stated", and a line
    # break does not unstate it.
    text = " ".join(_closed.read_text(encoding="utf-8").split())
    if "must not be cited as evidence for multi-role agents" not in text:
        F("S-5 V-6 CAN BE READ AS AGENT EVIDENCE",
          "the V-6 closure record does not state that arm C's result is bounded by V-7")
    else:
        P("S-5 the V-6 closure record states arm C must not be cited as multi-role evidence")

print("=" * 78)
print("V-7 SCOPING — was V-6 arm C's win search breadth, not deliberation?")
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
