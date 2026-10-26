# Direct Gate 6 no-fit host probe: owner approval packet

Status: **prepared, never installed or run as root**. `PHYSICAL_FIT_AUTHORITY=0`.
The Stage 2 broker and its SELinux policy are outside this procedure.

## Frozen payload and limits

- Bundle: `artifacts/stage3_b0_direct_gate6_probe_20261026/vixana_gate6_no_fit_probe.tar`
- SHA-256: `027be0fb26f97b23e9d374d85e94f66373612577190ff9382c6b7bd55fbfadd9`
- Source closure and each source hash: `manifest.json` inside the bundle. The bundle contains only the inert probe, exact production `gate6_os_resources`, `gate6_resources`, `gate6_types`, `canonical` sources, empty package initializers, and `rfc8785` 0.1.4 source and license.
- Interpreter: host `/usr/bin/python3` 3.14.x with `-I -S`; vendored dependency, no user site or `PYTHONPATH`.
- Probe-only policy: one CPU, 64 MiB memory, zero swap, `memory.oom.group=1`, **`pids.max=6`**, five-second per-check maximum and forty-second internal whole-probe deadline. These values do not approve a production B0 workload limit.
- Fixed worker: existing `vixana-stage2-worker` account. The manager drops UID/GID, supplementary groups and capabilities before releasing a child into its cgroup. The test requires `NoNewPrivs=1` and refuses writable cgroup controls.
- No dataset, model, fit, predictions, scientific token, network access, arbitrary command argument, or general root runner exists in the payload. The only accepted operation arguments are empty and `--watchdog`.

The probe uses **the production `CgroupV2Attempt` and `Gate6SlotReservation` implementations**, copied byte-for-byte into the bundle. Its allowlisted subprocesses are synthetic. It does not invoke `ScriptedSubprocessCoordinator.execute`, because that method's protected real branch requires a genuine registered workload authorization. Successful execution qualifies the resource classes and service setup, not the full production fitting route.

## Exact requested privileged change

Install this verified archive as root-owned, read-only files under `/opt/vixana-gate6-probe/current`; copy the archive to `/var/lib/vixana-gate6-probe/candidate.tar`. Run two transient systemd services with the properties below. No persistent service or Stage 2 unit change is requested. The main transient service needs `CAP_SETUID` and `CAP_SETGID` in bounding and ambient sets solely to create a child with the fixed unprivileged identity. `Delegate=cpu memory pids` and `ProtectControlGroups=no` let the manager create and enforce a child cgroup; they also give that manager cgroup control over its delegated subtree. The child must have no capabilities. The unit has `NoNewPrivileges=yes`, private network, strict filesystem protection except its delegated cgroup and runtime lock directory, and independent systemd runtime bounds. SELinux must remain Enforcing. Any denial stops the procedure; no additional grant is approved here.

**Approval required before executing any command below:** owner approval of the exact SHA-256, the two transient unit property sets, these capabilities and delegated cgroup access, installation paths, and rollback. Do not treat prior Stage 2 approval as approval here.

### Owner command sequence, after explicit approval

Run from `/home/shady/Vixana-V6-automl`. Stop on any error. Do not paste secrets into the log.

```bash
set -euo pipefail
cd /home/shady/Vixana-V6-automl
PKG="$PWD/artifacts/stage3_b0_direct_gate6_probe_20261026/vixana_gate6_no_fit_probe.tar"
EXPECTED=027be0fb26f97b23e9d374d85e94f66373612577190ff9382c6b7bd55fbfadd9
test "$(sha256sum "$PKG" | cut -d' ' -f1)" = "$EXPECTED"
sudo test ! -e /opt/vixana-gate6-probe
sudo test ! -L /opt/vixana-gate6-probe
sudo test ! -e /var/lib/vixana-gate6-probe
sudo test ! -L /var/lib/vixana-gate6-probe
sudo test ! -e /opt/vixana-gate6-probe/current
sudo test ! -L /opt/vixana-gate6-probe/current
sudo install -d -m 0700 /var/lib/vixana-gate6-probe
sudo install -o root -g root -m 0400 "$PKG" /var/lib/vixana-gate6-probe/candidate.tar
test "$(sudo sha256sum /var/lib/vixana-gate6-probe/candidate.tar | cut -d' ' -f1)" = "$EXPECTED"
sudo install -d -o root -g root -m 0755 /opt/vixana-gate6-probe
sudo install -d -o root -g root -m 0555 /opt/vixana-gate6-probe/current
sudo tar -xf /var/lib/vixana-gate6-probe/candidate.tar -C /opt/vixana-gate6-probe/current --no-same-owner --no-same-permissions
sudo chown -R root:root /opt/vixana-gate6-probe/current
sudo find /opt/vixana-gate6-probe/current -type d -exec chmod 0555 '{}' +
sudo find /opt/vixana-gate6-probe/current -type f -exec chmod 0444 '{}' +
test "$(sha256sum /opt/vixana-gate6-probe/current/probe.py | cut -d' ' -f1)" = 9f74bd93aeeda9d5e6fce95b81f1cef920f6e0838e7977d05408b35278cc0013
test "$(getenforce)" = Enforcing
```

