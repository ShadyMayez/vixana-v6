---
name: v8c-runtimedirectory-dual-role
description: "systemd RuntimeDirectory= silently does TWO independent things — fixing one broke the other twice, across three deploy cycles, before it was durable"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

While deploying the V-8c custody signer's systemd unit
(`docs/v8/migration/vixana-custody.service`), `RuntimeDirectory=vixana-custody` turned
out to bundle **two independent behaviors**, and removing it to fix one silently broke
the other — twice, across separate deploy cycles, each looking like success (`exit 0`)
until checked with real evidence.

## The two behaviors

1. **Ownership reconciliation.** `RuntimeDirectory=` re-asserts the directory's
   ownership to the unit's own `User=`/`Group=` as part of its own lifecycle
   bookkeeping — independent of, and apparently *after*, whatever `ExecStartPost=`
   does to that path. A `chgrp` via `ExecStartPost=+` on the directory reported
   `status=0` (genuinely ran, fully privileged — `+` bypasses `User=`/`Group=`/
   `CapabilityBoundingSet=`/namespacing per `systemd.service(5)` Table 2) yet the group
   reverted moments later. Files *created inside* the directory by the daemon itself
   (a socket via `bind()`) are outside `RuntimeDirectory=`'s tracking and are **not**
   reverted — that asymmetry (directory reverts, file inside doesn't) was the tell.
   **Diagnosed by:** `stat -c '%g %G'`, never `ls` name resolution (rules out a display
   artifact). **Fix:** drop `RuntimeDirectory=`; create the directory with
   `ExecStartPre=+/usr/bin/install -d -o <owner> -g <group> -m <mode> <path>` instead.

2. **Implicit `ReadWritePaths=` grant.** Under `ProtectSystem=strict`, the confined
   daemon process can only write to paths explicitly listed in `ReadWritePaths=` (or
   equivalent). `RuntimeDirectory=` automatically adds its own path to that writable
   set. Removing it for reason (1) **silently removed this too** — and the daemon
   needing to `bind()`/`unlink()` its own socket in that directory had no write access
   left at all.

## Why (2) hid behind two different symptoms before being found

- **First surfaced as `EADDRINUSE`** on `socket.bind()` — because a *stale* socket file
  (created back when `RuntimeDirectory=` still granted write access) already existed,
  and `bind()` checks existence *before* it needs to create anything — the missing
  write grant was invisible as long as something was already there.
- **After adding stale-socket cleanup** (`_clear_stale_socket()`, unlink-before-bind,
  itself correct and verified in isolation with no sandboxing directives at all),
  deploying it surfaced the *same* missing grant directly: `OSError: [Errno 30]
  Read-only file system` on the `unlink()`.

Two failures, one root cause, revealed in sequence because each fix peeled back one
layer of masking. **Fix:** `ReadWritePaths=/run/vixana-custody` alongside the existing
`ReadWritePaths=/var/lib/vixana-custody` — this only bind-mounts an *already-existing*
path back into the confined view as writable; it has no ownership logic of its own, so
it cannot reintroduce bug (1).

## The generalizable lesson

**When removing a systemd convenience directive (`RuntimeDirectory=`, `StateDirectory=`,
etc.) to fix one side effect, explicitly enumerate every side effect it provides —
ownership, cleanup-on-stop, and implicit sandbox exemptions are at minimum three
independent things bundled into one directive — before assuming the replacement is
complete.** Each of the three prior commits in this saga (`b452274`, `d755c2d`,
`95db090`) individually passed local tests and looked complete; only a genuine restart
cycle on the real host, checked with unprivileged reads (not `sudo`, not `ls` names),
surfaced each remaining gap. See [[v8b-mint-surface]] for the earlier, related finding
that module/package relocation is not evidence of isolation — this is the same
pattern one layer down: a systemd convenience directive's removal is not evidence its
side effects were accounted for.

## Verification method worth repeating

The eventual durable-fix confirmation required: (a) **two consecutive restarts**, not
one — the second-restart-only failure mode (`RuntimeDirectory=` reconciliation) would
have passed a single-restart check; (b) an **unprivileged** `stat -c '%g %G'` on the
directory as the actual non-owning identity, not `sudo ls` (root bypasses the exact
permission check being verified) and not name-resolved `ls -la` (masks a numeric gid
mismatch if two group names happen to coexist).
