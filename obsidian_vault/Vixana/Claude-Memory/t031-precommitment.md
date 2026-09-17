---
name: t031-precommitment
description: "T-031 pre-commitment — make the gate's coverage boundary explicit and countable; tests/desktop was born dead in 6230d3d"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# T-031 — pre-commitment (written BEFORE implementation, 2026-08-11)

Owner ruling: **treat this as a claim correction, not a fix.** Once `tests/desktop` is collectible
or explicitly excluded with a recorded reason, **restate what the gate covers.**

## 1. Recon — verified from bytes at `d64a644`

| fact | evidence |
|---|---|
| `tests/desktop/test_openhands_core.py` imports `openhands_engine` from `vixana-desktop/containers/session-template/` | file lines 1–13 |
| **that directory has never existed** | `vixana-desktop/containers/` contains only `gateway`; **3 files tracked** under `vixana-desktop` total |
| `openhands_engine` exists **nowhere** in the repo | `find` across the tree, 0 hits |
| `tests/desktop/` has **exactly one commit**, `6230d3d` — the same commit that added `vixana-desktop` | `git log --all -- tests/desktop/` |
| the module contains **3** `def test_` functions | computed |
| `pytest tests/` **aborts at collection**, exit 2 | `Interrupted: 1 error during collection` |

> **It was born dead.** Not "broke at some point" — the test was committed referencing a module that
> was never committed. It has never been collectible, for the entire life of the repo.

## 2. The coverage boundary, computed (0ac — never a prose count)

```
pytest tests/         --collect-only --continue-on-collection-errors -> 854/856 collected, 1 error
pytest tests/backend  --collect-only                                 -> 854/856 collected
```

**Identical.** `tests/desktop` contributes **0** collected tests; `tests/fixtures` and
`conftest.py` contribute none either (0al — the complement of `tests/backend` under
`testpaths = tests` is exactly `tests/desktop`, and it is empty of collectible tests).

> **So the correction is bounded and small: the gate has always excluded exactly 3 tests, all in one
> file, and those 3 have never executed.** Every "839 passed" in the record means *the backend gate*.
> **No prior conclusion is invalidated** — the failing-set comparison has been byte-identical across
> dozens of runs and is unaffected by a module that never collected.

## 3. Scope — narrow

`openhands_engine` cannot be installed; it does not exist. So the fix is the ticket's second option:
make the module **skip explicitly and countably**, naming the missing dependency, so the omission
appears in the summary line instead of aborting the run.

- `pytest.importorskip("openhands_engine", reason=...)` (or equivalent) at module level, with a
  reason naming the absent `vixana-desktop/containers/session-template/` path.
- ⛔ **NOT `--ignore=tests/desktop` and NOT a `collect_ignore` in conftest.** Both convert a visible
  error into a **silent** exclusion, making the omission permanent and unreadable. The whole point
  is that the boundary becomes *countable*.
- After the fix, `pytest tests/` must exit on its own merits, and **the gate command becomes the
  documented one.**

## 4. Failure signal — re-derived (0an)

- `pytest tests/ --collect-only` currently exits **2** with `1 error`. After: exit 0, **0 errors**.
- The full gate on `tests/` must report the **same 14 failures / 839 passed / 2 deselected**, with
  the skip count rising from **1** to **1 + N**, N ≥ 1, and N reported by pytest, not by me.
- **The failing set must stay byte-identical to [[gate-baseline-14.txt]] (`5d439c07`).** A module
  that never collected cannot change it; if it does, something else moved and the package stops.

This prediction is not falsifiable by any ruling here: it follows only from "the module never
collected", which is a computed fact, not a decision.

## 5. Attack — `docs/t031_independent_gate_coverage_attack.py`

Written and committed **before** dispatch. Discrimination is proved by **boundary injection**
(rule 0ap): the detector runs `pytest --collect-only` against a **synthetic tree in a temp dir**,
never against mutated repo bytes.

- **CONTROL** — synthetic tree with one healthy test module ⇒ detector reports **0** collection
  errors. Without this, a detector that always reports 0 would pass every negative below.
- **DISCRIMINATION** — synthetic tree with one module importing a nonexistent package ⇒ detector
  reports **exactly 1** error naming that module. Proves red-on-reality with **zero repo mutation**.
- **T-A** — `pytest tests/` has **0 collection errors**.
- **T-B** — every test directory under `testpaths` is accounted for: collected-count parity between
  `tests/` and `tests/backend` is asserted as a **number**, so a future directory that silently
  contributes nothing is visible (0k).
- **T-C** — any dependency-skipped module skips via an explicit named mechanism, and the skip is
  **countable** in the summary; a bare `collect_ignore` or `--ignore` fails the check.

## 6. Closed test list
Interpreter `backend/.venv312/bin/python`.
- `docs/t031_independent_gate_coverage_attack.py` — must reach 0 FAILED / 0 NOT_IMPLEMENTED
- `docs/wp3_independent_state_attack.py` — 13 · 10P / 0F / 3NI, must not regress
- `docs/t013_independent_ungoverned_gate_attack.py` — 12/12, must not regress
- `docs/v6_governance_wp0/validate_wp0_pack.py` — exit 0, runtime conformance `[OK]`
- **Full gate, now on `tests/`**, vs [[gate-baseline-14.txt]] with rule 0d applied first.

## 7. Out of scope — ticketed, not chased
- **Whether the desktop feature should exist at all.** `openhands_engine` was never committed, so
  either the module belongs in a repo that was never merged, or the test is a stub for unbuilt work.
  That is a product question → **T-036**, not this package.
- `tests/desktop/__pycache__` holding a 3.14 `.pyc` (from a failed collection under the wrong
  interpreter) — noise, not evidence.

## 8. Dispatch
Codex implements. **Claude writes only the attack and this note.** Rule 0aq: this package **does**
contain a dispatch, so it does not need a separate authorisation.

Related: [[tickets]] T-031 · [[active-task]] · [[decisions]] 0ap/0aq
