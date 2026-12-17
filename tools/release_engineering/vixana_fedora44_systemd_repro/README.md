# VIXANA V6 — Fedora 44 nested `systemd-run` reproduction harness

**Status: portable offline harness only. No live Fedora VM test has been performed.**

## Purpose

Attempt-09 returned **`Connection reset by peer`** from a nested `systemd-run`
`StartTransientUnit` call and did not establish a worker handshake. The currently
available evidence does **not** identify the peer that closed the connection,
or prove that `--pipe` or file-descriptor passing is responsible.

This standalone test package runs nine short, **marker-only** `systemd-run`
comparisons on a **disposable Fedora 44 VM**, records bounded launcher output,
selected journal/PID 1/audit evidence and a process/stdio summary, and leaves
VIXANA's production repo, signing system and previous attempts alone.

It is deliberately **not** a production Gate 6 probe or qualification.

## Current repository evidence

- Attempt-09's actual parent launcher arguments remain in the original
  checkout at `/home/shady/Vixana-V6-automl/artifacts/stage3_b0_direct_gate6_probe_20261026/remediated-no-fit-20261029-handshake-attempt-09-ddb6a3dfd147583a/main-status.txt`.
- Its actual worker launcher arguments and `Connection reset by peer` error
  are recorded in that original attempt directory's `main-stderr.log`.
- `profile.example.json` now reflects those recorded parent/worker properties;
  `{UNIT}` is replaced with each generated parent unit identity for `BindPaths`.
- The protected Fedora workstation is **not** an authorized reproduction VM.
  Do not run `arm` or `run` on it. A separate disposable Fedora VM is still
  required before any systemd matrix execution.

## Safety controls

- `run`, `arm` and `_inner` refuse to work unless PID 1 is systemd, VM
  virtualization is detected, `/etc/os-release` identifies **Fedora 44**, and
  the current machine ID is different from the protected Fedora host ID. They
  also require SELinux Enforcing and cgroup-v2 `cpu`, `memory`, and `pids`
  controllers.
- An additional **root-owned mode-0600 marker** is required, bound to the VM's
  machine ID. `arm` requires an explicit disposable-VM acknowledgement.
- The matrix spawns only `/usr/bin/python3 -c` marker commands. No VIXANA
  workers, datasets, fitting, scoring, signing, or authorization.
- Units are named `vixana-repro-<random>-<case>-<p|w>.service`; cleanup stops
  only those exact units. There are no wildcard stops or policy changes.
- Process stdout/stderr capture is limited to 32 KiB per stream **during**
  execution; bounded logs, wall-clock timeouts, exact command/result evidence.
- It does **not** change SELinux modes, PID 1 logging settings, cgroup global
  settings, trust pins, or authorizations.
- Parent and worker profile settings are copied from the Attempt-09 logged
  commands, including the worker's `OOMPolicy=kill` and the parent's dynamic
  cgroup `BindPaths`. Baseline matrix cases intentionally omit those settings;
  only the restricted/delegated cases apply the profiled parent. This is a
  launcher-property reproduction, not a full reproduction of VIXANA's process,
  observer handshake, boot layout, SELinux policy, or audit setup.
- The audit query uses the bounded start and end times and C-locale-compatible
  two-digit-year syntax. Every exact-unit stop result is retained in each case
  record. Exact-unit cleanup runs even if evidence collection raises an error;
  that error and the cleanup results are written into the case record.

## 1. Prepare an independent Fedora 44 guest

Use an existing authorized **independent virtualization host** (not the
protected VIXANA Fedora workstation), create a disposable Fedora 44 VM, and
configure a console/SSH entry method. Follow the official image and checksum
signature instructions. Do not pass private owner keys or the VIXANA dataset
into the guest.

Target guest attributes:

- Fedora Linux 44 x86_64; systemd `259.9-1.fc44` if that exact build is
  obtainable; preserve and record any version differences.
- SELinux **Enforcing** and the matching Fedora SELinux policy.
- Unified cgroup v2, a functioning systemd PID 1/system bus, and adequate
  permissions for bounded transient services and journal/audit observation.
- Suggested disposable resources: 2 virtual CPUs, 3 GiB RAM, 15 GiB free
  disk, and snapshot/revert support. These are provisioning suggestions, **not**
  the Gate 6 worker limits.

## 2. Install **inside the VM only**

Copy the extracted directory into the VM (e.g. using `scp`) and, from the VM,
run as the authorized VM administrator:

```bash
sudo install -d -m 0755 /opt/vixana-repro-lab
sudo install -m 0644 repro.py profile.example.json summarize.py /opt/vixana-repro-lab/
sudo python3 /opt/vixana-repro-lab/repro.py selftest
```

