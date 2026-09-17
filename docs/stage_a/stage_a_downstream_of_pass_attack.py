#!/usr/bin/env python3
"""STAGE A — what happens downstream of a confirmation PASS? COMMITTED RED.

⛔ TRACED FROM A REAL PASS, NOT FROM THE CODE'S DESCRIPTION OF ITSELF. The subject is
the acceptance run at `dbe036e`, whose persisted evidence lives in
`.claude/codex-artifacts/v5_acceptance/`. Names, comments and log wording are not
treated as proof of wiring anywhere below; every claim is a byte-level call site or
a persisted artifact.

## The asymmetry this exists to catch

A NON-PASS confirmation is cryptographically receipted:

    _confirmation_failure_receipt()  ->  CustodyBoundary.issue_confirmation_receipt()
                                     ->  ConfirmationFailureReceipt.issue()
                                     ->  confirmation_failure_receipt.json  (signed)

A PASS is not. It calls `record_confirmation("PASS")`, which sets an IN-MEMORY
attribute, and `transition(S_TERMINAL_ELIGIBLE)`, which appends one line to
`state_transitions.jsonl`. **The verdict that AUTHORISES terminal access is the one
with no signed evidence.** Failure is receipted; success is a log line.

⛔ `issue_confirmation_receipt(..., outcome="PASS")` EXISTS and is unit-tested at
`tests/backend/test_confirmation_outcomes.py:88`. The pipeline never calls it on the
PASS path. That is the satisfier shape catalogued in
`docs/standing_satisfier_detector.py` — a mechanism whose only invoker is a test.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/stage_a/stage_a_downstream_of_pass_attack.py
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

RUN = REPO / ".claude/codex-artifacts/v5_acceptance"
PIPELINE = REPO / "backend/brain/v5/v5_pipeline.py"
MAIN = REPO / "backend/main.py"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

_pipeline_src = PIPELINE.read_text(encoding="utf-8")
_main_src = MAIN.read_text(encoding="utf-8")

# ── A-0 CONTROL — a real PASS exists to trace ────────────────────────────
transitions = RUN / "state_transitions.jsonl"
_pass_line = None
if not transitions.exists():
    F("A-0 CONTROL", f"no persisted run at {transitions}; there is no PASS to trace and every "
                     f"check below would be vacuous")
else:
    for raw in transitions.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        record = json.loads(raw)
        if record.get("confirmation_outcome") == "PASS":
            _pass_line = record
    if _pass_line is None:
        F("A-0 CONTROL", "the persisted run records no PASS transition")
    else:
        P(f"A-0 CONTROL a real PASS exists to trace "
          f"({_pass_line['from_state']} -> {_pass_line['to_state']})")

# ── A-1 — a PASS is persisted somewhere OTHER than a transition line ─────
#
# ⛔ A state-transition record is a LOG OF A DECISION, not evidence of the decision's
# authority. If the only artifact of a PASS is one field on one jsonl line, then the
# verdict authorising protected access has the same durability and the same
# tamper-resistance as a debug log.
if _pass_line is None:
    NI("A-1 NOT EXERCISED", "no PASS")
else:
    carriers = []
    for artifact in sorted(RUN.glob("*.json")) + sorted(RUN.glob("*.jsonl")):
        if artifact.name == "state_transitions.jsonl":
            continue
        text = artifact.read_text(encoding="utf-8", errors="ignore")
        if re.search(r'"(confirmation_outcome|outcome)"\s*:\s*"PASS"', text):
            carriers.append(artifact.name)
    if not carriers:
        F("A-1 PASS PERSISTED ONLY AS A TRANSITION LINE",
          "no artifact other than state_transitions.jsonl records the PASS verdict. A non-PASS "
          "writes a SIGNED confirmation_failure_receipt.json; a PASS writes one jsonl field. The "
          "outcome that authorises terminal access is the one with no receipt.")
    else:
        P(f"A-1 the PASS verdict is carried by {carriers} as well as the transition log")

# ── A-2 — a PASS issues a custody confirmation receipt ───────────────────
#
# Derived by call site, not by name: find every call to issue_confirmation_receipt in
# the pipeline and ask whether any is reachable when outcome == "PASS".
_tree = ast.parse(_pipeline_src)
_receipt_calls: list[int] = []
for node in ast.walk(_tree):
    if isinstance(node, ast.Call):
        func = node.func
        name = getattr(func, "attr", None) or getattr(func, "id", None)
        if name == "issue_confirmation_receipt":
            _receipt_calls.append(node.lineno)

_enclosing = []
for lineno in _receipt_calls:
    for node in ast.walk(_tree):
        if isinstance(node, ast.FunctionDef) and node.lineno <= lineno <= (node.end_lineno or 0):
            _enclosing.append(node.name)
if not _receipt_calls:
    F("A-2 NO CUSTODY RECEIPT AT ALL", "the pipeline never calls issue_confirmation_receipt")
elif all(fn == "_confirmation_failure_receipt" for fn in _enclosing):
    F("A-2 PASS ISSUES NO CUSTODY RECEIPT",
      f"every issue_confirmation_receipt call (line(s) {_receipt_calls}) is inside "
      f"_confirmation_failure_receipt, which is called ONLY when outcome != 'PASS'. "
      f"⛔ issue_confirmation_receipt(outcome='PASS') EXISTS in custody and is unit-tested at "
      f"tests/backend/test_confirmation_outcomes.py:88 — a mechanism whose only invoker is a "
      f"test. Failure is receipted; success is not.")
else:
    P(f"A-2 a custody confirmation receipt is issued outside the failure path "
      f"(enclosing: {sorted(set(_enclosing))})")

# ── A-3 — the decline path returns a shape the production consumer reads ──
#
# ⛔ THE DECLINE IS MINE AND THIS CHECKS MY OWN WORK. `decline_terminal_audit` returns
# early with a dict that main.py's PASS branch then reads. If the shapes disagree, a
# PASS-but-declined run is recorded as COMPLETED with a zero score.
_pass_branch = "\n".join(_main_src.splitlines()[2082:2112])
_main_reads = sorted(set(re.findall(r'result\.get\("([a-z_]+)"', _pass_branch)))
_decline_keys: set[str] = set()
for node in ast.walk(_tree):
    if isinstance(node, ast.FunctionDef) and node.name == "_confirm_finalist_and_terminal_audit":
        for inner in ast.walk(node):
            if isinstance(inner, ast.Return) and isinstance(inner.value, ast.Dict):
                keys = {k.value for k in inner.value.keys
                        if isinstance(k, ast.Constant) and isinstance(k.value, str)}
                if "terminal_declined" in keys:
                    _decline_keys = keys
if not _decline_keys:
    NI("A-3 NOT EXERCISED", "no decline return dict found")
else:
    missing = [k for k in _main_reads if k not in _decline_keys]
    if missing:
        F("A-3 DECLINE SHAPE IS UNREADABLE BY THE PRODUCTION CONSUMER",
          f"main.py's PASS branch reads {_main_reads}; the decline dict provides "
          f"{sorted(_decline_keys)}; MISSING {missing}. A PASS-but-declined run reaching main.py "
          f"is recorded as status='completed' with best_score=0.0 — a completed run reporting no "
          f"score. The decline is currently only reachable from run_v5_production.py, but "
          f"main.py reads decline_terminal_audit from swarm config, so the path is not closed.")
    else:
        P("A-3 the decline dict satisfies every key the production consumer reads")

# ── A-4 — the decline path has test coverage ─────────────────────────────
_covered = any("decline_terminal_audit" in p.read_text(encoding="utf-8", errors="ignore")
               for p in (REPO / "tests").rglob("*.py"))
if _covered:
    P("A-4 the decline path is exercised by a test")
else:
    F("A-4 DECLINE PATH HAS ZERO TEST COVERAGE",
      "no file under tests/ mentions decline_terminal_audit. It gates access to a one-shot, "
      "non-recoverable protected resource and is verified by exactly one production run.")

# ── A-5 — terminal eligibility is not inferable from a return ────────────
#
# The pipeline comments claim a return is not proof of PASS. Checked as behaviour: the
# terminal gate must read a STORED outcome, not a control-flow position.
_gate = re.search(r'confirmation_outcome[^\n]*!=\s*"PASS"', _pipeline_src)
if _gate is None:
    F("A-5 NO STORED-OUTCOME GATE", "the terminal path does not compare a stored outcome to PASS")
else:
    P("A-5 terminal access is gated on a stored outcome, not on control flow")

print("=" * 78)
print("STAGE A — downstream of a confirmation PASS")
print("  ⛔ traced from the real PASS at dbe036e, not from the code's self-description")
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
