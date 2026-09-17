---
name: liveness-reports-the-past
description: "0-LIVE — a liveness check reports a process's past, not its current configuration; systemctl said active while the interpreter it needed was already unreachable"
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# 0-LIVE — a liveness check reports a process's past, not its current configuration

On 2026-08-25 I repointed `/srv/vixana/backend/.venv312/bin/python3.12` at an interpreter
under `/home/shady`. That venv is **also the `ExecStart` interpreter of `vixana-runner`
itself** (via `BindReadOnlyPaths=/srv/vixana:/opt/vixana-runner/source`), and the unit sets
`ProtectHome=yes`, so the service could no longer see its own interpreter.

Everything said fine:

- `systemctl is-active vixana-runner` → **`active`**
- `systemctl status` → `Active: active (running) since ...`, Main PID 857 healthy
- local `pytest` → **20 passed**

All of it false comfort. **PID 857 had started 22 minutes earlier and held an open file
descriptor to the old interpreter.** The service was running on a configuration that no
longer existed on disk. It would have crash-looped on the next restart.

> **0-LIVE — a liveness check reports a process's PAST, not its CURRENT configuration.**

**Why this is a new member of the family, not another tally mark.** Every prior instance
(0-BLIND, 0-NAME, 0-CLAIM, 0-VOCAB) is a *static* claim disagreeing with *static* reality —
you can catch them by reading harder. This one is a **runtime** claim that was **true when
made** and would become false the instant anything restarted. Reading harder cannot catch
it; only running something new can.

**How to apply:** for anything touching a long-lived service, `is-active` / `status` / "it
still works" are not evidence that a config change is sound. The only admissible evidence is
**new work executed through the service after the change** — for the runner, a real job
submitted and completing. That is what exposed this: the job was quarantined with
`PermissionError` on the interpreter path while `systemctl` still said `active`.

Corollary: a change you cannot verify by restarting (no root) is a change you cannot verify.
Prefer reverting to leaving it in a state whose only proof of correctness is an open fd.

## Sibling — a config file records INTENT; only behaviour records EFFECT

Same day, verifying `dnf versionlock`: I grepped `/etc/dnf/plugins/versionlock.list` and
`/etc/dnf/versionlock.list`, got nothing, and nearly reported the lock absent. Both are dnf4
paths; the file was empty and stale. The real state lives in `/etc/dnf/versionlock.toml`
(dnf5). **Reading the wrong config file would have reported UNLOCKED while locked** — and on
another day the same method would report LOCKED while unlocked, which is the dangerous
direction.

What settled it was behaviour, not configuration:

    $ dnf --assumeno upgrade python3.12
    Nothing to do.          # with 3.12.14-1.fc44 sitting in `updates`

> **A config file records INTENT; only the tool's behaviour records EFFECT.**

Same family as 0-LIVE: both are cases where the artifact you can read is a *claim about* the
running state rather than the running state. Prefer an observation that would change if the
property were false.

Precedent: [[v8c-runtimedirectory-dual-role]] — the same shape, where the fix was only real
once it was durable across two genuine restarts. Related: [[p2-tau-completed]] ·
[[remembering-vs-enumerating]]
