# Direct Gate 6 no-fit host probe: owner approval packet

Status: **prepared, never installed or run as root**. `PHYSICAL_FIT_AUTHORITY=0`.
The Stage 2 broker and its SELinux policy are outside this procedure.

## Frozen payload and limits

- Bundle: `artifacts/stage3_b0_direct_gate6_probe_20261026/vixana_gate6_no_fit_probe.tar`
- SHA-256: `333324c2307360333be84a8a019bce270cb3b6c9f94370384e900f9378b9da55`
- Source closure and each source hash: `manifest.json` inside the bundle. The bundle contains only the inert probe, exact production `gate6_os_resources`, `gate6_resources`, `gate6_types`, `canonical` sources, empty package initializers, and `rfc8785` 0.1.4 source and license.
- Interpreter: host `/usr/bin/python3` 3.14.x with `-I -S`; vendored dependency, no user site or `PYTHONPATH`.
- Probe-only policy: one CPU, 64 MiB memory, zero swap, `memory.oom.group=1`, **`pids.max=6`**, five-second per-check maximum and forty-second internal whole-probe deadline. These values do not approve a production B0 workload limit.
- Fixed worker: existing `vixana-stage2-worker` account. The manager drops UID/GID, supplementary groups and capabilities before releasing a child into its cgroup. The test requires `NoNewPrivs=1` and refuses writable cgroup controls.
- No dataset, model, fit, predictions, scientific token, network access, arbitrary command argument, or general root runner exists in the payload. The only accepted operation arguments are empty and `--watchdog`.

The probe uses **the production `CgroupV2Attempt` and `Gate6SlotReservation` implementations**, copied byte-for-byte into the bundle. Its allowlisted subprocesses are synthetic. It does not invoke `ScriptedSubprocessCoordinator.execute`, because that method's protected real branch requires a genuine registered workload authorization. Successful execution qualifies the resource classes and service setup, not the full production fitting route.

The intended service boundary is one bind mount from the exact systemd unit cgroup,
for example `/sys/fs/cgroup/system.slice/vixana-gate6-probe-no-fit-20261026.service`
to `/run/vixana-gate6-probe/cgroup`, with `ProtectControlGroups=yes` and no
`ReadWritePaths=/sys/fs/cgroup`. The probe refuses to start unless
`VIXANA_CGROUP_MOUNT` names that exact bind destination. It attempts ancestor and
sibling writes through the host mount, including `/sys/fs/cgroup/cgroup.freeze` and
`/sys/fs/cgroup/system.slice/cgroup.freeze`, and fails closed if either is writable.
Only the bound unit subtree is used for probe cgroups.

**Mount-semantics review status: UNPROVEN; PARTIAL OBSERVATION ONLY; QUALIFICATION BLOCKED.**
The owner-provided follow-up record
[`stage3_b0_direct_gate6_mount_semantics_evidence_20261026.md`](stage3_b0_direct_gate6_mount_semantics_evidence_20261026.md)
reports that a disposable transient unit observed the bind destination as `rw`
while `/sys/fs/cgroup` was `ro`, with SELinux Enforcing and no matching AVCs.
The probe then exited with status 20 at `MISSING_DELEGATED_CONTROLLER=cpu`:
`cgroup.controllers` listed controllers, but `cgroup.subtree_control` was empty.
It did not reach child-cgroup creation/readback or ancestor/sibling write
rejection checks. The report also records transient-unit and child-cgroup
cleanup. The raw execution log is not present in the artifact directory, so
these are owner-reported observations rather than independently revalidated
host evidence. They do not qualify the protected boundary or execution path.

The bind destination's reported writable semantics close the specific earlier
uncertainty about `BindPaths`, but controller delegation remains a concrete
fail-closed blocker. Do not retry with altered unit properties or extra
permissions under the prior authorization. Owner/security review must decide
whether to revise the delegation design and issue new authorization naming the
exact changed properties before another host probe.

Before any further host execution, owner/security review must first resolve the
failed `cpu` delegation and issue new authorization naming any revised unit
properties. A bounded requalification must retain the evidence already reported
and establish: (1) custody of raw `findmnt` output for the host and bind mounts;
(2) `cpu`, `memory`, and `pids` in the destination `cgroup.subtree_control`;
(3) successful child creation, writes/readback for `pids.max`, `memory.max`,
and `cpu.max`, inspection of `pids.current` and `pids.events`, and child removal;
(4) failed ancestor and sibling writes with no successful mutation; (5)
`getenforce=Enforcing`, unit status, and an AVC query showing no fresh denials;
and (6) cleanup proving no child cgroup, process, or transient unit remains.
The probe's own positive and negative checks are necessary but do not replace
this mount evidence.

