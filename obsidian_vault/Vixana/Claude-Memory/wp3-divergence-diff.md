---
name: wp3-divergence-diff
description: "WP3 state-core divergence diff — two state machines, the correct one unwired, the production one unenforced"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP3 divergence diff — state core, 2026-08-10 (read-only, verified from bytes)

## ✅ P0 CLOSED (conformance package, 2026-08-10) — verified BEHAVIOURALLY, not from the table
| probe | result |
|---|---|
| `S_CONFIRMATION → S_SEARCH` (the P0) | **refused** `IllegalStateTransition` |
| pause@`S_FINALIST_FROZEN` → resume `S_SEARCH` (the teleport) | **refused** |
| pause@`S_SEARCH` → resume `S_SEARCH` (legitimate) | **allowed** |
| full happy path to `S_END` (CONTROL) | **allowed** |
The two positives matter as much as the refusals: they prove the fix did not simply forbid
everything. 15 states; the three operational terminals have empty outgoing sets.

### ⛔ CONSEQUENCE: THE TRANSITION TABLE IS NO LONGER A COMPLETE DESCRIPTION OF LEGAL BEHAVIOUR
Some properties live in the **table** (which edges exist); others live in the **machine**
(conditions on an edge that a static set cannot express — the provenance-constrained resume).
**Every future conformance check must know which properties live where.**
- Table-level → verify by set comparison against `state_transition_table.md` (bidirectional).
- Machine-level → verify **behaviourally**, by driving the machine.
A check of the wrong kind gives a confidently wrong answer in either direction: a table diff misses
a machine-enforced constraint, and a behavioural probe misses an edge nobody exercises.

### ⚠️ THE REACHABILITY INVARIANT IS ENFORCED IN THE MACHINE, NOT IN THE EDGE TABLE
A naive traversal of `LEGAL_TRANSITIONS` **reports `S_SEARCH` as reachable after
`S_FINALIST_FROZEN`** — because `S_PAUSED_FOR_REVIEW → S_SEARCH` appears as an unconditional edge.
It is not unconditional: resume is legal only when the recorded pre-suspension state could itself
reach `S_SEARCH`, and that condition **cannot be expressed in a static edge set.**
**A future session running an edge-only traversal will conclude the invariant is broken. It is
not.** Check it with provenance-aware traversal, or behaviourally by driving the machine — which
is the stronger test anyway (rule 0r: test the proposition, do not infer it from structure).

## ⛔⛔ P0 (historical) — Q1 ANSWER RETRACTED. THE RUNTIME **IS** WEAKER, AND IT BREAKS THE ONE-SHOT GUARANTEE.
I recorded that this was the first control found *not* weaker than spec. **That was wrong.** I
verified `S_TERMINAL_EVAL` reachability and never diffed the full table. Found only when a
conformance assertion was attempted (rule 0q — mappings and claims are unfalsifiable until
something executes against them).

**`state_transition_table.md:50` — a STRICT PROHIBITION in the frozen spec:**
> *"**Confirmation Failure Lock:** Transition from `S_CONFIRMATION` on `FAIL` or `INCONCLUSIVE`
> back to `S_SEARCH` is STRICTLY PROHIBITED."*

**`backend/brain/v5/run_state.py:93` permits exactly that:**
```python
RunState.S_CONFIRMATION: { S_TERMINAL_ELIGIBLE, S_SEARCH, S_STOP_BUDGET }   # S_SEARCH = "FAIL, budget remains"
```

**Consequence: the 445-row confirmation partition is consumed, confirmation FAILS, and development
CONTINUES.** That is protected-partition reuse — the study learns from a consumed protected
surface and keeps searching. It voids the independence of everything downstream and defeats the
one-shot confirmation guarantee. The spec terminates the study on FAIL *and* on INCONCLUSIVE
(`:20-21` → `S_END`), matching the brief's "all three outcomes terminate the study".

