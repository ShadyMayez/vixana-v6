# Current investigation status — 2026-10-29

**Result:** `REPRODUCTION_NOT_ESTABLISHED`.

## Confirmed

- Attempt-09's parent `systemd-run` completed and the manager reached its
  pre-worker checks. The worker launcher then returned exit 1 with
  `Failed to start transient service unit: Connection reset by peer` before a
  complete worker challenge was received.
- The attempt's recorded command lines and bounded stdout/stderr remain in the
  original checkout at
  `/home/shady/Vixana-V6-automl/artifacts/stage3_b0_direct_gate6_probe_20261026/remediated-no-fit-20261029-handshake-attempt-09-ddb6a3dfd147583a/`.
- The exact nested command includes `--wait --pipe --collect`, an empty
  capability bounding/ambient set for the worker, and the Attempt-09 worker
  resource and namespace properties. Parent and worker properties are
  transcribed into `profile.example.json` from the logged commands and current
  production operation registry.
- The production audit-window date-formatting defect was fixed separately in
  `tools/release_engineering/stage3_b0_probe_lifecycle.py`; its relevant test
  is in `tests/v6/test_stage3_b0_probe_lifecycle.py`.

## Harness corrections in this copy

- Guard tests mock root identity, so they test the VM and marker guards rather
  than failing earlier on the developer's unprivileged UID.
- `ausearch` gets both bounded endpoints in the verified C-locale date format.
- The profile matches the recorded Attempt-09 parent/worker launch properties,
  and the parent cgroup bind source is substituted using the generated unit
  name.
- Per-case exact-unit cleanup results are captured in the JSON record.
- The local test/self-test paths do not invoke `systemd-run`, install files,
  provision a guest, touch the protected host, or run a worker.
- Offline verification in the repository: **23 unit tests passed**, Python
  compilation passed, the structural self-test passed, and all six source
  entries in `SHA256SUMS` verified.

## Review of reconstructed v2 ZIP

- ZIP SHA-256: `ec895bc683eed2342f41ba3bc92c0f60c5b0170d7dad5a559c6510d9902ddebc`;
  its six listed source/document hashes match its internal `SHA256SUMS`.
- It is not byte-identical to this repository-local harness. Its profile adds
  parent `OOMPolicy=kill` and worker `MemoryOOMGroup=yes`; Attempt-09's recorded
  commands instead show no parent OOMPolicy, worker `OOMPolicy=kill`, and no
  `MemoryOOMGroup`. Its `ausearch` dates use four-digit years, conflicting with
  the observed successful C-locale syntax. Those reconstructed values were not
  adopted.
- Adopted the additional guest SELinux/cgroup-v2 preconditions, exact
  allowlisting for the lab `BindPaths`, validated dynamic parent-unit binding,
  and cleanup in a `finally` path that records diagnostic exceptions. Tests
  exercise these behaviors without writing outside the repository or invoking
  systemd.

## Still unknown

- No independent disposable Fedora VM has run this matrix. No PID 1/D-Bus
  transport trace or matching runtime failure reproduction exists.
- The current machine is the protected `fedora` host (`machine-id
  1c21f35cb3e7416e8af468e069409c65`; `systemd-detect-virt` reports `none`).
  This host has `/dev/kvm`, but no `qemu-system-x86_64`, `virt-install`, or
  `virsh` binary and no Fedora/systemd image in the local Podman image list.
  These facts do not authorize installing virtualization or running a
  container-based substitute here.
- The logs localize the failure to the nested transient-unit request/response
  path, but do not establish which peer closed the connection or why.
- No production source fix is justified yet. Attempt-09 remains a consumed,
  failed no-fit qualification; Gate 6 is not qualified.

## Minimum next action

Run the bounded marker-only matrix from this exact harness on an independently
hosted disposable Fedora 44 VM with systemd, cgroup v2 and SELinux Enforcing.
Record version and policy differences from the protected host. Never run the
matrix on the protected Fedora workstation, and do not treat a harness pass as
Gate 6 authorization or qualification.

`PHYSICAL_FIT_AUTHORITY=0`; `fit_allowed=false`.