`ProtectControlGroups=private` is an alternative to evaluate only if the bind
mount fails this evidence test. It is not adopted here: a private cgroup namespace
could hide or remap the hierarchy, and its exact correspondence to the delegated
unit subtree must be demonstrated with the same positive and negative checks.
No additional permission, capability, or mount relaxation is authorized by this
packet.

## Exact requested privileged change

Install this verified archive as root-owned, read-only files under `/opt/vixana-gate6-probe/current`; copy the archive to `/var/lib/vixana-gate6-probe/candidate.tar`. Run two transient systemd services with the properties below only after the mount-semantics evidence above passes. No persistent service or Stage 2 unit change is requested. The main transient service needs `CAP_SETUID` and `CAP_SETGID` in bounding and ambient sets solely to create a child with the fixed unprivileged identity. `Delegate=cpu memory pids` is intended to delegate the unit subtree; the exact `BindPaths` behavior must be proven rather than inferred. The child must have no capabilities. The unit has `NoNewPrivileges=yes`, private network, strict filesystem protection, and independent systemd runtime bounds. SELinux must remain Enforcing. Any denial stops the procedure; no additional grant is approved here.

**Approval required before executing any command below:** owner approval of the exact SHA-256, the two transient unit property sets, these capabilities and delegated cgroup access, installation paths, and rollback. Do not treat prior Stage 2 approval as approval here.

### Owner command sequence, after explicit approval

Run from `/home/shady/Vixana-V6-automl`. Stop on any error. Do not paste secrets into the log.

```bash
set -euo pipefail
cd /home/shady/Vixana-V6-automl
PKG="$PWD/artifacts/stage3_b0_direct_gate6_probe_20261026/vixana_gate6_no_fit_probe.tar"
EXPECTED=333324c2307360333be84a8a019bce270cb3b6c9f94370384e900f9378b9da55
test "$(sha256sum "$PKG" | cut -d' ' -f1)" = "$EXPECTED"
sudo test ! -e /opt/vixana-gate6-probe
sudo test ! -L /opt/vixana-gate6-probe
sudo test ! -e /var/lib/vixana-gate6-probe
sudo test ! -L /var/lib/vixana-gate6-probe
sudo test ! -e /opt/vixana-gate6-probe/current
sudo test ! -L /opt/vixana-gate6-probe/current
sudo install -d -m 0700 /var/lib/vixana-gate6-probe
sudo install -d -m 0700 /var/lib/vixana-gate6-probe/baseline /var/lib/vixana-gate6-probe/final
sudo getenforce | sudo tee /var/lib/vixana-gate6-probe/baseline/selinux-enforce >/dev/null
sudo semodule -lfull | sudo tee /var/lib/vixana-gate6-probe/baseline/selinux-modules >/dev/null
sudo sha256sum /var/lib/vixana-gate6-probe/baseline/selinux-modules | sudo tee /var/lib/vixana-gate6-probe/baseline/selinux-modules.sha256 >/dev/null
sudo find /etc/systemd/system -xdev -type f -printf '%p %s %T@\n' | sort | sha256sum | sudo tee /var/lib/vixana-gate6-probe/baseline/systemd-files.sha256 >/dev/null
sudo install -o root -g root -m 0400 "$PKG" /var/lib/vixana-gate6-probe/candidate.tar
test "$(sudo sha256sum /var/lib/vixana-gate6-probe/candidate.tar | cut -d' ' -f1)" = "$EXPECTED"
sudo install -d -o root -g root -m 0755 /opt/vixana-gate6-probe
sudo install -d -o root -g root -m 0555 /opt/vixana-gate6-probe/current
python3 - "$PKG" <<'PY'
import sys, tarfile
from pathlib import PurePosixPath
allowed = {
    'backend/__init__.py', 'backend/automl/__init__.py', 'backend/automl/v6/__init__.py',
    'backend/automl/v6/canonical.py', 'backend/automl/v6/gate6_os_resources.py',
    'backend/automl/v6/gate6_resources.py', 'backend/automl/v6/gate6_types.py',
    'manifest.json', 'probe.py', 'rfc8785/LICENSE', 'rfc8785/__init__.py', 'rfc8785/_impl.py',
}
with tarfile.open(sys.argv[1], 'r') as tf:
    members = tf.getmembers()
    names = [m.name for m in members]
    if len(names) != len(set(names)) or set(names) != allowed:
        raise SystemExit('ARCHIVE_MEMBER_ALLOWLIST_MISMATCH')
    for m in members:
        p = PurePosixPath(m.name)
        if p.is_absolute() or '..' in p.parts or not m.isfile() or m.issym() or m.islnk():
            raise SystemExit('ARCHIVE_MEMBER_TYPE_OR_PATH_REJECTED')
print('ARCHIVE_ALLOWLIST_OK')
PY
sudo tar -xf /var/lib/vixana-gate6-probe/candidate.tar -C /opt/vixana-gate6-probe/current --no-same-owner --no-same-permissions
sudo chown -R root:root /opt/vixana-gate6-probe/current
sudo find /opt/vixana-gate6-probe/current -type d -exec chmod 0555 '{}' +
sudo find /opt/vixana-gate6-probe/current -type f -exec chmod 0444 '{}' +
sudo /usr/bin/python3 -I -S - /opt/vixana-gate6-probe/current <<'PY'
import hashlib, json, os, sys
from pathlib import Path
root = Path(sys.argv[1])
manifest = json.loads((root / 'manifest.json').read_text())
expected = set(manifest['source_sha256']) | {'manifest.json'}
actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()}
if actual != expected:
    raise SystemExit('INSTALLED_MEMBER_SET_MISMATCH')
for name, digest in manifest['source_sha256'].items():
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
        raise SystemExit('INSTALLED_SOURCE_HASH_MISMATCH')
print('INSTALLED_SOURCE_MANIFEST_OK')
PY
test "$(getenforce)" = Enforcing
```

