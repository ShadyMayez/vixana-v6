---
name: p2-tau-completed
description: P2 LANDED d97f15b — LoopOutcome had zero emit sites (the six-hour hang); 0-VOCAB coined; plateau-MDE-from-running-best defect; gate blocked by python 3.12.14 vs locked 3.12.13
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# P2 — τ completed, `d97f15b`

## The defect, and why it is the sharpest of its family

`LoopOutcome` had nine members and **ZERO emit sites**. That is the entire explanation for
the six-hour `blood-transfusion` run — not that τ stopped late or chose badly, but that **no
code path could decide to stop at all**.

`test_typed_loop_outcomes_exist` asserted `expected.issubset(defined)` and was **green
throughout that hang**. Every prior member of this family was a specification nothing
consumed; this one was a specification that *actively reported the gap as closed*.

> **0-VOCAB — a test that asserts a vocabulary exists certifies the vocabulary, not the
> capability.** 0-NAME at subsystem scale. Detection question: *what legitimately satisfies
> this, outside tests?* Nine enum members with zero emit sites satisfy it trivially.

Corollary that is now enforced, not just written down: **adding an enum member with no emit
site is how this defect was created.** `tests/backend/test_loop_outcome_reachability.py`
fails by name for any terminal member no code path can produce.

## What landed

- `backend/orchestration/tau_controller.py` — four triggers, four DISTINCT outcomes.
  "Budget ran out" and "problem solved" must never collapse into one stop reason.
- `backend/orchestration/outcome_reachability.py` — AST emit-site scanner. Excludes the
  definition module (declaring ≠ emitting) and the test tree (else the suite certifies
  itself). An unresolvable `LoopOutcome[name]` is UNRESOLVED **by name**, never absence.
- `LoopOutcome` += `FUTILITY`, `CEILING_REACHED`, `STUDY_INCONCLUSIVE_INTRACTABLE`, in the
  same commit as their emit sites.

## ⛔ The design defect I introduced and caught

I first derived the plateau MDE from **deltas of the running-best trajectory**. A running
best is monotone non-decreasing, so every delta is ≥ 0 and its dispersion measures the
*envelope*, not the study. **That estimator collapses toward zero exactly when the run goes
flat — which is when PLATEAU is supposed to fire.** It could not trigger on a genuinely
stalled study.

It surfaced as a failing fixture that looked like a bad fixture. **Tuning the fixture would
have shipped a plateau detector that structurally cannot fire.** Improvement is a property
of the running best; noise is a property of the raw scores; they are not the same series.

## Two prediction misses, same direction

1. Predicted the subject file goes **1 → 3** passing. True baseline was **2** passing
   (forgot `test_group_stat_transformer_schema_contract`); actual **2 → 4**.
2. Earlier the same turn, predicted "two fixed" by reasoning from the test *name* to its
   subject — 0-NAME applied by me.

Both are the same error: reasoning about a file from the tests I had in mind rather than
from a run. **Measure the baseline before predicting against it.**

## ⛔ 0-REMINT is broader than `_HARNESS_SOURCES`

I checked `_HARNESS_SOURCES`, found none of my files bound, and declared the receipt clean.
**Wrong.** The receipt also binds `locked_environment`, which is not a source digest. My
check was only as complete as its filter.

## ⛔ BLOCKER for the owner — the Phase 0 receipt is invalidated by a python patch bump

Gate `c0b4a8e8` (HEAD `addd425`, digest stable before==after):
`13 failed, 1329 passed, 3 skipped, 2 deselected, 11 errors`.

**12 new failures, 0 fixed — and NONE are P2's.** Proven by a stashed control run: with P2
stashed at clean HEAD, the same 11 errors + 1 failure reproduce.

Cause: `HarnessBindingError: python 3.12.14 does not match locked 3.12.13`.
`phase0_harness.py:99` compares `platform.python_version()` by **exact string equality**, so
a patch upgrade of the interpreter invalidates the whole receipt.

**Do not re-mint to make it green.** The Phase 0 receipt underpins the accuracy program's
provenance (`b45d2b6` and after); re-minting a receipt to match an environment that drifted
is a fitted receipt, and it would break verification of already-accepted results. This needs
an owner ruling: pin the interpreter back, or relax the binding to (major, minor) and
re-mint deliberately under that ruling.

## Pin attempt 2026-08-25 — owner ruled PIN, and the pin needs root

Owner ruling: **pin the interpreter back to 3.12.13. Do NOT re-mint, do NOT relax the
binding.** Relaxing to (major, minor) may be right but is a design question about what the
receipt claims, and answering it while a gate is red is answering it under pressure.

