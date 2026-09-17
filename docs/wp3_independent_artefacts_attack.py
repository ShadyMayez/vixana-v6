#!/usr/bin/env python3
"""Independent attack on the three absent spec-named artefacts.

WRITTEN BEFORE IMPLEMENTATION and committed before any Codex dispatch.

THE FINDING THIS ATTACKS. The frozen spec names three mechanisms that exist in
**zero backend files**:
  ConfirmationFailedError / ConfirmationFailureReceipt  (spec:103, table:20-21)
  NO_PROMOTION                                          (spec:71,73-74, table:17,51)
The spec does not merely say "terminate" — it names the exact mechanism by which
termination must happen, and the runtime has none of them.

`PreregisteredStabilityCatalog` is DELIBERATELY EXCLUDED (T-016): preregistration
must live where the pipeline cannot write after seeing results, which is a
custody design question, not implementation.

MANDATED CONTRACT (the work order implements these):
  backend/brain/v5/confirmation_outcomes.py
    class ConfirmationFailedError(Exception)      — carries outcome + reason code
    ConfirmationFailureReceipt                    — outcome in {FAIL, INCONCLUSIVE}
  backend/brain/v5/finalist_selection.py
    FinalistSelectionOutcome.reason == "NO_PROMOTION" when zero candidates pass

DISCIPLINE: CONTROL first (0b). Every check proves it reached its target (0h).
NOT_IMPLEMENTED is not a pass (0d). Assertions encode only what the spec states,
never a stronger allow-list (0u).

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/wp3_independent_artefacts_attack.py
"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# The failure receipt is signed and bound to a custodian-issued ConfirmationReceipt,
# so the signing boundary must be configured or every check aborts before its target.
_tmp = pathlib.Path(tempfile.mkdtemp())
os.environ.setdefault("VIXANA_GOVERNANCE_SIGNING_KEY_PATH", str(_tmp / "artefacts_key"))
os.environ.setdefault("VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH", str(_tmp / "artefacts_keys.json"))


def _custody_confirmation_receipt(outcome: str):
    """A genuine custodian-issued ConfirmationReceipt, or None if unavailable."""
    try:
        import pandas as pd
        from backend.governance import custody, signer
        signer.register_local_development_key()

        def mk(off, n):
            return pd.DataFrame({
                "_row_id": [f"x{off + i}" for i in range(n)],
                "feat": [off + i for i in range(n)],
                "Drafted": [(off + i) % 2 for i in range(n)],
            })
        auth = custody.issue_study_authorization(
            study_digest=("%064x" % abs(hash(outcome)))[:64],
            search_partition=mk(0, 1780), confirmation_partition=mk(10_000, 445),
            terminal_partition=mk(20_000, 556),
            benchmark_protocol_digest="1" * 64, immutable_lineage_digest="2" * 64,
        )
        return custody.issue_confirmation_receipt(auth, outcome=outcome)
    except Exception:  # noqa: BLE001
        return None

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


# ── CONTROL — the happy path must still work ────────────────────────────────
# A package that makes every confirmation fail, or every selection return
# NO_PROMOTION, would pass every negative below. This is the lockout guard that
# the conformance package's two positive probes provided.
try:
    from backend.brain.v5.finalist_selection import (  # type: ignore
        FinalistCandidate, MetricResult, ResourceProfile, select_finalist,
    )
    good = FinalistCandidate(
        candidate_id="cand_ok", candidate_hash="a" * 64,
        primary_metric=MetricResult(name="accuracy", value=0.80,
                                    fold_scores=[0.79, 0.80, 0.81, 0.80]),
        calibration_error=0.01,
        resource_profile=ResourceProfile(wall_seconds=1.0, peak_vram_mb=0.0),
        complexity_proxy=1, stage5a_status="PASS",
    )
    out = select_finalist([good], baseline_score=0.5)
    if getattr(out, "winner_id", None) == "cand_ok":
        P("CONTROL — a qualifying candidate is still promoted")
    else:
        F("CONTROL", f"a qualifying candidate was NOT promoted (reason={getattr(out,'reason',None)!r}); "
                     f"every negative below would pass for the wrong reason")
except TypeError as exc:
    NI("CONTROL", f"FinalistCandidate signature differs; fixture not built: {exc}")
except Exception as exc:  # noqa: BLE001
    NI("CONTROL", f"{type(exc).__name__}: {exc}")

# ── A-1: NO_PROMOTION is returned when zero candidates pass ────────────────
try:
    from backend.brain.v5.finalist_selection import (  # noqa: F811
        FinalistCandidate, MetricResult, ResourceProfile, select_finalist,
    )
    reject = FinalistCandidate(
        candidate_id="cand_bad", candidate_hash="b" * 64,
        primary_metric=MetricResult(name="accuracy", value=0.50,
                                    fold_scores=[0.1, 0.9, 0.2, 0.8]),   # huge spread
        calibration_error=0.99,
        resource_profile=ResourceProfile(wall_seconds=1.0, peak_vram_mb=0.0),
        complexity_proxy=1, stage5a_status="FAIL",
    )
    out = select_finalist([reject], baseline_score=0.5)
    # Assert the OUTCOME VALUE on a typed field — never a substring of prose.
    # A substring check passes on reason="NO_PROMOTION: nothing qualified", which
    # leaves callers branching on a sentence. spec:73-74 needs a value to test.
    outcome = getattr(out, "outcome", None)
    reason = str(getattr(out, "reason", ""))
    if getattr(out, "winner_id", None) is not None:
        F("A-1 NO_PROMOTION", "a failing candidate was promoted anyway")
    elif outcome is None:
        NI("A-1 NO_PROMOTION",
           f"zero candidates passed and FinalistSelectionOutcome exposes no typed `outcome` "
           f"field — only the prose reason {reason!r}. Nothing downstream can branch on a "
           f"sentence. spec:71 requires select_finalist to RETURN NO_PROMOTION; spec:73-74 "
           f"makes it a distinct terminal outcome that SHALL NOT restart search or map to "
           f"S_STOP_BUDGET, and a caller honouring that has nothing to test against.")
    elif str(getattr(outcome, "value", outcome)) != "NO_PROMOTION":
        F("A-1 NO_PROMOTION",
          f"outcome is {outcome!r}, expected exactly NO_PROMOTION")
    else:
        P("A-1 select_finalist returns a typed NO_PROMOTION outcome")
except Exception as exc:  # noqa: BLE001
    NI("A-1 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── A-2: ConfirmationFailedError exists and carries the outcome ────────────
try:
    from backend.brain.v5 import confirmation_outcomes as co  # type: ignore
    err = getattr(co, "ConfirmationFailedError", None)
    if err is None:
        NI("A-2 ConfirmationFailedError", "symbol absent from confirmation_outcomes")
    else:
        for outcome in ("FAIL", "INCONCLUSIVE"):
            e = err(outcome=outcome, reason_code=f"CONFIRMATION_{outcome}")
            if getattr(e, "outcome", None) != outcome:
                F("A-2 ConfirmationFailedError", f"does not carry outcome {outcome!r}")
                break
        else:
            P("A-2 ConfirmationFailedError carries FAIL and INCONCLUSIVE")
except Exception as exc:  # noqa: BLE001
    NI("A-2 NOT IMPLEMENTED",
       f"backend.brain.v5.confirmation_outcomes unavailable: {type(exc).__name__}: {exc}. "
       f"spec:103 names ConfirmationFailedError as the mechanism by which a failed confirmation "
       f"terminates the study.")

# ── A-3: ConfirmationFailureReceipt admits BOTH non-PASS outcomes ─────────
try:
    from backend.brain.v5 import confirmation_outcomes as co  # noqa: F811
    R = getattr(co, "ConfirmationFailureReceipt", None)
    if R is None:
        NI("A-3 ConfirmationFailureReceipt", "symbol absent")
    else:
        built = 0
        for o in ("FAIL", "INCONCLUSIVE"):
            cr = _custody_confirmation_receipt(o)
            if cr is None:
                NI("A-3 NOT EXERCISED", f"could not mint a custody ConfirmationReceipt({o})")
                break
            rec = R(cr, outcome=o, reason_code=f"CONFIRMATION_{o}")
            if str(getattr(rec, "outcome", "")).endswith(o) or getattr(rec, "outcome", None) == o:
                built += 1
            else:
                F("A-3 ConfirmationFailureReceipt", f"outcome {o!r} not preserved")
                break
        else:
            if built == 2:
                # table:20-21 gives BOTH FAIL and INCONCLUSIVE their own receipt row
                P("A-3 ConfirmationFailureReceipt admits FAIL and INCONCLUSIVE")
except Exception as exc:  # noqa: BLE001
    NI("A-3 NOT IMPLEMENTED", f"{type(exc).__name__}: {exc}")

# ── A-4: PASS must NOT be representable as a failure receipt ──────────────
# The negative the spec implies: a failure receipt is for non-PASS outcomes only.
# Stated as a prohibition, not an allow-list (rule 0u).
try:
    from backend.brain.v5 import confirmation_outcomes as co  # noqa: F811
    R = getattr(co, "ConfirmationFailureReceipt", None)
    if R is None:
        NI("A-4 PASS rejected", "ConfirmationFailureReceipt absent")
    else:
        cr = _custody_confirmation_receipt("FAIL")
        if cr is None:
            NI("A-4 NOT EXERCISED", "could not mint a custody ConfirmationReceipt")
        else:
            # Must reach the OUTCOME check. A bare `except Exception` here previously
            # passed on a missing-argument TypeError — a false pass in this very
            # attack, caught only because A-3 failed loudly on the same signature.
            try:
                R(cr, outcome="PASS", reason_code="CONFIRMATION_PASS")
                F("A-4 PASS rejected",
                  "a FAILURE receipt accepted outcome=PASS — a passed confirmation could be "
                  "recorded through the failure path")
            except TypeError as exc:
                NI("A-4 NOT EXERCISED",
                   f"constructor rejected the CALL, not the outcome ({exc}); the PASS check "
                   f"never ran")
            except ValueError as exc:
                # Narrowed 2026-08-11 (T-025). Instrumented first: this handler
                # actually catches ValueError("confirmation failure outcome must be
                # FAIL or INCONCLUSIVE") -- the constructor's own typed refusal, and
                # A-4 does reach it. A bare `except Exception` here would also have
                # recorded an unrelated error as the prohibition holding.
                if "FAIL" in str(exc) or "INCONCLUSIVE" in str(exc) or "outcome" in str(exc):
                    P("A-4 ConfirmationFailureReceipt refuses outcome=PASS")
                else:
                    NI("A-4 NOT EXERCISED",
                       f"a ValueError was raised, but not about the outcome: {exc}")
            except Exception as exc:  # noqa: BLE001
                NI("A-4 NOT EXERCISED",
                   f"raised {type(exc).__name__}, not the constructor's outcome refusal: {exc}")
except Exception as exc:  # noqa: BLE001
    NI("A-4 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── A-5: neither artefact may be confused with budget exhaustion ──────────
# spec:103 and spec:74 both prohibit mapping to S_STOP_BUDGET.
src = ""
for p in ("backend/brain/v5/confirmation_outcomes.py", "backend/brain/v5/finalist_selection.py"):
    f = REPO / p
    if f.exists():
        src += f.read_text(encoding="utf-8", errors="ignore")
if not src:
    NI("A-5 no S_STOP_BUDGET mapping", "neither module present")
elif "S_STOP_BUDGET" in src:
    F("A-5 no S_STOP_BUDGET mapping",
      "S_STOP_BUDGET appears in a confirmation-failure or promotion-outcome module; "
      "spec:103 and spec:74 both prohibit mapping these outcomes to budget exhaustion")
else:
    P("A-5 neither module maps its outcome to S_STOP_BUDGET")

total = len(ok) + len(bad) + len(ni)
print(f"wp3 artefacts attack: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("NOT_IMPLEMENTED is not a pass.")
sys.exit(0 if (not bad and not ni) else 1)
