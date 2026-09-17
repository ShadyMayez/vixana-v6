#!/usr/bin/env bash
# V-8c rollback — undo everything v8c_stage1_project.sh / v8c_stage2_custody.sh creates. Owner action.
# ⛔ THE OLD KEY AT ~/.vixana/governance IS NEVER TOUCHED BY THE MIGRATION, so rollback
# is a removal of the NEW state, not a restore of the old one. That asymmetry is the
# point: there is nothing to restore because nothing was destroyed.
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo "run as root: sudo $0" >&2; exit 2; fi

systemctl disable --now vixana-custody 2>/dev/null || true
rm -f /etc/systemd/system/vixana-custody.service
systemctl daemon-reload 2>/dev/null || true
rm -f /etc/vixana/custody-topology.json
rmdir /etc/vixana 2>/dev/null || true

# ⛔ THE COPIED KEY IS SHREDDED, NOT UNLINKED. A rollback that leaves private material
# in a directory it is removing has moved the key, not removed it.
if [[ -d /var/lib/vixana-custody ]]; then
  find /var/lib/vixana-custody -type f -exec shred -u {} + 2>/dev/null || true
  rm -rf /var/lib/vixana-custody
fi

userdel vixana-agent   2>/dev/null || true
userdel vixana-custody 2>/dev/null || true
groupdel vixana-clients 2>/dev/null || true

echo "rolled back. ~/.vixana/governance untouched; /srv/vixana left in place (16G — remove by hand if you want it gone)."