**The pin is correct and it fixes the receipt** — verified: with a 3.12.13 interpreter,
`test_phase0_harness_receipt.py` + `test_v6_dataset_portability.py` = **20 passed**.

⛔ **But every no-root implementation is closed, for a reason worth keeping:**

`backend/runner/runner.py::_install_venv_facade` handles an ABSOLUTE `bin/python3.12`
symlink with `shutil.copy2(source_entry.resolve(strict=True), ...)` — it copies the resolved
binary into the scratch facade. That only works if the interpreter sits at an absolute path
**visible inside the service's mount namespace**, with its stdlib reachable.

The unit (`/etc/systemd/system/vixana-runner.service`) sets `ProtectHome=yes` and
`BindReadOnlyPaths=/srv/vixana:/opt/vixana-runner/source`. Proven by observation:

| interpreter location | result |
|---|---|
| `/home/shady/.local/.../3.12.13` | `PermissionError` — ProtectHome masks it |
| `/srv/vixana/backend/.venv312/_interpreter` | `FileNotFoundError: '/srv/vixana/...'` — **/srv/vixana is NOT in the service namespace**; the service sees the repo ONLY at `/opt/vixana-runner/source` |
| `/usr/bin/python3.12` | works (current, 3.12.14) |

`/opt/vixana-runner/source` is unreadable to `shady` on the host, so pointing there would
work in-service and break every local invocation. **There is no path visible to both.**

⛔ **NEAR-MISS: the runner's OWN `ExecStart` interpreter is this same venv** (via the bind
mount). Repointing it into `/home` did not fail loudly — `systemctl is-active` said `active`
and local pytest went green — because PID 857 held an open fd to the old interpreter. It
would have crash-looped on the next restart. **V-8c shape: correct-looking until a real
restart.** Fully reverted; runner re-verified green (`exit=0, 20 passed`).

### The command the owner must run (needs root)
```
sudo dnf downgrade python3.12 python3.12-libs      # 3.12.14-1.fc44 -> 3.12.13-6.fc44
```
Both `python3.12` and `python3.12-libs` are installed at 3.12.14-1.fc44 and 3.12.13-6.fc44
is in `updates`. Recommended follow-up so `dnf update` cannot silently re-break it — the
drift happened *because* the venv depends on a mutable system package:
```
sudo dnf install python3-dnf-plugin-versionlock
sudo dnf versionlock add python3.12 python3.12-libs
```

## `locked_environment` planning turn — DRAFTED AND HELD
`docs/aip/LOCKED_ENVIRONMENT_BINDING_PLAN.md`, written while the gate is red so the argument
is not made under pressure. Not to be acted on until the gate returns to 12.

**The finding is sharper than the question asked.** It is not over-binding or under-binding:
**nothing in the code says what the receipt CLAIMS.** The guard is precise without being
explicit about what it is precise about. A reader of `phase0_harness.py:99` cannot tell
whether exact patch equality is byte-provenance by design or strictness by accident.
Owner elevated this to a **must-fix regardless of which binding wins** — the receipt must
state its claim in words, not only enforce it in a comparison.

Lean (both owner and me): **keep exact, make the environment immutable** — the guard fired
on a TRUE POSITIVE, and relaxing a guard in response to a true positive converts it into a
default. Rejected the middle option (warn on patch drift) as 0-CLAIM: the drift *did* go
unnoticed until a hard failure caught it, so a warning would have changed nothing.

**Decisive test, pre-registered before running:** re-run Phase 0 under two *Fedora* 3.12.x
builds (NOT Fedora vs python-build-standalone — that measures build provenance, not patch
level, and would confidently answer a question nobody asked), through the runner, lock and
seeds identical, digests compared bit-for-bit.
⛔ **The outcome is asymmetric and that is fixed in advance:** a DIFFERENCE closes the
question permanently in favour of exact binding; a MATCH licenses only "patch level did not
affect these artifacts on this pair" and does NOT license relaxing. The test can refute the
safety of relaxing, never establish it.

## Runner defect found by the negative control (filed separately)
A quarantined job writes `quarantine/<id>.json` + `.error.txt` with a full traceback, but
**never writes `runs/<id>/exit_code.txt` or `summary.json`**; `cli status` says `UNKNOWN`.
Since `exit_code.txt` is the documented SOLE completion proof, an observer polling it blocks
forever on an already-dead job. ⛔ I first reported this as "no record at all" — **wrong, I
had not looked in `quarantine/`.** Corrected before the report went anywhere.

