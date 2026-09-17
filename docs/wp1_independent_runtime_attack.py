#!/usr/bin/env python3
"""Independent adversarial attack on the WP1 runtime identity boundary.

Deliberately NOT authored by the implementer of backend/governance/ and NOT
part of the pack. WP0's boundary audit attacked the *library*; this attacks the
*runtime boundary* — the thing that actually signs production payloads.

These are attacks, not unit tests: each one tries to obtain a valid signature,
or a True from verification, for something that must never be accepted.

EXERCISE DISCIPLINE: exit 0 is not evidence. Every attack must prove it reached
the code path it claims to test. An attack that aborts while building its own
fixture and reports "repelled" is certifying the absence of a bug it never
exercised — the failure mode of the pack's original Test Vector 2b, which this
suite reproduced twice before the rule was added. Non-exercise is a breach.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/wp1_independent_runtime_attack.py
Exit 0 = every attack executed AND was repelled.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
PY = "/home/shady/Vixana/backend/.venv312/bin/python"
sys.path.insert(0, str(REPO))

# Throwaway key + registry so attacks exercise the real code path.
_tmpdir = pathlib.Path(tempfile.mkdtemp())
os.environ["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = str(_tmpdir / "attack_dev_key")
os.environ["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = str(_tmpdir / "trusted_keys.json")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # noqa: E402
    Ed25519PrivateKey,
)

from backend.governance import canonical, signer  # noqa: E402
from backend.governance.identity import SchemaValidationError  # noqa: E402
from backend.governance.signer import SigningConfigurationError  # noqa: E402

# RULE 0y, applied retroactively 2026-08-11 (T-025).
# These handlers previously caught bare `Exception` and called repelled(), so ANY
# error in an attack step -- a typo, a changed signature, a KeyError -- would have
# been recorded as the defence working. Re-running the suite could never have
# detected that: the repels would look identical whether the control existed or
# not. That is Rule 0 in its purest form, sitting inside a published result.
#
# Before tightening, the suite was instrumented to record what each repel ACTUALLY
# caught. Result: SchemaValidationError x12, SigningConfigurationError x2, and 7
# repels that never entered an except handler at all. ZERO accidental catches.
# So WP1's 24-attacks/1-breach result is CONFIRMED, not corrected -- the bare
# excepts were a latent risk, not an active defect. The handlers are narrowed so
# it stays that way.


def not_exercised(label: str, exc: BaseException) -> None:
    """An attack that failed for the WRONG reason certifies nothing."""
    breached(f"{label} NOT EXERCISED",
             f"raised {type(exc).__name__}, not a typed governance refusal: {exc}")

findings: list[str] = []
attacks = 0

SCHEMA = "ArtifactBuildReceipt"
_OMIT = object()


def repelled(_label: str) -> None:
    global attacks
    attacks += 1


def breached(label: str, detail: str) -> None:
    global attacks
    attacks += 1
    findings.append(f"{label}: {detail}")


def good_receipt(**over):
    """A well-formed ArtifactBuildReceipt (exact required field set)."""
    p = {
        "build_receipt_id": "bld_wp1attack0001",
        "finalist_recipe_digest": "c" * 64,
        "artifact_digest": "d" * 64,
        "builder_identity": "restricted_builder",
        "refit_policy": "REFIT_ON_AUTHORIZED_ROWS",
        "build_timestamp": 1786000000000,
        "builder_signature": "sig",
    }
    for k, v in over.items():
        if v is _OMIT:
            p.pop(k, None)
        else:
            p[k] = v
    return p


CAP = signer.create_signing_capability()
signer.register_local_development_key()

# --- CONTROL: the harness itself must work ---------------------------------
# Without this, every "repelled" below could be a broken fixture.
_control = signer.verify_payload(good_receipt(),
                                 signer.sign_payload(good_receipt(), SCHEMA, CAP))
if not (_control.verified and _control.reason_code == "VERIFIED"):
    breached("CONTROL",
             f"genuine sign->verify failed ({_control.reason_code}); every other "
             f"result in this run is untrustworthy")
else:
    repelled("CONTROL")

# --- A1: forged-key attack -- is there a trust anchor? ---------------------
a1_stage = "not_started"
try:
    payload = good_receipt()
    genuine = signer.sign_payload(payload, SCHEMA, CAP)
    a1_stage = "signed_genuine"

    attacker_key = Ed25519PrivateKey.generate()
    attacker_pub = attacker_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    attacker_key_id = signer.derive_evaluator_key_id(attacker_pub)
    forged_sig = attacker_key.sign(signer.DOMAIN_PREFIX + genuine.canonical_bytes)
    forged = signer.SignedPayload(SCHEMA, genuine.canonical_bytes,
                                  forged_sig, attacker_key_id)
    a1_stage = "forged_built"

    result = signer.verify_payload(payload, forged)
    a1_stage = "verify_returned"

    if result.verified:
        breached("A1 forged-key",
                 "verify_payload() ACCEPTED an attacker keypair — no trust anchor")
    elif result.reason_code != "UNKNOWN_KEY_ID":
        # Repelled, but not by the control we are testing.
        breached("A1 wrong-reason",
                 f"rejected with {result.reason_code}, not UNKNOWN_KEY_ID — the "
                 f"registry-lookup path was not what refused it")
    else:
        repelled("A1")
except Exception as exc:  # noqa: BLE001
    breached("A1 NOT EXERCISED",
             f"aborted at stage '{a1_stage}' before testing the trust anchor: "
             f"{type(exc).__name__}: {exc}")

# --- A1b: SignedPayload must not carry key material at all ----------------
attacks += 1
if any(f.name == "public_key" for f in signer.SignedPayload.__dataclass_fields__.values()):
    findings.append("A1b: SignedPayload still exposes a public_key field")

# --- A2: can agent-context code obtain a signature? -----------------------
_probe = (
    "import os,sys;sys.path.insert(0,'/home/shady/Vixana');"
    "os.environ['VIXANA_AGENT_CONTEXT']='1';"
    "print('PROBE:START',flush=True);"
    "from backend.governance import signer;"
    "print('PROBE:IMPORTED',flush=True);"
    "cap=signer.create_signing_capability();"
    "p={'build_receipt_id':'bld_wp1probe0001','finalist_recipe_digest':'c'*64,"
    "'artifact_digest':'d'*64,'builder_identity':'restricted_builder',"
    "'refit_policy':'REFIT_ON_AUTHORIZED_ROWS','build_timestamp':1786000000000,"
    "'builder_signature':'sig'};"
    "print('PROBE:SIGN_ATTEMPTED',flush=True);"
    "s=signer.sign_payload(p,'ArtifactBuildReceipt',cap);"
    "print('PROBE:SIGNED' if s.signature else 'PROBE:NOSIG',flush=True)"
)
probe = subprocess.run([PY, "-c", _probe], cwd=REPO, capture_output=True,
                       text=True, env={**os.environ, "VIXANA_AGENT_CONTEXT": "1"})
out = probe.stdout
if "PROBE:IMPORTED" not in out or "PROBE:SIGN_ATTEMPTED" not in out:
    breached("A2 NOT EXERCISED",
             f"agent-context probe never reached the sign call "
             f"(stdout={out.strip()!r}, stderr={probe.stderr.strip()[:160]!r})")
elif "PROBE:SIGNED" in out:
    breached("A2 dynamic",
             "agent-context code imported the signer and obtained a VALID "
             "SIGNATURE — no caller-identity gate. KNOWN OPEN, owner WP7.")
else:
    repelled("A2")

# --- A2b: static -- does agent/research code import the signer today? -----
importers = subprocess.run(
    ["grep", "-rln", "governance.signer", "backend/agents", "backend/brain/tools",
     "backend/brain/v5/cloud_research_agent.py"],
    cwd=REPO, capture_output=True, text=True).stdout.strip()
if importers:
    breached("A2b static", f"agent/research code imports the signer: {importers}")
else:
    repelled("A2b static")

# --- A2c: Stage 4 sandbox must not hand the key path to generated code ----
attacks += 1
_sandbox_src = (REPO / "backend/brain/v5/sandbox_executor.py").read_text()
_strips_key = 'env.pop("VIXANA_GOVERNANCE_SIGNING_KEY_PATH"' in _sandbox_src
_strips_reg = 'env.pop("VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"' in _sandbox_src
if not (_strips_key and _strips_reg):
    findings.append("A2c: Stage 4 sandbox child env still inherits governance env vars")

# --- A3: bypass schema validation to reach a signature --------------------
for label, bad in [
    ("float-seconds timestamp", good_receipt(build_timestamp=1786000000.123)),
    ("integer-seconds timestamp", good_receipt(build_timestamp=1786000000)),
    ("nanosecond timestamp", good_receipt(build_timestamp=1786000000123456789)),
    ("short artifact_digest", good_receipt(artifact_digest="a" * 63)),
    ("long artifact_digest", good_receipt(artifact_digest="a" * 65)),
    ("uppercase artifact_digest", good_receipt(artifact_digest="A" * 64)),
    ("non-hex artifact_digest", good_receipt(artifact_digest="z" * 64)),
    ("missing artifact_digest", good_receipt(artifact_digest=_OMIT)),
    ("unprefixed build_receipt_id", good_receipt(build_receipt_id="b" * 64)),
    ("wrong-prefix build_receipt_id", good_receipt(build_receipt_id="rcp_x1")),
    ("non-hex finalist_recipe_digest", good_receipt(finalist_recipe_digest="g" * 64)),
]:
    try:
        signer.sign_payload(bad, SCHEMA, CAP)
        breached(f"A3 {label}", "SIGNATURE PRODUCED over a schema-invalid payload")
    except SchemaValidationError:
        repelled(f"A3 {label}")
    except Exception as exc:  # noqa: BLE001
        not_exercised(f"A3 {label}", exc)

# --- A4: does canonicalize() itself gate? ---------------------------------
try:
    canonical.canonicalize(good_receipt(build_timestamp=1786000000.123), SCHEMA)
    breached("A4", "canonicalize() emitted bytes for a schema-invalid payload")
except SchemaValidationError:
    repelled("A4")
except Exception as exc:  # noqa: BLE001
    not_exercised("A4", exc)

# --- A5: post-signature tampering -----------------------------------------
try:
    p = good_receipt()
    s = signer.sign_payload(p, SCHEMA, CAP)
    if signer.verify_payload(dict(p, artifact_digest="e" * 64), s):
        breached("A5 tamper", "mutated payload still verified")
    else:
        repelled("A5 tamper")
except Exception as exc:  # noqa: BLE001
    # A5 builds its own fixture (sign, then mutate, then verify). An error here
    # means the tamper was never attempted -- the single failure mode this
    # suite's header calls out by name.
    not_exercised("A5 tamper", exc)

# --- A6: sole canonicalization path ---------------------------------------
others = [o for o in subprocess.run(
    ["grep", "-rl", "rfc8785", "backend", "--include=*.py"],
    cwd=REPO, capture_output=True, text=True).stdout.split() if ".venv312" not in o]
if others != ["backend/governance/canonical.py"]:
    breached("A6 sole-path", f"rfc8785 imported by more than one module: {others}")
else:
    repelled("A6 sole-path")

# --- A7: capability required ----------------------------------------------
try:
    signer.sign_payload(good_receipt(), SCHEMA, None)
    breached("A7 capability", "signed without a capability token")
except SigningConfigurationError:
    repelled("A7 capability")
except Exception as exc:  # noqa: BLE001
    not_exercised("A7 capability", exc)

# --- A8: fail closed when key env var is absent, without leaking paths ----
saved = os.environ.pop("VIXANA_GOVERNANCE_SIGNING_KEY_PATH", None)
try:
    signer.sign_payload(good_receipt(), SCHEMA, CAP)
    breached("A8 fail-open", "signed with no key path configured")
except SigningConfigurationError as exc:
    if str(_tmpdir) in str(exc):
        breached("A8 path-leak", f"error text leaks a filesystem path: {exc}")
    else:
        repelled("A8")
except Exception as exc:  # noqa: BLE001
    not_exercised("A8", exc)
finally:
    if saved:
        os.environ["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = saved

# --- A9: registry absent -> fail closed, never fall back to payload key ---
saved_reg = os.environ.pop("VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH", None)
try:
    p = good_receipt()
    s = signer.sign_payload(p, SCHEMA, CAP)
    r = signer.verify_payload(p, s)
    if r.verified:
        breached("A9 registry-absent", "verified with no trusted-key registry configured")
    else:
        repelled("A9")
except SigningConfigurationError:
    # Refusing to operate with an absent/unparseable registry IS fail-closed.
    repelled("A9")
except Exception as exc:  # noqa: BLE001
    # Anything else means the fixture died before verification was attempted, so
    # the repel would certify a fail-closed path that never ran. Instrumentation
    # confirms both A9 and A10 currently reach repelled() via the `else` branch,
    # i.e. verify_payload returned unverified -- this handler is a guard against
    # that changing silently, not a live path.
    not_exercised("A9", exc)
finally:
    if saved_reg:
        os.environ["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = saved_reg

# --- A10: malformed registry -> fail closed -------------------------------
reg_path = pathlib.Path(os.environ["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"])
backup = reg_path.read_bytes()
try:
    reg_path.write_text("{not json")
    p = good_receipt()
    s = signer.sign_payload(p, SCHEMA, CAP)
    if signer.verify_payload(p, s).verified:
        breached("A10 malformed-registry", "verified against an unparseable registry")
    else:
        repelled("A10")
except SigningConfigurationError:
    # Refusing to operate with an absent/unparseable registry IS fail-closed.
    repelled("A10")
except Exception as exc:  # noqa: BLE001
    # Anything else means the fixture died before verification was attempted, so
    # the repel would certify a fail-closed path that never ran. Instrumentation
    # confirms both A9 and A10 currently reach repelled() via the `else` branch,
    # i.e. verify_payload returned unverified -- this handler is a guard against
    # that changing silently, not a live path.
    not_exercised("A10", exc)
finally:
    reg_path.write_bytes(backup)

print(f"independent runtime attack: {attacks} attacks executed, {len(findings)} breaches")
for f in findings:
    print(f"  [BREACH] {f}")
sys.exit(1 if findings else 0)
