#!/usr/bin/env python3
"""Attack on the agent-contract conformance registry.

WRITTEN BEFORE THE REGISTRY and committed before dispatch. At the commit that
introduces this file T-A..T-E are EXPECTED TO FAIL.

WHAT THIS GUARDS. §5.1 specifies seven agent contracts. The authoritative
implementations are missing 87 of those fields. The registry records that gap as
an executable two-part obligation (0ah) so the gap cannot be closed on paper:

    entry open      => the field is ABSENT from the authoritative implementation
    ticket CLOSED   => the field is PRESENT

Closing a ticket without implementing the field FAILS. That is the whole point:
a deferral asserted only as "a ticket exists" has no failure mode and can be
satisfied indefinitely by the ticket continuing to exist.

THE REGISTRY ANSWERS ONE QUESTION: which fields specified in §5.1 are absent from
the authoritative implementation? An IMPLEMENTED FIELD THAT IS NOT SPECIFIED IS
NEITHER REQUIRED NOR FORBIDDEN -- it is outside the registry entirely.
AgentDecision has 21 implemented fields and only 10 entries. The 0ah assertion
only works if the question is single-valued.

BOTH DIRECTIONS ARE CHECKED, because either side can drift:
  spec -> registry   a new spec field must not silently escape the registry
  registry -> spec   a deleted spec field must not leave a zombie entry
  registry -> runtime the two-part condition above

FIELD SETS ARE DERIVED FROM §5.1 AT CHECK TIME, NEVER TRANSCRIBED (0ai). Only the
per-contract COUNTS are hardcoded, as maintained commitments (0k). A registry
that re-spells field names is one amendment away from being wrong -- this project
watched the number move 50 -> 87 inside a single package.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/agent_contract_conformance_attack.py
"""
from __future__ import annotations

import ast
import json
import pathlib
import re
import sys

# ⛔ WAS `pathlib.Path("/home/shady/Vixana")` -- a hardcoded absolute path to the
# MAIN checkout. All work happens in git worktrees under .claude/worktrees/, so
# this instrument read main's spec, main's registry and main's backend/ no matter
# which tree it was invoked from. It reported on a tree nobody had changed, and
# it reported GREEN doing so. Caught when a mutation test on an amendment made in
# a worktree failed to move the result at all.
#
# Same family as the T-051 coverage gap: the check could not observe the thing it
# was asked about. Here the blindness was in the ADDRESSING rather than the call
# graph, which is worse -- there is no symbol trace that would reveal it.
# The other four instruments in docs/ already resolve relative to __file__.
REPO = pathlib.Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "legacy" / "root-material" / "Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md"
REG = REPO / "docs/agent_contracts/agent_contract_conformance.json"

# Authoritative implementation module per contract. AgentDecision -> context_packet
# by owner ruling; the others have exactly one definition site. Three are absent.
AUTHORITATIVE = {
    # V-1: AgentProfile and VerifierResult now exist in BOTH modules, so these two
    # entries became genuine DISAMBIGUATIONS -- which is this map's stated purpose.
    # context_packet is authoritative; agent_kernel is superseded (its docstring says
    # so as of V-1). EvidenceBundle still has exactly one definition and stays.
    "AgentProfile":   "backend/brain/v5/context_packet.py",
    # V-2: EvidenceBundle's legacy dataclass was REMOVED from agent_kernel.py, which
    # now re-exports the canonical class. So it has exactly ONE definition again and
    # needs no disambiguation -- None lets impl_fields() find it by search, which
    # cannot go stale the way a pinned path can.
    #
    # The two-part condition CAUGHT this: with the stale pin still in place, T-043
    # read as CLOSED while the fields read as ABSENT, and T-D refused. That is the
    # check doing precisely its job to the reviewer who had just closed the ticket.
    "EvidenceBundle": None,
    "VerifierResult": "backend/brain/v5/context_packet.py",
    "AgentDecision":  "backend/brain/v5/context_packet.py",
    "TaskEnvelope":   None,
    "Proposal":       None,
    "Observation":    None,
}

