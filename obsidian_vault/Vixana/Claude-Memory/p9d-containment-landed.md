---
name: p9d-containment-landed
description: P9-d LANDED 0c3f797 -- RLIMIT_AS + systemd-run --scope per dataset child closes the systemd scope-teardown mechanism that killed the P9 batch three times.
metadata: 
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# P9-d — containment landed

Commit `0c3f797` on `claude/quirky-wiles-0f77d6` in `/srv/vixana`, 2026-09-01/02.

## What it closes

The FULL SEVERITY finding in [[p9c-confirmation-floor]]: `setsid`+`nohup`+`disown`
detaches from the shell session, not the systemd/cgroup scope. A sibling's OOM-kill marks
the whole scope `Failed with result 'oom-kill'`, which kills every process sharing that
scope regardless of its own memory — confirmed via `journalctl -k`, including a
247KB-RSS orchestrator process killed by a sibling's death.

The active-task.md note left at the end of the prior session asked which of two fixes to
use (`RLIMIT_AS` vs `systemd-run --scope`) and did not answer it. This package implements
**both**, not a choice — the resource-efficiency plan names both explicitly and in that
order, so no exclusive choice was actually required.

## What was built

- `backend/accuracy/batch_containment.py` — `rlimit_as_preamble(mem_gb)` (Python source
  string that sets `RLIMIT_AS` before any heavy import, so a blowup raises a clean
  `MemoryError` well below the kernel OOM-killer's threshold) and
  `systemd_scope_prefix(unit_name, mem_max_gb)` (`systemd-run --user --scope --collect`
  command prefix, each child in its own cgroup scope, `MemoryMax` as a second independent
  ceiling).
- `backend/accuracy/p9_isolated_batch_orchestrator.py` — promoted from `/tmp` scratch into
  the repo, `launch_contained_child()` now runs every dataset child through both layers.
  Checkpointing (`write_summary` after every dataset) was already sound from the prior
  session and carried over unchanged.
- `tests/backend/test_batch_containment.py` — 2 unit tests (preamble byte value, scope
  prefix shape) + 1 integration test (`test_deliberate_blowup_fails_one_dataset_batch_continues`)
  that proves the acceptance criterion directly: a deliberate blowup under both layers
  raises `MemoryError` and exits non-zero, and a second child launched immediately after
  succeeds — one dataset's death does not take down the batch.

## Verification, not just assertion

- Manual reproduction outside pytest: real `systemd-run` transient unit created and
  auto-collected via `--collect`; `journalctl -k` showed **zero** OOM-killer lines for the
  contained blowup; `systemctl --user list-units --failed` showed no leftover `p9-` units.
- Full gate run twice. First run hard-crashed (`Fatal Python error: Aborted` inside a
  CatBoost native `.fit()` thread, in `test_sherlock_integration.py`) — not attributable to
  this package (zero existing files modified). Isolated rerun of that one test passed
  cleanly (42.85s). Second full gate run from clean HEAD completed without crashing: **9
  failed / 1446 passed / 12 skipped / 3 deselected, 18m53s**. None of the 9 failures are in
  files this package touches; `test_denial_is_recorded` is the documented pre-existing
  T-006 failure. This is a genuine control (rerun-from-clean-HEAD), not an assumption that
  the crash was unrelated.

## Open, not chased down

A minor test-count reconciliation: pre-package `--collect-only` reported 1463/1465
selected (2 deselected); post-package total is 1446+9+12+3=1470 (1467 selected, 3
deselected). Expected delta from 4 new test functions (3 unit + 1 integration, deselected
by default) is +4 total/+1 deselected; observed is +5/+1. Off by one, unexplained, judged
low-priority since none of this package's files could produce an extra unrelated test —
flagged here rather than silently dropped.

## Consequence

No later item in the resource-efficiency plan, and no P9 cohort relaunch, should run
without this containment in place. See [[active-task]] for what's queued next.
