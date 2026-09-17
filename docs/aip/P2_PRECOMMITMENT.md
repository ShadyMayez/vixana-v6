# P2 pre-commitment — τ and the budget controller

## Recon first, per the standing question: what is already failing that says this?

It fired on its first use. Two of the twelve baseline failures are
`test_bounded_loop_orchestrator`, whose own docstring specifies eight required loop
behaviours -- including **"2. Budget exhaustion routes cleanly to
RESOURCE_BUDGET_EXHAUSTED"** and **"3. Stage 2 plateau activates Stage 3 escalation."**
Two of P2's four τ triggers were already specified before this phase opened.

## What already exists

`backend/brain/v5/plan_schema.py` defines `LoopOutcome`, a nine-member enum including
`PLATEAU_STOP` and `RESOURCE_BUDGET_EXHAUSTED`.

**Every member has ZERO emit sites.** `grep -rn "LoopOutcome" backend/` outside its own
definition returns nothing. The vocabulary for stopping exists and nothing in the codebase
produces it.

> **That is the whole explanation for the six-hour `blood-transfusion` run. It is not that τ
> stopped late or chose badly -- there is no code path by which the loop can decide to stop
> at all.** The same shape as `agent_loop` with no production caller, and as
> `test_stage2_agentic_hpo` asserting a contract nothing consumed.

`FamilyBudgetPolicy` in `backend/orchestration/family_budget.py` IS wired (`main.py`,
`controller.py`) but governs per-family trial counts, not study termination. It is not τ.

## Therefore P2 is COMPLETE τ, not BUILD τ

Building a parallel termination vocabulary would leave the existing one unreachable and add
a second declaration of the same thing -- the defect family this project keeps hitting. The
work is to give `LoopOutcome` its first emit sites and add the three members it lacks.

## Pre-committed test list (written before implementation)

| id | assertion |
|---|---|
| TAU-1 | BUDGET_EXHAUSTED fires when the evaluation count is reached, by injection |
| TAU-2 | PLATEAU fires when K expansions pass without improving best fitness by > MDE |
| TAU-3 | FUTILITY fires when best fitness is below the floor and the trend is flat |
| TAU-4 | CEILING_REACHED fires when best fitness is within MDE of a MEASURED ceiling |
| TAU-5 | each trigger produces a DISTINCT outcome; "budget ran out" != "problem solved" |
| TAU-6 | a run that stops reports WHICH trigger fired and the evidence for it |
| TAU-7 | `STUDY_INCONCLUSIVE_INTRACTABLE` is terminal and DISTINCT from failure |
| TAU-8 | a hung evaluation is killed and recorded as `outcome=timed_out`, not lost |
| TAU-9 | a timeout is an Observation, not an exception that ends the study |
| TAU-10 | budget is derived from n x p and task type, not fixed |
| TAU-11 | budget is committed BEFORE any result exists, and is digest-bound |
| TAU-12 | a model marked UNAVAILABLE is never retried within a run |
| TAU-13 | model-routing failures are recorded outcomes, not log lines |
| TAU-14 | τ with no trigger satisfied does NOT stop -- absence of a stop is not a stop |
| TAU-15 | LoopOutcome now has emit sites; the enum is reachable |

## Acceptance gate
`blood-transfusion` completes in bounded time with a recorded τ trigger, and all four
triggers are demonstrated firing by injection.
