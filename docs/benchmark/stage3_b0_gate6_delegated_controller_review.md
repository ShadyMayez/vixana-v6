# Stage 3 B0 Gate 6 delegated-controller review

**Status: OWNER/SECURITY DECISION REQUIRED — NOT HOST-QUALIFIED**
**Fit authority: `PHYSICAL_FIT_AUTHORITY=0`**

## Observed failure

The latest reported transient probe saw the bind destination as writable while
the host cgroup mount was read-only. It then stopped with status 20 because
`cpu` was absent from the delegated unit's `cgroup.subtree_control`. The probe
did not reach child-cgroup control readbacks or ancestor/sibling write
rejection. Its raw host log is not in evidence custody. This remains partial
reported evidence, not a successful qualification.

## Smallest proposed change

Keep the transient manager's existing `Delegate=cpu memory pids` scope and
request Owner/security review to add exactly:

```ini
DelegateSubgroup=gate6-manager
```

The reported host runs systemd 259, which supports this property. The
subgroup keeps the manager process out of the delegated service parent so it
can enable domain controllers under cgroup v2's no-internal-process rule.
The application change in `backend/automl/v6/gate6_os_resources.py` checks
that only `cpu`, `memory`, and `pids` are available, enables only those that
are missing in the exact protected delegated parent, and requires kernel
readback before creating a worker cgroup. Unprotected construction never
writes `cgroup.subtree_control` and fails closed when a controller is
disabled. No new capability, controller, ancestor write, or sibling write is
proposed.

`Delegate=` makes requested controllers available to the delegatee; the
delegatee must enable them in its own `cgroup.subtree_control`. See the
[systemd cgroup delegation guidance](https://systemd.io/CGROUP_DELEGATION/),
[systemd resource-control properties](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html),
and [Linux cgroup v2 controller rules](https://docs.kernel.org/admin-guide/cgroup-v2.html).

## Required fresh host evidence after renewed authorization

- Prove `cpu`, `memory`, and `pids` are available; request only missing
  controllers and capture complete readback.
- Create a child under the exact delegated subtree; write each authorized
  memory, swap, OOM-group, PID, and CPU control; read each value back exactly.
- Prove writes to a parent/ancestor and a sibling subtree are rejected.
- Prove the worker is in the child subgroup, has the fixed non-root identity,
  and has no capabilities; preserve the existing no-new-privileges boundary.
- Keep SELinux Enforcing. Any AVC denial, controller mismatch, timeout,
  unexpected process, or failed cleanup stops the attempt.
- Verify child process-tree kill, child-cgroup removal, transient-unit
  inactivity/removal, and complete rollback. Preserve raw stdout/stderr and
  journal evidence under a new immutable probe identity.

## Decision to renew

Before any host probe, the delegated-host Owner and Security approver must
explicitly approve the exact property addition `DelegateSubgroup=gate6-manager`
alongside the existing `Delegate=cpu memory pids`, the updated inert probe
payload hash, the bounded timeout, and the positive/negative checks above.
That approval must identify the exact host, unit scope, operator, and evidence
custodian. No previous approval or partial report is treated as renewed
authorization. This note is a review packet only; it contains no approved
privileged command and no host operation was performed.

## Software evidence

Pure temporary-file tests cover the controller-selection and readback logic,
including unavailable controllers, disabled controllers without protected
authority, and rejected writes. They do not emulate kernel cgroup semantics
or qualify a host. Until the renewed host procedure passes, protected Gate 6
remains blocked.
