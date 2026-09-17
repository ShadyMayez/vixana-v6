---
name: accuracy-runner-foundation
description: "Autonomous delivery foundation — /srv/vixana canonical clone + vixana-runner. Closed 2026-08-20 at e10ac34."
metadata:
  node_type: memory
  type: project
---

# Autonomous delivery foundation — CLOSED 2026-08-20

**Canonical repo is `/srv/vixana`** (ordinary clone, real `.git`, no remotes → cannot push to
`main`). Historical worktrees under `/home/shady/Vixana/.claude/worktrees/` are **reference only**.

**`vixana-runner.service`** — systemd, `User=vixana-agent`. Spool `/var/lib/vixana-runner/`
(`queue` 2770, `runs` 2750, both group `vixana-clients`; `env`/`work` 0700). Three job types only —
`focused_test`, `full_gate`, `benchmark`. **Arbitrary shell is unrepresentable in the schema, not
merely rejected.** `exit_code.txt` written last and atomically = the sole proof of completion.
**A dropped MCP connection is UNKNOWN; the artifact decides.**

**Canonical-path namespace.** `BindReadOnlyPaths=/srv/vixana:/opt/vixana-runner/source` +
`BindPaths=/var/lib/vixana-runner/work:/srv/vixana`. systemd sorts mounts by destination, so
**`/opt` sorts before `/srv`** and the read-only alias exists before the snapshot covers the
canonical path. **A `/var/lib` alias would sort AFTER and silently bind the already-covered
snapshot** — self-referential and wrong-looking-right.

## ⛔ What must be PRESENT ≠ what must be STABLE
Two exclusion lists differing by exactly one entry. `.git` is **copied** (Phase-0 needs
`git merge-base` ancestry) and **digest-excluded** (mutable bookkeeping: an ordinary
`git rev-parse` rewrites `.git/index`). Nothing is lost — **commit identity is pinned more
strongly by `requested_head` vs `observed_head`**, which names *which commit*, not merely that
bytes were stable.

## The guard caught its own observers — three times
1. **`.codex`** — Codex's sandbox tmpfs, appearing while it waited on an artifact
2. **`.git/index`** — Claude's own read-only `git rev-parse` during review
3. **real source mutation** — still trips it, proved in both directions

**Each time it refused to certify a run where every test passed.** An instrument that only agrees
with you is measuring nothing.

## Defects found by RUNNING, not reading — 6 of 7
Spool locked out the submitter · import-time repo writes vs `ProtectSystem=strict` ·
**`exit_code.txt` never written** (I reviewed the schema, not the write path — 0-BLIND again) ·
artifact files group-`vixana-agent` · `MemoryDenyWriteExecute` blocking `llvmlite` JIT via
`shap`→`numba` · scratch workdir breaking root-relative tests (**my own design ruling**).

⚠ **Setgid propagates DIRECTORY group, never file ownership.** Bit us three times: runner
artifacts, then `/srv/vixana/.git`. `find -type d -exec chmod g+s` is what stops a fourth.

## ⛔ AF3R-3 was a FALSE PROOF
It asserted redaction of a `/home/shady` path while the condition it stood for failed on
`/srv/vixana`. **One of seven acceptance criteria proved nothing.** Successor derives the runtime
root and fails if the canonical root appears unredacted. → same family as **0-NAME**: a check that
tests an easier case than the one it claims.

## Owner ruling that overrode mine — worth keeping
I proposed baselining around four path failures as "unrelated debt". **Owner: they contradict
Phase 0's portability claim; a second baseline institutionalises known-broken behaviour.** Correct —
Phase 0's deliverable *was* portability. Fix (`a323fdb`) contains **zero path literals**; root
derives from `VIXANA_PROJECT_ROOT` with a module-relative fallback.

**Gate baseline unchanged: 14 identities, `75835bb8…`** — byte-identical on three consecutive runs.

Related: [[process-tiers]] · [[decisions]] 0-NAME/0-BLIND/0ap/0aq

---

## ⛔⛔ 2026-08-23 — THE RUNNER ITSELF WAS THE DEFECT. 350 restarts, zero diagnosis.

Fixed at `f211303`. The guard had caught its own observers four times before; this is the
first time the **runner** was the fault, and the failure mode was the worst kind — loud
enough to stop all work, silent enough to leave no evidence where anyone would look.