Run the main no-fit probe with a **75-second external timeout** and a **60-second systemd limit**. The transient unit name is fixed for evidence retrieval.

```bash
set +e
sudo timeout -k 5s 75s systemd-run --unit=vixana-gate6-probe-no-fit-20261026 --wait --pipe --collect \
  -p 'User=root' -p 'Group=root' \
  -p 'Delegate=cpu memory pids' -p 'ProtectControlGroups=no' \
  -p 'CapabilityBoundingSet=CAP_SETUID CAP_SETGID' \
  -p 'AmbientCapabilities=CAP_SETUID CAP_SETGID' \
  -p 'NoNewPrivileges=yes' -p 'PrivateNetwork=yes' \
  -p 'RestrictAddressFamilies=AF_UNIX' -p 'ProtectHome=yes' \
  -p 'ProtectSystem=strict' \
  -p 'ReadWritePaths=/sys/fs/cgroup /run/vixana-gate6-probe' \
  -p 'RuntimeDirectory=vixana-gate6-probe' -p 'RuntimeDirectoryMode=0700' \
  -p 'MemoryMax=256M' -p 'MemorySwapMax=0' -p 'TasksMax=32' \
  -p 'CPUQuota=200%' -p 'RuntimeMaxSec=60s' -p 'TimeoutStopSec=5s' \
  -p 'KillMode=control-group' -p 'UMask=0077' \
  -E PHYSICAL_FIT_AUTHORITY=0 \
  /usr/bin/python3 -I -S /opt/vixana-gate6-probe/current/probe.py \
  2>&1 | tee artifacts/stage3_b0_direct_gate6_probe_20261026/owner_no_fit.log
PROBE_RC=${PIPESTATUS[0]}
set -e
printf 'probe_rc=%s\n' "$PROBE_RC"
```

If and only if `PROBE_RC=0` and every `PROBE_STEP` has the required evidence, run the separate whole-slot watchdog check. Its expected outcome is systemd timeout, and its journal must show termination; a successful exit is a **failure** of this check.

```bash
set +e
sudo timeout -k 5s 15s systemd-run --unit=vixana-gate6-probe-watchdog-20261026 --wait --pipe --collect \
  -p 'User=root' -p 'Group=root' -p 'NoNewPrivileges=yes' \
  -p 'CapabilityBoundingSet=' -p 'AmbientCapabilities=' \
  -p 'PrivateNetwork=yes' -p 'RestrictAddressFamilies=AF_UNIX' \
  -p 'ProtectHome=yes' -p 'ProtectSystem=strict' -p 'ProtectControlGroups=yes' \
  -p 'MemoryMax=64M' -p 'TasksMax=4' -p 'UMask=0077' \
  -p 'RuntimeMaxSec=2s' -p 'TimeoutStopSec=2s' -p 'KillMode=control-group' \
  -E PHYSICAL_FIT_AUTHORITY=0 \
  /usr/bin/python3 -I -S /opt/vixana-gate6-probe/current/probe.py --watchdog \
  2>&1 | tee artifacts/stage3_b0_direct_gate6_probe_20261026/owner_watchdog.log
WATCHDOG_RC=${PIPESTATUS[0]}
set -e
printf 'watchdog_rc=%s\n' "$WATCHDOG_RC"
sudo journalctl -u vixana-gate6-probe-no-fit-20261026 -u vixana-gate6-probe-watchdog-20261026 -n 120 --no-pager
sudo ausearch -m AVC -ts recent --success no
```

Stop and roll back on unexpected AVC, source mismatch, privilege retention, missing kernel event/readback, cleanup failure, or any failed check. Preserve the log and exact AVC. No policy/capability change may be inferred or applied from this packet.

### Rollback and final verification

The transient units have no installed unit files. After capturing logs, stop any remnant, verify both units are inactive and no probe cgroup or child remains, then remove only the dedicated installed package and copied archive. A cleanup failure is a qualification failure requiring operator investigation; do not erase its evidence.

```bash
sudo systemctl stop vixana-gate6-probe-no-fit-20261026.service vixana-gate6-probe-watchdog-20261026.service 2>/dev/null || true
! systemctl is-active --quiet vixana-gate6-probe-no-fit-20261026.service
! systemctl is-active --quiet vixana-gate6-probe-watchdog-20261026.service
sudo find /sys/fs/cgroup -maxdepth 8 -name 'vixana-gate6-*' -print
sudo test -f /opt/vixana-gate6-probe/current/manifest.json
sudo rm -rf -- /opt/vixana-gate6-probe/current
sudo rmdir /opt/vixana-gate6-probe
sudo rm -f -- /var/lib/vixana-gate6-probe/candidate.tar
sudo rmdir /var/lib/vixana-gate6-probe
getenforce
```

The owner must report both command return codes, per-step kernel records, journal timeout event, fresh AVCs, worker `/proc` identity, tree cleanup, and final host state. **No protected-host qualification is claimed until that evidence is independently reviewed.**