**Two further original-11 divergences, same direction (spec stricter, runtime looser):**
| | spec | runtime |
|---|---|---|
| `S_FINALIST_SELECT` on `NO_PROMOTION` | `S_END` only; back to `S_SEARCH` or `S_STOP_BUDGET` **STRICTLY PROHIBITED** (`:51`) | allows **both** (`:85-86`) |
| `S_STOP_BUDGET` | `→ S_END` (`:26`) | `set()` — terminal |

**Sixth instance of spec-strong / runtime-weak, and the most serious**: it is inside the machine I
called correct, the spec names it *prohibited in capitals*, and it defeats the guarantee the
architecture exists to protect.

**This also explains Codex's C6 block:** my reachability invariant ("no path returns to `S_SEARCH`
after `S_FINALIST_FROZEN`") is unsatisfiable against the *current runtime* precisely because
`S_FINALIST_FROZEN → S_CONFIRMATION → S_SEARCH` exists. Against the **spec** it holds trivially.
The invariant is right; the runtime is wrong.

## ⛔ CEILING — REVISED 2026-08-10 after the two-pipeline finding. Quote THIS version verbatim.
> **The governed V5 path emits six stages, four of which are search or end. It names no
> confirmation state, no terminal state, no finalist state, and no stability state. Clause 26's
> guarantee is not merely unenforced on the default path — the default path has no vocabulary in
> which to express it.**

**WP3 SCOPE CONSEQUENCE — larger than "make the assignments legal".** Wiring a machine into a path
that cannot name confirmation or terminal means the step must **ADD those transitions to V5**, not
merely validate existing ones. That is *giving production something to say*, not *constraining
what it says*. **T-D stays `NOT_IMPLEMENTED` until V5 can name a terminal state — now an explicit
WP3 deliverable, not a step-4 side effect.**

**Govern the V5 path ONLY.** The legacy path's 25 stages made it look like the important one; it
is opt-in and ungoverned (→ T-013). Wiring the formal machine onto it would produce an
impressively-governed path nobody runs while the executing path stayed at six stages — **the
project's own defect class committed deliberately: correct implementation, wrong target.**

## ⛔ CEILING — original version (superseded by the above; both readings were locally correct)
> **The formal state machine enforces the spec topology correctly, including
> confirmation-before-terminal. It has zero production importers. Production runs on
> `LiveRunState.stage`, a free-form string with no transition enforcement. Clause 26's guarantee is
> implemented in code that nothing calls.**

**Both readings are locally correct**, which is what makes this worse than WP2's scaffolding:
auditing `v5/run_state.py` finds a correct implementation and stops; auditing `main.py` finds free
strings and assumes the real machine lives elsewhere.

## ⛔ Q1 HEADLINE RETRACTED — corrected statement, quote THIS
> **The formal state machine enforces confirmation-before-terminal correctly and permits
> confirmation-failure-to-search, which the frozen spec strictly prohibits. It is both stronger and
> weaker than assessed. The hypothesis "correct implementations don't get wired" does not hold
> here — this implementation is wired into nothing, and is also wrong.**

### Why the check that passed was insufficient — the generalisable error
Attack **T-A** asked one question: *can `S_TERMINAL_EVAL` be reached without confirmation?* It
tested the **forward bypass**, ran correctly, and passed correctly. **The violation sat two lines
away in the same table** — the *backward* edge `S_CONFIRMATION → S_SEARCH`.

**Verifying one reachability property and concluding "the machine is correct" is the error.** Same
shape as CONTROL's weak form: **a real check, correctly passing, standing in for a claim far
broader than what it tested.** A passing test licenses only the proposition it encodes.

### Not drift — a deliberate local optimisation
The runtime comment reads `# S_SEARCH  → "FAIL, budget remains"`. Someone reasoned *we still have
budget, keep going*, **without the confirmation-independence argument in view.** This was not
oversight; it was a local optimisation made against a global constraint that was not present to the
author. That is a different failure mode from drift and needs a different guard: the constraint has
to be mechanically checkable at the point of the local decision.

