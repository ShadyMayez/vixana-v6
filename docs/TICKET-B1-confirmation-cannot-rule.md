# BLOCKER B-1 — confirmation cannot rule on any production run

**Derived 2026-08-15 from the first real production run (`23f40a5`). Read-only derivation.**
**Class: BLOCKER, not a wiring gap.** The distinction was the point of the derivation.

## What the run produced

```
outcome:      INCONCLUSIVE
reason_code:  CONFIRMATION_UNCOMPUTABLE
confirmation score: 0.8292   (445-row confirmation partition)
benchmark_manifest.governance_thresholds.criterion_ref: None
```

`v5_pipeline.py:1451-1454` — `reason_code = "CONFIRMATION_FLOOR_NOT_MET" if outcome == "FAIL"
else "CONFIRMATION_UNCOMPUTABLE"`. `confirmation_criterion.py:133` returns
`INCONCLUSIVE / CONFIRMATION_CRITERION_MISSING` when no criterion exists.

## The derivation — half-built, not unwired

**The consumption half is complete and reachable from production:**

| component | status |
|---|---|
| `ConfirmationCriterion` (18 fields), `from_mapping`, `evaluate_confirmation` | exist |
| `V5Pipeline.__init__(…, config=…)` → `self.config.get("confirmation_criterion")` (`v5_pipeline.py:486`) | caller-supplied, reachable |
| `main.py:2045` passes `config=v5_config` | production route can carry one |

**The production half does not exist:**

| derivation | result |
|---|---|
| modules referencing `ConfirmationCriterion` in `backend/` | **3** — definition, consumer, manifest recorder |
| any agent or framing stage that CONSTRUCTS one | **none** |
| values of `derivation_method` anywhere in the repo | **only `"test"`** |
| `absolute_floor` in `backend/` | **nowhere** — only in the plan and vault notes |
| `main.py`'s `v5_config` (`load_swarm_config()["scientific_loop"]`) | carries no criterion |

> **There is nothing to wire.** The plan's §5 ruling — *the framing agent proposes an
> `absolute_floor`, custody commits it before results exist* — has a complete CONSUMER and
> **no PRODUCER**. The only criteria that have ever existed were hand-authored in
> `tests/backend/test_v5_pipeline.py` with `derivation_method="test"`.

## The consequence

> **On any production run `criterion_ref` is `None`, so `INCONCLUSIVE / CONFIRMATION_UNCOMPUTABLE`
> is the ONLY outcome confirmation can reach. The governed path cannot complete a study by
> construction** — not because the design is wrong, but because half of it was never built.

## ⛔ A-0b's shape, one layer in

**A mechanism whose only invoker is a test fixture.** A-0b was a guard whose satisfier was never
built; B-1 is a judge whose criterion has no producer. The question that found both is identical:
**what legitimately satisfies this, outside tests?**

That makes it the **second** member of the mirror family in
`docs/v6/TICKET-id-column-as-feature.md`, and the detection asymmetry recorded there applies
again: searching for "a claim with no backing" does not find either.

## What this says about T-018

T-018's fix is **half-landed**, and the halves point in opposite directions:

- **landed:** the aspirational `target_metric` no longer adjudicates confirmation. `fcbfaf3`'s
  defect — *"a well-generalising pipeline at 74% terminated for missing a number the project
  refuses to promise"* — **did not occur.** The run scored 0.8292 and was not failed for missing
  0.90.
- **not landed:** nothing replaced it. The run was neither passed nor failed; it was
  **un-judgeable**.

`target_metric` still exists in the manifest and in `V5Pipeline.__init__`. It no longer governs.
