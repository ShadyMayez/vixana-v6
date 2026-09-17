---
name: wp3-vocabulary-precommitment
description: "Written BEFORE WP3 implementation — every production stage string mapped to a formal state, with the gaps recorded as findings"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP3 vocabulary pre-commitment (written 2026-08-10, BEFORE implementation)

Same discipline as the wiring step's test list: the mapping is enumerated **before** anything is
built, so "this string maps here" cannot be decided after seeing what breaks.
Per the owner's instruction: **if a string has no legitimate target state, that is a finding, not a
mapping problem.**

## A. Strings that map cleanly
| production `stage` | → `RunState` | note |
|---|---|---|
| `queued` | `S_INTAKE` | the default |
| `stage_1_data_reasoning` **and** `stage 1 data reasoning` | `S_SEARCH` | **two spellings of one stage** |
| `stage 2 model council` | `S_SEARCH` | |
| `stage 3 advanced lab` | `S_SEARCH` | |
| `hypothesis_generation` | `S_SEARCH` | |
| `fast_tournament`, `deep_tournament` | `S_SEARCH` | |
| `reflection` | `S_SEARCH` | |
| `supervisor` | `S_STABILITY_CHECK` | supervisor evaluates candidates |
| `supervisor_finalist` | `S_FINALIST_SELECT` | |
| `finalizing` | `S_FINALIST_FROZEN` | |
| `completed` | `S_END` | |

**The two spellings of stage 1 — `stage_1_data_reasoning` and `stage 1 data reasoning`, underscores
versus spaces — are a one-line proof that nothing validates these strings.** Stronger evidence than
any grep: two spellings of the same logical stage cannot coexist under validation.

## B. ⛔ FINDING 1 — production has NO confirmation or terminal state at all
**No production `stage` value maps to `S_CONFIRMATION`, `S_TERMINAL_ELIGIBLE`, `S_TERMINAL_EVAL`,
or `S_REPORT_FROZEN`.**

So the confirmation-before-terminal guarantee is not merely unenforced — **the production state
vocabulary has no concept of either event.** The question "can production reach terminal without
confirmation?" has no production-side referent. Four of the eleven formal states are unreachable
because production cannot name them.

## C. ⛔ FINDING 2 — four production strings have NO legitimate target state
`failed` · `cancelled` · `blocked` · `paused_for_review`

The formal machine's only non-happy terminal is `S_STOP_BUDGET`, which means *budget exhausted* —
not failure, not cancellation, not a human-requested pause. **These are not mapping problems; the
formal machine lacks states for them.**

Resolution required before wiring, and it is a spec question, not an implementation one: either
add explicit failure/cancellation/pause states to the formal machine (a WP0 amendment, since the
state list is frozen in `state_transition_table.md`), or rule that these are **display-only labels
carrying no state meaning** and keep them strictly outside the state machine. **Do not silently map
them onto `S_STOP_BUDGET`** — that would record a user-cancelled run as budget-exhausted.

## D. ⛔ FINDING 3 — three assignment sites are UNBOUNDED
`main.py:807` `update(stage=stage, …)`, `main.py:1038` `set_stage=set_stage`,
`main.py:2163` `stage=event`.
**`stage=event` means an arbitrary event string becomes a run stage.** Any enumeration of literals
is incomplete by construction while these exist; they must be closed or routed through the machine.

## E. Ownership decision — `LiveRunState` survives as a DERIVED VIEW
It feeds the UI, so deleting it breaks status reporting. Defensible shape:
**`RunStateMachine` owns state and legality; `LiveRunState` becomes a derived projection that
cannot be set independently.** If both remain writable there are still two sources of truth and
this diff simply repeats next package.

## F. Attack expectation
The negative "production cannot reach terminal evaluation without confirmation" **cannot be
expressed against production today** — there is no `S_TERMINAL_EVAL` to reach (Finding 1). The
attack must therefore assert the reachability property and report `NOT_IMPLEMENTED` until wiring
lands, exactly as the custody suite did. **That makes the gap executable rather than narrative.**

See [[wp3-divergence-diff]], [[wp2-divergence-diff]].
