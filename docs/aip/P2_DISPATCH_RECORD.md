# P2 — dispatch record

Written BEFORE implementation. Predictions here are falsifiable against the post-gate run.

## The control state (captured before any implementation)

`tests/backend/test_loop_outcome_reachability.py`, run against the tree as it stands:

```
2 failed, 5 passed
FAILED test_lor1_every_terminal_outcome_is_emitted_by_some_code_path
FAILED test_lor7_the_three_new_members_exist_and_are_terminal
```

Direct scan output:

```
emitted members: {}   <- ZERO emit sites for ANY LoopOutcome member
```

The shape matters more than the count. **LOR-2 … LOR-6 pass** — the scanner ignores the
definition module, ignores the test tree, reports a dynamic `LoopOutcome[name]` access as
UNRESOLVED rather than absent, finds a real static emit in a control fixture, and refuses
to count a docstring or string-literal mention. So the scanner is not broken; it works, and
the thing it measures is absent. Had LOR-2..6 failed too, LOR-1's red would have been
uninformative — a crashing scanner reports nothing, which is indistinguishable from
reporting nothing found.

This red state is the discrimination proof and it is only available now. A test that goes
green in the same commit that first makes it satisfiable has proved nothing.

## Prediction (owner-accepted, recorded before dispatch)

| Quantity | Prediction |
|---|---|
| Baseline gate failures | **12 stays 12** |
| Baseline failures fixed by P2 | **zero** |
| `test_bounded_loop_orchestrator.py` | **1 → 3 passing within the file** |
| `test_loop_outcome_reachability.py` | 5 → **7** passing (LOR-1, LOR-7 flip) |

P2 adds capability and adds tests; it does not repair anything the baseline was failing on.

### Why my first prediction was wrong

I predicted "two fixed" by reasoning from the test *name*
(`test_bounded_loop_orchestrator`) to its subject. The two failing tests in that file fail
on `AttributeError: 'DataTransformExecutor' object has no attribute 'transform_validation'`
— unrelated to τ. The file contains τ's specification in its docstring *and* fails on
`transform_validation`; those are two unrelated facts about one file and I collapsed them.
That is **0-NAME applied by me**, in the turn after 0-NAME became a standing rule.

## The defect this file exists to prevent recurring

`test_typed_loop_outcomes_exist` asserted:

```python
defined_outcomes = {item.value for item in LoopOutcome}
assert expected_outcomes.issubset(defined_outcomes)
```

It was **green throughout a six-hour hang caused by exactly the thing it appears to check.**
Nine enum members with zero emit sites satisfy it trivially.

Every prior member of this family was a specification nothing consumed. This one is worse:
a specification that *actively reported the gap as closed*. New standing rule:

> **0-VOCAB — a test that asserts a vocabulary exists certifies the vocabulary, not the
> capability.** 0-NAME at subsystem scale. Detection question: *what legitimately satisfies
> this, outside tests?*

The three new members (`FUTILITY`, `CEILING_REACHED`, `STUDY_INCONCLUSIVE_INTRACTABLE`) are
subject to the same rule from the moment they are added. **Adding an enum member with no
emit site is how this defect was created.**

## Coverage note on the subject file

`tests/backend/test_bounded_loop_orchestrator.py` opens with a docstring claiming **8
required architectural loop behaviors**. It contains **5 tests**. Behaviours **2 (budget
exhaustion → `RESOURCE_BUDGET_EXHAUSTED`)** and **3 (Stage 2 plateau → Stage 3 escalation)**
have **no test at all**.

That is the mechanism by which the docstring could specify τ correctly while nothing
enforced it — the specification and the enforcement were in the same file, and the reader
assumes a numbered list of eight is covered by the tests beneath it.

## Scope boundary

`transform_validation` is **P2b**, after τ lands and gates cleanly. Landing them together
makes neither attributable. It is a real defect in the Pass A/B alignment path, which is
Phase 7's foundation in the accuracy program, so it matters beyond fixing two tests.
