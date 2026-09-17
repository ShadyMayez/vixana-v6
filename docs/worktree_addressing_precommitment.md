# Pre-commitment — the gate must measure the tree it runs in

**Written before the fix is dispatched.** Owner-ruled precondition package, sequenced *ahead of*
V-1 rather than folded into it, so that V-1's gate measures V-1.

## The defect

`pytest tests/` run from a git worktree imports **main's** `backend/`.

Seven test modules carry, at import time:

```python
sys.path.insert(0, str(Path("/home/shady/Vixana").resolve()))
```

That places the main checkout at `sys.path[0]` for the whole pytest session. Verified directly —
after that insert, `backend.__file__` is `/home/shady/Vixana/backend/__init__.py`.

Five further tests read main's **source** by absolute path, including
`test_no_hardcoded_columns.py:28`, which scans `backend/brain/v5/` for forbidden domain literals —
the R0 generality guarantee.

### ⛔ It failed loudly only by accident

The worktree gate aborts at collection with
`ModuleNotFoundError: No module named 'backend.brain.v5.confirmation_criterion'` — a module this
worktree has and main lacks, added by T-018 §5.

**Without a new module the run goes green against main's code.** Any V-package modifying only
existing files would have passed a gate that never saw it. The loud failure is the lucky case.

> **CEILING: no worktree gate result predating this fix has a verified subject.**

## Scope — 28 distinct sites, mechanical

Derived by `docs/instrument_absolute_root_detector.py`, deduplicated by (site, value).

| where | count | shape |
|---|---|---|
| `tests/` | 7 | `sys.path.insert` of the main checkout — redirects the whole gate |
| `tests/` | 5 | absolute reads of main's source / outputs |
| `tests/` | 1 | absolute output path |
| `docs/` | 15 | `REPO = '/home/shady/Vixana'` and two subject paths |

Every fix is the same change: resolve from `__file__`. **No behaviour change.**

## Why a cross-tree baseline is legitimate here

The baseline is taken on `main`, not in the worktree, because in the worktree there is no valid
before-state to measure.

> On `main`, the `sys.path` insert is a **no-op pointing at the tree already under test.** Main's
> gate is therefore not a different measurement — it is *the same measurement with the defect
> inert*. That is the property that makes the comparison legitimate, and it is exactly the property
> that fails in a worktree.

## PRE-COMMITTED EXPECTED DELTA — derived, with each component attributed

Baseline: `main` @ `ab23409`, `pytest tests/`.
Target: worktree @ post-fix, same invocation.

The worktree contains exactly two code packages main does not:

| # | source | expected effect on the gate | attribution |
|---|---|---|---|
| 1 | **T-018 §5** (`b273e30`) | **+1 passed** — `test_full_run_without_criterion_is_inconclusive_and_never_reaches_terminal` is new | new test, added in that package |
| 2 | **T-018 §5** (`b273e30`) | **0** — the three regressed tests were repaired to the committed-criterion contract and pass | measured: 36 passed in that file, by my own run |
| 3 | **T-051** (`6097018`) | **0** — added no tests; backend selection was 82P/1F with the 1F confirmed pre-existing by stashing | measured |
| 4 | this package | **0** — mechanical addressing only | pre-commitment |

**Expected: main's `passed` + 1, with the failing set byte-identical to main's.**

Anything else is a **finding about the fix**, not noise to absorb. In particular a change in the
*failing set* means the worktree gate is seeing code main's gate did not, which is the whole point —
but each such difference must be named and attributed to package 1, 2 or 3, or it is unexplained.

## ⛔ NAMED BRANCH — `test_no_hardcoded_columns.py` / `test_general_agent_autonomy.py`

These two tests will, for the first time, read **the worktree's** `data_transforms.py` — the file
T-051 rewrote, and the file carrying T-059's substring column resolution.

**Both outcomes are results. The interpretation is fixed here, in advance, so that attribution is
not argued after the fact.**

- **PASS** ⇒ the R0 generality check is clean on code it has never read. The guarantee is
  re-established, not merely restated.
- **FAIL** ⇒ **this is NOT a regression from this package.** It is *the first time the check ever
  looked.* T-051 introduced a literal the generality guarantee bans, and the guarantee was
  structurally unable to see it.

> **If it fails: STOP. Report. Do not fix inside this package.** A banned literal in
> `data_transforms.py` is a generality defect and gets its own dispatch.

## Close conditions

1. Worktree `pytest tests/` completes — no collection abort.
2. Result matches the derived expectation above, or every difference is named and attributed.
3. `docs/instrument_absolute_root_detector.py` exits **0** — the instrument now proving its own
   class is empty.
4. The three frozen instruments (t018 7/7, t051 9/9, t051-coverage 6/6) unchanged and still green.

## Provenance of this document

Written **before dispatch**, after the recon that produced the 28-site enumeration. The enumeration
itself was produced by a detector with four defects of my own, all found by perturbing it and
watching whether the result moved as predicted — which is why **step 7b** now exists.
