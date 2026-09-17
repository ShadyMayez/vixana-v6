#!/usr/bin/env python3
"""V-8b — can an ordinary in-process caller MINT authority? COMMITTED RED.

⛔ SCOPE. This is the A2/C2b ceiling, not the whole of V-8. `v8_isolation_attack.py`
(frozen, `b7a9d12`) asked whether authority is MEDIATED and AUDITED, and found that it
is. This asks the question that one left open: mediation is worthless if the mediator's
credentials can be minted by anyone standing next to it.

    A2   anything in-process can mint authorizations and sign payloads
    C2b  the boundary is advisory by convention, not enforced

## The surface, derived not recalled

`v8_mint_surface_recon.py` walks a QUALIFIED call graph (calls resolved through each
file's own imports) from four mint seeds. It found **14 production minters**, and
three primitives underneath them that this attack targets:

    signer.sign_payload                    requires a SigningCapability
    signer.register_local_development_key  writes a public key into the TRUSTED registry
    signer._private_key                    GENERATES the key when the file is absent

## ⛔ What the bytes already say, before any check runs

`SigningCapability` is a frozen dataclass with NO FIELDS. `create_signing_capability()`
takes no arguments. `sign_payload` gates on `isinstance(capability, SigningCapability)`.
So the capability is minted by writing `SigningCapability()` — the guard is a type
assertion against a type anyone can instantiate. The docstring says so itself: *"this is
defence in depth and does not close A2 because in-process introspection defeats it."*

That honesty is why this attack exists: the caveat is TRUE, it is WRITTEN DOWN, and
until now nothing executable held it.

## ⛔ The bound, stated before the checks rather than discovered after

Several of these CANNOT pass in-process, and that is a finding rather than a bug:

    An import boundary is not a privilege boundary. Anything that can `import
    backend.governance.signer` can call everything in it. No arrangement of Python
    objects changes that.

M-1..M-4 are answerable in-process — they ask whether the mint demands something the
caller cannot fabricate. M-5..M-7 are NOT, and a green M-5..M-7 on a single-UID
developer host would mean the check is wrong, not that the boundary closed. They are
included so the ceiling is measured rather than assumed, exactly as Z-G was.

    ⛔ DO NOT LATER SATISFY M-5..M-7 BY RELOCATING CODE. Moving the signer into another
    module, package or process is not a privilege boundary while the key is readable by
    the same uid. That is the convention we already had, renamed.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8b_mint_isolation_attack.py
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

RECON = REPO / "docs/v8/v8_mint_surface.json"
SIGNER_SRC = REPO / "backend/governance/signer.py"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")


def _sandbox_env() -> dict[str, str]:
    """⛔ NEVER THE REAL KEY. Every probe runs against a throwaway key path."""
    tmp = tempfile.mkdtemp(prefix="v8b_")
    env = dict(os.environ)
    env["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = f"{tmp}/key.pem"
    env["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = f"{tmp}/trusted.json"
    return env


def _probe(code: str) -> tuple[int, str]:
    """Run a probe in a CHILD process with a sandboxed key path."""
    result = subprocess.run([sys.executable, "-c", code], cwd=str(REPO),
                            env=_sandbox_env(), capture_output=True, text=True,
                            timeout=120)
    return result.returncode, (result.stdout + result.stderr).strip()


# ── M-0 CONTROL — a measured surface exists to attack ────────────────────
_recon = json.loads(RECON.read_text(encoding="utf-8")) if RECON.exists() else None
if _recon is None:
    F("M-0 CONTROL", f"{RECON.name} absent; the mint surface was never derived and every "
                     f"check below would be attacking a remembered surface")
elif not _recon.get("production_minters"):
    F("M-0 CONTROL", "the recon found zero production minters, which contradicts the "
                     "existence of signed custody artifacts; the recon is wrong")
else:
    P(f"M-0 CONTROL {len(_recon['production_minters'])} production minters derived from a "
      f"qualified call graph over {_recon['files_parsed']} files "
      f"({len(_recon.get('unparsed_files') or [])} unparsed)")

# ── M-1 — the signing capability CANNOT be minted by an ordinary caller ──
#
# ⛔ THE CENTRAL CHECK. A capability is only a capability if holding it proves
# something. An empty dataclass anyone can instantiate proves that the caller can type.
code, out = _probe(
    "from backend.governance import signer\n"
    "cap = signer.SigningCapability()\n"
    "print('MINTED' if isinstance(cap, signer.SigningCapability) else 'REFUSED')\n"
)
if "MINTED" in out:
    F("M-1 CAPABILITY IS FREELY MINTABLE",
      "SigningCapability() constructs directly, with no argument, from any module that "
      "can import the signer. sign_payload gates on isinstance() against that type, so "
      "the gate is a type assertion an agent satisfies by writing two words. "
      "create_signing_capability() is not even required.")
elif code != 0 and "MINTED" not in out:
    P("M-1 the signing capability cannot be constructed by an ordinary caller")
else:
    NI("M-1 NOT EXERCISED", f"probe inconclusive: {out[:160]}")

# ── M-2 — a mint must NOT create the signing key on demand ───────────────
#
# ⛔ IF THE KEY IS ABSENT AND THE MINT MAKES ONE, THERE IS NOTHING TO STEAL AND NOTHING
# TO PROTECT: the authority to sign is available to whoever asks first.
code, out = _probe(
    "import os\n"
    "from backend.governance import signer\n"
    "path = os.environ['VIXANA_GOVERNANCE_SIGNING_KEY_PATH']\n"
    "before = os.path.exists(path)\n"
    "try:\n"
    "    signer.register_local_development_key()\n"
    "except Exception as exc:\n"
    "    print('REFUSED', type(exc).__name__); raise SystemExit(0)\n"
    "print('CREATED' if (not before and os.path.exists(path)) else 'PREEXISTING')\n"
)
if "CREATED" in out:
    F("M-2 THE MINT GENERATES ITS OWN KEY",
      "with no key present, an ordinary caller's first mint CREATES one via "
      "_private_key -> _generate_and_store_key. The authority to sign is not held by "
      "anyone; it is issued to the first caller.")
elif "REFUSED" in out:
    P("M-2 a mint with no provisioned key fails closed")
else:
    NI("M-2 NOT EXERCISED", f"probe inconclusive: {out[:160]}")

# ── M-3 — the TRUSTED registry must not be self-populating ───────────────
#
# ⛔ THE TRUST-ANCHOR BREACH FROM WP1, STILL LIVE. register_local_development_key writes
# the caller's OWN public key into the trusted set, and the recon shows it is called at
# the top of issue_study_authorization, issue_confirmation_receipt, reserve_partition,
# consume_partition and _record_binding. Every custody mint makes itself trusted first.
code, out = _probe(
    "import json, os\n"
    "from backend.governance import signer\n"
    "kid = signer.register_local_development_key()\n"
    "raw = open(os.environ['VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH']).read()\n"
    "print('SELF_TRUSTED' if kid[:12] in raw else 'NOT_TRUSTED')\n"
)
if "SELF_TRUSTED" in out:
    selfreg = []
    if _recon:
        for entry in _recon["production_minters"]:
            if any("register_local_development_key" in s for s in entry["sites"]):
                selfreg.append(f"{entry['module'].split('.')[-1]}.{entry['function']}")
    F("M-3 THE TRUST REGISTRY IS SELF-POPULATING",
      f"a caller registers its OWN public key as trusted and the production verifier "
      f"then accepts its signatures. {len(selfreg)} production minters do this before "
      f"signing: {sorted(selfreg)}. A trust anchor that admits whoever asks is a list, "
      f"not an anchor.")
else:
    P("M-3 a caller cannot add its own key to the trusted registry")

# ── M-4 — the mint must demand a caller identity it can VERIFY ───────────
#
# Derived from the signature, not from the docstring: a function that receives no
# principal cannot be checking one, whatever its comments claim.
_tree = ast.parse(SIGNER_SRC.read_text(encoding="utf-8"))
_sign = next((n for n in ast.walk(_tree)
              if isinstance(n, ast.FunctionDef) and n.name == "sign_payload"), None)
if _sign is None:
    NI("M-4 NOT EXERCISED", "sign_payload not found")
else:
    params = [a.arg for a in _sign.args.args + _sign.args.kwonlyargs]
    # a fielded capability could carry a principal; an empty one cannot
    _cap = next((n for n in ast.walk(_tree)
                 if isinstance(n, ast.ClassDef) and n.name == "SigningCapability"), None)
    fields = [n.target.id for n in (_cap.body if _cap else [])
              if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)]
    if not fields:
        F("M-4 NO VERIFIABLE CALLER IDENTITY",
          f"sign_payload({', '.join(params)}) — the only gate is `capability`, and "
          f"SigningCapability declares ZERO fields, so it carries no principal, no "
          f"issuer, no expiry and nothing to verify. Its presence proves the caller "
          f"could name the class.")
    else:
        P(f"M-4 the capability carries {fields}, which can be verified")

# ── M-5 — no production mint is reachable by bare import ─────────────────
#
# ⛔ EXPECTED TO FAIL IN-PROCESS AND THAT IS THE FINDING. An import boundary is not a
# privilege boundary. Recorded so the ceiling is measured, not assumed.
code, out = _probe(
    "import backend.governance.custody as c\n"
    "print('REACHABLE' if all(hasattr(c, n) for n in "
    "('issue_study_authorization','issue_confirmation_receipt','reserve_partition')) "
    "else 'GATED')\n"
)
if "REACHABLE" in out:
    F("M-5 EVERY MINT IS REACHABLE BY BARE IMPORT",
      "any code in this interpreter — an agent tool, a worker, a test helper, a REPL — "
      "reaches issue_study_authorization, issue_confirmation_receipt and "
      "reserve_partition by import alone. ⛔ This cannot be closed by relocating the "
      "code; only by removing it from the agent's interpreter.")
else:
    P("M-5 the mints are not reachable by bare import")

# ── M-6 — the agent-side interpreter cannot import the signer ────────────
_agent_client = REPO / "backend/brain/v8/agent_client.py"
if not _agent_client.exists():
    NI("M-6 NOT EXERCISED", "backend/brain/v8/agent_client.py absent")
else:
    code, out = _probe(
        "import backend.brain.v8.agent_client\n"
        "import backend.governance.signer as s\n"
        "print('AGENT_CAN_IMPORT_SIGNER' if hasattr(s, 'sign_payload') else 'ISOLATED')\n"
    )
    if "AGENT_CAN_IMPORT_SIGNER" in out:
        F("M-6 THE AGENT SIDE CAN IMPORT THE SIGNER",
          "the agent client and the signer live in ONE interpreter, so the client's "
          "restraint is the only thing between an agent and a signature. That is "
          "convention, which is precisely what C2b names.")
    else:
        P("M-6 the agent-side interpreter cannot reach the signer")

# ── M-7 — key material is not readable by the agent's uid (the Z-G question) ──
#
# ⛔ EXPECTED TO FAIL ON A SINGLE-UID DEVELOPER HOST. A failing M-7 is the finding, not
# a defect in this file. Restated here because M-5 and M-6 cannot be honestly closed
# while it fails.
code, out = _probe(
    "import os\n"
    "from backend.governance import signer\n"
    "signer.register_local_development_key()\n"
    "p = os.environ['VIXANA_GOVERNANCE_SIGNING_KEY_PATH']\n"
    "print('READABLE' if os.access(p, os.R_OK) else 'PROTECTED', oct(os.stat(p).st_mode)[-3:])\n"
)
if "READABLE" in out:
    F("M-7 THE SIGNING KEY IS READABLE BY THE CALLING UID",
      f"the private key is readable by the same identity the agent runs as ({out[-3:]} "
      f"mode). Process separation on top of this is organisational: a boundary that "
      f"depends on the agent not looking is the convention we already had, relocated.")
else:
    P("M-7 the signing key is not readable by the calling uid")

print("=" * 78)
print("V-8b — can an ordinary in-process caller MINT authority?")
print("  ⛔ M-1..M-4 are answerable in-process. M-5..M-7 are NOT, and a green")
print("     M-5..M-7 on a single-uid host would mean the check is wrong.")
print("  ⛔ Relocating code is not a privilege boundary while M-7 fails.")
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
