---
name: t032-t035-precommitment
description: "T-032 + T-035 pre-commitment — one class: controls whose guarantee lives only outside the gate. Two self-contained gate-resident tests."
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# T-032 + T-035 — pre-commitment (written BEFORE implementation, 2026-08-11)

Owner ruling: **one class, one test per control, each failing when its control is removed.**
Scoped together because both are *controls whose guarantee lives only outside the gate*.

## 0. Binding constraints from the ruling

1. **Self-contained tests. NOT shell-outs to `docs/*_attack.py`.** Implementing them by invoking an
   attack would answer **T-037** by accident, in a work order, without a ruling.
2. **T-035 is a GATED DEFERRAL, not a fix. It is NOT marked CLOSED.**
3. **Part A's gap predicate is derived from CAPABILITY, not from two names** (0af/0al) — see §3.
4. **T-032's ceiling, verbatim, in the closing claim:**
   > `VIXANA_ALLOW_UNGOVERNED` is an env var any in-process caller can set. It inherits **A2/C2b
   > exactly — it is a default, not a boundary.**
   A gate test proves the default is **asserted inside the gate**. It does **not** upgrade the
   default to a boundary, and no closing claim may read that way.
5. **Depth limit spent.** This is the one critique round on the T-035 design. The next observation
   goes to a ticket, not another layer.

## 1. The class, measured (ceiling — this package does NOT close it)
**9 attack/audit files, ~218 P/F/NI assertions, ZERO invoked by the gate.** → **T-037**, its own
package. Closing two controls does not close the class, and no claim here may suggest it does.

## 2. T-032 — the ungoverned-mode refusal
One test asserting that with `VIXANA_ALLOW_UNGOVERNED` unset, **each of the four non-V5 entry
functions raises `UngovernedModeRefused`** — the four derived from the T-013 scope, not re-spelled
(0ai): `run_legacy_linear_pipeline`, `run_brain_v2_executor`, `_run_v4_pipeline`,
`run_hybrid_v3_pipeline`.

**CONTROL, required (0b):** `_run_v5_pipeline` must **not** raise it. Without this, a change that
refused everything would satisfy the test while breaking the only architecture carried forward.

**Today deleting all four `refuse_if_ungoverned` calls leaves the gate 160/160 green.** After this
package it must not.

## 3. T-035 — clause 27 as a two-part deferral gate

**Part A — the gap is real** (both conjuncts required):

**A1. No production path can produce a transition into `S_PAUSED_FOR_REVIEW`** — derived by
enumerating **capability**, i.e. every call site that could effect the transition, not by grepping
two names. Enumerated at `03d2619`, excluding vendored `.venv312`:

| | count | detail |
|---|---|---|
| constant-target `transition` / `transition_run_state` sites | **18** | exactly **1** targets `S_PAUSED_FOR_REVIEW`: `main.py:2147` |
| dynamic-target sites (**the 0al blind spot**) | **2** | `main.py:593` and `main.py:887` |
| `raise VixanaPauseEscalationException` | **0** | across all repo-owned `backend/` |

Both dynamic sites must be **resolved, not waved past**:
- `main.py:593` is inside `transition_run_state` itself — a **pass-through** of the funnel's own
  parameter, not an independent origin. Its callers are the 18 constant sites.
- `main.py:887` is in `set_stage`; its target comes from `MACHINE_TERMINAL_STAGE_TARGETS`, whose
  value set must be **derived by AST** and asserted to exclude `S_PAUSED_FOR_REVIEW`. Derived
  today: `S_END_UNGOVERNED`, `S_FAILED`, `S_BLOCKED`, `S_CANCELLED` — four terminals, none paused.

**A2. The clause-27 machinery is intact** — `can_resume_to_search` defined, **enforced inside
`transition`**, and provenance recorded on suspension. **Load-bearing:** unreachable code is exactly
what gets deleted with nothing noticing.

