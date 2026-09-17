# TICKET — `Id` is used as a model feature (open)

**Found:** 2026-08-14, while sizing the `v6_cls` restriction space for V-9.
**Status:** OPEN, and **DEMONSTRATED** as of 2026-08-14 — no longer a hypothetical concern.
Deliberately NOT fixed. Fix takes option C's shape — see below.

## ⛔ DEMONSTRATED CONTAMINATION (V-9c, `6017a7c`)

Two of the thirteen compositional winners in the V-9c pair search select partly on the row
identifier:

```
  identity | Shuttle >= 4.07 & Id >= 254.227  | balanced_accuracy
  identity | Id >= 254.227 & Position != 'LS' | balanced_accuracy
```

**A framing that selects on a row identifier is not a framing at all.** This is the first time
the defect has visibly touched a result rather than sitting as a theoretical concern, and it
raises the ticket's standing without changing its content.

**It did not drive the conclusion.** Excluding both winners gives `11/700`, `q = 0.01571`,
CI `[0.00880, 0.02792]` — still NOT_ADMISSIBLE against `q_max = 0.005563`. Reported this way
deliberately: the defect contaminated two winners AND the verdict survives their removal, and
both halves belong in the record.

## The defect

`Id` is numeric with **1820 distinct values over 1820 rows** — a pure row identifier. It is
passed into every model as a feature.

`v6_arms._build_preprocessor` drops identifier-like columns by a derived cardinality rule,
but only for **object** columns:

```python
if features[column].nunique(dropna=True) > 0.5 * max(len(features), 1):
    continue        # reached only for non-numeric columns
```

`Id` is numeric, so it never reaches that branch.

## ⛔ The comparison stands; the absolute scores do not

**All four arms carried the identifier identically, so V-6's ranking is unaffected.** But
every absolute figure — **including the confirmation event** — was produced by models with a
row identifier available, and a tree model can absorb an identifier into leaf structure.

> **Any future citation of a V-6 absolute number carries that qualifier.**

## ⛔ The mechanism is the same class as the guards that got walked around

`_build_preprocessor` was written against **the shape the defect usually takes** — a
high-cardinality text column — rather than against **the property that matters**, which is
cardinality relative to row count, regardless of dtype.

And `IdentifierQuarantine` already exists in `split_policy.py`, with exactly this
responsibility, and is **not wired into this path**. A guarantee with no callers is the 0as
pattern.

### Consolidated: four instances in one stretch of work

A check keyed to a **declaration or a proxy** while the **underlying reality** went
unchecked:

| # | check | keyed to | what actually varied |
|---|---|---|---|
| 1 | `induced_task_type` | the transform's NAME | the materialised target |
| 2 | `assert_target_consistent` (absent in v1) | the declared metric | the produced target values |
| 3 | `assert_comparable` | the declared task TYPE | the measured quantity's scale |
| 4 | `_build_preprocessor` | column DTYPE | cardinality relative to row count |

Three were fixed by **eliminating the gap** (v2 makes framings comparable by construction)
rather than by widening the guard. This one is the fourth, and the same move applies: quarantine
by the property, not by the dtype.

Two more were found later, bringing the direct-family total to seven:

| # | check | keyed to | what actually varied |
|---|---|---|---|
| 5 | a statistic's name (`q`) | the label | the sampling frame beneath it (V-9b pool 35 vs V-9c pool 58) |
| 6 | `TICKET-arm-d-nondeterminism` status line | "OPEN. NOT fixed in place" | option C had landed at `61c11b4` |
| 7 | `agent_loop.py:440` docstring | "through a single gateway" | the module has **zero** gateway tokens |

## ⛔ THE MIRROR — an enforcement with no legitimate counterpart

**Found 2026-08-15 (A-0b). This is the inverse shape and it needs its own entry, because a
detector for one direction will not catch the other.**

The seven above are all **a declaration contradicting reality** — a name, a status, a docstring
or a label saying one thing while the thing beneath it is another. A-0b is the mirror:

> **The guard is REAL and correct. The thing that legitimately satisfies it was never built.**

`V5Pipeline.run()` refuses at line 1 unless `VIXANA_GOVERNANCE_SIGNING_KEY_PATH` and
`VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH` are set. Derived across the whole repo: **every setter is a
test fixture or an attack instrument.** No deployment surface, no `.env`, no operator doc. The
`Dockerfile` sets three other `VIXANA_*` vars and neither of these.

`fcbfaf3`'s own message records how it happened, and nothing was hidden — it was stated plainly
and read as complete:

> *"The pipeline now genuinely REQUIRES signing configuration; resolved in the ENVIRONMENT via an
> autouse session fixture that respects preset values and creates no key, never by softening the
> requirement."*

**The package recorded a test-suite resolution as THE resolution.** The guard was strengthened
correctly and its legitimate counterpart was left unstated, so production has been unable to
start V5 since 2026-08-10.

⛔ **Detection asymmetry:** searching for *"a claim with no backing"* finds the seven. Finding
this one required asking *"what legitimately satisfies this enforcement, outside tests?"* — a
question no existing detector asks.

## Why this is NOT fixed here

Identical to `TICKET-arm-d-nondeterminism.md`. V-6 is confirmed, its protected entitlement is
spent and not resettable, and `v6_finalists.json` cannot be regenerated. Changing
`_build_preprocessor` at HEAD would make HEAD produce numbers that do not correspond to the
confirmed record.

**Owner ruling 2026-08-14: when fixed, wire `IdentifierQuarantine` in behind a snapshot
boundary exactly as Arm D did**, preserving an executable path back to what V-6 actually ran.
See `backend/brain/v5/v6_arms_frozen.py` and `docs/v6/v6_frozen_snapshot_check.py` for the
pattern, including the call site that stops the snapshot reading as dead code.

---

## T-006 standing CORRECTED 2026-08-15 — derived, not assumed

T-006 has been carried as *"latent by implementation choice"* — that `has_been_evaluated()`
ignores outcome, and V5 merely happens to call `record_evaluation` instead.

**That description was wrong, and the correction is stronger than the deferral claimed.**

Derived — every call site of `has_been_evaluated`, whole repo:

| site | kind |
|---|---|
| `terminal_eval_contracts.py:90` | the definition |
| `v5_pipeline.py:1601` | **a comment forbidding its use, not a call** |
| `docs/wp2_independent_custody_attack.py:611` | attack instrument |
| `tests/backend/test_v6_governance_core.py` ×4 | test fixtures |

**Zero production call sites.**

And the one-shot is enforced by a **guard**, not by a choice. `record_evaluation` refuses only on
a prior *success*:

```python
if any(e["request_key"] == request_key and e.get("outcome") == "success" for e in entries):
    raise RuntimeError("... already has a successful evaluation. One-shot violated.")
```

So a denial appends `outcome != "success"` and the next attempt still passes — **denials are
retryable, exactly as the comment at 1601 claims.**

> **T-006's defect is real in `has_been_evaluated` and unreachable from production.** The
> one-shot survives on a raise in the ledger, with the comment at 1601 as a second layer
> preventing a future edit from swapping in the defective predicate.

**Standing: still DEFERRED, but the reason is now derived rather than assumed.** *"Latent by
implementation choice"* is the wrong description and should not be repeated.
