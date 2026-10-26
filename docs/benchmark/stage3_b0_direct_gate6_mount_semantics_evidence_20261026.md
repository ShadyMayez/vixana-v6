# Direct Gate 6 mount-semantics evidence — 2026-10-26

## Scope

This was the owner-authorized disposable root transient-unit boundary probe only.
It did not install the probe archive, change SELinux or persistent systemd state,
run a no-fit workload, or perform fitting or prediction.

## Observed result

The unit exited with `status=20` at the delegated-controller check:

```text
boundary_probe_rc=20
MISSING_DELEGATED_CONTROLLER=cpu
```

The probe therefore did not create or configure a child cgroup and did not claim
qualification.

The mount observations were:

```text
/run/vixana-gate6-boundary/cgroup  cgroup  rw,nosuid,nodev,noexec,relatime,seclabel,nsdelegate,...
/sys/fs/cgroup                     cgroup  ro,nosuid,nodev,noexec,relatime,seclabel,nsdelegate,...
```

This positively demonstrates that the exact bind destination was writable while
the host cgroup hierarchy was read-only inside the unit. However, the destination
`cgroup.subtree_control` was empty even though `cgroup.controllers` listed
`cpuset cpu io memory hugetlb pids rdma misc dmem`. The requested `cpu memory pids`
delegation was therefore not demonstrated.

SELinux reported `Enforcing`, and the post-probe AVC query reported `<no matches>`.
The probe exited before the ancestor/sibling write checks, child readback, and
child removal checks. No additional permission or capability was applied.

The follow-up cleanup check reported `inactive` with return code 4 for the
transient unit, no remaining `vixana-gate6-boundary-*` cgroup, and the expected
exit-20 journal record. Cleanup therefore passed.

## Disposition

**FAIL-CLOSED / BLOCKED.** Do not retry with altered unit properties or additional
permissions under this authorization. First verify transient-unit cleanup and
then revise the reviewed design or obtain a new owner authorization that names
the exact change. `PHYSICAL_FIT_AUTHORITY=0` remains in force.
