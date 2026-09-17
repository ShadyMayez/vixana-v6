---
name: tierb-batch-1-precommitment
description: "Tier B batch 1 — T-039's t032 half, T-038, T-041. One pre-commitment, one attack, one dispatch, one gate."
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# Tier B batch 1 — pre-commitment (written BEFORE implementation, 2026-08-11)

First application of rule **0ar**. Three mechanical instrument fixes, **one** of everything.
T-034 contributed **zero** items (recon closed with no fixes warranted).

## ⛔ THE BOUND, VERBATIM — carry it into the closing claim
> **T-038 and T-041 both FAIL CLOSED today. Neither has produced a false green.**
> The exposure is an **instrument going green over a hollow control**, not a hollow control.
> Same bound as T-039. Nothing in the closing claim may read as either having been broken.

## The three items

### 1. T-039's `t032` half — two substring predicates (Claude-authored, no dispatch)
`docs/t032_t035_independent_gate_resident_controls_attack.py`
- **T-A** `_refusal in s` — a test module *mentioning* `UngovernedModeRefused` in a comment
  satisfies it.
- **T-B** the `_markers` loop, `if v in _s` — same shape; narrowing it from 2 markers to 3 raised
  the *difficulty* of an accidental match, not its *kind*.
Replace both with AST node matching. `wp3` T-L's equivalent fix (`b2b29cf`) is the model.

### 2. T-038 — the V5 control over-constrains (Codex, `tests/`)
`tests/backend/test_gate_resident_controls.py:221` wraps the control in `pytest.raises(Exception)`,
so it asserts *"V5 raises, and not the refusal"* when its proposition is only *"V5 is not refused"*.
If V5 ever returned early the control would go red for an unrelated reason. **Fails closed.**

### 3. T-041 — a reference is not an invocation (Codex, `tests/`)
`tests/backend/test_gate_resident_controls.py:350` (and `:247`) assert enforcement with
`isinstance(node, ast.Name) and node.id == "can_resume_to_search"`. A **mention** satisfies it —
`_ = can_resume_to_search` would pass. Must require an `ast.Call` whose `func` is that Name.

> **Why T-041 matters more than its size:** the **attack is currently stricter than the
> gate-resident control it mirrors**, and *the gate is what runs on every change*. The stronger
> instrument runs rarely, the weaker one runs always. That asymmetry is worse than either predicate
> alone. The fix is a **port** of the two-line change already written in `b2b29cf`, not a design.

## Failure signal — re-derived (0an)
- Gate on `tests/`: **14F / 841P / 2S / 2D**, failing set byte-identical to
  [[gate-baseline-14.txt]] (`5d439c07`). **Counts must not move** — no test is added or removed;
  two assertions change shape inside existing tests.
- All instruments hold: `t032` **5/5**, `wp3` **13 · 10P/0F/3NI**, `t013` **12/12**, `t031` **5/5**,
  `t033` **5/5**, WP0 validator exit 0 conformance `[OK]`, T-034 detector exit 0.

Not falsifiable by any ruling here: it follows only from "no test count changes".

## Discrimination — per item, and the *hollow case* is the target
- **Items 1** — by **injection** (0ap option 3): a synthetic source carrying the markers only in
  comments/imports. **Old predicate passes it (CONTROL), new predicate refuses.** No repo mutation.
- **T-041** — **Codex-performed mutation** (0ap option 1): make `transition` *reference*
  `can_resume_to_search` without calling it ⇒ the gate test must **fail**. Restore byte-identical,
  report both digests. The old predicate passing that state is the CONTROL.
- **T-038** — by **injection**: monkeypatch `_run_v5_pipeline` to return `None`. The **old** control
  fails (it demands an exception); the **new** one passes. That is the whole proposition.

## Closed test list
`tests/backend/test_gate_resident_controls.py` (2 tests, must stay 2), the six `docs/` instruments
above, the WP0 validator, and the **full gate on `tests/`** with rule 0d applied first.

## Out of scope
Anything under `backend/` (T-041's mutation is temporary and restored). T-037 (**parked**).
T-040, T-019, T-022, T-036, T-017 (**Tier C — do not self-promote**).

Related: [[process-tiers]] · [[decisions]] 0ar/0-NAME/0ap · [[tickets]] T-038 / T-039 / T-041