**Part B — when the gap closes, the obligation comes due.** The moment a production trigger exists,
the test demands `resume_run` consult the provenance, and fails otherwise.

### ⛔ Stated limits of the filter — an incomplete absence-proof is `NOT_EXERCISED`, not green
*"Found no matches"* and *"established there are none"* must not collapse into one pass.
- A dynamic-target transition site whose target set **cannot be resolved** from an enumerable source
  ⇒ **NOT_EXERCISED**, naming the site. Never a pass.
- Raise sites are classified: direct construction naming a class / **bare re-raise** / anything
  else. **A bare re-raise cannot ORIGINATE an exception** — it re-raises the one in flight, and with
  zero origination sites there is none — so the 6 bare re-raises in `backend/` are soundly excluded
  by argument, not by omission. Any raise of a **third** shape ⇒ **NOT_EXERCISED**.

### Why `wp0_deferred_obligations.json` is NOT reused — recorded per the ruling
That file governs **`LEGAL_TRANSITIONS` edge reachability**. Production reachability is a
**different notion**: `S_PAUSED_FOR_REVIEW` has **9 inbound edges** (from `_PAUSABLE_STATES`) and
**zero callers**. It is edge-reachable and production-unreachable at the same time. Reusing that
file would conflate the two and make the WP0 gate assert something it does not mean.

### Why there is no ticket-status conjunct
Owner ruling: dropped. 0ah exists to catch *closing the ticket without closing the gap*; a condition
with **no ticket-status input cannot be wrong about ticket status**. Both halves derive from the
runtime. Cost accepted: nothing schedules a human revisit of T-020 — **scheduling a human revisit is
not the gate's job.**

## 4. Failure signal — re-derived (0an)
- Gate on `tests/`: **14F / 839P / 2S / 2D**, failing set byte-identical to
  [[gate-baseline-14.txt]] (`5d439c07`). **Passed count rises by exactly the number of new tests.**
- The three existing attacks must not regress: wp3 **13 · 10P/0F/3NI**, t013 **12/12**,
  t031 **5/5**.
- ⛔ **T-035 must NOT reduce wp3's NI count.** It adds a gate-resident assertion; it closes nothing.

Not falsifiable by any ruling here: both follow from "the tests are new and the pause path is
unchanged".

## 5. Discrimination — Codex-performed mutation (0ap option 1)
The properties under test exist only in the source, so injection cannot reach them. **Codex mutates
on instruction and reports; I re-derive by running the gate myself and verifying restore digests.**
1. Delete `refuse_if_ungoverned` from **one** entry function ⇒ the T-032 test **fails naming that
   function**. Restore byte-identical.
2. Remove `can_resume_to_search`'s enforcement in `transition` ⇒ the T-035 test **fails on A2**.
   Restore byte-identical.
3. Inject a `raise VixanaPauseEscalationException` ⇒ the T-035 test **fails on Part B**, not on A1.
   Restore byte-identical.

A test that has never been red proves nothing about the day the control is removed.

## 6. Closed test list
Interpreter `backend/.venv312/bin/python`.
- the new test file (Codex names it), run alone and inside the gate
- `tests/backend/test_v5_hitl_pause_resume.py` (9) — **must stay untouched and green**
- `docs/wp3_independent_state_attack.py`, `docs/t013_independent_ungoverned_gate_attack.py`,
  `docs/t031_independent_gate_coverage_attack.py`
- `docs/v6_governance_wp0/validate_wp0_pack.py` — exit 0, conformance `[OK]`
- **Full gate on `tests/`**, rule 0d applied first.

## 7. Out of scope
The 9 fabricating HITL tests (**they test the handler, which is legitimate**); wiring attacks into
the gate (**T-037**); anything under `docs/`; T-020's actual fix.

Related: [[tickets]] T-032 / T-035 / T-037 · [[wp3-step5-recon]] · [[decisions]] 0ah/0af/0al/0ap