## ⚠️ (superseded) WORKING HYPOTHESIS — the first "no" to Q1
Five instances of spec-strong / runtime-weak, and **here the implementation is right**. So the
pattern is not *"implementations get weakened"* — it is **"correct implementations don't get
wired."** That is arguably more dangerous: **a weak implementation at least runs.**
Carry this into every future diff: ask "is it wired" **before** "is it correct".

Three questions asked, not one. The third is what the WP2 diff earned.

## Q3 — HOW MANY? **Two relevant, and there are two files literally named `run_state.py`.**
13 files contain state-machine-shaped constructs; most are unrelated (registry, graph, awareness,
traffic). Two matter:
- `backend/brain/v5/run_state.py` — **the formal one**
- `backend/orchestration/run_state.py` — **the informal one**

## Q1 — IS THE RUNTIME WEAKER? **The formal machine is NOT weaker. It is correct.**
`LEGAL_TRANSITIONS` (`backend/brain/v5/run_state.py:72-108`) enforces the spec topology exactly:
```
S_CONFIRMATION → {S_TERMINAL_ELIGIBLE (PASS), S_SEARCH (FAIL+budget), S_STOP_BUDGET}
S_TERMINAL_ELIGIBLE → {S_TERMINAL_EVAL}
S_TERMINAL_EVAL → {S_REPORT_FROZEN}
```
**`S_TERMINAL_EVAL` is reachable ONLY from `S_TERMINAL_ELIGIBLE`, itself reachable ONLY from
`S_CONFIRMATION`.** Terminal-without-confirmation is impossible by construction, with
`IllegalStateTransition` raised otherwise. This is the first control found *not* weaker than spec.

## Q2 — WHICH DOES PRODUCTION REACH? ⛔ **NOT THAT ONE.**
| | Production importers |
|---|---|
| `RunStateMachine` (formal, correct) | **ZERO** — imported only by its own module and `tests/backend/test_v6_governance_core.py` |
| `LiveRunState` (informal) | **`backend/main.py`** |

**The correct state machine is dead code. The production path uses the informal one.**
This is the WP2 custody pattern repeated exactly: a spec-aligned control that exists, passes its
tests, and is never reached — while production runs on something else.

## What production actually uses — no enforcement of any kind
`backend/orchestration/run_state.py:9-11` — `LiveRunState.stage` is a **free-form `str`**
defaulting to `"queued"`, mutated by `update(**kwargs)` doing bare `setattr`. There is **no
transition table, no legality check, no illegal-transition error**.
`grep` for `LEGAL_TRANSITIONS` / `IllegalStateTransition` outside `v5/run_state.py`: **nothing.**

**20 `stage=` assignments in `backend/main.py`**, all free strings, and they do not even share a
vocabulary with the formal machine — `"stage_1_data_reasoning"`, `"stage 2 model council"`,
`"supervisor_finalist"`, `"finalizing"`, `"completed"`, `"paused_for_review"`, `"failed"`.
Note `"stage 2 model council"` vs `"stage_1_data_reasoning"`: **spaces in one, underscores in
another**, which alone shows nothing validates these.

## The answer to the specific hunt
**Can production reach terminal evaluation without confirmation? The question does not even
typecheck against production**, because production has no `S_TERMINAL_EVAL` state to reach and no
confirmation state to pass through. Clause 26's guarantee is enforced in a module nothing calls.

**This is the fifth instance of spec-strong / runtime-weak, and the most serious**, because it is
the guarantee the whole architecture exists to protect. It is also a *new* failure shape: not one
weak machine, and not an absence — **a correct machine and an unenforced one coexisting, with
production on the unenforced one.** Reading either in isolation gives a clean answer.

## Nothing reconciles them
No mapping, adapter, or sync exists between `LiveRunState.stage` strings and `RunState` enum
members. They are unrelated vocabularies.

## Consequence for WP3 scope
WP3 is **not** "harden the state core" — the state core is already correct. It is **wire the formal
machine into production and retire or subordinate the informal one**, then prove production cannot
transition illegally. Same shape as WP2's seam-first ordering.

See [[wp2-divergence-diff]], [[decisions]], [[active-task]].
