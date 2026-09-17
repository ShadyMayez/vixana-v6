---
name: t024-precommitment
description: "Written BEFORE T-024 — the four sites, the closed test list, and the scope boundary that must not move"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# T-024 pre-commitment (written 2026-08-11, BEFORE implementation)

## Scope — four sites, computed not quoted (rule 0ac)
| site | function | form | target |
|---|---|---|---|
| `main.py:2354` | `_run_v4_pipeline` | **raw** `state["stage"]="completed"` | `S_END_UNGOVERNED` |
| `main.py:4525` | `run_legacy_linear_pipeline` | `set_stage(..., "completed")` | `S_END_UNGOVERNED` |
| `controller.py:952` | `run` (Brain V2) | `set_stage(..., "completed")` | `S_END_UNGOVERNED` |
| `controller.py:2662` | `run` (Brain V2) | `set_stage(..., "completed")` | `S_END_UNGOVERNED` |

Plus: `wp0_deferred_obligations.json` → `ticket_status: "CLOSED"`.
**The gate forces this pairing** — closing the ticket without adding inbound edges fails, and adding
edges while it is open fails. This is the first package where **the gate demands work rather than
recording intent.**

## ⛔ SCOPE BOUNDARY — the thing most likely to expand
**Do NOT let this become "should these pipelines exist?"** That is **T-013**, a separate ruling, and
**it is not due.** T-024 gives three pipelines an honest terminal state. It does **not** retire,
gate, deprecate, or restrict them. A V4 run that completes still completes.

Second boundary: `resume_run`'s teleport (**T-020**) stays untouched. T-F's deferred set goes
**2 → 1**, not 2 → 0.

## Closed test list (rule 0n) — frozen, will not be extended after seeing failures
Files referencing V4/legacy/Brain-V2 completion or the state vocabulary:
1. `test_v6_governance_core.py` — conformance + state machine. **Must move**; it asserts the graph.
2. `test_live_run_stage_vocabulary.py` — `RunStage` vocabulary. Moves **only if** a new UI stage
   string is introduced. **If it moves, question whether the projection was needed at all.**
3. `test_sherlock_integration.py` — `test_v4_pipeline_syncs_live_runtime_stage_on_completion`
   asserts V4 completion syncs the live stage. **Must move** — that is exactly the behaviour
   changing.
4. `test_hybrid_v3_dispatcher.py`, `test_hybrid_v3_pipeline.py` — legacy dispatch.
5. `test_governance_mode.py`, `test_governance_summary.py`,
   `test_context_loop_governance_integration.py` — read stage as governance evidence.
6. `evidence_package_generator.py` — **not a test.** If it moves, the evidence package's terminal
   vocabulary changed shape → **surface it, never absorb it.**

**Anything not listed that moves is a real regression.**

## UI projection — the decision this forces
`S_END_UNGOVERNED` must project to a `RunStage`. `apply_transition` maps every formal state to the
operator vocabulary, and the UI collapses to four values.

**Ruling: project to `COMPLETED`.** An ungoverned run *did* complete; showing `failed` would repeat
the exact misrepresentation clause 28 exists to prevent, one layer out. **The distinction lives in
the RECORD (formal state + reason code `RUN_COMPLETED_UNGOVERNED`), not in the operator's
four-value status.** This is deliberate and recorded here rather than decided during
implementation — the [[wp3-step4-precommitment]] §A lesson.

⚠ **Consequence, stated so it is not discovered later:** the UI cannot distinguish a governed from
an ungoverned completion. Clause 28's non-comparability control lives in the **evidence layer**;
the four-value status is not an evidence surface. → ticket if it ever needs to be.

## Prediction
`test_v6_governance_core` and `test_sherlock_integration` move. **If the failing set is unchanged,
the wiring is not in the path** — the same signal as step 4.

## Claim when it lands
> **Three confirmation-less pipelines name a terminal state that does not assert a confirmation.**

**NOT** that they are governed. **NOT** that their evidence is now separated — clause 28's
non-comparability control is spec-only until an evidence-layer package implements it. **T-I closes;
nothing else does.**
