#!/usr/bin/env python3
"""Attack on the agent-contract spec amendment.

WRITTEN BEFORE THE AMENDMENT and committed before dispatch. At the commit that
introduces this file T-A..T-E are EXPECTED TO FAIL.

WHAT THIS ATTACKS. The controlling document is internally inconsistent in four
ways, and a spec that contradicts itself cannot be conformed to -- so the
conformance registry that measures production against it cannot be built until
this is reconciled.

  1  §5.1 defines 5 contracts; roadmap line 1056 instructs implementing 7.
  2  `Observation` and `VerifierResult` have NO schema anywhere; they appear only
     as flow mentions.
  3  §8.2 states "Every artifact names its study, stage, parent decision, schema
     version, and digest" -- and NONE of §5.1's schemas satisfies it. Proposal
     and AgentDecision satisfy 0/5.
  4  `VerifierResult` has two routes: §8.1 `C-->>S` (critic to supervisor) vs
     §5.1's `AgentDecision.verifier_results` (agent to supervisor).

THE ROUTING RULING DRIVES THE COUNT, NOT THE REVERSE. §8.1 governs: if the agent
carries its own verification results, "verification passed" is satisfiable
without verification having been adversarial, because the agent sits between the
critic and the supervisor and can filter, reorder or summarise. That is Rule 0 at
the architecture level. So VerifierResult is a first-class handoff artifact and
the count is SEVEN.

⛔ CEILING. Routing the critic to the supervisor is a DESIGN that resists
agent-mediated verification. It is NOT enforcement. Anything in-process can still
construct a VerifierResult and hand it to the supervisor directly -- A2 and C2b
are open, and the typed-proposal boundary is advisory by convention until process
isolation lands.

STATED LIMIT (0-NAME). This reads a markdown document, so it cannot be fully
AST-structural. It parses the YAML blocks and asserts on EXTRACTED KEYS, never on
raw document substrings: a key is a parsed datum, a mention in prose is not.
Where a claim could only be prose -- the AgentProfile envelope exemption -- the
amendment is required to encode it as a machine-readable KEY so it can be
asserted at all.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/spec_amendment_agent_contracts_attack.py
"""
from __future__ import annotations

import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "legacy" / "root-material" / "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


def contracts(text: str) -> dict[str, list[str]]:
    """Parse §5.1's `#### \\`Name\\`` blocks into {contract: [field keys]}."""
    if "### 5.1 Required kernel contracts" not in text:
        return {}
    sec = text.split("### 5.1 Required kernel contracts")[1].split("### 5.2")[0]
    out: dict[str, list[str]] = {}
    for m in re.finditer(r"#### `(\w+)`\s*\n+\s*```yaml\n(.*?)```", sec, re.S):
        out[m.group(1)] = [
            l.split(":")[0].strip()
            for l in m.group(2).strip().splitlines()
            if l.strip() and ":" in l and not l.strip().startswith("#")
        ]
    return out


def roadmap_named(text: str) -> set[str]:
    """The contracts the roadmap instructs implementing — derived, not re-spelled."""
    for line in text.splitlines():
        if "prompt registry" in line and "Implement" in line:
            return set(re.findall(r"`(\w+)`", line))
    return set()


# §8.2's universal rule, and the field that satisfies each clause.
ENVELOPE = {
    "study":          ("study_digest", "study"),
    "stage":          ("stage",),
    "parent decision": ("parent_decision_id", "parent_decision"),
    "schema version": ("schema_version",),
    "digest":         ("digest", "task_id", "bundle_id", "proposal_id",
                       "decision_id", "observation_id", "verifier_result_id"),
}
HANDOFF = {"TaskEnvelope", "EvidenceBundle", "Proposal", "AgentDecision",
           "Observation", "VerifierResult"}


def envelope_gaps(name: str, fields: list[str]) -> list[str]:
    return [k for k, cands in ENVELOPE.items() if not any(c in fields for c in cands)]


TEXT = DOC.read_text(encoding="utf-8") if DOC.exists() else ""
SPEC = contracts(TEXT)
ROADMAP = roadmap_named(TEXT)

# ── CONTROL — the parser must actually find something (0d) ───────────────────
if not TEXT:
    F("CONTROL DOCUMENT MISSING", f"{DOC.name} not found; every check below would pass vacuously")
elif not SPEC:
    F("CONTROL §5.1 NOT PARSED",
      "no `#### `Name`` + yaml blocks extracted from §5.1. Every assertion below would report "
      "'no violation found' while inspecting nothing.")
elif not ROADMAP:
    F("CONTROL ROADMAP LINE NOT FOUND",
      "could not locate the 'Implement ... prompt registry' line, so the 5-vs-7 comparison has "
      "only one side (0d).")
else:
    P(f"CONTROL parsed {len(SPEC)} §5.1 contracts and a roadmap list of {len(ROADMAP)}")


