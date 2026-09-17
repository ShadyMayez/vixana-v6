# P9-d — batch containment (pre-commitment, written before implementation)

## Premise, re-derived from bytes (2026-09-01, this session)

The P9-c batch (criteria `ce06fda`/`e05e109`) died a third time tonight, before this session
started, confirming the two defects [[p9c-confirmation-floor]] already named:

- `bank-marketing` exited code=1 with `ValueError: Product space too large to allocate arrays!`
  (`docs/aip/results/cohort_batch/bank-marketing.json`, RSS at exit only 1.28GB — not a memory
  event).
- `phishing-websites` was kernel-OOM-killed at 11.24GB anon-rss (`journalctl -k`, PID 3324294,
  scope `app-io.github.aaddrick.claude-desktop-debian-2668434.scope`), confirming the ~11GB
  ceiling a third time, and confirming the scope-teardown mechanism is live: the child shared a
  cgroup scope with the desktop app.

`/tmp/p9_isolated_batch_orchestrator.py` (untracked scratch script) already checkpoints
(`write_summary` after every dataset — proven: `summary.json` recorded `bank-marketing`'s ERROR
outcome before `phishing-websites` even launched). It has neither `RLIMIT_AS` nor a dedicated
systemd scope; it launches children with bare `setsid`, which the prior session proved does not
detach from the parent's cgroup scope.

**Q2 finding**: `backend/brain/v5/sandbox_executor.py` already applies `RLIMIT_AS` (1.5GB) inside
a child subprocess for a different subsystem (untrusted LLM-authored Stage-4 feature code). The
mechanism is precedented in this codebase; this package reuses the pattern, not the code (that
sandbox is a different security boundary — target isolation, not memory containment for a
legitimate long-running pipeline run).

## Scope

Only item 1 of the resource-efficiency plan: RLIMIT_AS (6GB) + systemd-run --scope (per dataset)
+ checkpoint (already present, verified not rebuilt). Items 2-6 are separate packages.

## Design

Two new small, pure, testable functions in `backend/accuracy/batch_containment.py`:

- `rlimit_as_preamble(mem_gb: float) -> str` — Python source injected at the top of the child's
  code, before any heavy import, so `resource.setrlimit(RLIMIT_AS, ...)` is in effect before
  numpy/pandas/sklearn/V5 pipeline allocate anything. A breach raises `MemoryError` in the child
  interpreter — caught by Python's normal exception path, not the kernel OOM-killer, so no scope
  failure and no cascade to siblings.
- `systemd_scope_prefix(unit_name: str, mem_max_gb: float | None) -> list[str]` — command prefix
  (`systemd-run --user --scope --collect --unit=... [-p MemoryMax=...]`) giving the child its own
  cgroup scope, distinct from the orchestrator's and the desktop app's. Defense in depth: if a
  breach somehow bypasses `RLIMIT_AS` (e.g. mmap-backed native allocation in a C extension), the
  cgroup `MemoryMax` kill or an OOM inside this scope only tears down this scope, not the parent.

The orchestrator (`/tmp/p9_isolated_batch_orchestrator.py`, currently untracked) is promoted into
the repo at `backend/accuracy/p9_isolated_batch_orchestrator.py`, using both. Checkpointing logic
(`write_summary`) is carried over unchanged — it already satisfies its half of item 1.

## Closed test list

1. `test_rlimit_as_preamble_sets_correct_byte_value` — pure, asserts the generated source string
   contains the exact byte count for a given GB value.
2. `test_systemd_scope_prefix_shape` — pure, asserts the returned command list has `systemd-run`,
   `--scope`, `--collect`, a unique `--unit`, and (when given) the `MemoryMax` property.
3. `test_deliberate_blowup_fails_one_dataset_batch_continues` — integration-marked (spawns real
   subprocesses, requires `systemd-run` on the host). Uses a SMALL test-scale rlimit (200MB, not
   6GB — the host has ~7GB available right now and this must not risk it) so the mechanism is
   proven without spending real headroom. Two synthetic "datasets": one whose child code
   allocates in an unbounded loop, one that is trivial and always succeeds. Asserts: (a) the
   blowup child exits non-zero with `MemoryError` in its output, not silently killed; (b)
   `journalctl -k` shows no OOM-killer event attributable to this test's PID (RLIMIT_AS caught it
   before the kernel needed to); (c) the orchestrator's loop proceeds to the second dataset and it
   succeeds; (d) both datasets' checkpoints exist in `summary.json` afterward.

## Predicted gate outcome, derived

New files only (`backend/accuracy/batch_containment.py`, its test, the promoted orchestrator
module). No existing production code path is touched — the P9 harness and pipeline are untouched
by this package. **Predicted: gate's failing set unchanged from the pre-package baseline
(`/tmp/gate_pre_containment.txt`, captured before this package's diff), 3 new tests added and
passing (2 unit + 1 integration), 0 fixed, 0 new failures.**

## What each outcome licenses

- **Predicted outcome holds** → land. The batch can be relaunched using the new orchestrator
  module; that relaunch is item 1's actual deployment, not part of this package's gate.
- **The integration test cannot prove containment on this host** (e.g. `systemd-run --user`
  scopes are unavailable in this sandbox, or the RLIMIT test itself gets OOM-killed rather than
  raising `MemoryError`) → this is a stop condition, not a result to explain away. It would mean
  the primary claim of item 1 — that a blowup fails cleanly — is false on the actual host, and
  landing anyway would repeat the exact failure class this package exists to close.
- **A new gate failure appears anywhere outside the 3 new tests** → stop, do not land, diagnose
  before amending anything.

## Stop conditions

- The integration test cannot demonstrate a clean `MemoryError` under the test-scale rlimit.
- `systemd-run --user --scope` is unavailable or fails structurally on this host (not just this
  test's specific unit name).
- Any existing test outside this package's own 3 new ones changes status versus
  `/tmp/gate_pre_containment.txt`.

## Detection floor

This package does not measure an effect size; it tests a binary mechanism (does the child raise
`MemoryError` cleanly, does the orchestrator's loop survive it). No floor applies.
