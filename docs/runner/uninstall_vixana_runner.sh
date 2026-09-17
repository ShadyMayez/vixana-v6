#!/usr/bin/env bash
# Owner-run removal. Existing spool and immutable run artifacts are preserved.
set -euo pipefail

UNIT_DESTINATION=/etc/systemd/system/vixana-runner.service

if [[ $EUID -ne 0 ]]; then
  echo "run as root: sudo $0" >&2
  exit 2
fi

systemctl disable --now vixana-runner.service 2>/dev/null || true
if [[ -e $UNIT_DESTINATION ]]; then
  rm -f -- "$UNIT_DESTINATION"
fi
systemctl daemon-reload

echo "Removed the unit; /var/lib/vixana-runner, /opt/vixana-runner, and any old /srv/vixana/.cache/runner spool were preserved."