## ✅ RESOLVED 2026-08-25 — gate back to 12, environment pinned

Owner ran `sudo dnf downgrade python3.12 python3.12-libs` → **3.12.13-2.fc44**, plus
`versionlock` on both. Gate `54ff8029` at `e2cd4c4`:
**`12 failed, 1341 passed, 3 skipped, 2 deselected` — 0 new / 0 fixed vs `gate-baseline-12.txt`,
0 errors.** Digest stable before==after, `requested_head == observed_head`.
Prediction was recorded before dispatch and confirmed exactly on every load-bearing figure.
1341 = baseline 1312 + P2's 29. **`gate-baseline-12.txt` is valid again; no re-mint occurred.**

⛔ **`3.12.13-6.fc44` DOES NOT EXIST.** I recommended it from `dnf --cacheonly list` — stale
cached metadata read as current availability (**0f**). `dnf install` failed with `No match
for argument`; transaction aborted atomically, nothing changed. Only ONE Fedora build of
3.12.13 exists (`-2`), so my claim that the pin was on "the less patched build" was wrong
and there is nothing to move to. This also **removes the same-version control** from the
binding plan's decisive test — see the AMENDED section there.

⛔ **HAZARD I created: I proposed `dnf` commands WHILE a full gate was running.** The
interpreter is not part of the source tree, so the digest guard would NOT have caught a
mid-run swap — the gate would have silently straddled two interpreters. Only the failed
transaction saved it. **Never change the interpreter during a gate.**

Related: [[accuracy-phases-4-11]] · [[aip-phase0-p1]] · [[decisions]] · [[tickets]]

## Next
- **P2b** — `DataTransformExecutor.transform_validation` is missing; the 2 remaining
  `test_bounded_loop_orchestrator` failures. Deliberately NOT landed with τ, so each is
  attributable. It is the Pass A/B alignment path, i.e. Phase 7's foundation.

## P2b CLOSED `67a0ab6` — the missing method was NOT the defect

`transform_validation` did not exist; two tests named it, nothing in production called it.
Acceptance was owner-set as **"a statistic fitted in a training fold cannot reach a
validation row"** — by ROW IDENTITY, not column shape. That framing is what forced the recon
that found the real defect.

⛔ **The leak:** `engineer_features_global` has three replay-guarded blocks — MAP fitted spec
values when `_fitted_transform_state` is set, else COMPUTE from `self.df`.
`fitted_transform_state_` was assigned **only in `fit()`**, so any caller using
`engineer_features_global()` directly (exactly what both failing tests do) left it None and
`transform()` silently took the recompute branch. **Every group statistic was refitted ON THE
VALIDATION FRAME** — no error, no warning — so a validation row's own value entered the
statistic applied to it. "Add the method, tests go green" would have shipped the leak, and
Phase 7 would have inherited it.

Fix fails closed: `UnfittedTransformError`. Same shape as `paired_mde` requiring `k_folds` —
the wrong answer made UNAVAILABLE, not discouraged. `transform()` delegates, so there is no
safe method sitting beside a near-identically named unsafe one.

**Gate `9357c604`: 10 failed / 1345 passed. Predicted 12→10 zero new BEFORE dispatch;
returned exactly that, same two tests named.** Digest stable, head guard matched. The two
originally-failing tests were NOT edited (0 diff lines).

### Codex earned its keep by CONTRADICTING the contract
I specified the proof against `score_z_by_group`. Codex reported that block is structurally
skipped. **I verified before accepting:** `_z_by_` and `_pct_by_` columns are never produced;
`minmax`/`freq_tier` are. A proof written against `z` would have passed **VACUOUSLY** —
0-BLIND, and I would have walked into it. Retargeted to `minmax`, with an in-test comment so
nobody "restores" it to `z` later. → ticket DEAD-FEATURE-BLOCK-001.

Also checked a latent risk Codex did NOT flag: state capture is guarded on
`_fitted_transform_state`, so a second `engineer_features_global()` could re-capture from an
already-transformed frame. Tested empirically — stable, and no production caller does it
twice. Closed by observation, not by reasoning.

**Baseline is now `gate-baseline-10.txt`;** `gate-baseline-12.superseded.txt` retained.

## `locked_environment` RULED + re-mint REHEARSED `6795518`

