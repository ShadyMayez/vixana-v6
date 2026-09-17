#!/usr/bin/env python3
"""A1-X — POST-IMPLEMENTATION SUCCESSOR COVERAGE for the invalidated A-1.

⛔ THIS IS COVERAGE, NOT A PRE-COMMITMENT. It was written AFTER the implementation
landed, with the answer in hand. It must never be cited as blind evidence, and its
result must never be combined with the frozen attack's into a single score.

## Why A-1 was INVALIDATED, not superseded

`docs/stage_a/stage_a_downstream_of_pass_attack.py` A-1 hardcoded
`RUN = REPO / ".claude/codex-artifacts/v5_acceptance"` and used that ONE OLD
DIRECTORY as a proxy for "the live acceptance run".

    ⛔ IT WAS WRONG WHEN WRITTEN. No authorised change made its proposition expire —
    a path is not a run. That is INVALIDATED (wrong invariant), not SUPERSEDED
    (a valid snapshot whose scope ended). The distinction is recorded in
    docs/instrument_lifecycle_record.md.

The proxy-vs-reality defect this project has catalogued nine times, committed inside
the instrument written to catch it. The frozen attack is preserved BYTE-FOR-BYTE at
`a705e95`; A-1 stays RED there for ever, which is the honest record.

## What A1-X does differently

The run directory is a REQUIRED EXPLICIT ARGUMENT. It does not scan for "latest", it
does not default to a path, and it refuses to guess. A verifier that chooses its own
subject can choose a subject that passes.

Run:
  python docs/stage_a/stage_a1x_pass_receipt_coverage.py <RUN_DIR>
"""
from __future__ import annotations

import hashlib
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

# ── the subject is supplied, never inferred ──────────────────────────────
if len(sys.argv) != 2:
    print(__doc__)
    print("⛔ REFUSED: exactly one argument required — the run directory to verify.\n"
          "   A1-X does not scan, default, or guess. That is the defect it replaces.",
          file=sys.stderr)
    raise SystemExit(2)

RUN = Path(sys.argv[1]).resolve()
if not RUN.is_dir():
    print(f"⛔ REFUSED: {RUN} is not a directory", file=sys.stderr)
    raise SystemExit(2)

OUTCOME = RUN / "production_run_outcome.json"
RECEIPT = RUN / "confirmation_pass_receipt.json"
MANIFEST = RUN / "benchmark_manifest.json"
TRANSITIONS = RUN / "state_transitions.jsonl"

# ── X-0 CONTROL — the supplied directory is a real completed run ──────────
_outcome = None
if not OUTCOME.exists():
    F("X-0 CONTROL", f"{OUTCOME.name} absent; the supplied directory is not a completed run "
                     f"and every check below would be vacuous")
else:
    _outcome = json.loads(OUTCOME.read_text(encoding="utf-8"))
    P(f"X-0 CONTROL subject supplied explicitly: {RUN}")

# ── X-1 — the run COMPLETED and its verdict is PASS ──────────────────────
#
# ⛔ COMPLETED AND PASS ARE TWO PROPOSITIONS. A truncated run has no failure receipt
# either, so absence-of-failure means nothing without the completion signal. This is
# the near-miss that produced the original Stage A trace.
if _outcome is None:
    NI("X-1 NOT EXERCISED", "no outcome file")
else:
    issues = []
    if _outcome.get("status") != "COMPLETED":
        issues.append(f"status={_outcome.get('status')!r}, not COMPLETED")
    if _outcome.get("passed_line_230") is not True:
        issues.append(f"passed_line_230={_outcome.get('passed_line_230')!r}")
    # the outcome file does NOT itself carry the verdict value; corroborate it from
    # the authority record rather than assuming it.
    verdict = None
    if TRANSITIONS.exists():
        for raw in TRANSITIONS.read_text(encoding="utf-8").splitlines():
            if raw.strip():
                rec = json.loads(raw)
                if rec.get("confirmation_outcome"):
                    verdict = rec["confirmation_outcome"]
    if verdict != "PASS":
        issues.append(f"the run's transition record shows confirmation_outcome={verdict!r}")
    if issues:
        F("X-1 RUN NOT COMPLETED-AND-PASS", " | ".join(issues))
    else:
        P("X-1 the run COMPLETED and its recorded verdict is PASS")

# ── X-2 — a PASS receipt was persisted ───────────────────────────────────
_receipt = None
if not RECEIPT.exists():
    F("X-2 NO PASS RECEIPT",
      f"{RECEIPT.name} absent. This is the whole defect: a non-PASS writes a signed "
      f"confirmation_failure_receipt.json while a PASS wrote only a transition line.")
