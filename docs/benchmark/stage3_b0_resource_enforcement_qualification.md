# Stage 3 B0 resource boundary and protected-host qualification

`PHYSICAL_FIT_AUTHORITY=0`. This milestone ran only bounded, disposable Python
probes. It started no broker, real worker, Core learner, preprocessing fit, or
benchmark. The compact, source-pinned result is
[`stage3_b0_os_resource_qualification.json`](stage3_b0_os_resource_qualification.json).
The detailed local record is ignored output at
`artifacts/stage3_b0_os_resource_qualification/record.json`.

## Implemented boundary and observed no-fit behavior

The real worker coordinator requires registered Gate 6 authority, the exact
approved policy, a root-owned cgroup v2 parent with delegated CPU, memory, and
pids controllers, and the fixed protected B0 slot directory
`/var/lib/vixana-stage2/runs`. It attaches a gated launcher before allowing
the worker to read the request. It writes and verifies `memory.max`,
`memory.swap.max=0`, `memory.oom.group=1`, and `cpu.max`; it records kernel
memory, CPU, OOM, and task peaks and uses `cgroup.kill` to empty the full tree.
The slot uses `flock` bound to the commitment and retains stale cgroup identity
if cleanup fails. A real worker does not inherit the writable slot descriptor.
The protected manager must drop the gated subprocess to the existing
`vixana-stage2-worker` UID/GID, clear supplementary groups, and verify all four
UID/GID fields, zero inherited/permitted/effective/ambient capabilities, and
`NoNewPrivs=1` before releasing it. Root-owned mode-0700 cgroup directories
keep that worker from changing its limits. Missing credential-drop capability
fails before B0 intake. These source checks grant no authority. The protected
installation has not exercised them.

The disposable user-slice probe on kernel `7.2.10-200.fc44.x86_64` observed:

| No-fit case | Exit | Memory peak | OOM kills | CPU throttles | Peak tasks | Tree empty |
|---|---:|---:|---:|---:|---:|---:|
| Within 64 MiB | 0 | 12,201,984 B | 0 | 0 | 1 | yes |
| Over 64 MiB | -9 | 67,108,864 B | 2 | 0 | 1 | yes |
| Descendant over 64 MiB | -9 | 67,108,864 B | 3 | 0 | 2 | yes |
| Wall timeout | -9 | 3,674,112 B | 0 | 0 | 1 | yes |
| Four CPU competitors under one-core quota | 0 | 20,819,968 B | 0 | 10 | 5 | yes |
| Four threads plus leader | 0 | 4,710,400 B | 0 | 0 | 5 | yes |

Swap peak was zero in all six cases. The timeout flag was true only in the
wall-time case (0.51 seconds with a 0.5-second limit). Separate tests verified
kernel-limit tampering refusal, unavailable cgroup refusal, cross-process
exclusive reservation, crash release, refusal of a stale reservation with
a live cgroup, and refusal of a different commitment on a stale lock.
`pids.peak` counts tasks, including threads; two-core CPU quota
limits aggregate capacity but does not prohibit more than two threads. There
is no qualified CPU affinity or protected-host thread policy yet. An explicit
`pids.max` is not installed because an approved maximum task count does not
exist; task peaks are observations, not task-count enforcement.

## Host finding and proposed protected changes

SELinux is enforcing. The installed socket and service are inactive; the
socket unit is static. The socket is configured at
`/run/vixana-stage2/local-broker.sock`, mode `0660`, group
`vixana-stage2-read`; the runtime directory is root-owned, mode `0750`, and
labelled `vixana_stage2_runtime_t`. `matchpathcon` expects the same type for
the socket path. The service requests `vixana_stage2_broker_t`. The historical
AVC in `artifacts/stage2_corrected_priority_a_preparation/PRIORITY_A_EXECUTION_REPORT.md`
specifically denied `init_t` `{ create }` on
`vixana_stage2_broker_t:unix_stream_socket`. The local policy source allows
the broker domain to create its own socket but lacks the systemd-to-broker
socket create permission. That is the narrow source-level explanation for the
recorded denial, not proof that the installed compiled policy matches source
or that no further denial exists. Unprivileged access could not read the
installed module store or audit log, and no new activation was attempted.

For separate owner and SELinux review, the proposed policy-source addition is
exactly:

```diff
 allow init_t vixana_stage2_broker_t:process transition;
+allow init_t vixana_stage2_broker_t:unix_stream_socket create;
 allow init_t vixana_stage2_worker_t:process transition;
```

