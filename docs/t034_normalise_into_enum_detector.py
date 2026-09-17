#!/usr/bin/env python3
"""T-034 — detector for NORMALISE-INTO-ENUM paths. Run at package close.

⚠ THIS FILE REPORTS. IT DOES NOT JUDGE.
Its core signal is a HEURISTIC: a str-keyed dict whose values are members of one
enum, where the number of accepted keys exceeds the number of members. On its
first run that heuristic scored 5/7 -- two of the seven hits were NOT alias
tables:
  * TRUST_LEVEL_STRENGTH (EvidenceStrength) is a SEMANTIC MAP -- distinct domain
    concepts classified into a strength, not spellings of one member.
  * the Stage5GateOutcome hit was a RETURN-DICT LITERAL that merely contained an
    enum member.
So the output below is a CANDIDATE LIST REQUIRING HUMAN CLASSIFICATION, never a
defect list. Treating a candidate as a finding is the error this header exists to
prevent.

WHY THIS EXISTS. Rule: an enum is NOT a vocabulary if something normalises into
it. The accepted input set is the enum PLUS every alias, so a check derived from
the enum members inherits a blind spot the size of the alias table. T-013 found
ArchitectureMode accepting 17 strings for 5 members: an attack driving only the
canonical values would have left `v1`, `v2`, `legacy`, `linear`, `hybrid` --
what an operator actually types -- entirely ungated.

WHAT AN ALIAS TABLE IS NOT. An alias table is NOT ITSELF A DEFECT. The exposure
is CONDITIONAL ON A CHECK EXISTING over that enum. At the 2026-08-11 sweep no
boundary check existed over any of the four unhandled sites, so there was nothing
incomplete and nothing to repair. This detector's value is the DELTA on a later
run -- new alias tables appearing as the agent kernel introduces typed-proposal
enums (Proposal, AgentDecision, VerifierResult), because that is the moment a
boundary check starts being written against enum members.

AST-structural throughout, so rule 0-NAME does not bite: nothing here matches a
name in source text.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/t034_normalise_into_enum_detector.py
"""
from __future__ import annotations

import ast
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
ENUM_BASES = {"Enum", "StrEnum", "IntEnum", "Flag", "IntFlag"}

# Recorded baseline — the 2026-08-11 sweep, AFTER human classification.
# The detector's job on later runs is to surface what is NOT in here.
BASELINE_ALIAS_TABLES = {
    "ArchitectureMode":  "backend/runtime/architecture_mode.py",   # handled by T-013
    "CandidateStatus":   "backend/brain/tools/model_comparison_reporter_tool.py",
    "ToolDecision":      "backend/brain/tools/tool_decision_reporter_tool.py",
    "EvidenceStatus":    "backend/brain/tools/evidence_ledger_audit_tool.py",
    "RepoAction":        "backend/brain/tools/github_repo_intake_tool.py",
}
BASELINE_CLASSIFIED_NOT_ALIASES = {
    "EvidenceStrength":   "semantic map (TRUST_LEVEL_STRENGTH): domain concepts -> strength",
    "Stage5GateOutcome":  "return-dict literal that merely contains an enum member",
}


