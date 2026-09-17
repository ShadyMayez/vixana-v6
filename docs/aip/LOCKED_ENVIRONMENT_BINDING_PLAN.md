# Planning turn — what should `locked_environment` bind?

**Status: DRAFTED AND HELD.** Written while the gate is red so the argument is not made
under pressure to unblock a phase. Do not act on it until the gate returns to 12.

Owner ruling already in force: the interpreter is pinned back to 3.12.13; the binding is
**not** relaxed and the receipt is **not** re-minted. This document exists only to answer
the design question that ruling deliberately deferred.

## The question

`backend/accuracy/phase0_harness.py:99`:

```python
expected_python = str(lock_manifest.get("python_version", ""))
if platform.python_version() != expected_python:
    raise HarnessBindingError(...)
```

Exact string equality. A CPython **patch** bump (3.12.13 → 3.12.14, a Fedora security
update) invalidated the entire Phase 0 receipt and produced 12 gate failures.

Should `locked_environment` bind the patch version, or (major, minor)?

## What the receipt already binds, and what that implies

`locked_environment` is one of nine top-level components. It carries `python_version`,
`dependency_lock{path, sha256}`, `locked_package_count`, `locked_packages_digest`, and with
`verify_installed` it refuses on any missing / mismatched / extra distribution.

The other eight components — `code_revision`, `dataset_manifest`,
`feature_schema_and_transforms`, `split_and_fold_identities`, `seeds`,
`metric_and_threshold_policy`, `candidate_registry`, `budget` — are digests of **data and
code**. They are already exact and already deterministic.

**So the numerical content of a result is carried by the dependency lock and the seeds, not
by the interpreter patch level.** numpy, scikit-learn, lightgbm and catboost do the
arithmetic; they are pinned exactly and independently verified against installed
distributions.

## The two candidate claims

The binding cannot be chosen without deciding what the receipt asserts:

- **(a) Byte-provenance** — "*these exact environment bytes produced these results.*"
  Exact patch equality is correct and (major, minor) is a lie.
- **(b) Reproducibility** — "*these results are reproducible in a controlled environment.*"
  (major, minor) + the dependency lock + seeds is correct, and exact patch equality is
  over-binding that will be relaxed under pressure the first time a CVE lands.

Nothing in the current code says which. **That is the actual defect** — the guard is precise
without being explicit about what it is precise *about*.

## The decisive test, which nobody has run

This should not be settled by argument. It is empirically checkable:

> Re-run the Phase 0 provenance computation and the accuracy verification under 3.12.13 and
> 3.12.14 with the dependency lock and seeds held identical, and compare every emitted
> digest and score bit-for-bit.

- **If all digests match** → the patch level demonstrably does not affect results, and
  claim (b) is defensible on evidence rather than plausibility.
- **If anything differs** → exact binding is vindicated and the question is closed
  permanently, with a concrete counter-example on the record.

