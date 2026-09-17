---
name: wp3-step3-confirmation-precommitment
description: "Written BEFORE WP3 step 3 — V5 skips confirmation entirely, plus the closed list of tests the gate will move"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP3 step 3 pre-commitment (written 2026-08-10, BEFORE implementation)

## ⛔ THE FINDING THAT RESHAPED THIS STEP — V5 SKIPS CONFIRMATION ENTIRELY
`v5_pipeline.py:304` carves `df_confirmation`. It then appears **only** at `:312-313` (the
partition commitment) and `:324` (a log line). **It is never evaluated.**
`_terminal_audit_and_export` (`:1153`) evaluates the **terminal** partition directly once the
finalist is locked.

**The production flow is finalist → terminal.** `state_transition_table.md:49` ("No Skip
Transitions") forbids exactly that, and the machine cannot express it. **So wiring the state
machine would have failed on the FLOW, not on the assignments** — and step 3 must give V5 the
confirmation event it lacks before any wiring is meaningful.

This is the same shape as the wiring step, one level deeper: the partition is *carved and
committed* — it looks governed in the commitment — and then never used. **A committed partition
that is never evaluated is indistinguishable, in the evidence package, from one that was.**

### Second finding, folded in — the one-shot guarantee dies with the process
`:1162` `getattr(self, "_terminal_holdout_audited", False)` is an **in-memory instance attribute**.
A new `V5Pipeline` object resets it, so two evaluations in two processes are both permitted.
The persistent `TerminalEvalLedger` (`terminal_eval_contracts.py:83`) exists with **zero callers**.
**The one-shot terminal guarantee is currently enforced by a boolean that does not survive a
restart.**

## CLOSED TEST LIST — expected to move; nothing else may
Closed-by-the-system (rule 0n) — enumerable from a finite suite.

1. **`tests/backend/test_v5_pipeline.py:1444,1447`**
   `test_v5_pipeline_feasibility_probes_and_terminal_holdout_firewall` calls
   `_terminal_audit_and_export(...)` **directly**, bypassing any confirmation gate, and asserts the
   second call is refused (`len(calls) == 1`). Its one-shot assertion stays valid; **the direct
   call may now need a PASS precondition.** Was previously on the wiring step's *must-not-move*
   list — it moves now for a different and legitimate reason.
2. `tests/backend/test_v5_stages_modular.py` — `_evaluate_holdout` / full-run coverage
3. `tests/backend/test_holdout_evaluation_with_sample_weight.py` — builds its own `df_holdout` and
   calls `_evaluate_holdout` directly; **should NOT move** unless the gate is placed inside
   `_evaluate_holdout` rather than around the terminal audit. **If it moves, that is a signal the
   gate is in the wrong place.**
4. `tests/backend/test_stage_combination_framework.py::test_stage5_tier_b_holdout_gate`
5. Full-`run()` suites that will now traverse confirmation: `test_bounded_loop_orchestrator.py`
   (integration-marked), `test_pipeline_audit_fixes.py`, `test_target_metric_normalization.py`,
   `test_v5_intake.py`, `test_custodian.py`

**Anything not listed that moves is a real regression.** Do not extend after seeing failures.

## ⛔ OUTCOME — 6 regressions, NONE on the closed list. Four fixed; two are real design findings.
Gate after step 3: **20 failed / 826 passed** against the 14 baseline. **The tests I predicted
would move did not, and six others did** — the pre-commitment worked precisely because it was
closed: a plausible story about why six regressions were acceptable was never available.

**Fixed (4):** `run_state_machine` was set in `__init__` (`:169`) and unavailable to instances built
via `V5Pipeline.__new__` → made a lazy property. And the pipeline now genuinely **requires signing
configuration to run**, because confirmation is mandatory and its receipt must be signed — resolved
in the *environment* (an autouse session fixture in `tests/conftest.py` that respects preset values
and creates no key), never by softening the requirement in code.

### FINDING A — a resumed run CANNOT confirm, and terminates INCONCLUSIVE
`df_confirmation` is created only at `:359`, inside the non-resume branch. It is then passed as
`df_confirmation if "df_confirmation" in locals() else None` (`:709`, `:855`), so **on the resume
path it is `None`** and confirmation returns `INCONCLUSIVE`.

**Every resumed study therefore terminates INCONCLUSIVE.** Fail-closed is the right default, but it
makes HITL resume useless: a human pauses for review, resumes, and the study is dead. The real gap
is that **the resume path does not reconstruct the protected partitions**, so it cannot honour the
row commitments it was authorised under.
Also flagged: `"df_confirmation" in locals()` is a fragile idiom for a governance-critical input —
absence should be explicit, not inferred from scope.

### FINDING B — `S_SEARCH → S_SEARCH` is not a legal transition, and correctly so
The corrupt-fold retry path calls `transition(S_SEARCH)` while already in `S_SEARCH`. The spec gives
`S_SEARCH` exactly three targets (`state_transition_table.md:12,13,32`) — `S_STABILITY_CHECK`,
`S_STOP_BUDGET`, `S_PAUSED_FOR_REVIEW` — and **no self-loop.**
**A retry within a phase is not a state transition.** Fix by not calling `transition()` when the
phase is unchanged. **Do not add a self-loop edge**: that would make the machine unable to
distinguish "still searching" from "illegally re-entered search", which is exactly the P0 just
closed.

## Prediction
**Expect real movement** — unlike the partition-wiring step, where the gate was structurally blind.
This alters control flow: a path that previously ran straight to the terminal partition now
requires a PASS. **An unchanged failing set would mean the gate is not in the path.**

## Claim ceiling when it lands
> **V5 performs a confirmation event and cannot reach the terminal partition without a PASS. This
> does NOT mean the study is governed: C2b and A2 remain open, so anything in-process can still
> mint an authorization and sign a payload. T-C and T-D remain unexpressible until step 4.**

See [[wp3-divergence-diff]], [[decisions]] (Rule 0), [[tickets]].
