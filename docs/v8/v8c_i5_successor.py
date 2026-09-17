#!/usr/bin/env python3
"""I-5X — SUCCESSOR for the INVALIDATED I-5 verb-derivation clause.

⛔ COVERAGE, NOT A PRE-COMMITMENT. Written after the grammar landed. Never combine its
result with the frozen V-8c attack's score.

## ⛔ I-5's derivation was INVALIDATED — wrong when written, not overtaken

I-5 derives the verb set by walking `custody_service.py` for an `ast.Compare` whose
left side is an `ast.Subscript` and whose comparator is a string constant — i.e.
`request["action"] == "issue_grant"`.

    NO VERSION OF THAT FILE HAS EVER USED THAT SHAPE.

The original dispatched on `op = request.get("op")` then `if op == "issue"` — left is a
Name, not a Subscript. So the derivation returned empty and I-5 reported
NO CLOSED VERB SET. It happened to be the right verdict, for a reason that had nothing
to do with the code: the check could not have found a verb set in ANY input.

    ⛔ THAT IS INVALIDATED, NOT SUPERSEDED. Compare M-7, which was CORRECT when written
    and was overtaken by an authorised API removal. I-5's derivation was broken the
    moment I wrote it, and it produced a red that looked like a finding. A check that
    cannot pass is as useless as one that cannot fail — it just fails safe, so nobody
    looks.

This is the second instrument defect I have produced in this work — the first was the
bare-name closure in `v8_mint_surface_recon.py` that matched every `.walk()` in the
repo. Both were proxies for a call graph. Recorded rather than quietly repaired.

⛔ THE FROZEN ATTACK IS NOT EDITED. I-5 stays red there. The substance it was meant to
check is verified here and by `tests/backend/test_custody_protocol.py` (38 tests).

## What this actually checks

The grammar now lives in `backend/governance/custody_protocol.py` as a closed frozenset,
imported by both the service and the client — one implementation, not two. This reads
that module directly and then exercises the LIVE SOCKET, because a grammar that is
narrow in source and permissive on the wire is not narrow.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8c_i5_successor.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

failures: list[str] = []
passes: list[str] = []

from backend.governance import custody_protocol as P  # noqa: E402

# ── the action set is CLOSED and contains no reader ──────────────────────
# ⛔ MODULE CONSTANTS ARE RESOLVED BEFORE THE SET IS READ. My first draft of this
# successor collected only string LITERALS inside the ACTIONS assignment and found
# none, because ACTIONS is built from named constants — the third proxy-for-reality
# defect in this work, after the bare-name closure in v8_mint_surface_recon.py and
# I-5's own verb derivation. A derivation that cannot follow a name is not derivation.
source = ast.parse((REPO / "backend/governance/custody_protocol.py").read_text("utf-8"))
constants: dict[str, str] = {}
for node in source.body:
    if (isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)):
        constants[node.targets[0].id] = node.value.value

declared: set[str] = set()
for node in ast.walk(source):
    if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "ACTIONS" for t in node.targets):
        for inner in ast.walk(node.value):
            if isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                declared.add(inner.value)
            elif isinstance(inner, ast.Name) and inner.id in constants:
                declared.add(constants[inner.id])
if not declared:
    failures.append("ACTIONS could not be derived from the module source; an "
                    "underivable grammar is UNRESOLVED, not narrow")
elif declared != set(P.ACTIONS):
    failures.append(f"declared {sorted(declared)} != runtime {sorted(P.ACTIONS)}")
elif any("key" in action for action in declared):
    failures.append(f"an action names key material: {sorted(declared)}")
else:
    passes.append(f"closed action set of {len(declared)}, no reader: {sorted(declared)}")

# ── no request field names a location or carries code ────────────────────
fields = set()
for expected in P._FIELDS.values():
    fields |= set(expected)
forbidden = {f for f in fields if any(t in f for t in
             ("path", "file", "dir", "socket", "code", "cmd", "command", "module",
              "script", "eval", "exec", "import"))}
if forbidden:
    failures.append(f"request fields name locations or code: {sorted(forbidden)}")
else:
    passes.append(f"no request field names a location or code (fields: {sorted(fields)})")

# ── the LIVE SOCKET refuses what the grammar refuses ─────────────────────
#
# ⛔ SOURCE NARROWNESS IS NOT WIRE NARROWNESS. This is the half a static check cannot do.
from backend.brain.v8.custody_service import CustodyService  # noqa: E402

service = CustodyService().start()
try:
    grant = service.issue_grant(purpose="score_confirmation")
    if not grant.get("signature"):
        failures.append("the allowed typed operation did not return a signed grant; "
                        "every refusal below would be vacuous")
    else:
        passes.append("the allowed typed operation succeeds over the socket")

    hostile = [
        ({"action": "read_key"}, P.REASON_ACTION_UNKNOWN, "read_key"),
        ({"action": "stop"}, P.REASON_ACTION_UNKNOWN, "shutdown kill-switch"),
        ({"action": "issue_grant", "purpose": "score_confirmation",
          "key_path": "/var/lib/vixana-custody/signing.key"},
         P.REASON_FIELD_UNKNOWN, "smuggled key location"),
        ({"action": "issue_grant", "purpose": "../../etc/passwd"},
         P.REASON_PURPOSE_UNKNOWN, "path as purpose"),
        ({"action": "denial_count", "code": "__import__('os').system('id')"},
         P.REASON_FIELD_UNKNOWN, "executable payload"),
        ({"action": "denial_count", "extra": 1}, P.REASON_FIELD_UNKNOWN, "extra field"),
    ]
    for request, expected_code, label in hostile:
        reply = service._call(**request)
        if reply.get("ok"):
            failures.append(f"the socket ACCEPTED a hostile request ({label})")
        elif reply.get("reason_code") != expected_code:
            failures.append(f"{label}: refused with {reply.get('reason_code')!r}, "
                            f"expected {expected_code!r} — refusing for the wrong "
                            f"reason is how a boundary drifts into refusing everything")
        elif set(reply) != {"ok", "reason_code"}:
            failures.append(f"{label}: the refusal carries {sorted(reply)}; a peer must "
                            f"learn nothing but the code")
    if not failures:
        passes.append(f"the live socket refused {len(hostile)} hostile requests, each "
                      f"with its expected reason code and no extra detail")
finally:
    service.stop()

print("=" * 78)
print("I-5X — SUCCESSOR for the INVALIDATED I-5 verb-derivation clause")
print("  ⛔ coverage, not pre-commitment. NEVER combine with the frozen attack's score.")
print("  ⛔ I-5's derivation was WRONG WHEN WRITTEN: it looked for a syntactic shape no")
print("     version of custody_service.py has ever used. Its red was right by accident.")
print("=" * 78)
for line in passes:
    print(f"  [passed] {line}")
for line in failures:
    print(f"  [FAILED] {line}")
print("-" * 78)
print(f"  {len(passes)} passed, {len(failures)} failed")
if not failures:
    print("  The IPC grammar is closed and typed IN SOURCE AND ON THE WIRE.")
    print("  ⛔ This does NOT close M-5/M-6/M-7. No host change has been made.")
print("=" * 78)
sys.exit(1 if failures else 0)
