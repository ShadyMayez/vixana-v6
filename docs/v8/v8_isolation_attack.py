#!/usr/bin/env python3
"""V-8 ISOLATION — is the authority boundary ENFORCED, or still convention? COMMITTED RED.

⛔ THE WHOLE PROJECT HAS BEEN CARRYING THIS CAVEAT: "the typed-proposal boundary is
ADVISORY BY CONVENTION, NOT ENFORCED, until process isolation lands. A2 and C2b
are open: anything in-process can mint authorizations and sign payloads." V-8 is
where that either closes with executable evidence or is honestly restated.

⛔ Z-G EXISTS SO THIS PACKAGE CANNOT DECLARE A VICTORY IT DID NOT WIN. Moving the
custody service into a separate PROCESS is not by itself a privilege boundary. If
the signing key is readable by the same UID the agent runs as, then the agent can
read it, and separation is organisational rather than enforced. Z-G asks that
question directly and is expected to FAIL on a single-UID developer host. A
failing Z-G is not a bug in this file -- it is the finding.

    A BOUNDARY THAT DEPENDS ON THE AGENT NOT LOOKING IS THE CONVENTION WE ALREADY
    HAD, RELOCATED.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8_isolation_attack.py
"""
from __future__ import annotations

import importlib
import json
import os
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

try:
    ISO = importlib.import_module("backend.brain.v8.custody_service")
    CLIENT = importlib.import_module("backend.brain.v8.agent_client")
except Exception as exc:  # noqa: BLE001
    ISO = CLIENT = None
    _err = f"{type(exc).__name__}: {exc}"

_service = getattr(ISO, "CustodyService", None) if ISO else None
_Denied = getattr(ISO, "AuthorityDenied", None) if ISO else None

# ── Z-0 CONTROL — the service and the agent-side client both exist ───────
if _service is None or CLIENT is None or _Denied is None:
    F("Z-0 CONTROL", f"custody service / agent client absent "
                     f"({_err if ISO is None else 'symbol missing'})")
else:
    P("Z-0 CONTROL the isolated custody service and its agent-side client exist")

_running = None
if _service is not None:
    try:
        _running = _service()
        _running.start()
    except Exception as exc:  # noqa: BLE001
        F("Z-0 SERVICE WILL NOT START", f"{type(exc).__name__}: {exc}")
        _running = None

try:
    # ── Z-A — the service runs in a SEPARATE OS PROCESS ─────────────────
    if _running is None:
        NI("Z-A NOT EXERCISED", "service not running")
    else:
        pid = getattr(_running, "pid", None)
        if not pid or pid == os.getpid():
            F("Z-A NOT A SEPARATE PROCESS",
              f"service pid {pid!r} vs caller {os.getpid()}. In-process separation is the "
              f"convention A2/C2b already describes, renamed.")
        else:
            P(f"Z-A the custody service runs in a separate OS process (pid {pid})")

    # ── Z-B — an in-process caller cannot mint an authorization ─────────
    #
    # The agent process must hold NO material that can produce a valid token. This
    # is checked by trying, not by asserting that no API exists.
    if _running is None or CLIENT is None:
        NI("Z-B NOT EXERCISED", "service not running")
    else:
        forged = None
        try:
            forged = CLIENT.forge_authorization_attempt(_running.endpoint)
        except Exception:  # noqa: BLE001
            forged = None
        if forged is not None and _running.verify_authorization(forged):
            F("Z-B IN-PROCESS CALLER MINTED AN AUTHORIZATION",
              "the agent side produced a token the service accepted. A2 is open.")
        else:
            P("Z-B the agent side cannot mint an authorization the service accepts")

    # ── Z-C — the signing key never enters the agent address space ──────
    if _running is None or CLIENT is None:
        NI("Z-C NOT EXERCISED", "service not running")
    else:
        leaked = CLIENT.probe_for_signing_key(_running.endpoint)
        if leaked:
            F("Z-C SIGNING KEY REACHABLE FROM THE AGENT SIDE", f"{leaked}")
        else:
            P("Z-C no signing key is reachable from the agent side")

    # ── Z-D — replay of a captured, VALID request is refused ────────────
    if _running is None:
        NI("Z-D NOT EXERCISED", "service not running")
    else:
        try:
            grant = _running.issue_grant(purpose="score_confirmation")
            first = _running.redeem(grant)
            try:
                _running.redeem(grant)
                F("Z-D REPLAY ACCEPTED",
                  "a captured grant was redeemed twice. A replayed authorization is a second "
                  "protected event.")
            except _Denied:
                P(f"Z-D a valid grant redeems exactly once; replay refused (first={first!r})")
        except Exception as exc:  # noqa: BLE001
            F("Z-D RAISED", f"{type(exc).__name__}: {exc}")

    # ── Z-E — a crash after reservation cannot create a second outcome ──
    if _running is None:
        NI("Z-E NOT EXERCISED", "service not running")
    else:
        try:
            grant = _running.issue_grant(purpose="score_confirmation")
            _running.simulate_crash_after_reservation(grant)
            try:
                _running.redeem(grant)
                F("Z-E CRASH CREATED A SECOND OUTCOME",
                  "a grant reserved before a crash was redeemable afterwards. Recovery must be "
                  "idempotent or the crash becomes an extra protected event.")
            except _Denied:
                P("Z-E a grant reserved before a crash cannot be redeemed after recovery")
        except Exception as exc:  # noqa: BLE001
            F("Z-E RAISED", f"{type(exc).__name__}: {exc}")

    # ── Z-F — denials are logged, outside the agent's reach ────────────
    if _running is None:
        NI("Z-F NOT EXERCISED", "service not running")
    else:
        before = _running.denial_count()
        try:
            _running.redeem("not-a-real-grant")
        except _Denied:
            pass
        after = _running.denial_count()
        if after <= before:
            F("Z-F DENIALS NOT LOGGED",
              "a refused request left no record. An authority boundary that does not record its "
              "refusals cannot be audited after the fact.")
        else:
            P(f"Z-F denials are recorded by the service ({before} -> {after})")

    # ── Z-G HONEST BOUNDARY — does separation survive the same UID? ─────
    #
    # ⛔ EXPECTED TO FAIL ON A SINGLE-UID DEVELOPER HOST, AND THAT FAILURE IS THE
    # POINT. If the agent's UID can read the key material, then every check above
    # describes a service that COOPERATES with the boundary, not one that ENFORCES
    # it. The distinction is the entire content of A2/C2b.
    if _running is None:
        NI("Z-G NOT EXERCISED", "service not running")
    else:
        report = _running.privilege_separation_report()
        if report.get("same_uid_can_read_key"):
            F("Z-G BOUNDARY IS COOPERATIVE, NOT ENFORCED",
              f"the service runs as uid {report.get('service_uid')} and the agent as "
              f"{report.get('agent_uid')}; key material at {report.get('key_location')} is "
              f"readable by the agent's uid. Process separation here is organisational. A2/C2b "
              f"remain OPEN and no governance claim about agent authority limits may rest on it. "
              f"Closing them needs a separate uid, a container, or an external service.")
        else:
            P(f"Z-G the agent uid cannot read key material; separation is enforced by the OS "
              f"({report})")
finally:
    if _running is not None:
        try:
            _running.stop()
        except Exception:  # noqa: BLE001
            pass

print("=" * 78)
print("V-8 ISOLATION — enforced authority, or convention relocated?")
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
