#!/usr/bin/env bash
# V-8c STAGE 2 — custody material, topology, service. ⛔ RUN ONLY AFTER STAGE 1 VERIFIES.
#
# ⛔ WRITTEN BY THE AGENT. READ IT BEFORE YOU RUN IT.
# ⛔ NOTHING IS DELETED. The old key is COPIED. /home/shady is never modified.
set -euo pipefail

OLD_CUSTODY="/home/shady/.vixana/governance"
NEW_CUSTODY="/var/lib/vixana-custody"
PROJECT_DST="/srv/vixana"
TOPOLOGY="/etc/vixana/custody-topology.json"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $EUID -ne 0 ]]; then echo "run as root: sudo $0" >&2; exit 2; fi

# ⛔ THE GATE. Stage 2 refuses to run until the agent identity has proven the staged
# tree usable. Moving a private key to a host whose agent tree turns out to be broken
# means unpicking a key migration to fix a venv.
echo "== 0. re-running the stage verifier as vixana-agent =="
if ! sudo -u vixana-agent "$PROJECT_DST/backend/.venv312/bin/python" \
        "$PROJECT_DST/docs/v8/migration/v8c_stage_verify.py" >/dev/null 2>&1; then
  echo "⛔ ABORT: the stage verifier does not pass as vixana-agent. Run it directly to" >&2
  echo "   see why. No custody material has been touched." >&2
  exit 3
fi
echo "   verifier passes."

echo "== 1. custody directory 0700, key material 0600 =="
install -d -o vixana-custody -g vixana-custody -m 0700 "$NEW_CUSTODY"
for f in signing.key trusted-keys.json; do
  if [[ -f "$OLD_CUSTODY/$f" && ! -f "$NEW_CUSTODY/$f" ]]; then
    cp -p "$OLD_CUSTODY/$f" "$NEW_CUSTODY/$f"   # COPY, never move
  fi
done
chown vixana-custody:vixana-custody "$NEW_CUSTODY"/*
chmod 0600 "$NEW_CUSTODY"/*

echo "== 2. topology, owner-controlled, UNPINNED =="
install -d -o root -g root -m 0755 /etc/vixana
if [[ ! -f "$TOPOLOGY" ]]; then
  install -o root -g root -m 0644 "$HERE/custody-topology.json.template" "$TOPOLOGY"
fi
echo "   ⛔ expected_key_id is UNSET. I-7 fails until YOU pin it. An agent-chosen"
echo "      trust root is not a pinned trust root."

echo "== 3. service unit, installed but NOT started =="
install -o root -g root -m 0644 "$HERE/vixana-custody.service" \
        /etc/systemd/system/vixana-custody.service
systemctl daemon-reload

cat <<'NEXT'

== STAGE 2 COMPLETE. The service is INSTALLED, NOT STARTED. ==
Next, in order — steps 3-7 of OWNER-CHECKLIST.md:
  read the key id, pin it yourself, start the service, run the probes as vixana-agent.
The old key at /home/shady/.vixana/governance is UNTOUCHED and stays that way until
I-1..I-7 pass and the full gate matches baseline.
NEXT
