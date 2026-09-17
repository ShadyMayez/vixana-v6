---
name: wp3-step3-precommitment
description: "Written BEFORE WP3 step 3 — the 31 stage strings mapped to formal states, four orphans recorded as findings, and the closed list of tests whose meaning changes"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP3 step 3 pre-commitment (written 2026-08-10, BEFORE implementation)

## ⛔ CORRECTIONS 2026-08-10 — THREE MAPPING ERRORS, found only by attempting to wire
Codex halted on an illegal `S_SEARCH → S_INTAKE` transition in normal production flow. That was
correct, and investigating it invalidated three of my mappings. **The production sequence in
`record_debate` (`main.py:2485`) is the evidence** — actual order of `set_stage` calls:
`blocked → target_guard → brain_v2_planning → sherlock → search → timeseries → profile →
physics_math → skill_injection → memory_recall → features → hypothesis_generation → hpo →
finalist_training → finalizing → evaluate → report → completed`

### Error 1 — `search` is a NAME COLLISION, and a fifth orphan
`main.py:2653` is *external web research* — "Planning privacy-safe external search from Sherlock
deductions", running `search_engine.plan_and_search`. **It is not the model search loop.** It fires
*before* `profile`, i.e. during intake. I mapped it to `S_SEARCH` on the name alone.
**It belongs with the four orphans as an activity, not a state.** Fifth orphan.
*Rule 0m again, from the other side:* I enumerated orphans from the four obviously-not-states and
missed one that **looked** like a legitimate state because its name collided with a real one.

### Error 2 — `evaluate` is post-finalist, NOT search-loop
`main.py:3970` runs **after** `finalizing` and evaluates `prepared_val_raw` / `y_val` — the
validation set — then `threshold_optimizer.optimize(y_val, …)`. Mapping it to `S_SEARCH` would
have made `S_FINALIST_FROZEN → S_SEARCH` legal, **silently undoing the finalist freeze** — the
exact teleport rule 0o describes, this time reached by a mapping error rather than a clause gap.
**Correct target: `S_CONFIRMATION`.**

### Error 3 — `finalizing` is packaging, not freezing
`main.py:3967` fires only `if stop_requested(run_id)` and its message is *"Packaging the confirmed
run outputs."* **Closer to `S_REPORT_FROZEN` than `S_FINALIST_FROZEN`.**

## ⛔⛔ CORRECTION 4 — I WAS MAPPING TWO PIPELINES' VOCABULARIES AS ONE
Tracing `y_val` revealed `main.py` drives **two pipelines**, and the 31-member vocabulary is split
across both:

| | function | stages emitted |
|---|---|---|
| **DEFAULT, governed** | `_run_v5_pipeline` (`:1824`) → `V5Pipeline` | `stage_1_data_reasoning`, `stage 2 model council`, `stage 3 advanced lab`, `completed`, `paused_for_review`, `failed` — **~6** |
| legacy | **`run_legacy_linear_pipeline`** (`:2300`) | the other ~25 — `sherlock`, `search`, `profile`, `hpo`, `evaluate`, `report`, … — **18 `set_stage` calls** |

**`V5_PIPELINE` is the default** (`backend/runtime/architecture_mode.py:54,63` — fallback), so the
governed path is the one that matters and the legacy path runs only when explicitly selected.

### This REVERSES correction 2's consequence
`evaluate` lives in **`run_legacy_linear_pipeline`**, not the governed path. So mapping it to
`S_CONFIRMATION` was right *for the legacy pipeline* — and **Finding 1 stands unchanged for the
pipeline that actually runs**: the governed V5 path emits **no confirmation, no terminal, no
finalist, and no stability stage at all.** Six stages, four of which are search or end.

### And the threshold-leakage finding is LOW severity
`y_val` comes from `split_dataset` at `main.py:2898` — the plain 80/20 validation split inside the
**legacy** path — not the confirmation partition. **Ordinary cross-fitting; no one-shot surface
consumed, independence claim intact.** Ticket it, do not chase it.

### Consequence for WP3 scope
**Wiring the formal V6 machine onto the legacy vocabulary would govern the wrong pipeline.**
The mapping must be split per path, and the governed path's six stages are the ones that matter.
That the governed pipeline reports almost no state is itself the finding — it is not that
production uses an informal machine *instead of* the formal one, but that **the governed path
barely reports state at all** while the legacy path has the rich, unvalidated vocabulary.

## ⛔ THIS CHANGES FINDING 1 (the confirmation gap) — SUPERSEDED, see correction 4
`[[wp3-divergence-diff]]` recorded that **no** production stage maps to confirmation. With
`evaluate` correctly mapped, **production does have a confirmation-shaped step** — it evaluates a
held-back validation set after the finalist is chosen.
The gap is narrower than stated but **not closed**: there is still nothing for
`S_TERMINAL_ELIGIBLE` or `S_TERMINAL_EVAL`, so T-D remains unexpressible.

