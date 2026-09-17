#!/usr/bin/env python3
"""M-7X — SUCCESSOR COVERAGE for the SUPERSEDED M-7 clause. The key is still readable.

⛔ THIS IS COVERAGE, NOT A PRE-COMMITMENT. Written AFTER the M-1..M-4 package landed,
with the answer in hand. Never cite it as blind evidence and never combine its result
with the frozen attack's score.

## Why M-7 turned green, and why that green is FALSE

`v8b_mint_isolation_attack.py` (frozen, `df0c338`) probes M-7 like this:

    signer.register_local_development_key()      # <- provision, then check the key
    print('READABLE' if os.access(p, os.R_OK) ...)

The M-1..M-4 package REMOVED that function: it now raises SELF_REGISTRATION_REMOVED.
So the probe dies on its first line, "READABLE" never appears in the output, and the
clause reports PASSED — while the key on disk is exactly as readable as it was before.

    ⛔ THE ATTACK PREDICTED THIS IN ITS OWN HEADER: "a green M-5..M-7 on a single-uid
    host would mean the check is wrong, not that the boundary closed." It was right,
    and the failure arrived through the exact door it named.

Disposition: **SUPERSEDED**, not INVALIDATED. M-7 was CORRECT when written at
`df0c338` — it measured a real property through the API that then existed. An
authorised change (removing self-registration) made its probe unable to reach the
question. That is a valid snapshot whose scope ended, not an invariant that was wrong.
Compare A-1, which was INVALIDATED because a path was never a run.

⛔ THE FROZEN ATTACK IS NOT EDITED. M-7 stays green-but-meaningless there for ever,
and this file is the honest record beside it. Rewriting the instrument to keep its
score truthful is how a suite stops being evidence.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8b_m7_successor.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

failures: list[str] = []
notes: list[str] = []

tmp = tempfile.mkdtemp(prefix="m7x_")
env = dict(os.environ)
env["VIXANA_GOVERNANCE_SIGNING_KEY_PATH"] = f"{tmp}/key.pem"
env["VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH"] = f"{tmp}/trusted.json"

# ⛔ PROVISION THROUGH THE CURRENT API, WHICH IS THE WHOLE POINT OF THE SUCCESSOR.
probe = (
    "import os, stat\n"
    "from backend.governance import signer\n"
    "signer.provision_signing_material()\n"
    "p = os.environ['VIXANA_GOVERNANCE_SIGNING_KEY_PATH']\n"
    "st = os.stat(p)\n"
    "print('UID', os.getuid(), st.st_uid)\n"
    "print('MODE', oct(stat.S_IMODE(st.st_mode)))\n"
    "print('READABLE' if os.access(p, os.R_OK) else 'PROTECTED')\n"
    "print('BYTES', len(open(p,'rb').read()))\n"
)
result = subprocess.run([sys.executable, "-c", probe], cwd=str(REPO), env=env,
                        capture_output=True, text=True, timeout=120)
out = (result.stdout + result.stderr).strip()

if result.returncode != 0:
    failures.append(f"the successor probe itself failed, so M-7 is UNRESOLVED rather "
                    f"than answered: {out[:300]}")
else:
    lines = dict(line.split(" ", 1) for line in out.splitlines() if " " in line)
    if "READABLE" in out:
        failures.append(
            f"M-7 STILL OPEN — the provisioned private key is READABLE by the calling "
            f"uid (process uid {lines.get('UID', '?').split()[0]}, file mode "
            f"{lines.get('MODE', '?')}, {lines.get('BYTES', '?')} bytes read "
            f"successfully). Anything running as this identity can read the signing "
            f"key and issue itself any capability it likes.")
    else:
        notes.append("the key is not readable by the calling uid")

print("=" * 78)
print("M-7X — SUCCESSOR COVERAGE for the SUPERSEDED M-7 clause")
print("  ⛔ coverage, not pre-commitment. NEVER combine with the frozen attack's score.")
print("  ⛔ the frozen M-7 reports PASSED because its probe calls a function that was")
print("     removed. That green is an artifact of the API change, not a closed boundary.")
print("=" * 78)
for line in notes:
    print(f"  [passed] {line}")
for line in failures:
    print(f"  [FAILED] {line}")
print("-" * 78)
if failures:
    print("  M-7 REMAINS OPEN. Same interpreter, same uid, readable key.")
    print("  ⛔ Do not describe V-8 as closed, and do not close this by relocating code.")
else:
    print("  M-7 closed — verify this is real and not another probe artifact.")
print("=" * 78)
sys.exit(1 if failures else 0)