For the production-profile comparisons, provision the **throwaway guest-only**
worker account to match UID/GID `61002` if it does not already exist:

```bash
getent group 61002 || sudo groupadd --gid 61002 vixana-stage2-worker
getent passwd vixana-stage2-worker || sudo useradd --system --uid 61002 --gid 61002 --no-create-home --shell /usr/sbin/nologin vixana-stage2-worker
```

Install `audit` (for `ausearch`) and optionally `strace`, if those packages
are available in the guest. The harness marks unavailable audit tooling as
unavailable rather than reporting a false absence of denials.

First compare the **exact Attempt-09 parent and worker unit properties**
against `profile.example.json`. Make an independent VM-only `profile.json`
with those verified settings; no production repo edits are required.

## 3. Arm and execute (guest only)

Review the VM identity and available features. Then run:

```bash
sudo python3 /opt/vixana-repro-lab/repro.py arm --ack I_AM_IN_A_DISPOSABLE_FEDORA_VM
sudo python3 /opt/vixana-repro-lab/repro.py run \
  --profile /opt/vixana-repro-lab/profile.json \
  --output /var/tmp/vixana-repro-lab01
sudo python3 /opt/vixana-repro-lab/summarize.py /var/tmp/vixana-repro-lab01
```

Optional: add `--strace` for **client-side** syscall observations where strace
is installed and allowed. It does **not** trace PID 1, and strace itself may
alter timing. First establish a no-tracing baseline.

Do not claim that a successful marker test proves the original production
handshake will work: it isolates `systemd-run` behavior, not the full worker.

## 4. Comparison matrix

| Test | What varies from the nearby case |
|---|---|
| `direct_plain` | Direct, unprivileged-properties `systemd-run` baseline from VM operator |
| `nested_plain` | One nested manager service, without worker `--wait` or `--pipe` |
| `nested_wait` | Nested worker with `--wait` but no `--pipe` |
| `nested_pipe` | Nested worker with `--pipe` but no `--wait` |
| `nested_wait_pipe` | Nested worker with both `--wait` and `--pipe` |
| `nested_wait_pipe_devnull` | Above with `/dev/null` for stdio |
| `nested_wait_pipe_inherit` | Above with inherited parent standard descriptors |
| `nested_wait_pipe_restricted` | Add proposed parent/worker restrictions but omit delegation |
| `nested_wait_pipe_delegated` | Add the profile delegation properties |

**Important comparison caveat:** The outer parent itself is launched via
`--wait --pipe --collect` to get its diagnostic JSON. Thus this matrix varies
**the nested worker's** flags; it does not isolate the outer parent's stdio
flags. Additional focused experiments can follow if evidence points there.

A lack of a stdout marker is expected in some no-`--pipe` cases. Inspect the
recorded worker journal, launch exit codes, and unit state before classifying.

## 5. Evidence and interpretation

Each run generates a unique run ID and a root-only output directory containing:

- `inventory.json`: Fedora, systemd, policy, SELinux, cgroup, VM identity,
  profile hash; `host_comparability_verified` deliberately set `false`.
- `<case>.json`: exact marker-only commands, process status, bounded stdout,
  stderr, SHA-256 of streams, relevant unit journals, PID 1 journals, selected
  unit readbacks and available AVC audit query.

Inspect the earliest failing boundary. For a `Connection reset by peer` case,
compare whether (a) PID 1 saw the job, (b) any transient unit was created,
(c) stdio type changed, (d) `strace` reported a failed `sendmsg` / `recvmsg`,
and (e) a relevant AVC exists. Where observations are missing, label the
source **unknown**, not exonerated.

If a marker-only case fails only when `--pipe` is present, that supports
narrowing the cause toward descriptor transfer; it is not by itself proof
of a particular PID 1, D-Bus, or SELinux implementation bug.

Archive the results on the authorized independent VM and have the engineer
review them before any Attempt-10 packaging. Do not upload private data,
secrets, or unrelated journald entries.

## Local tests and provenance

Run on any Python 3 environment (no Fedora guest needed):

```bash
python3 -m unittest discover -s tests -v
python3 -m py_compile repro.py summarize.py
```

The safety/unit tests verify code paths only; **they do not prove Fedora
systemd behavior**. There is no production signature, host authorization or
Gate 6 qualification in this package.

## Minimum external dependency

Provide an **independently hosted disposable Fedora 44 VM**, with authorized
root access, and make this package available inside it. Without such a VM the
live reproduction remains unestablished. Do not substitute the protected
Fedora host or attempt to reuse any consumed one-use decision.
