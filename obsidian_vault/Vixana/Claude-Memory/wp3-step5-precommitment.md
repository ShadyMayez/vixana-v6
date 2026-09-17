---
name: wp3-step5-precommitment
description: "WP3 step 5 pre-commitment — make the HITL pause path's deadness executable as a two-part condition; main.py:5041 stays untouched"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# WP3 step 5 — pre-commitment (written BEFORE implementation, 2026-08-11)

Owner ruling: **prove the deadness executable.** Do not wire the pause, do not retire HITL, and
**do not touch `main.py:5041`.** Recon: [[wp3-step5-recon]].

## Deliverable
One new check, **T-L**, in `docs/wp3_independent_state_attack.py`, plus a re-pointing of T-C/T-F's
deferral reason. No production code changes. No Codex dispatch — the deliverable *is* the check.

## The two-part condition (modelled on the WP0 deferral gate)
The obligation being encoded: **if a production pause exists, the machine must be transitioned into
`S_PAUSED_FOR_REVIEW` AND `resume_run` must read the provenance back.**

- **Part A — no production pause trigger exists** (today's state):
  PASS, recording *why* the resume bypass is not a live defect. It also asserts the guard has not
  been quietly deleted while dead: `can_resume_to_search` must still exist and must still be
  enforced inside `RunStateMachine.transition`.
- **Part B — a production pause trigger exists**:
  FAIL unless **both** (i) the trigger path transitions to `S_PAUSED_FOR_REVIEW`, and (ii)
  `resume_run` consults the machine (`can_resume_to_search`, or a transition through it).

Detector for "a production pause trigger exists": any `raise VixanaPauseEscalationException` in
`backend/`, **or** any static caller of `_pause_and_exit` other than its own `def`. Derived by AST
from the source, not re-spelled (0ai).

> **Why a plain "assert it is dead" check is not enough.** That is satisfiable forever by nobody
> touching the feature, and it would fire *against* the person who finally wires it correctly. The
> two-part form is the only shape whose failure mode points at the right party: it goes red when a
> pause is wired **without** the read-back, and stays green when both land together.

## ⛔ Explicitly OUT of scope — and why each would be a false green
- **`main.py:5041`.** Routing the last raw stage write through the funnel turns T-C and T-F green
  and changes nothing observable, because `resume_run` cannot execute. It would retire WP3's last
  residual by tidying a dead line. T-C/T-F stay `NOT_IMPLEMENTED`, **re-pointed** from "T-020 read-
  back missing" to the real blocker: the path is unreachable.
- Raising the pause exception, calling `_pause_and_exit`, machine rehydration, `run_state.json`
  writers — all feature work, all ticketed, none of it step 5.
- The 9 fabricating tests in `test_v5_hitl_pause_resume.py` — ticketed (**T-035**), not touched, by
  ruling. What they *should* assert depends on how the pause path is eventually resolved.
- The frontend (`brain_v2_stage`, T-022) — untouched, its own package.

## Failure signal — re-derived, and checked against my own rulings (0an)
The attack currently reports **12 checks · 9 passed · 0 FAILED · 3 NOT_IMPLEMENTED**. After this
step: **13 checks · 10 passed · 0 FAILED · 3 NOT_IMPLEMENTED**.

**The NOT_IMPLEMENTED count must NOT drop.** This step closes no residual — that is the point of the
ruling. If it drops, something was tidied that should not have been. Nothing in this document makes
that prediction unsatisfiable: T-L is a new check and the three deferrals are untouched by it.

## Discrimination proof — REQUIRED (0ab), and it must be red for the right reason (0ao)
1. T-L green on the tree as-is.
2. Inject a `raise VixanaPauseEscalationException(...)` into the V5 loop → **T-L must FAIL naming
   the missing resume read-back**, not merely fail. Restore byte-identical, verify by digest (0am).
3. Separately, delete `can_resume_to_search`'s enforcement in `transition` → T-L must FAIL. Restore
   byte-identical.

A green T-L that has never been red proves nothing about the day the pause is wired.

## Closed test list
Interpreter `backend/.venv312/bin/python`.
- `docs/wp3_independent_state_attack.py` — 13 checks, 10P / 0F / 3NI
- `docs/t013_independent_ungoverned_gate_attack.py` — 12/12, must not regress
- `docs/v6_governance_wp0/validate_wp0_pack.py` — exit 0, runtime conformance `[OK]`
- `tests/backend/test_v5_hitl_pause_resume.py` (9), `tests/backend/test_v6_governance_core.py`

No production code changes, so the **full gate is not re-run** for this step; the failing set cannot
move. If any production file is touched, that ruling is void and the gate runs.

Related: [[wp3-step5-recon]] · [[wp3-divergence-diff]] · [[tickets]] T-020