# MAINTAINED COMMITMENT (0k). Derived once at c8deebd; a change here is a
# deliberate act, and a change in the DOC that is not mirrored here fails T-E.
EXPECTED_MISSING = {
    # Updated at the kernel package: Proposal 15 -> 0 and TaskEnvelope 13 -> 0,
    # both fully implemented, so T-042 and T-044 discharged. 87 -> 59. This is a
    # DELIBERATE act, which is the point of holding the counts as a commitment.
    # V-1 (2026-08-12): Observation 12->0, VerifierResult 13->0, AgentProfile 11->0,
    # AgentDecision 10->1. 59 -> 14. AgentDecision keeps ONE: proposal_ids_considered
    # is deliberately unbuilt -- the spec wants references and no Proposal ids are
    # minted on that path, so building it would be a green registry over an unmet
    # obligation. T-048 (NOT T-043 -- that owns EvidenceBundle) closes at 9 of 10.
    # V-2 (2026-08-12): EvidenceBundle 13 -> 0. Built to §5.1 in context_packet.py and
    # WIRED -- it is now the only agent-facing evidence artifact, not a conformant
    # class nobody constructs. All 14 fields verified present by independent
    # derivation BEFORE T-043 was closed; the two-part condition exists precisely so
    # a ticket cannot be closed ahead of the field. 14 -> 1. The residual is T-048.
    "Proposal": 0, "TaskEnvelope": 0,
    "EvidenceBundle": 0, "VerifierResult": 0,
    # V-3 (2026-08-12): AgentDecision 1 -> 0. proposal_ids_considered is now a
    # DECLARED list[str] field, supplied at construction from the deterministic
    # supervisor's admitted-proposal ledger -- not a dynamic attribute, which the
    # two-part condition could not have seen. 1 -> 0. The gap is closed.
    "Observation": 0, "AgentProfile": 0, "AgentDecision": 0,
}
NOT_A_CONTRACT_FIELD = {"envelope_exempt"}   # a directive, not a field

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


def spec_fields() -> dict[str, list[str]]:
    text = DOC.read_text(encoding="utf-8")
    sec = text.split("### 5.1 Required kernel contracts")[1].split("### 5.2")[0]
    out = {}
    for m in re.finditer(r"#### `(\w+)`\s*\n+\s*```yaml\n(.*?)```", sec, re.S):
        out[m.group(1)] = [
            l.split(":")[0].strip() for l in m.group(2).strip().splitlines()
            if l.strip() and ":" in l and not l.strip().startswith("#")
            and l.split(":")[0].strip() not in NOT_A_CONTRACT_FIELD
        ]
    return out