⛔ This test requires 3.12.13 restored (owner's `dnf downgrade`) and must run **through the
runner**, not locally — `/home` is masked to the service, so a local result is not evidence
about the gate. Note the two interpreters I had available are also different *builds*
(Fedora vs python-build-standalone), so the comparison must not use that pair: it would
measure build provenance, not patch level.

### AMENDED 2026-08-25 — the "two builds of the same version" control is UNAVAILABLE

I originally specified *two Fedora builds of the same upstream version* as the control that
isolates build provenance from patch level, and named `3.12.13-6.fc44` as the second build.

**`3.12.13-6.fc44` does not exist.** I read it from `dnf --cacheonly list`, i.e. stale
cached metadata, and treated it as current availability — 0f, figures expire, derive from
bytes. A refreshed `dnf list --showduplicates python3.12` returns only:

```
python3.12.x86_64 3.12.13-2.fc44 fedora
python3.12.x86_64 3.12.14-1.fc44 updates
```

`sudo dnf install python3.12-3.12.13-6.fc44` failed with `No match for argument`. The
transaction aborted atomically; nothing changed.

**Consequences for this plan:**

1. There is exactly ONE Fedora build of 3.12.13, so the same-version control cannot be run.
   Anything claiming to be that control would be measuring something else.
2. The only available pair is **3.12.13-2.fc44 vs 3.12.14-1.fc44**. That IS a clean
   patch-level comparison — same builder, same distro, one upstream patch apart — so the
   decisive test is still runnable, and it compares exactly the drift that occurred.
3. What it can no longer separate: if digests differ, the cause could in principle be the
   Fedora packaging delta rather than the upstream patch. Given `-2`→`-1` spans one upstream
   release, this is a small risk, but it must be **stated in the result, not discovered
   afterwards**.
4. Running it requires temporarily lifting the versionlock and re-installing 3.12.14, then
   restoring 3.12.13. ⛔ **Never while a gate is running** — the interpreter is not part of
   the source tree, so the digest guard would NOT catch a mid-run swap, and the gate would
   silently straddle two interpreters. (I proposed `dnf` commands during a live gate on
   2026-08-25; the transaction happened to fail, which is the only reason it cost nothing.)

## PRE-REGISTRATION — what the test's outcome licenses, fixed BEFORE it runs

⛔ **The test's result does not automatically decide the binding.** Written in advance so a
green result cannot become an argument it was never entitled to make. Same discipline as
fixing the framing experiment's branches before opening the data.

### If every digest matches bit-for-bit (two Fedora 3.12.x builds)

**It licenses:** the statement that patch level did not affect *these* artifacts, on *this*
pair of builds, under *this* dependency lock and seed set. That is one observation.

**It does NOT license:**
- relaxing the binding to (major, minor);
- the claim that no future patch bump could affect results;
- treating the receipt's meaning as settled — a match is evidence about behaviour, not a
  statement about what the receipt *claims*, and the claim is the open question.

A single negative observation cannot establish a universal. Concretely: a patch release that
touches `random`, `statistics`, float repr, or hash behaviour could move a digest, and none
of those were exercised by one comparison. **A green result changes nothing about the
ruling; it only removes one specific worry.**

### If any digest differs

**It licenses:** closing the question permanently in favour of exact binding, with a
concrete counter-example on the record. This branch is decisive; the other is not.

### The asymmetry is deliberate

The test can only *refute* the safety of relaxing, never *establish* it. It is therefore
worth running for the refutation, and worth running for the counter-example it would put on
the record — but a match must not be reported as "safe to relax."

## Required regardless of the ruling — the receipt must state its claim

Elevated by the owner to a must-fix independent of which binding wins:

> **Whatever `locked_environment` ends up meaning, the receipt must say so in words, not
> only enforce it in a comparison.**

The present defect is neither over-binding nor under-binding. It is that the guard is
**precise without being explicit about what it is precise about** — a reader of
`phase0_harness.py:99` can see *that* patch equality is required and cannot tell whether
that is byte-provenance by design or strictness by accident. Deliverable: the receipt
carries an explicit `claim` field (or equivalent documented statement) naming which of (a)
byte-provenance or (b) reproducibility it asserts, so the next person to hit a
`HarnessBindingError` can tell whether the guard is doing its job or overreaching.

## Recommendation, pending that test

**Keep exact patch equality. Make the environment immutable instead of making the check
lenient.**

Reasoning: the guard fired **correctly**. It detected a real, unnoticed change to the
environment underpinning the accuracy program's provenance. Relaxing a guard in response to
a true positive converts it into a default — and the drift happened *because* the venv
depends on a mutable system package, so leniency treats the symptom.

```
sudo dnf install python3-dnf-plugin-versionlock
sudo dnf versionlock add python3.12 python3.12-libs
```

The versionlock is the more important half. A plain downgrade restores green and leaves the
trap armed for the next `dnf update`; **a pin that only holds until the next update is a
default, not a boundary.**

### The honest cost of this recommendation

Exact binding means a CPython security update **blocks the gate** until someone rules. That
is a real cost and it must be paid deliberately rather than discovered. It needs a written
re-mint procedure, which does not currently exist:

1. Owner ruling authorising the interpreter change, with the reason recorded.
2. Re-run the decisive test above; record whether any digest moved.
3. Re-mint via `build_harness_receipt` against the tree — **never hand-edit the receipt**
   (precedent: the P0-X re-mint, where only `code_revision` changed and the JSON was
   generated, not edited).
4. **Retain the superseded receipt**, the way `gate-baseline-14.superseded.txt` was retained
   — deleting it would make every prior gate unverifiable.
5. Re-gate and confirm the failure set before/after.

### Rejected alternative

*Compare on (major, minor) and emit a warning when the patch differs.* Rejected: a warning
nobody reads is 0-CLAIM — a governance artifact asserting a property is not evidence the
system has it. It would have produced a line in a log that no one saw, and the drift would
still be undetected. The refusal is the feature.

## Open question for the owner

If the decisive test shows **all digests identical** across two Fedora 3.12.x builds, does
that change the ruling? My position is no — it would show the patch level does not *currently*
affect results, not that it cannot. But that is a claim about risk tolerance, which is the
owner's to set, not mine.