Before the host probe, run the production coordinator watchdog checks. These are
non-fit tests and must show the production terminal reason and descendant cleanup:

```bash
timeout -k 3s 30s pytest -q \
  tests/v6/test_gate6_worker.py::test_child_process_timeout_contained \
  tests/v6/test_stage3_b0_os_resources.py::test_os_enforced_no_fit_timeout_and_orphan_cleanup
```

Run the main no-fit probe with a **75-second external timeout** and a **60-second systemd limit**. The transient unit name is fixed for evidence retrieval.

```bash
set +e
sudo timeout -k 5s 75s systemd-run --unit=vixana-gate6-probe-no-fit-20261026 --wait --pipe --collect \
  -p 'User=root' -p 'Group=root' \
  -p 'Delegate=cpu memory pids' \
  -p 'CapabilityBoundingSet=CAP_SETUID CAP_SETGID' \
  -p 'AmbientCapabilities=CAP_SETUID CAP_SETGID' \
  -p 'NoNewPrivileges=yes' -p 'PrivateNetwork=yes' \
  -p 'RestrictAddressFamilies=AF_UNIX' -p 'ProtectHome=yes' \
  -p 'ProtectSystem=strict' -p 'ProtectControlGroups=yes' \
  -p "BindPaths=/sys/fs/cgroup/system.slice/vixana-gate6-probe-no-fit-20261026.service:/run/vixana-gate6-probe/cgroup" \
  -p 'RuntimeDirectory=vixana-gate6-probe' -p 'RuntimeDirectoryMode=0700' \
  -p 'MemoryMax=256M' -p 'MemorySwapMax=0' -p 'TasksMax=32' \
  -p 'CPUQuota=200%' -p 'RuntimeMaxSec=60s' -p 'TimeoutStopSec=5s' \
  -p 'KillMode=control-group' -p 'UMask=0077' \
  -E PHYSICAL_FIT_AUTHORITY=0 -E VIXANA_CGROUP_MOUNT=/run/vixana-gate6-probe/cgroup \
  /usr/bin/python3 -I -S /opt/vixana-gate6-probe/current/probe.py \
  2>&1 | tee artifacts/stage3_b0_direct_gate6_probe_20261026/owner_no_fit.log
PROBE_RC=${PIPESTATUS[0]}
set -e
printf 'probe_rc=%s\n' "$PROBE_RC"
```

If and only if `PROBE_RC=0` and every `PROBE_STEP` has the required evidence, run the separate systemd emergency timeout check. It is not the production Gate 6 watchdog. Its expected outcome is systemd timeout, and its journal must show termination; a successful exit is a **failure** of this check.