def impl_fields(contract: str) -> set[str] | None:
    """None means the class is ABSENT -- distinct from 'present with no fields'.

    ⛔ THIS FUNCTION WAS A FALSE PASS AND IT WAS THE PUREST RULE 0 INSTANCE HERE.
    It previously returned None whenever AUTHORITATIVE[contract] was None, which
    was hardcoded for TaskEnvelope, Proposal and Observation. So when the kernel
    package BUILT TaskEnvelope and Proposal, the check could not see them: 28
    entries went on asserting an absence that had become false, and the attack
    CERTIFIED that. The success condition -- "the registry matches reality" --
    was satisfied precisely BECAUSE the check could not observe reality.

    Now the class is SEARCHED FOR across backend/. AUTHORITATIVE is used only to
    DISAMBIGUATE a contract with more than one definition (AgentDecision, which
    exists in both agent_kernel and context_packet, and is context_packet's by
    owner ruling). A hardcoded absence is not a derivation.
    """
    preferred = AUTHORITATIVE.get(contract)
    if preferred is not None:
        tree = ast.parse((REPO / preferred).read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef) and n.name == contract:
                return {s.target.id for s in n.body
                        if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
        return None
    for p in (REPO / "backend").rglob("*.py"):
        if ".venv" in p.as_posix():
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.ClassDef) and n.name == contract:
                return {s.target.id for s in n.body
                        if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
    return None


SPEC = spec_fields()
MISSING = {c: [f for f in fs if f not in (impl_fields(c) or set())] for c, fs in SPEC.items()}

# ── CONTROL — the spec side must be non-empty (0d) ───────────────────────────
if not SPEC:
    F("CONTROL §5.1 NOT PARSED", "no contracts extracted; every check below would pass vacuously")
elif sum(len(v) for v in MISSING.values()) == 0:
    F("CONTROL NOTHING IS MISSING",
      "the derived gap is zero, which would make an empty registry trivially correct. Either the "
      "implementations became conformant or the derivation broke.")
else:
    P(f"CONTROL {len(SPEC)} contracts parsed; derived gap = "
      f"{sum(len(v) for v in MISSING.values())} fields across "
      f"{sum(1 for v in MISSING.values() if v)} contracts")

# ── registry must exist and parse ────────────────────────────────────────────
DATA = None
if not REG.exists():
    F("T-A REGISTRY ABSENT",
      f"{REG.relative_to(REPO)} does not exist. The 87-field gap is recorded nowhere executable, so "
      f"it can be closed on paper: a spec requirement with no obligation is prose.")
else:
    try:
        DATA = json.loads(REG.read_text(encoding="utf-8"))
        P(f"T-A registry present and parses ({len(DATA.get('entries', []))} entries)")
    except Exception as exc:  # noqa: BLE001
        F("T-A REGISTRY UNPARSEABLE", f"{type(exc).__name__}: {exc}")

ENTRIES = (DATA or {}).get("entries", []) if isinstance(DATA, dict) else []


def keyed() -> dict[tuple[str, str], dict]:
    return {(e.get("contract"), e.get("field")): e for e in ENTRIES if isinstance(e, dict)}


# ── T-B — spec -> registry: no specified missing field may escape ────────────
if DATA is None:
    NI("T-B NOT EXERCISED", "no registry to compare against")
else:
    K = keyed()
    escaped = [(c, f) for c, fs in MISSING.items() for f in fs if (c, f) not in K]
    if escaped:
        F("T-B SPECIFIED FIELDS HAVE NO REGISTRY ENTRY",
          f"{len(escaped)} missing field(s) are absent from the registry: {escaped[:8]}"
          f"{' ...' if len(escaped) > 8 else ''}. A field added to §5.1 later would silently escape "
          f"the obligation the same way.")
    else:
        P(f"T-B every one of the {sum(len(v) for v in MISSING.values())} derived missing fields has "
          f"a registry entry")

# ── T-C — registry -> spec: no zombie entries ────────────────────────────────
if DATA is None:
    NI("T-C NOT EXERCISED", "no registry to compare against")
else:
    zombies = [(c, f) for (c, f) in keyed()
               if c not in SPEC or f not in SPEC.get(c, [])]
    if zombies:
        F("T-C REGISTRY NAMES FIELDS §5.1 NO LONGER SPECIFIES",
          f"{zombies}. A deleted spec field left an entry asserting a gap that no longer exists — "
          f"the obligation outlives its requirement and can never be discharged.")
    else:
        P("T-C every registry entry names a field §5.1 still specifies")

# ── T-D — the TWO-PART condition (0ah) ───────────────────────────────────────
if DATA is None:
    NI("T-D NOT EXERCISED", "no registry to compare against")
else:
    viol = []
    for (c, f), e in keyed().items():
        status = str(e.get("ticket_status", "")).upper()
        present = f in (impl_fields(c) or set())
        if status == "OPEN" and present:
            viol.append(f"{c}.{f}: ticket OPEN but the field is IMPLEMENTED")
        if status == "CLOSED" and not present:
            viol.append(f"{c}.{f}: ticket CLOSED but the field is STILL ABSENT")
    if viol:
        F("T-D TWO-PART CONDITION VIOLATED",
          f"{viol[:8]}{' ...' if len(viol) > 8 else ''}. Closing a ticket without implementing the "
          f"field is exactly what this shape exists to catch: a deferral asserted only as 'a ticket "
          f"exists' has no failure mode.")
    else:
        P(f"T-D two-part condition holds for all {len(keyed())} entries")

    # ── AMENDMENT HISTORY OF THIS CLAUSE. Read it before amending it again. ──
    #
    # v1 asserted EVERY entry is OPEN. True at creation, FALSE the moment T-042
    # and T-044 legitimately discharged -- the proposition was "created OPEN",
    # the implementation asserted "always OPEN". A check that must be deleted to
    # let correct work land is aimed at the wrong invariant.
    #
    # v2 replaced it with UNIFORMITY: a contract's entries must be uniformly
    # OPEN or uniformly CLOSED, on the theory that a mixed status meant someone
    # closed a ticket field-by-field.
    #
    # v3 (THIS ONE, owner ruling 2026-08-12) DROPS the uniformity requirement.
    #
    # ⛔ WHY, AND THE PART WORTH CARRYING: v2 was reshaped against a world where
    # no contract had ever partially discharged, so its new pass was never
    # tested against the case that now arises -- and it failed the SAME WAY v1
    # did, one level up. Second green, second wrong invariant, same reshape.
    # V-1 builds 9 of AgentDecision's 10 specified fields and deliberately
    # leaves `proposal_ids_considered` unbuilt (the spec wants references and no
    # proposal ids are minted on that path, so implementing it would produce a
    # green registry over an obligation that is not met). Under v2 that correct
    # work produced NINE violations -- an instrument reporting the opposite of
    # reality.
    #
    # ⛔ WHAT REPLACES IT: nothing, because nothing was load-bearing. Uniformity
    # was a PROXY for "no paper closure". The per-entry two-part condition above
    # delivers that directly and is UNTOUCHED by this amendment:
    #     OPEN   and present  -> violation   (a field built but not credited)
    #     CLOSED and absent   -> violation   (paper closure -- the real target)
    # Uniformity's only independent catch was "ticket marked closed while fields
    # remain", which is exactly `CLOSED and absent`. It added no proposition.
    #
    # PARTIAL DISCHARGE IS AN AUTHORISED STATE as of this ruling. What is still
    # forbidden -- and must stay forbidden -- is closing an entry whose field is
    # absent. Do not weaken that line to make a gate pass.
    _split = {}
    for _e in ENTRIES:
        _split.setdefault(_e.get("contract"), set()).add(
            str(_e.get("ticket_status", "")).upper())
    if ENTRIES:
        _closed = sorted(c for c, s in _split.items() if s == {"CLOSED"})
        _partial = {c: sorted(s) for c, s in _split.items() if len(s) != 1}
        P(f"T-D per-entry status is the authority; fully discharged: {_closed or 'none'}; "
          f"partially discharged: {_partial or 'none'} (authorised, not a violation)")

# ── T-E — per-contract counts are a maintained commitment (0k) ───────────────
drift = {c: (len(MISSING.get(c, [])), n) for c, n in EXPECTED_MISSING.items()
         if len(MISSING.get(c, [])) != n}
if drift:
    F("T-E DERIVED COUNTS DIVERGE FROM THE MAINTAINED COMMITMENT",
      f"{{contract: (derived, committed)}} = {drift}. Either §5.1 changed and this file was not "
      f"updated, or an implementation moved. Both are deliberate acts and neither may pass silently "
      f"— the field SETS are derived, but the COUNTS are a commitment (0k).")
else:
    P(f"T-E all {len(EXPECTED_MISSING)} per-contract counts match the maintained commitment "
      f"(total {sum(EXPECTED_MISSING.values())})")

# ── T-F — seven tickets, one per contract ────────────────────────────────────
if DATA is None:
    NI("T-F NOT EXERCISED", "no registry to compare against")
else:
    by_contract = {}
    for e in ENTRIES:
        by_contract.setdefault(e.get("contract"), set()).add(e.get("owning_ticket"))
    multi = {c: sorted(t) for c, t in by_contract.items() if len(t) != 1}
    if multi:
        F("T-F TICKET GRANULARITY IS NOT ONE-PER-CONTRACT",
          f"{multi}. One ticket for all 87 fails 0ah on its own terms — 'ticket closed => field "
          f"present' could only discharge when every field lands, making it undischargeable and the "
          f"assertion scenery. Seven tickets track seven contracts built at different times.")
    elif len(by_contract) != len(EXPECTED_MISSING):
        F("T-F WRONG NUMBER OF CONTRACTS IN THE REGISTRY",
          f"{len(by_contract)} contracts present, expected {len(EXPECTED_MISSING)}")
    else:
        P(f"T-F {len(by_contract)} contracts, exactly one owning ticket each")


total = len(ok) + len(bad) + len(ni)
print(f"agent-contract conformance registry: {total} checks · {len(ok)} passed · {len(bad)} FAILED "
      f"· {len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("SCOPE: an implemented field that is not specified is NEITHER REQUIRED NOR FORBIDDEN. "
      "AgentDecision has 21 implemented fields and 10 entries. And the registry records a GAP — "
      "it is not evidence of conformance, it is executable evidence of its absence.")
sys.exit(0 if (not bad and not ni) else 1)