**Owner ruling: (a) keep exact patch equality; make the environment immutable instead.**
The (b) case was genuinely weighed — the other eight components are code/data digests, the
numerics live in the dependency lock and seeds, the arithmetic libraries are pinned exactly.
It lost on one point: **the drift happened BECAUSE the venv depended on a mutable system
package**, so (b) treats the symptom and leaves the mechanism live. versionlock treats the
mechanism. Owner also ruled: an all-identical decisive-test result would NOT change it —
"these exact bytes" is worth more than "probably equivalent", because every claim built on
the receipt inherits the weaker meaning.

`locked_environment` now carries `claim: BYTE_PROVENANCE...` bound INSIDE the component it
describes. The frictionless option — the unbound `v8c-lock.manifest.json`, which is READ but
never digested — would have shipped with no re-mint and been **0-CLAIM by construction**.
⛔ Twice in two turns the frictionless option was the one that DETACHES a claim from the
thing it claims about.

### The rehearsal broke, which is why it was worth running
Stop condition "only `code_revision` moves" was **FALSIFIED**: `locked_environment` moved
too, because the claim was deliberately bound inside it. Not hidden reach — the stop
condition was incompatible with the design ruled one turn earlier. **Halted and reported
rather than amending my own falsified prediction**: *a stop condition the party about to fail
it can revise is not a stop condition.*

Corrected, strictly stronger, and measured: exactly two components move — `code_revision`,
and `locked_environment` whose ONLY delta is the added key (all other keys byte-identical,
`python_version` 3.12.13→3.12.13). **The enforced value is untouched: the claim describes
the comparison, it does not alter it.**

Intermediate count **DERIVED = 21** (10 failed + 11 errors), not the estimated 22, via a 10s
focused run instead of a 24min gate. `test_v6_dataset_portability` PASSES under a stale
receipt — its earlier failure was the BINDING error, not staleness. **Two causes, different
failure sets; never reuse a remembered set.**

Gate `ef3219d1` @ `6795518`: **10 failed / 1345 passed, 0 new / 0 fixed.** Digest stable,
head matched, **interpreter identity start==end (`0a1978e9…`)** — first real exercise of
GATE-INTERPRETER-BINDING-001, done manually.

Procedure written AS EXECUTED, including the break:
`docs/accuracy/PHASE0_REMINT_PROCEDURE.md`. Superseded receipt retained as
`docs/accuracy/phase0_harness_receipt.superseded-2026-08-25.json`.

**Baseline unchanged: `gate-baseline-10.txt` still current.**

## RUNNER-COMPLETION-001 CLOSED `bb45e6e`
Quarantined jobs now write `summary.json` THEN `exit_code.txt` (that order: anything seeing
the completion proof is guaranteed the summary exists). New
`QUARANTINED_BEFORE_EXECUTION_EXIT_CODE = 74`, distinct from a pytest failure (1) and from
`RUNNER_ERROR_EXIT_CODE` (70). `cli status` reports RUNNER_ERROR, not UNKNOWN.

Both writes INDIVIDUALLY guarded — `_quarantine_job` is documented must-not-raise, and
turning "jobs die silently" into "the worker dies silently" would be strictly worse.
Acceptance was the **negative control** (rq9: patch `atomic_text` to raise on exit_code.txt,
assert quarantine still completes), not the happy path. `_write_summary` uses `atomic_json`,
so the two writes are genuinely independent and the control does not test one thing twice.

Gate `bc0bfe99`: **10 failed / 1347 passed, 0 new / 0 fixed**, predicted before dispatch.
Digest stable, head matched, interpreter identity stable start→end.

⛔ Residual, deliberately accepted: publishing is best-effort, so an unrecoverable filesystem
write failure can still leave no completion artifact — it cannot crash the worker. The defect
is NARROWED, not eliminated.

## DEAD-FEATURE-BLOCK-001 CLOSED `dda9c17` — and the contract was wrong TWICE

Owner ruling: **delete, do not repair.** *A feature family that has never once executed is
not a regression to fix; it is a claim the code never made good on.* Repairing the
indentation would INTRODUCE behaviour, change what "V5 pipeline" means, and make every future
run non-comparable with every past one — with no V5 baseline to measure a repair against.

### The package shipped at a THIRD the size I specified
Two successive Codex contradictions, each verified independently before acceptance:
1. My "the replay branch is dead too" — **WRONG.** `_capture_fitted_transform_state`
   (L763) detects pct/z by **column-name marker, not provenance**, so a column arriving in
   the input frame or made by a Pass-A agent snippet IS captured.
2. My follow-up "then replay is live, assert it works" — **ALSO WRONG.** The whole construct
   is indented inside the min-max `except` suite, so BOTH branches run only when min-max
   raises.