def sources() -> dict[str, ast.AST]:
    out = {}
    for p in (REPO / "backend").rglob("*.py"):
        if ".venv" in p.as_posix():
            continue
        try:
            out[p.relative_to(REPO).as_posix()] = ast.parse(
                p.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
    return out


SRC = sources()

# ── enums and their member counts ────────────────────────────────────────────
enums: dict[str, tuple[str, int]] = {}
missing_hooks: list[str] = []
for rel, tree in SRC.items():
    for n in ast.walk(tree):
        if not isinstance(n, ast.ClassDef):
            continue
        if not ({ast.unparse(b).split(".")[-1] for b in n.bases} & ENUM_BASES):
            continue
        members = sum(
            1 for s in n.body
            if isinstance(s, ast.Assign) and isinstance(s.value, ast.Constant)
            for t in s.targets if isinstance(t, ast.Name))
        enums[n.name] = (rel, members)
        for s in n.body:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and s.name == "_missing_":
                missing_hooks.append(f"{rel}:{s.lineno} {n.name}._missing_")

# ── candidate normalisers ────────────────────────────────────────────────────
candidates: list[tuple[str, int, int, str, int, str]] = []
for rel, tree in SRC.items():
    # map each dict node to its enclosing function, so the report can carry the
    # discriminator that separated alias tables from semantic maps by hand:
    # an alias table sits inside a `_safe_*` / `_normalize_*` coercion function
    # that takes a value and returns the enum with a default.
    owner: dict[int, str] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(fn):
                owner.setdefault(id(sub), fn.name)
    for n in ast.walk(tree):
        if not isinstance(n, ast.Dict) or not n.keys:
            continue
        if not all(isinstance(k, ast.Constant) and isinstance(k.value, str)
                   for k in n.keys if k is not None):
            continue
        targets = set()
        for v in n.values:
            head = ast.unparse(v).split(".")[0]
            if head in enums:
                targets.add(head)
            elif isinstance(v, ast.Tuple) and v.elts:
                h2 = ast.unparse(v.elts[0]).split(".")[0]
                if h2 in enums:
                    targets.add(h2)
        if len(targets) != 1:
            continue
        enum_name = targets.pop()
        _, members = enums[enum_name]
        accepted = len(n.keys)
        if accepted > members:
            candidates.append(
                (enum_name, members, accepted, rel, n.lineno,
                 owner.get(id(n), "<module level>")))

# ── unresolvable dynamic lookups — reported, NOT omitted (0al) ───────────────
# "found no matches" must not read as "established there are none".
unresolved: list[str] = []
for rel, tree in SRC.items():
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and ast.unparse(n.func) == "getattr"
                and len(n.args) >= 2 and not isinstance(n.args[1], ast.Constant)):
            unresolved.append(f"{rel}:{n.lineno} {ast.unparse(n)[:70]}")

# ── report ───────────────────────────────────────────────────────────────────
print(f"t034 normalise-into-enum detector")
print(f"  enum classes scanned         : {len(enums)}")
print(f"  _missing_ hooks              : {len(missing_hooks) or 0}"
      f"{'  <- a whole route CLOSED BY EVIDENCE, not by absence of looking' if not missing_hooks else ''}")
for m in missing_hooks:
    print(f"      {m}")
print(f"  candidate normalisers        : {len(candidates)}  (accepted keys > members)")
print()

new = [c for c in candidates if c[0] not in BASELINE_ALIAS_TABLES
       and c[0] not in BASELINE_CLASSIFIED_NOT_ALIASES]
known = [c for c in candidates if c[0] in BASELINE_ALIAS_TABLES]
dismissed = [c for c in candidates if c[0] in BASELINE_CLASSIFIED_NOT_ALIASES]

print("CANDIDATES REQUIRING CLASSIFICATION (new since the 2026-08-11 baseline):")
if not new:
    print("  none")
for name, members, accepted, rel, line, fn in sorted(new):
    print(f"  ** {name}: {members} members -> {accepted} accepted  {rel}:{line}  in {fn}()")
print("     Discriminator: an ALIAS TABLE sits inside a _safe_*/_normalize_* coercion that takes a")
print("     value and returns the enum with a default. A SEMANTIC MAP is a module-level lookup")
print("     keyed on domain concepts. Classify before treating any of these as a finding.")
print()
print(f"KNOWN ALIAS TABLES (baseline, classified by hand): {len(known)}/{len(BASELINE_ALIAS_TABLES)} seen")
for name, members, accepted, rel, line, fn in sorted(known):
    print(f"     {name}: {members} -> {accepted}  {rel}:{line}")
print()
print(f"PREVIOUSLY DISMISSED as not alias tables: {len(dismissed)}")
for name, *_ in sorted(dismissed):
    print(f"     {name}: {BASELINE_CLASSIFIED_NOT_ALIASES[name]}")
print()
print(f"UNRESOLVED — dynamic getattr(obj, <var>), NOT covered by this scan: {len(unresolved)}")
for u in unresolved[:12]:
    print(f"     {u}")
if len(unresolved) > 12:
    print(f"     ... and {len(unresolved) - 12} more")
print()
print("An alias table is NOT itself a defect. The exposure is CONDITIONAL ON A CHECK EXISTING over")
print("that enum. This detector's value is the DELTA when the kernel introduces typed-proposal")
print("enums, because that is when boundary checks start being written against enum members.")
sys.exit(1 if new else 0)
