---
name: wp3-step5-recon
description: "WP3 step 5 recon — the entire HITL pause/resume path is unreachable, so T-020's stated fix is unimplementable"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# WP3 step 5 — recon (2026-08-11, read-only, verified from bytes at `86cb16f`)

**Conclusion: T-020's stated fix cannot be implemented, because there is no recorded entry state to
read back — nothing in production ever enters `S_PAUSED_FOR_REVIEW`.**

## The chain, each link verified

| # | claim | evidence |
|---|---|---|
| 1 | `VixanaPauseEscalationException` is **defined but never raised** | declared `v5_pipeline.py:62`; zero `raise` sites in the repo |
| 2 | so `main.py:2143`'s `except` is dead, and **`transition_run_state(S_PAUSED_FOR_REVIEW)` at `main.py:2149` never executes** | it is the *only* transition into that state anywhere |
| 3 | therefore `_pre_suspension_state` is **never recorded** | `run_state.py:279-280` sets it only on entry to `S_PAUSED_FOR_REVIEW` |
| 4 | `_pause_and_exit` — the only writer of `paused_hypothesis.json` and the only other `paused_for_review` writer — has **no static callers** | `v5_pipeline.py:1651`, sole grep hit is its own `def` |
| 5 | `_pause_and_exit` **never touches the state machine** even if called | no `run_state_machine` / `transition` in its body; its DB write is wrapped in `except Exception: logger.warning` |
| 6 | `resume_run` therefore **cannot pass its own preconditions** | `main.py:4969` 400s unless `status == "paused_for_review"`; `main.py:4990` 400s unless `paused_hypothesis.json` exists |
| 7 | `run_state.json` has **two readers and zero writers** repo-wide | `main.py:4956` (resume cold path), `main.py:6056`. So the cold-resume recovery branch is dead too |
| 8 | `RunStateMachine` has **no rehydration** | `to_dict()` exists with no consumer; no `from_dict`; `state_transitions.jsonl` is append-only and read only by a test |
| 9 | `can_resume_to_search` is **correct and unreachable** | `run_state.py:162`, enforced at `:231-234`, gated behind a state nothing enters |

## The suite does not discriminate this
`tests/backend/test_v5_hitl_pause_resume.py` (9 tests) **fabricates** the paused state — it writes
`{"status": "paused_for_review", "stage": "paused_for_review"}` straight into `RUNS` and inserts a
DB row (`:163`, `:177`, `:397`, `:444`). It never *causes* a pause. So nine green tests assert the
behaviour of a state **production cannot produce**, and would stay green if the pause path were
deleted outright. Rule 0 at suite level. No frontend calls `/resume/` either.

## Why this is the WP3 thesis one layer further out
[[wp3-divergence-diff]] found *a correct machine and an unenforced one coexisting, with production
on the latter*. This is worse: a correct clause (`BL21-CLAUSE-27`), a correct guard
(`can_resume_to_search`), a correct transition table — and **no production path at all**. The spec
amendment, the invariant, the test-catalog rows and the closure row are all satisfied by code that
cannot run. Rule 0p's own warning text names this exact clause: *"`BL21-CLAUSE-27`'s
constrained-resume requirement was deferred in [the weaker] form and remains unread by production
two packages later."* It is not merely unread — it is unreachable.

## ⛔ The trap in the narrow fix
`main.py:5041` (`state["stage"] = "stage_1_data_reasoning"`) is the last raw stage write, and the
sole remaining residual behind the WP3 attack's T-C and T-F `NOT_IMPLEMENTED`. **Routing it through
the funnel would turn both green and change nothing observable**, because the enclosing function
cannot execute. That is precisely the "make the diff close" move [[tickets]] T-021 warned against,
and it would retire the last WP3 residual by making a dead line tidy.

## Options put to the owner (2026-08-11)
1. **Prove the deadness executable** — add a check that fails the day a pause is wired without a
   machine transition. Narrowest; closes nothing cosmetically.
2. **Wire the pause for real** — raise the escalation, transition the machine, then read it back on
   resume. This is a feature, not a WP3 step.
3. **Retire the HITL path** under the T-013 precedent — gate it, delete later.

Related: [[wp3-divergence-diff]] · [[tickets]] T-020 · [[decisions]] 0p