It permits systemd `init_t` to create a Unix stream socket carrying the
broker socket type. It does not grant listen, accept, connect, file write, or
broker activation, but any SELinux grant broadens `init_t` authority over
objects of this target type. The owner must first compare the installed
module with reviewed source, build and review the exact module delta, and
retain the current package for rollback. Only after separate approval should
an administrator install it, inspect fresh AVCs, and test the inactive socket
under a no-fit activation plan. Rollback is to stop the candidate socket,
restore the saved prior policy module, reload policy, and confirm the prior
inactive state and labels. Do not run `audit2allow` as a blanket fix.

The installed service also reports `Delegate=no` and
`ProtectControlGroups=yes`. It cannot presently supply the required
root-owned delegated cgroup parent. The candidate systemd service delta for
separate security review is:

```ini
[Service]
Delegate=cpu memory pids
ProtectControlGroups=no
```

This gives the broker service write access to its delegated cgroup subtree,
which expands its host control surface. The parent path, ownership,
`cgroup.subtree_control`, controller readback, placement of the actual worker,
and cleanup must be qualified on the protected host before a real attempt.
Rollback is removal of the drop-in, daemon reload, and verification that
`Delegate=no` and `ProtectControlGroups=yes` are restored. The fixed B0 slot
directory must also be verified root-owned and not group or world writable;
its permissions were inaccessible to this unprivileged session. Neither
candidate change was applied.

The installed worker account is UID/GID `61002`; the broker unit currently has
an empty capability bounding set and empty ambient capabilities. The direct
Gate 6 launcher therefore cannot currently perform its required UID/GID drop.
For this direct launch path, the additional candidate service delta requiring
separate owner/security approval and protected no-fit qualification is:

```ini
[Service]
CapabilityBoundingSet=CAP_SETUID CAP_SETGID
AmbientCapabilities=CAP_SETUID CAP_SETGID
```

Keep `NoNewPrivileges=yes` and all other existing restrictions. These two
capabilities permit the trusted coordinator to change subprocess identity;
compromise of that coordinator would gain those identity-changing powers.
Qualification must verify the broker's effective capability set and confirm
that the launched worker has none of these capabilities, no supplementary
groups, cannot write cgroup controls or open the protected lock, and cannot
regain privilege. Source verification rejects a worker retaining privileges.
Rollback removes this capability override, reloads the unit, and confirms
both capability sets are empty again. The historical Stage 2 planner instead
uses a systemd transient service with a fixed worker UID and
`ProtectControlGroups=yes`; that is not yet a qualified Gate 6 Core launcher
and must not be silently substituted. No capability or credential change was
performed here; only pure validation fixtures tested these checks.

The safe next host procedure, after separate owner approval, is: capture the
installed policy and unit hashes; review and apply only the approved deltas;
activate the broker socket with a no-fit health request; inspect fresh AVCs
and socket label; run the six bounded scripted cgroup probes under the
protected delegated parent and fixed slot, using the verified unprivileged
worker identity; verify a second process is denied
the slot and that all trees are empty; stop the candidate units and preserve
the read-only evidence. Do not register a scientific commitment or start a
real worker during this qualification.

## Complete 300-second slot

Gate 6 now records the batch clock before Mainline intake. The clock includes
intake, preprocessing, worker launch, all 17 planned fits, locked finalist
refit, and finalization. The existing 30-second finalization reserve leaves
270 seconds. A uniform 20-second ceiling would require 340 seconds and is
rejected before intake. Mainline also refuses each fit if the remaining
usable time cannot reserve all remaining planned ceilings. A failed or timed
out candidate consumes wall time and is not automatically retried. Gate 6
keeps per-attempt and complete-slot deadline checks; no attempt receives a
fresh 300 seconds. The fixed coordinate count and evaluation strategy remain
unchanged.

One deterministic proposal for Science and owner approval is **14 seconds per
attempt** for all 17 coordinates, including the locked refit. This reserves
238 seconds for attempts, 30 seconds for finalization, and 32 seconds for
intake, launch, and other inter-fit work. It is a scheduling proposal only;
the physical Core runtime has not been tested, and the proposal may be too
short to complete Core. The failure/timeout policy and exact resource and
hardware approval also remain open.

The first-fit preflight remains blocked. Disposable no-fit success does not
qualify the protected broker, real worker runtime, physical fit, or scientific
benchmark.

The complete-slot clock is enforced by admission/refusal and finalization
checks in Mainline; it is not an asynchronous watchdog for coordinator intake
or finalization code. Protected deployment must also demonstrate a supervised
whole-slot deadline covering the coordinator, plus its termination grace.
Per-attempt cgroup cleanup and subprocess timeouts alone do not prove that
whole-slot watchdog. This remains part of protected runtime qualification;
no claim that physical Core completes inside 300 seconds is made.