else:
    _receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    P(f"X-2 a PASS receipt is persisted ({RECEIPT.stat().st_size} bytes)")

# ── X-3 — the receipt's own outcome is PASS ──────────────────────────────
if _receipt is None:
    NI("X-3 NOT EXERCISED", "no receipt")
else:
    outcome_field = (_receipt.get("payload") or {}).get("outcome")
    if outcome_field != "PASS":
        F("X-3 RECEIPT OUTCOME IS NOT PASS", f"payload.outcome={outcome_field!r}")
    else:
        P("X-3 the receipt's payload records outcome=PASS")

# ── X-4 — the detached signature VERIFIES against the custody identity ────
#
# ⛔ A SIGNATURE FIELD IS NOT A VERIFIED SIGNATURE. This reconstructs the SignedPayload
# and calls the production verifier, which checks the payload canonicalises to the
# stored bytes AND that the key id is in the trusted registry — never key material
# carried by the payload itself.
if _receipt is None:
    NI("X-4 NOT EXERCISED", "no receipt")
else:
    try:
        from backend.governance.signer import SignedPayload, verify_payload

        signed = SignedPayload(
            schema_name=_receipt["schema_name"],
            canonical_bytes=_receipt["canonical_bytes"].encode("utf-8"),
            signature=bytes.fromhex(_receipt["signature"]),
            evaluator_key_id=_receipt["evaluator_key_id"],
        )
        result = verify_payload(_receipt["payload"], signed)
        if not result.verified:
            F("X-4 SIGNATURE DOES NOT VERIFY",
              f"reason_code={result.reason_code}; key_id={_receipt['evaluator_key_id'][:24]}...")
        else:
            P(f"X-4 the detached signature VERIFIES against the trusted custody registry "
              f"({result.reason_code}, key {_receipt['evaluator_key_id'][:20]}...)")
    except Exception as exc:  # noqa: BLE001
        F("X-4 VERIFICATION RAISED", f"{type(exc).__name__}: {exc}")

# ── X-5 — the receipt is BOUND to this run's manifest and criterion ───────
#
# ⛔ DERIVED BINDING, NOT A NAME MATCH. receipt.manifest_digest is recomputed here from
# the persisted manifest. Because criterion_ref lives INSIDE the manifest and inside
# its hash, a matching manifest digest binds the receipt to the exact committed floor.
if _receipt is None or not MANIFEST.exists():
    NI("X-5 NOT EXERCISED", "receipt or manifest absent")
else:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    recomputed = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    claimed = (_receipt.get("payload") or {}).get("manifest_digest")
    criterion = (manifest.get("governance_thresholds") or {}).get("criterion_ref")
    issues = []
    if claimed != recomputed:
        issues.append(f"receipt.manifest_digest {str(claimed)[:16]}... != recomputed "
                      f"{recomputed[:16]}... — the receipt is not bound to THIS manifest")
    if not criterion:
        issues.append("the bound manifest carries no criterion_ref, so the receipt is not "
                      "bound to any committed floor")
    if issues:
        F("X-5 RECEIPT NOT BOUND TO THIS RUN", " | ".join(issues))
    else:
        P(f"X-5 receipt.manifest_digest matches the persisted manifest, which carries "
          f"criterion {criterion.get('criterion_id')} at threshold "
          f"{criterion.get('threshold_value')} — receipt bound to run AND floor")

# ── X-6 — terminal evaluation did NOT occur ──────────────────────────────
#
# The whole package declines terminal deliberately. Verified from the authority record,
# not from the runner's own claim about itself.
if not TRANSITIONS.exists():
    F("X-6 NO TRANSITION RECORD", "cannot establish that terminal evaluation was declined")
else:
    states = set()
    for raw in TRANSITIONS.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            rec = json.loads(raw)
            states.update({rec.get("from_state"), rec.get("to_state")})
    if "s_terminal_eval" in states:
        F("X-6 TERMINAL WAS EVALUATED",
          "s_terminal_eval appears in the transition record; the one-shot was spent")
    elif "s_terminal_eligible" not in states:
        F("X-6 ELIGIBILITY NEVER REACHED",
          "s_terminal_eligible absent — a PASS should have reached eligibility even when the "
          "evaluation is declined")
    else:
        P("X-6 s_terminal_eligible reached and s_terminal_eval absent — one-shot NOT spent")

print("=" * 78)
print("A1-X — POST-IMPLEMENTATION SUCCESSOR COVERAGE (successor to the INVALIDATED A-1)")
print(f"  subject: {RUN}")
print("  ⛔ coverage, not pre-commitment. NEVER combine with the frozen attack's score.")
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
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