# ── T-A — §5.1 and the roadmap must name the SAME set ────────────────────────
if SPEC and ROADMAP:
    _only_roadmap = sorted(ROADMAP - set(SPEC))
    _only_spec = sorted(set(SPEC) - ROADMAP)
    if _only_roadmap or _only_spec:
        F("T-A §5.1 AND THE ROADMAP DISAGREE",
          f"§5.1 defines {len(SPEC)} ({sorted(SPEC)}); the roadmap names {len(ROADMAP)}. "
          f"Named for implementation but unspecified: {_only_roadmap or 'none'}. "
          f"Specified but not named: {_only_spec or 'none'}. A document that instructs implementing "
          f"a contract it does not define cannot be conformed to, and the gap closes by accident "
          f"inside a wiring order.")
    else:
        P(f"T-A §5.1 and the roadmap name the same {len(SPEC)} contracts")


# ── T-B — the two flow-only contracts must acquire real schemas ──────────────
for _c in ("Observation", "VerifierResult"):
    _f = SPEC.get(_c)
    if not _f:
        F(f"T-B {_c} HAS NO SCHEMA",
          f"{_c} is named in the agent loop and the §8.1 sequence but has no `#### `{_c}`` block "
          f"in §5.1. It is a required contract with nothing to conform to.")
    elif len(_f) < 5:
        F(f"T-B {_c} SCHEMA IS A STUB", f"only {len(_f)} fields: {_f}")
    else:
        P(f"T-B {_c} has a schema ({len(_f)} fields)")


# ── T-C — §8.2 binds §5.1, and the exemption must be WRITTEN, not inferred ───
# §8.2 is stated universally; a universal rule that exempts the objects it was
# written for is not a rule.
if SPEC:
    _viol = {}
    for _name, _fields in SPEC.items():
        if _name not in HANDOFF:
            continue
        _gaps = envelope_gaps(_name, _fields)
        if _gaps:
            _viol[_name] = _gaps
    if _viol:
        F("T-C HANDOFF ARTIFACTS DO NOT SATISFY §8.2",
          f"{_viol}. §8.2 says every artifact names its study, stage, parent decision, schema "
          f"version and digest.")
    else:
        P(f"T-C all {len(HANDOFF & set(SPEC))} handoff artifacts satisfy §8.2's five envelope fields")

    # The exemption must be a machine-readable KEY, not prose. An exemption that
    # has to be inferred is the thing that decays.
    _ap = SPEC.get("AgentProfile")
    if _ap is None:
        F("T-C AgentProfile MISSING", "no AgentProfile block to check the exemption on")
    elif "envelope_exempt" not in _ap:
        F("T-C THE AgentProfile EXEMPTION IS NOT MACHINE-READABLE",
          "AgentProfile is exempt from §8.2 because it is a ROLE DEFINITION, not a handoff artifact "
          "-- study/stage/parent_decision_id are category errors on it, not omissions. That "
          "exemption must be an explicit `envelope_exempt` key in its own block. Inferring it from "
          "absence in the sequence diagram is how an exemption decays into an oversight.")
    else:
        P("T-C AgentProfile's §8.2 exemption is declared as a machine-readable key")


# ── T-D — the routing correction, structurally encoded ───────────────────────
# §8.1 governs: the critic reports to the SUPERVISOR. So AgentDecision carries
# REFERENCES, not embedded results. Encoded as a field RENAME so the change is
# checkable rather than a prose qualifier nobody can assert on.
_ad = SPEC.get("AgentDecision")
if _ad is None:
    F("T-D AgentDecision MISSING", "no AgentDecision block in §5.1")
elif "verifier_results" in _ad:
    F("T-D AgentDecision STILL EMBEDS VERIFIER RESULTS",
      "`verifier_results` remains. §8.1 routes the critic to the SUPERVISOR; if the agent carries "
      "its own verification, 'verification passed' is satisfiable without verification having been "
      "adversarial, because the agent sits between critic and supervisor and can filter, reorder or "
      "summarise. Must become `verifier_result_ids` -- references, not embedded results.")
elif "verifier_result_ids" not in _ad:
    F("T-D AgentDecision HAS NO VERIFIER LINKAGE",
      "neither `verifier_results` nor `verifier_result_ids`. Removing the field entirely severs the "
      "decision from its verification, which is worse than embedding it.")
else:
    P("T-D AgentDecision references verification by id; the critic reports to the supervisor")


# ── T-E — `outcome` on Observation, with visible provenance ──────────────────
# An owner ruling ADDING a field to the spec. Without it a tool failure is
# indistinguishable from a missing observation -- NOT_EXERCISED reading as fine.
_ob = SPEC.get("Observation")
if _ob is None:
    NI("T-E NOT EXERCISED", "no Observation block yet; T-B covers its absence")
elif "outcome" not in _ob:
    F("T-E Observation CANNOT EXPRESS A FAILED TOOL CALL",
      "no `outcome` field. A tool that times out still produces an artifact; without a finite "
      "outcome enum a failure is indistinguishable from a missing observation, which is "
      "NOT_EXERCISED reading as fine -- the defect class this project has hit most.")
else:
    P("T-E Observation carries a finite `outcome`, so a failed tool call is expressible")


total = len(ok) + len(bad) + len(ni)
print(f"spec amendment (agent contracts): {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("SPEC TEXT ONLY. The registry that measures production against this document is the NEXT "
      "package, built against the reconciled text. And AUTHORITATIVE IS NOT CONFORMANT: "
      "context_packet.AgentDecision is missing 7 of the spec's 9 fields.")
sys.exit(0 if (not bad and not ni) else 1)