```bash
set +e
sudo timeout -k 5s 15s systemd-run --unit=vixana-gate6-probe-watchdog-20261026 --wait --pipe --collect \
  -p 'User=root' -p 'Group=root' -p 'NoNewPrivileges=yes' \
  -p 'CapabilityBoundingSet=' -p 'AmbientCapabilities=' \
  -p 'PrivateNetwork=yes' -p 'RestrictAddressFamilies=AF_UNIX' \
  -p 'ProtectHome=yes' -p 'ProtectSystem=strict' -p 'ProtectControlGroups=yes' \
  -p "BindPaths=/sys/fs/cgroup/system.slice/vixana-gate6-probe-watchdog-20261026.service:/run/vixana-gate6-probe/cgroup" \
  -p 'RuntimeDirectory=vixana-gate6-probe' -p 'RuntimeDirectoryMode=0700' \
  -p 'MemoryMax=64M' -p 'TasksMax=4' -p 'UMask=0077' \
  -p 'RuntimeMaxSec=2s' -p 'TimeoutStopSec=2s' -p 'KillMode=control-group' \
  -E PHYSICAL_FIT_AUTHORITY=0 -E VIXANA_CGROUP_MOUNT=/run/vixana-gate6-probe/cgroup \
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

The transient units have no installed unit files. Before installation, record the
SELinux mode, module list, and a hash of `/etc/systemd/system` file metadata. After
capturing logs, stop any remnant and require every cleanup assertion below. A
cleanup failure preserves the installed package and all evidence for investigation;
the deletion commands must not run.

```bash
sudo systemctl stop vixana-gate6-probe-no-fit-20261026.service vixana-gate6-probe-watchdog-20261026.service 2>/dev/null || true
! systemctl is-active --quiet vixana-gate6-probe-no-fit-20261026.service
! systemctl is-active --quiet vixana-gate6-probe-watchdog-20261026.service
if sudo ps -eo pid=,args= | grep -F '/opt/vixana-gate6-probe/current/probe.py' | grep -v grep; then
  echo 'CLEANUP_FAILED_PROBE_PROCESS_REMAINS' >&2; exit 1
fi
if sudo find /sys/fs/cgroup -maxdepth 8 -type d -name 'vixana-gate6-*' -print -quit | grep -q .; then
  echo 'CLEANUP_FAILED_PROBE_CGROUP_REMAINS' >&2; exit 1
fi
test "$(getenforce)" = Enforcing
sudo semodule -lfull > /tmp/vixana-gate6-modules.after
sudo sha256sum /tmp/vixana-gate6-modules.after
sudo test -f /opt/vixana-gate6-probe/current/manifest.json
# Compare these with the pre-install baseline before deleting anything.
sudo find /etc/systemd/system -xdev -type f -printf '%p %s %T@\n' | sort | sha256sum | sudo tee /var/lib/vixana-gate6-probe/final/systemd-files.sha256 >/dev/null
sudo semodule -lfull | sudo tee /var/lib/vixana-gate6-probe/final/selinux-modules >/dev/null
sudo sha256sum /var/lib/vixana-gate6-probe/final/selinux-modules | sudo tee /var/lib/vixana-gate6-probe/final/selinux-modules.sha256 >/dev/null
cmp /var/lib/vixana-gate6-probe/baseline/systemd-files.sha256 /var/lib/vixana-gate6-probe/final/systemd-files.sha256
cmp /var/lib/vixana-gate6-probe/baseline/selinux-modules.sha256 /var/lib/vixana-gate6-probe/final/selinux-modules.sha256
test "$(sudo cat /var/lib/vixana-gate6-probe/baseline/selinux-enforce)" = "$(getenforce)"
sudo rm -rf -- /opt/vixana-gate6-probe/current
sudo rmdir /opt/vixana-gate6-probe
sudo rm -f -- /var/lib/vixana-gate6-probe/candidate.tar
sudo rm -rf -- /var/lib/vixana-gate6-probe/baseline /var/lib/vixana-gate6-probe/final
sudo rmdir /var/lib/vixana-gate6-probe
getenforce
```

The owner must report both command return codes, per-step kernel records, journal timeout event, fresh AVCs, worker `/proc` identity, tree cleanup, and final host state. **No protected-host qualification is claimed until that evidence is independently reviewed.**
