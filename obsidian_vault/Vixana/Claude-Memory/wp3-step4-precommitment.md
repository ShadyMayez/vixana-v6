---
name: wp3-step4-precommitment
description: "Written BEFORE WP3 step 4 — the 15→UI mapping decision, settled, plus two pre-existing UI defects it exposed"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP3 step 4 pre-commitment (written 2026-08-10, BEFORE implementation)

## A. The UI mapping decision — SETTLED, and it is small
`vixana/src/app/hooks/useRunPolling.ts:5-10` is the whole contract:
```ts
function mapRunStageToWorkspaceStatus(stage: string): WorkspaceStatus {
  if (stage === "completed") return "completed";
  if (stage === "failed")    return "failed";
  if (stage === "blocked")   return "blocked";
  return "running";
}
```
**`WorkspaceStatus` has four values.** The UI does not need fifteen; it needs three terminal
labels and a catch-all. So the mapping is nearly determined rather than a design space:

⛔ **§A's `S_END` row is FALSIFIED — see §F.** Retained here as written so the correction is
legible rather than silently overwritten.

| formal state | `stage` string | → `WorkspaceStatus` |
|---|---|---|
| `S_END` | ~~`completed`~~ **outcome-dependent** | see §F |
| `S_FAILED` | `failed` | failed |
| `S_BLOCKED` | `blocked` | blocked |
| all others | their existing stage string | running |

**Constraint on step 4: the derived view must keep emitting `completed` / `failed` / `blocked`
for those three**, or terminal runs silently display as running. Everything else may collapse to
the catch-all — that collapse is a *deliberate* choice recorded here, not "whichever string was
nearest".
`RunSummaryPanel.tsx:301` separately renders the raw `stage` with `replace(/_/g, " ")`, so the
stage string remains the human-readable detail. **Do not collapse the stage string itself** — only
its projection onto `WorkspaceStatus`.

## B. ⛔ TWO PRE-EXISTING UI DEFECTS this exposed — ticket, do NOT fix in step 4
1. **`cancelled` falls through to "running".** The mapper has no `cancelled` branch, so a
   **user-cancelled run displays as still running, indefinitely.** With `S_CANCELLED` now a formal
   terminal state, the gap becomes visible in the UI as well as the record.
2. **`paused_for_review` falls through to "running".** A suspended run awaiting human review is
   shown as active work.

Both are frontend-type changes (`WorkspaceStatus` is a TS union) and touch components; both are
**out of scope for step 4**, which must not become a UI package. → **T-019**.

## C. T-E is the load-bearing check — it must ATTEMPT TO SET, not inspect
A derived view that still has a writable `setattr` path is **two sources of truth wearing one
name**, and class inspection cannot tell them apart. T-E currently inspects
(`"def update(" in live_src and "setattr(" in live_src`) — **that is a Rule 0 violation in the
check**: it passes on any refactor that renames `update` while leaving state writable.
**Rewrite T-E behaviourally before dispatch:** construct a `LiveRunState`, attempt to set `stage`
directly and via any update path, and assert the attempt is **refused** — while a legitimate
state change *through the machine* still propagates to the view. Both halves, or a view that
refuses everything passes.

## C2. ⛔ THE FINDING THAT RESHAPED STEP 4 — the funnel is bypassed
`backend/main.py:800` `set_stage()` looked like a single chokepoint: it validates via
`validate_run_stage`, writes `RUNS[run_id]["stage"]`, and mirrors into `LiveRunState`. 29 callers
go through it.

**Eleven writes do not.** 14 subscript writes to `["stage"]` exist; 3 (`:530`, `:805`, `:2105`)
call `validate_run_stage` on the preceding line and are legitimate. The other **11 assign a bare
string literal**, bypassing both the funnel and the validator — and they are the ones that matter:

