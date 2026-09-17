---
name: wp3-conformance-precommitment
description: "Written BEFORE the WP3 conformance package — the closed test list, including the test that asserts the P0 hole"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP3 conformance pre-commitment (written 2026-08-10, BEFORE implementation)

Scope: four edges + four clause-27 states + the std-dev correction. All three are
*make-runtime-match-frozen-spec*, all mechanically checkable against the pack.
The four **absent artefacts** are a separate package — creating something that does not exist is a
different risk profile from correcting a wrong value, and mixing them would stop the conformance
package being verifiable by a plain diff against the frozen table.

## A. The four edges being changed
| edge | now | must become | authority |
|---|---|---|---|
| `S_CONFIRMATION → S_SEARCH` | legal | **removed** | `state_transition_table.md:50` — STRICTLY PROHIBITED |
| `S_CONFIRMATION → S_STOP_BUDGET` | legal | **removed** | `spec:103` — "MUST NOT be treated as search budget exhaustion" |
| `S_FINALIST_SELECT → {S_SEARCH, S_STOP_BUDGET}` | legal | **removed**, `→ S_END` added | `state_transition_table.md:17,51` |
| `S_STOP_BUDGET → ∅` | terminal | **`→ S_END`** | `state_transition_table.md:26` |
`S_CONFIRMATION`'s only non-`S_END` successor must be `S_TERMINAL_ELIGIBLE` (PASS). That single
structural assertion encodes both `:50` and `:103` as **structure rather than prose.**

## B. ⛔ A TEST ASSERTS THE HOLE — closed list, item 1
`tests/backend/test_v6_governance_core.py::test_confirmation_fail_loops_back` (`:60-70`):
```python
sm.transition(RunState.S_CONFIRMATION)
sm.transition(RunState.S_SEARCH, reason="Confirmation FAIL, budget remains")
assert sm.state == RunState.S_SEARCH
```
**It is named for the behaviour the spec prohibits in capitals, and asserts it succeeds.**
It will break, and **the break is correct** — this test was asserting the hole. It must be
**inverted** (assert `IllegalStateTransition`) and **renamed**, not deleted: the prohibition then
has a permanent guard, and the rename stops a correct assertion living under a false name (0g).

## C. CLOSED TEST LIST — nothing else may move
1. `test_v6_governance_core.py::test_confirmation_fail_loops_back` — invert + rename
2. `test_v6_governance_core.py::test_full_success_path` (`:72-82`) — the happy path; must still
   pass unchanged, and is the CONTROL proving the reconciliation did not simply forbid everything
3. `tests/backend/test_v5_hitl_pause_resume.py` — clause-27 constrained resume
4. `tests/backend/test_hybrid_v3_dispatcher.py`, `tests/backend/test_v4_judge_agent.py` — touch
   `fold_std`/`fold_scores`; may move on the ddof change
**Closed-by-the-system (rule 0n). Anything not listed that moves is a real regression.**

## D. ⛔ EXTRA FINDING — the labelling prohibition is violated literally
`spec:83`: *"The standard deviation calculation MUST NOT be labeled or calculated as variance."*
`finalist_selection.py:63-65`:
```python
@property
def fold_variance(self) -> float:
    return self.primary_metric.fold_std        # a STD returned under the name VARIANCE
```
and `:155` emits `"fold_std": c.fold_variance`, `:212` prints `fold_std={winner.fold_variance}`.
The gate parameter is `max_fold_variance` (`:83`) compared against a **standard deviation** (`:93`).
**So the value is a std, mislabelled variance, and the threshold is named for variance while
holding a std-scale number.** Both halves of `:83` are violated — mislabelled *and* the underlying
computation is population (ddof=0) where the spec requires sample (ddof=1).
Rename to `fold_std` throughout **and** fix ddof. Renaming alone leaves the permissive gate.

## E. The observable that proves it worked
**The reachability invariant must go from UNSATISFIABLE to SATISFIED in this package.** That is
what demonstrates the edges actually closed rather than the table merely being edited.

## F. Prediction
Expect regression movement. Removing both non-PASS confirmation edges and the `NO_PROMOTION`
edges breaks anything assuming a failed confirmation continues. **Those breaks are correct.**

See [[wp3-divergence-diff]], [[wp3-prose-constraint-sweep]], [[decisions]].