## ⚠️ SEPARATE FINDING — possible threshold leakage, needs its own ticket
`main.py:3977` runs `threshold_optimizer.optimize(y_val, raw_scores, …)` — **selecting a decision
threshold using validation labels.** If that validation set is the confirmation partition, this is
**threshold leakage**, explicitly on the brief's leakage list. Out of scope for the mapping;
recorded so it is not lost.

Wiring `RunStateMachine` into production turns **every one of ~20 stage assignments into a
transition that either is or is not legal**. An illegal transition that previously succeeded
silently will now raise, so control flow genuinely changes. This maps the vocabulary and closes
the affected-test list **before** anything is built.

## A. The 27 that map to a formal state
| production stage | → state |
|---|---|
| `queued` | `S_INTAKE` |
| `profile`, `target_guard` | `S_INTAKE` (profiling and target validation are intake work — `target_guard` now pairs with the Stage 0 detector) |
| `brain_v2_planning` | `S_INTAKE` |
| `features`, `hypothesis_generation`, `search`, `hpo`, `evaluate` | `S_SEARCH` |
| `fast_tournament`, `deep_tournament`, `reflection`, `timeseries` | `S_SEARCH` |
| `stage_1_data_reasoning`, `stage_2_modeling`, `stage_3_advanced_lab` | `S_SEARCH` |
| `supervisor` | `S_STABILITY_CHECK` |
| `supervisor_finalist` | `S_FINALIST_SELECT` |
| `finalist_training`, `finalizing` | `S_FINALIST_FROZEN` |
| `report` | `S_REPORT_FROZEN` |
| `completed` | `S_END` |
| `failed` | `S_FAILED` *(new, clause 27)* |
| `cancelled` | `S_CANCELLED` *(new)* |
| `blocked`, `blocked_before_training` | `S_BLOCKED` *(new)* |
| `paused_for_review` | `S_PAUSED_FOR_REVIEW` *(new)* |

## B. ⛔ FINDING — four strings are NOT run states at all
`sherlock` · `physics_math` · `memory_recall` · `skill_injection`

These name an **agent, a knowledge base, and two operations** — not phases of a run. They were
being displayed in the `stage` field because it was the only channel available.
**Per the orphan-string ruling: a string with no legitimate target state is a finding, not a
mapping problem.** Do not invent states for them and do not force them onto `S_SEARCH` merely
because they occur during search — that would make the state field mean "most recent activity"
rather than "where the run is", which is precisely the ambiguity this package exists to remove.

**Resolution: they belong in a separate activity/detail field, not in `stage`.** A run in
`S_SEARCH` may have current activity `sherlock`; the two are different facts.

## C. Still-missing states — the confirmation/terminal gap persists
**No production stage maps to `S_CONFIRMATION`, `S_TERMINAL_ELIGIBLE`, `S_TERMINAL_EVAL`.**
Step 3 does not close this. Production still cannot *name* those events, so **T-D remains
`NOT_IMPLEMENTED` after step 3** and only becomes expressible once those events exist and
`LiveRunState` is subordinated (step 4).
**Do not let a partially-wired machine flip T-C or T-D early** — T-D passing before step 4 would
mean production has *a* terminal state, not that it cannot reach one without confirmation.

## D. Tests whose meaning may change — CLOSED LIST
Direct assertions on a specific stage value:
1. `test_hybrid_v3_dispatcher.py:164` — `state["stage"] == "completed"`
2. `test_v5_hitl_pause_resume.py:255` — `RUNS[run_id]["stage"] == "stage_1_data_reasoning"`
3. `test_live_run_stage_vocabulary.py` — the step-1 vocabulary suite (expected to adapt)

Plus the **HITL pause/resume suite generally** (`test_v5_hitl_pause_resume.py`), because clause 27
constrains resume: suspension records its entry state, and resume into `S_SEARCH` is legal only
from a state that could itself reach `S_SEARCH`. **A test pausing from a late state and resuming
into search will now fail, and that failure is correct.**

**Anything not on this list that changes behaviour is a real regression, not a contract change.
The list is closed and must not be extended after seeing failures** (rule 0n: this set is
closed-by-the-system — a finite suite — unlike the stage vocabulary, which was open by
construction).

## E. Prediction
**Expect real regression movement**, unlike the partition-wiring step where the gate was
structurally blind. This alters control flow: previously-silent illegal transitions now raise.

See [[wp3-divergence-diff]], [[wp3-vocabulary-precommitment]], [[decisions]].