### The chain
1. **MY FAULT.** I ran `umask 077` before a backup mirror clone and it **leaked into the git
   commits that followed**. Five objects written `-r--------`, one dir `drwx--S---`, owned
   `shady`, unreadable by `vixana-agent`.
2. Snapshot copy failed `EACCES` on those objects.
3. `process_job` raised **before writing any artifact** → run dir held three EMPTY files and
   nothing explaining why.
4. `run_forever` had **no exception handling** → worker died.
5. systemd restarted it, **the job was still queued**, same exception, and the retry then hit
   `FileExistsError` on the run dir the first attempt had already created.
6. **350 restarts.** Every later job blocked behind it.

### The fix
- `run_forever` wraps `process_job`; a raising job is **QUARANTINED** to
  `spool/quarantine/` with a `.error.txt` carrying the exception **and full traceback**,
  and the loop continues. **Quarantined, not deleted** — a job that vanishes looks like a
  job that never ran.
- `_quarantine_job` **must not raise**; if quarantining itself fails it unlinks the queue
  entry, because leaving it queued resumes the loop. RQ-5 breaks the quarantine dir on
  purpose and asserts this.
- An existing run dir is still refused (reusing it could pass a **partial** run off as a
  complete one) — but the refusal is now caught, not looped.
- `quarantine` is created **lazily by the worker**, not in `initialize()`. Adding it to
  `initialize()` instantly broke submission with EACCES, because the **submitter runs as a
  different user** and only needs the queue.

### ⛔ RULES
- **`umask 077` leaks into every later git write in that shell.** Scope it to the single
  command, never to a shell that will later commit.
- **A worker loop must survive any single job.** No exception handling in a `while True`
  service loop is a crash-loop waiting for its first bad input.
- **A crash before the first artifact write is undiagnosable.** The run dir looked empty and
  healthy; the only evidence was in `journalctl`.

## Focused jobs may cover several paths — `21e352c`

`submit focused_test --test-path A --test-path B --test-path C`

**Why:** a full gate is ~13.5 min over the whole suite. Nine gates in one session = **2.03 h
of wall clock**, 28 min of it thrown away on runs the guard invalidated. **The suite was
never the problem; the granularity was.** Verified end to end: 3 paths, one job,
**19 tests in 6.85 s** against 13.5 min for the gate covering them.

- Every element gets the same `tests/` containment check — one good path must not smuggle a
  bad one past the boundary (FM-4).
- Paths sorted + de-duplicated: two submissions naming the same set produce the same command.
  **A focused run has to be as reproducible as a gate or it is not evidence.**
- **WIRE field stays `test_path`**; `test_paths` is only the in-memory shape. Emitting the
  internal name produced a document this same parser rejected, breaking the spool round trip
  — caught by the existing suite, not by review.
- `job.test_path` raises on a multi-path job rather than returning the first of several.

> **STANDING DISCIPLINE: focused job per change, full gate ONCE before a push.
> Nine gates was the mistake, not the gate.**

## ⛔ RULE 0-REMINT — remembering is not a control
Any change to a file in **`_HARNESS_SOURCES`** (`active_path_policy.py`, `phase0_harness.py`,
`phase0_run.py`, `split_policy.py`, `v4_gateway.py`, **`v6_arms.py`**, `runtime_paths.py`,
`operational_paths.json`, `v6_arm_registration.json`) invalidates the Phase 0 receipt and
produces **11 errors** in `test_phase0_harness_receipt.py`.

**I predicted this pattern in Package C and again in Package F, wrote it into the notes both
times, and still forgot it on the third occasion.** Three for three on predicting it, one for
three on acting on it.

⇒ **Before committing, if `git diff --name-only` intersects `_HARNESS_SOURCES`, re-mint.**
Dry-run the diff first and state the expected fields.

The receipt's AST bindings are precise and worth trusting:
- `fold_metric_ast_digest` fires when `_fold_assignment` / `_metric_score` change (Package F)
- `transform_ast_digest` fires when `_feature_frame` changes (quarantine wiring)
So a 4-field re-mint is not an anomaly — it means a **modelling or transform** body moved,
and the 4th field names which.
