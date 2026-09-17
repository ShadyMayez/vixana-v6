#!/usr/bin/env python3
"""V-6 FREEZE — are eight finalists and TWO criteria actually frozen? COMMITTED RED.

⛔ THE AMENDMENT THIS ENFORCES (pre-commitment §8): EIGHT FINALISTS, TWO CRITERIA.
Eight because each arm produces its own candidate per study, and that is what is
being compared. Two because the acceptance rule belongs to the STUDY, not to the
competitor.

    A PER-ARM THRESHOLD IS A PER-ARM ADVANTAGE. If each arm were judged against
    its own criterion, an arm could be accepted at a bar another arm was denied,
    and the comparison would measure the thresholds rather than the arms.

⛔ THE ORDERING VIOLATION IS CHECKED, NOT HIDDEN. §8 requires the criteria to be
committed BEFORE any development run. Development ran at a1d9431. Any criterion
authored now is authored by someone who has seen the development scores. F-ORD
below therefore does not ask "was it written first" -- that answer is known and
is no -- it asks the question that actually matters:

    DOES THE CRITERION HAVE ANY FREE PARAMETER THAT COULD HAVE BEEN FITTED?

A rule with zero degrees of freedom cannot be fitted to observed scores no matter
when it was written. Every numeric input must trace to §2's pre-committed
uncertainty targets, which were derived before anything ran. A criterion carrying
a bare threshold -- any number not derived from those -- FAILS, however
reasonable that number looks.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_freeze_attack.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

FINALISTS = REPO / "docs/v6/v6_finalists.json"
CRITERIA = REPO / "docs/v6/v6_criteria.json"
PRECOMMIT = REPO / "docs/v6/v6_cohort_precommitment.md"
ARMS = ("A_deterministic", "B_single_agent", "C_agent_team", "D_external_automl")
STUDIES = ("v6_cls", "v6_reg")

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


FIN = _load(FINALISTS)
CRI = _load(CRITERIA)

# ── F-0 CONTROL — both freeze artifacts exist ────────────────────────────
if FIN is None or CRI is None:
    F("F-0 CONTROL", f"missing freeze artifacts: "
                     f"{'finalists ' if FIN is None else ''}{'criteria' if CRI is None else ''}")
else:
    P("F-0 CONTROL both freeze artifacts load")

# ── F-A — exactly EIGHT finalists, one per arm per study ────────────────
if FIN is None:
    NI("F-A NOT EXERCISED", "no finalists artifact")
else:
    entries = FIN.get("finalists") or []
    keyed = {(e.get("arm"), e.get("study")) for e in entries if isinstance(e, dict)}
    expected = {(arm, study) for arm in ARMS for study in STUDIES}
    if len(entries) != 8 or keyed != expected:
        F("F-A FINALIST SET",
          f"expected exactly 8 finalists covering {len(expected)} (arm, study) pairs; got "
          f"{len(entries)} entries covering {len(keyed)}. Missing: {sorted(expected - keyed)}; "
          f"unexpected: {sorted(keyed - expected)}")
    else:
        P("F-A exactly eight finalists, one per arm per study")

# ── F-B — every finalist is content-bound and non-degenerate ────────────
_REQUIRED = ("arm", "study", "candidate_digest", "fitted_model_digest",
             "search_score", "baseline_score", "scoring_regime", "freezable")
if FIN is None:
    NI("F-B NOT EXERCISED", "no finalists artifact")
else:
    issues = []
    for entry in (FIN.get("finalists") or []):
        if not isinstance(entry, dict):
            issues.append("a finalist entry is not an object")
            continue
        tag = f"{entry.get('arm')}/{entry.get('study')}"
        absent = [f for f in _REQUIRED if entry.get(f) in (None, "")]
        if absent:
            issues.append(f"{tag} missing {absent}")
            continue
        if entry["scoring_regime"] != "out_of_fold":
            issues.append(f"{tag} scoring_regime={entry['scoring_regime']!r}")
        if entry["freezable"] is not True:
            issues.append(f"{tag} is not freezable; a probe run can never be a cohort finalist")
    if issues:
        F("F-B FINALIST CONTENT", " | ".join(issues))
    else:
        P("F-B every finalist is content-bound, out-of-fold and freezable")

# ── F-C — exactly TWO criteria, one per study, never per arm ────────────
if CRI is None:
    NI("F-C NOT EXERCISED", "no criteria artifact")
else:
    entries = CRI.get("criteria") or []
    studies = [e.get("study") for e in entries if isinstance(e, dict)]
    blob = json.dumps(CRI)
    per_arm = [arm for arm in ARMS if arm in blob]
    if len(entries) != 2 or sorted(studies) != sorted(STUDIES):
        F("F-C CRITERION COUNT",
          f"expected exactly 2 criteria, one per study; got {len(entries)} for {studies}")
    elif per_arm:
        F("F-C PER-ARM CRITERION",
          f"the criteria artifact names {per_arm}. A criterion that mentions an arm can be varied "
          f"per arm, and a per-arm threshold is a per-arm advantage.")
    else:
        P("F-C exactly two criteria, one per study, naming no arm")

# ── F-D ORDERING — zero free parameters, so nothing could be fitted ─────
#
# ⛔ THE DECISIVE CHECK. Every numeric input to a criterion must be declared as
# derived, and must trace to a value that appears in the pre-commitment. A bare
# number -- one that is not carried by a `derived_from` reference -- is a free
# parameter, and a free parameter chosen after development is a fitted parameter.
if CRI is None:
    NI("F-D NOT EXERCISED", "no criteria artifact")
else:
    precommit_text = PRECOMMIT.read_text(encoding="utf-8") if PRECOMMIT.exists() else ""
    issues = []
    if not precommit_text:
        issues.append("the pre-commitment document is unreadable; no value can be traced to it")
    for entry in (CRI.get("criteria") or []):
        tag = entry.get("study")
        inputs = entry.get("inputs")
        if not isinstance(inputs, dict) or not inputs:
            issues.append(f"{tag} declares no inputs, so nothing can be traced")
            continue
        for name, spec in inputs.items():
            if not isinstance(spec, dict) or "value" not in spec or "derived_from" not in spec:
                issues.append(f"{tag}.{name} is a bare value with no derived_from reference")
                continue
            source = str(spec["derived_from"])
            if source.startswith("precommitment:"):
                quoted = source.split(":", 1)[1]
                if quoted not in precommit_text:
                    issues.append(f"{tag}.{name} cites {quoted!r}, which does not appear in the "
                                  f"pre-commitment")
            elif not source.startswith(("measured:", "artifact:")):
                issues.append(f"{tag}.{name} cites {source!r}, which is neither a pre-commitment "
                              f"quotation nor a value measured at evaluation time")
        # a threshold literal anywhere in the rule text is a free parameter
        rule = str(entry.get("rule", ""))
        literals = [n for n in re.findall(r"(?<![\w.])\d+\.\d+(?![\w.])", rule)]
        if literals:
            issues.append(f"{tag} rule carries bare numeric literal(s) {literals}; every number "
                          f"must enter through a traced input")
    if issues:
        F("F-D CRITERION HAS FREE PARAMETERS", " | ".join(issues))
    else:
        P("F-D every criterion input traces to the pre-commitment or to evaluation-time "
          "measurement; zero free parameters, so nothing could have been fitted to the "
          "development scores already observed")

# ── F-E — the criteria are not vacuous ─────────────────────────────────
#
# A rule everything passes measures nothing. This is checked against the recorded
# DEVELOPMENT evidence, which is legitimate here precisely because the rule has
# no free parameters: observing that it discriminates cannot change it.
if CRI is None or FIN is None:
    NI("F-E NOT EXERCISED", "both artifacts required")
else:
    issues = []
    for entry in (CRI.get("criteria") or []):
        if not entry.get("discrimination_note"):
            issues.append(f"{entry.get('study')} records no discrimination note; a criterion whose "
                          f"separating power was never examined may be satisfied by every arm")
    if issues:
        F("F-E CRITERION VACUITY UNEXAMINED", " | ".join(issues))
    else:
        P("F-E each criterion records how it separates the development evidence")

# ── F-F — nothing here opens the protected partition ───────────────────
if FIN is None and CRI is None:
    NI("F-F NOT EXERCISED", "no artifacts")
else:
    # ⛔ VALUES, NOT TOKENS. The first version failed whenever the string
    # "confirmation_score" appeared anywhere -- but a criterion MUST name the
    # quantity it will be evaluated against, so that version failed the correct
    # artifact for containing the word it is required to contain. It measured
    # vocabulary rather than disclosure. The threat is a protected quantity that
    # HAS A VALUE before the event; a named placeholder awaiting measurement is
    # the opposite of a leak.
    _PROTECTED = ("confirmation_score", "terminal_score", "pos_rate", "class_balance",
                  "confirmation_rows", "terminal_rows", "confirmation_baseline_score")

    def _valued_leaks(node, path="") -> list[str]:
        found = []
        if isinstance(node, dict):
            for key, value in node.items():
                here = f"{path}.{key}" if path else str(key)
                if key in _PROTECTED:
                    # a bare number, or an input spec whose "value" is populated
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        found.append(f"{here}={value}")
                    elif isinstance(value, dict) and value.get("value") is not None:
                        found.append(f"{here}.value={value.get('value')}")
                found.extend(_valued_leaks(value, here))
        elif isinstance(node, list):
            for index, item in enumerate(node):
                found.extend(_valued_leaks(item, f"{path}[{index}]"))
        return found

    leaked = _valued_leaks({"finalists": FIN, "criteria": CRI})
    if leaked:
        F("F-F PROTECTED CONTENT IN A FREEZE ARTIFACT",
          f"{leaked}. A freeze happens BEFORE the protected event; a freeze artifact carrying a "
          f"protected quantity WITH A VALUE means the event already happened.")
    else:
        P("F-F protected quantities appear only as unmeasured placeholders, never with values")

print("=" * 78)
print("V-6 FREEZE — eight finalists, two criteria, zero free parameters")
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