Kept: replay, its nesting, `_capture_fitted_transform_state`. Deleted: only the synthesis
`else`, which provably never produced a column. The asymmetry that justified it:
**synthesis provably never produced anything; replay's error-path behaviour is
UNCHARACTERISED, which is not the same as absent.** *"Never observed" is not "never runs."*

### A third correction — on arithmetic, and I was wrong
Codex asked to change a fixture to `[0.0, 1.0, 1.0, 0.0, 1.0, 0.0]`. I derived `[0.0, 0.0,
...]` because 10/2 and 20/4 are both exactly 5.0, so group min==max. **Then I measured
instead of arguing:** the ratio feature is epsilon-adjusted, the rows differ in the far
decimals, min-max separates them. Codex right. ⛔ **I reasoned from a model of the code
rather than the code — while checking someone else's work.** Fixture now carries a comment
saying the values were MEASURED, not derived.

Also refused an unspecified request: Codex asked me to confirm "this one-line test-baseline
correction" without stating it. On a package whose acceptance IS column-set identity, that
could equally have meant the deletion was not behaviour-preserving — opposite consequences.
**Never confirm an unstated change to the thing being asserted.**

Gate `e696aa66` @ `dda9c17`: **10 failed / 1349 passed, 0 new / 0 fixed.** Column set
IDENTICAL before and after (24 columns). Digest stable, head matched.

New tickets: **PASSTHROUGH-LEAK-001** (P2b severity — the same leak in a path P2b did not
cover; the bound is a NAMING CONVENTION, not a guard) and **NESTING-REACHABILITY-001**.

## THE SESSION'S META-FINDING
Codex contradicted a substantive technical claim in one of my contracts **four times**, and
was right every time. Each claim was one I held confidently enough to write into a
specification. **The split is not catching sloppiness — it is catching CONFIDENT wrongness,
which is the only kind that ships.** Twice it caught the PREMISE of a requirement, which is a
level above catching an implementation error.

Enumerating before acting changed the answer in two consecutive packages: the `v6_arms`
check went toward LESS alarming (accuracy results unaffected), the dead-block check toward
MORE complicated. Both times the enumeration was the difference.

## ⛔ dda9c17 REVERTED (`f9d8918`), REPAIRED (`8eb8884`) — the ruling rested on a false premise

The standing question, run at recon on the NEXT package, fired on the one just closed.

`test_accuracy_upgrades::test_kinetic_momentum_and_pos_zscore` asserts
`Sprint_40yd_z_by_Position` **BY NAME**, dates to `6230d3d` (2026-08-09), and had been failing
continuously for **sixteen days**. So the pct/z features were **specified AND tested**, and
never delivered because of an indentation defect. That is a **regression** — precisely the case
the "delete, don't repair" ruling distinguished itself from.

The deletion broke nothing (0 new / 0 fixed; that test failed identically either way) but
removed the only code that could ever make it pass — leaving declaration and reality
disagreeing MORE, the opposite of the package's purpose.

Owner ruling: **revert and repair.** *Withdrawing a specification is a bigger act than
repairing an implementation* — deleting the test would leave a system quietly doing less than
specified with the evidence removed. And *a red test nobody intends to fix decays into
background noise*, which is how this survived sixteen days.

Repair moved the construct out of the min-max `except` suite into normal flow. Reachability
asserted DIRECTLY — including an assertion that **min-max does NOT raise on the fixture**, so
(a1) proves normal-path reachability rather than accidentally exercising the old error path.
Same vacuous-green shape Codex caught on the `z`-column proof earlier.

**Gate `d16474c4` @ `8eb8884`: 9 failed / 1349 passed. Predicted 10→9 zero new; returned
exactly that, same test named.** Baseline now `gate-baseline-9.txt`.

⛔ **MEASUREMENT BOUNDARY 2026-08-25 `8eb8884`:** V5 emits 10 more group-relative features
(25→35 on the seed-7 fixture, purely additive, verified per-column by checksum — no
pre-existing column changed name, order or value). **V5 runs after this are NOT comparable
with runs before it.** Accuracy program unaffected (`v6_arms` does not use
`DataTransformExecutor`).

### Why I skipped the check — the part worth keeping
I did not skip it from haste. I ran it faithfully on P2, P2b and the runner package. On
DEAD-FEATURE-BLOCK-001 I arrived with a diagnosis **I had found myself** during P2b recon —
and a finding I discovered *felt like it had already been checked*.
**The check I skipped is the one I felt I had already done.**
→ now a required gate step at recon AND close: [[process-tiers]]