*(I first counted 6 by grep; the AST check in T-F caught the undercount, because `head` had
truncated the output. **A comparison against a truncated input is a comparison against a different
question** — rule 0d's shape, in my own hand. The number is frozen at 11 in the attack per rule 0k.)*

| line | write | reached by |
|---|---|---|
| `main.py:1973` | `"completed"` | **normal return from the V5 pipeline** |
| `main.py:2017` | `"paused_for_review"` | `VixanaPauseEscalationException` |
| `main.py:2026` | `"failed"` | bare `except Exception` |
| `main.py:2214` | `"completed"` | normal return from the **V4** pipeline |
| `main.py:2295`, `:4437` | `"failed"` | bare `except Exception` |
| `main.py:4427` | `"blocked"` | `SuspiciousTargetError` |
| `main.py:4930` | `"cancelled"` | stop-all — **and §B.1 means the UI shows this as running** |
| `main.py:1837`, `:2054`, `:4858` | `"stage_1_data_reasoning"` | V5 / V4 / resume entry |

**Those are exactly the three terminal labels the UI keys on** (§A). So the picture from step 3 —
"V5 cannot reach the terminal partition without a PASS" — is true of the *partition* and false of
the *displayed state*: `:1973` writes `completed` on any non-exception return, consulting nothing.
**The state the operator sees is set by a raw dict write that the machine never observes.**

There are therefore **three** stores of stage, not two: `RunStateMachine`, `RUNS[run_id]["stage"]`,
and `LiveRunState.stage`. Subordinating only the third would leave the bypass intact and T-E green
— the check would pass while the guarantee stayed broken. **Step 4 must make the machine
authoritative for all three**, or it has moved a symptom.

## C2b. SCOPE EXPANDED — machine authoritative for all three stores
Ruling 2026-08-10: step 4 expands. Leaving T-F red as a named exclusion is the shape this project
keeps finding — a correct mechanism beside an uncontrolled one, the correct one carrying the
guarantee and the uncontrolled one carrying production. T-D cannot honestly flip while `:1973`
stands: it would mean *production cannot reach a terminal state without a PASS, except through the
path that actually runs*, which is not a narrow claim but a false one.

**Same discovery as step 3, one layer out.** Step 3: V5 never evaluated the confirmation partition.
Step 4: the terminal *state* is written regardless of what confirmation decided. Those were always
different claims; only now is the difference visible.

### ALL ELEVEN, with intended formal state. **4 have no defensible target — each is a finding.**
*(This line first read "5". It was wrong: the table lists F1–F4, and 7 ✅ + 4 ⛔ = 11. Corrected
2026-08-10 after Codex halted on the downstream inconsistency it caused.)*

| # | line | current | intended | verdict |
|---|---|---|---|---|
| 1 | `:1837` | `stage_1_data_reasoning` | `S_INTAKE` | ✅ defensible |
| 2 | `:2054` | `stage_1_data_reasoning` | `S_INTAKE` | ✅ defensible (V4, T-013) |
| 3 | `:4858` | `stage_1_data_reasoning` | — | ⛔ **F1** |
| 4 | `:1973` | `completed` | `S_END` | ⛔ **F2** |
| 5 | `:2214` | `completed` | — | ⛔ **F3** (V4) |
| 6 | `:2017` | `paused_for_review` | `S_PAUSED_FOR_REVIEW` | ✅ must record entry state (clause 27) |
| 7 | `:2026` | `failed` | `S_FAILED` | ⛔ **F4** |
| 8 | `:2295` | `failed` | `S_FAILED` | ✅ defensible (V4) |
| 9 | `:4437` | `failed` | `S_FAILED` | ✅ defensible |
| 10 | `:4427` | `blocked` | `S_BLOCKED` | ✅ defensible |
| 11 | `:4930` | `cancelled` | `S_CANCELLED` | ✅ defensible (+ T-019) |

**F1 — resume teleports to intake.** `:4858` is commented *"Reset status/state to running"* and sets
`stage_1_data_reasoning` unconditionally. **This is the universal teleport the clause 27 amendment
was written to forbid, alive in production.** Suspension records an entry state; resume ignores it
and re-enters at intake. A run that paused at `S_FINALIST_FROZEN` resumes claiming to be profiling
data. No single formal state is the right target — **resume must restore the recorded state**, which
is a behaviour change, not a mapping.

**F2 — `completed` is written on any non-exception return.** The gate lives at `:1438`
(`confirmation_outcome != "PASS"`), and non-PASS raises `ConfirmationFailedError` at `:1392`. So
`:1973` is *indirectly* conditioned — **by exception control flow, not by a decision.** It cannot
distinguish "confirmation passed" from "confirmation never ran" (rule 0w2: a non-execution path
reaching a typed outcome). The missing decision is what state a V5 run is in when it returns without
exception and without having confirmed. **`S_END` is correct only when `confirmation_outcome ==
PASS`; otherwise there is no answer yet, and that gap is the finding.**

**F3 — V4 names `completed` and has no confirmation at all.** `grep -c confirmation
backend/brain/v4/v4_pipeline.py` → **0**. V4 therefore **cannot legitimately reach `S_END`**, because
`S_END` is downstream of `S_CONFIRMATION` in the frozen table. Either V4 gets a distinct terminal
state marking it ungoverned, or T-013 stops being deferrable. **Do not map V4 onto `S_END` to make
the diff close.**

**F4 — a governance refusal is rendered identically to a crash.** `ConfirmationFailedError`
propagates out of `run()` into the bare `except Exception` at `:2026` and becomes `"failed"`. A
study that was correctly refused at confirmation and a study that hit a `KeyError` produce **the
same operator-visible state and the same UI label** (rule 0y's shape, at the application layer).
`S_FAILED` is the right formal state for the crash and the wrong one for the refusal.

## C2c. FINAL CUT — F1 and F3 split out; T-F red at exactly 2, BY NAME
Ruling 2026-08-10. Step 4 carries **nine** in-scope writes: **7 clean subordinations + F2 (`:1973`) and F4 (`:2026`),
which ARE the channel.** 11 − 2 deferred = 9. *(I wrote "eight" three times, propagated from the
"5 findings" slip above; Codex refused to start rather than guess which of the nine to drop.)* F1 (→ T-020) and
F3 (→ T-021) are split out, and T-F stays red at 2.

**Why this is not the deferral I argued against.** The rejected version was *eleven unspecified
bypasses ticketed as a class* — that decays, because nobody knows what is in it and it becomes "the
raw writes ticket". This is two bypasses, each with a diagnosed cause and a named successor
package, each requiring a decision **step 4 cannot legitimately make**: F1 is resume semantics, F3
forces the T-013 ruling. Folding them in means step 4 silently answers two questions it was not
scoped to ask.

The condition that keeps it honest: **T-F asserts the residual BY LINE, not by size.** Deferring a
*different* two fails exactly as loudly as deferring three. A count without names is where the
eleven-bypass version would have gone wrong.

## C2d. ⛔ THE ACTUAL DELIVERABLE — a channel, not eight edits
**F2 and F4 are one defect seen from both ends, not two adjacent bypasses.** The confirmation
outcome reaches the state field *only* through the presence or absence of an exception: `:1973`
infers PASS from silence, `:2026` renders a refusal identically to a `KeyError`.

> **Step 4's deliverable is: make the confirmation outcome an explicit input to the state
> transition. The nine subordinations follow from that.**

State it that way in the work order or **Codex will route the nine and patch the two exception
sites separately, leaving the same inference-from-silence with better plumbing** — and every
structural check would go green. T-G exists to catch precisely that: it probes the channel, asking
whether a terminal state is reachable with no exception raised and no PASS recorded.

## C3. CLOSED TEST LIST — expected to move; nothing else may
**⚠ THIS LIST SUPERSEDES the narrower one written for the unexpanded step 4.** There is exactly
one closed list for this step. It was re-enumerated because the **scope changed by ruling before
dispatch** — not because failures appeared and the list was stretched to fit them. That is rule
0n's legitimate case; the illegitimate one is extending a list *after* seeing what moved, which
remains forbidden here.

Closed-by-the-system (rule 0n): the enumerable set of `tests/backend` files referencing
`set_stage`, `LiveRunState`, `validate_run_stage`, or a `"stage"` key. **11 files, frozen.**

1. `test_live_run_stage_vocabulary.py` — **the primary target.** Owns the `RunStage` vocabulary and
   `validate_run_stage`; it must move, and if it does *not*, the machine is not authoritative.
2. `test_v5_hitl_pause_resume.py` — exercises `:2017` **and `:4858`**, so it is the test that F1
   lands on. **It must move.** If pause/resume tests pass unchanged after resume stops teleporting
   to intake, they were never asserting the resumed state.
3. `test_governance_mode.py`, `test_governance_summary.py`,
   `test_context_loop_governance_integration.py` — read stage as governance evidence.
4. `test_hybrid_v3_dispatcher.py`, `test_hybrid_v3_pipeline.py` — legacy dispatch paths.
5. `test_big_awareness.py`, `test_sherlock_integration.py`, `test_task_awareness_governor.py` —
   incidental stage reads; **should NOT move.** If they do, the change reached further than
   subordination and that is the signal, not the noise.
6. `evidence_package_generator.py` — not a test; **if it moves, the evidence package's stage field
   changed shape**, which is a reporting change and must be surfaced, never absorbed.

**Anything not on this list that moves is a real regression. Do not extend the list after seeing
failures.** The closed list's value in step 3 was not that it predicted correctly — it predicted
the wrong set entirely — but that it removed the option to explain away whatever appeared.

## C4. Prediction
**Expect real movement**, and specifically expect it in `test_live_run_stage_vocabulary.py`. Unlike
the partition-wiring step, where the gate was structurally blind, this changes who is allowed to
write a field that 11 sites currently write directly. **An unchanged failing set would mean the
subordination is not in the path** — most likely that `LiveRunState` was made derived while the
`RUNS` dict bypasses were left alone, which is precisely the half-fix T-F exists to catch.

## D. When T-D flips — the whole claim, and nothing more
> **Production can name a terminal state and cannot reach it without a PASS.**

**Not** that the study is governed: C2b and A2 remain open, so anything in-process still mints
authorizations and signs payloads. **And T-018 means what confirmation compares against is still
wrong** — a preregistered absolute floor, not `target_metric`.

See [[wp3-divergence-diff]], [[decisions]], [[tickets]].


## E. ⛔ TWO ARITHMETIC SLIPS IN ONE PACKAGE — the pattern, not the instances
Both were counts I asserted in prose and neither survived contact with a machine:

1. **6 vs 14 raw writes** — `head` truncated my grep; the AST check in T-F caught it.
2. **8 vs 9 in scope**, and **5 vs 4 findings** — propagated from a miscount in my own table;
   **Codex halted rather than guess which of the nine to drop.**

The instances differ; the shape does not. **Every count I stated in prose was wrong, and every
count a tool computed was right.** Neither error was caught by re-reading — I re-read both notes
several times. They were caught by a check that recomputed the number independently.

**Standing consequence: a number that appears in a work order, a claim, or a ceiling must be
computed by something executable at the moment it is used, or it must be quoted from a frozen
artefact that was.** Prose counts are assertions about the world with no mechanism keeping them
true, and they rot silently between the writing and the reading. See [[decisions]] rule 0d/0k.


## F. ⛔ `S_END` IS REACHED TWO WAYS — §A's mapping was wrong
Surfaced by Codex refusing to implement a contradiction between my own amendment ("INCONCLUSIVE may
not reach `S_END`") and the frozen table.

**The table governs; my amendment was misworded.** `run_state.py:109-112`:
```
S_CONFIRMATION -> S_TERMINAL_ELIGIBLE   # PASS
S_CONFIRMATION -> S_END                 # FAIL or INCONCLUSIVE
```
FAIL/INCONCLUSIVE **do** reach `S_END`, legitimately. What they must not reach is
`S_TERMINAL_ELIGIBLE` — which is exactly what T-G asserts, so the check was right while the prose
was wrong.

**The consequence §A missed.** `S_END` is reached by *both*
`… → S_REPORT_FROZEN → S_END` (governed, after a PASS and terminal evaluation) *and*
`S_CONFIRMATION → S_END` (refused). Under §A both project to `"completed"`, so **a study correctly
refused at confirmation would display to the operator as finished.**

That is the [[wp0-audit]] failure mode again, at the UI layer: **affirmatively wrong evidence, not
missing evidence.** It is also rule 0w2's exact shape — a typed outcome (`completed`) reachable
without the thing it names having happened.

> **The UI projection is a function of `(state, outcome)`, not of state alone.**

A refused run genuinely *is* at `S_END`; the formal state is not wrong, **the label is**. This is
the sharpest argument yet for carrying the outcome as a value: without it, the projection cannot be
computed at all. → **T-H**.

Consequent fix to T-E: E2 can no longer use `S_END` to test propagation, because `S_END`'s label is
outcome-dependent and E2's proposition is only *"a machine write reaches the view"* (rule 0r —
one proposition per check). E2 now uses `S_BLOCKED`, whose projection is unambiguous.

**Four checks in this package were wrong before any code was written** (T-E unsatisfiable, T-G
trivially satisfiable, T-F's prose count, §A's mapping). Every one was found by an implementer
refusing to build against them, never by me re-reading. See [[decisions]] 0ab, 0ac.
