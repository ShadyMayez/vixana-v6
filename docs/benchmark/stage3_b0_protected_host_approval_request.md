# Stage 3 B0 protected-host approval request

Status: **Phase A complete; owner, security, and administrator approval
pending.** `PHYSICAL_FIT_AUTHORITY=0`. No privileged change, broker
activation, worker launch, model fit, prediction, benchmark, or scientific
authorization was performed.

The machine-readable preparation record is
[`stage3_b0_protected_host_preparation.json`](stage3_b0_protected_host_preparation.json),
digest `ee543554c2bb7c777b4863d636275a60493500f26a615ced8f2b09576068afe7`.
The observed host is Fedora kernel `7.2.10-200.fc44.x86_64` with SELinux
`Enforcing`. Both broker units are inactive; the socket unit is static. The
runtime directory has the expected `vixana_stage2_runtime_t` label. The
service is root-owned, has `Delegate=no`, `ProtectControlGroups=yes`, empty
capability sets, and `NoNewPrivileges=yes`. The protected run directory could
not be inspected as the unprivileged caller; its required state is root-owned
and mode `0700` or stricter.

## Exact changes requested for review

1. Review and, if accepted, add this single SELinux rule to the reviewed
   `vixana_stage2` module:

   ```selinux
   allow init_t vixana_stage2_broker_t:unix_stream_socket create;
   ```

   This permits systemd `init_t` to create the broker Unix stream socket type.
   It does not grant listen, accept, connect, or broker file access. The
   installed compiled module must be compared with the reviewed source before
   installation. No `audit2allow` output is accepted as a substitute.

2. Review a service drop-in containing exactly:

   ```ini
   [Service]
   Delegate=cpu memory pids
   ProtectControlGroups=no
   CapabilityBoundingSet=CAP_SETUID CAP_SETGID
   AmbientCapabilities=CAP_SETUID CAP_SETGID
   ```

   The first two settings allow the trusted broker to create and manage its
   delegated cgroup subtree. The two capabilities permit the coordinator to
   launch the existing non-root `vixana-stage2-worker` account (UID/GID
   `61002`). The worker must receive no supplementary groups, no inherited,
   permitted, effective, or ambient capabilities, and `NoNewPrivs=1`. The
   broker's new capability surface is limited to identity changes and must be
   accepted as a deliberate trust decision.

## Required approval record

Approval must identify the exact SELinux rule and all four systemd properties,
the administrator who may apply them, the qualification window, and the
rollback owner. Approval of host qualification does not approve a Core fit,
dataset admission, seed, positive class, preprocessing, metric, hardware
parity, or timing policy.

## Bounded qualification after approval

Before applying anything, save the current unit properties, unit hashes,
policy-module identity, runtime labels, ownership, and an inactive-workload
check. Apply only the approved deltas. Then perform the following no-fit
checks under an external timeout:

- socket creation, label, and broker health response;
- delegated `cpu`, `memory`, and `pids` controllers;
- `memory.max`, `memory.swap.max=0`, `cpu.max`, OOM-group, and descendant cleanup;
- worker UID/GID `61002`, zero capabilities, no supplementary groups, and `NoNewPrivs=1`;
- inability of the worker to open the protected slot lock or change cgroup controls;
- cross-process slot exclusion, stale-lock refusal, and stale-cgroup refusal;
- whole-slot watchdog behavior and terminal receipt cleanup.

Unexpected AVCs, policy mismatches, privilege retention, limit tampering, or
cleanup failures stop the qualification and preserve diagnostics. No scientific
Gate 6 authorization may be created for these checks.

## Rollback

Stop the candidate socket and service, restore the saved SELinux module and
reload policy, remove the systemd drop-in, daemon-reload, and verify
`Delegate=no`, `ProtectControlGroups=yes`, empty capability sets, inactive
units, prior labels, and prior ownership. Preserve the before/after hashes and
the qualification record.

## Scheduling decision still open

The current 300-second complete slot cannot fund 17 operations at 20 seconds
each plus the 30-second finalization reserve. Option A retains 300 seconds and
proposes an unapproved uniform 14-second ceiling, increasing engineering-smoke
timeout risk. Option B requests a larger engineering-smoke budget and requires
a revised policy and handoff digest plus fresh owner and Science approval.
Neither option is approved, and the Core portfolio and selection algorithm stay
unchanged.
