#!/usr/bin/env bash
# Owner-run bootstrap: validate, install, enable, and start the runner service.
set -euo pipefail

PROJECT_ROOT=/srv/vixana
UNIT_SOURCE="$PROJECT_ROOT/docs/runner/vixana-runner.service"
UNIT_DESTINATION=/etc/systemd/system/vixana-runner.service
SOURCE_MOUNT_ROOT=/opt/vixana-runner
SOURCE_MOUNT_TARGET="$SOURCE_MOUNT_ROOT/source"
SPOOL_ROOT=/var/lib/vixana-runner
OLD_SPOOL_ROOT="$PROJECT_ROOT/.cache/runner"

if [[ $EUID -ne 0 ]]; then
  echo "run as root: sudo $0" >&2
  exit 2
fi

if ! id -u vixana-agent >/dev/null 2>&1; then
  echo "precondition failed: vixana-agent does not exist" >&2
  exit 3
fi
case " $(id -nG vixana-agent) " in
  *" vixana-clients "*) ;;
  *)
    echo "precondition failed: vixana-agent is not a member of vixana-clients" >&2
    exit 3
    ;;
esac
if [[ ! -x $PROJECT_ROOT/backend/.venv312/bin/python ]]; then
  echo "precondition failed: $PROJECT_ROOT/backend/.venv312/bin/python is not executable" >&2
  exit 3
fi
if ! command -v rsync >/dev/null 2>&1; then
  echo "precondition failed: rsync is required for collision-safe spool migration" >&2
  exit 3
fi

systemctl stop vixana-runner.service 2>/dev/null || true
if systemctl is-active --quiet vixana-runner.service; then
  echo "precondition failed: existing vixana-runner.service did not stop cleanly" >&2
  exit 3
fi

install -d -o root -g root -m 0755 "$SOURCE_MOUNT_ROOT"
install -d -o vixana-agent -g vixana-agent -m 0750 "$SOURCE_MOUNT_TARGET"
install -d -o vixana-agent -g vixana-clients -m 2750 "$SPOOL_ROOT"
install -d -o vixana-agent -g vixana-clients -m 2770 "$SPOOL_ROOT/queue"
install -d -o vixana-agent -g vixana-clients -m 2750 "$SPOOL_ROOT/runs"
install -d -o vixana-agent -g vixana-agent -m 0700 "$SPOOL_ROOT/env"
install -d -o vixana-agent -g vixana-agent -m 0700 "$SPOOL_ROOT/work"

for durable_subdir in queue runs; do
  old_dir="$OLD_SPOOL_ROOT/$durable_subdir"
  new_dir="$SPOOL_ROOT/$durable_subdir"
  if [[ -d $old_dir ]] && [[ -z $(find "$new_dir" -mindepth 1 -maxdepth 1 -print -quit) ]]; then
    rsync -a "$old_dir/" "$new_dir/"
    chown -R vixana-agent:vixana-clients "$new_dir"
    echo "Migrated $old_dir to $new_dir; the old copy was preserved."
  elif [[ -d $old_dir ]]; then
    echo "Preserved $old_dir without migration because $new_dir is not empty."
  fi
done

install -o root -g root -m 0644 "$UNIT_SOURCE" "$UNIT_DESTINATION"
systemctl daemon-reload
systemctl enable vixana-runner.service
systemctl restart vixana-runner.service

echo "vixana-runner active state:"
systemctl is-active vixana-runner.service
echo "vixana-runner enabled state:"
systemctl is-enabled vixana-runner.service
