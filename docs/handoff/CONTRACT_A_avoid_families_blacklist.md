# CONTRACT A (implement first) — unconditional family blacklist

**For antigravity to implement. Claude Code does not edit backend/.**
Priority: ABOVE Contract B. Rationale at the end.

## Defect

`backend/brain/v5/stage2_model_council.py:1648`

```python
"avoid_families": [r["model"] for r in all_results],
```

This blacklists EVERY model family that was tried, unconditionally, with no reference to how any
of them scored. It is a mechanical list comprehension, not an agent decision.

Combined with `scripts/run_openml_benchmark.py:241` passing `target_metric=0.999` — unreachable on
credit-g, whose noise ceiling is far below it — Stage 2 always misses its target, so it always
emits this hypothesis, so it always blacklists everything it just tried.

## Verified evidence

`runs/openml_bench_1788826555/credit-g_seed42/hypothesis_ledger.json` contains:

```json
"avoid_families": ["CatBoost","LightGBM","ExtraTrees","RandomForest","XGBoost","TabPFN","flaml"],
"target_value": 0.999
```

All seven competitive families excluded in one step. The pipeline then finalised on
`Layer2_LogisticRegression`, which on 2 of 3 seeds produced a fully degenerate decision rule
(confusion matrix `[[0,60],[0,140]]` — every row predicted class 1) on seeds 42 and 46.

## Required change

1. **Make the blacklist conditional on performance.** Only families whose best observed score is
   materially below the best achieved score should be avoided. Suggested rule, but use your
   judgement and state what you chose: exclude a family only if
   `best_score(family) < best_overall - 2 * fold_std(best_overall)`, i.e. only when it is
   distinguishably worse. Never emit a blacklist containing every family tried.
2. **Guard against the empty-portfolio outcome.** If applying the rule would exclude every
   available family, emit an EMPTY avoid list and log a warning naming the situation. Forcing the
   next loop into a fallback learner because nothing survived the filter is the failure being fixed.
3. **Do not silently clamp the target.** `target_metric=0.999` is the benchmark's pre-registered
   value and must not be rewritten by Stage 2. If the target is unreachable, that belongs in the
   failure analysis text, not in a change to the portfolio.

## Acceptance

- A unit test asserting that when all families score similarly, `avoid_families` is EMPTY.
- A unit test asserting that a family scoring far below the best IS listed.
- A unit test asserting `avoid_families` never equals the full set of tried families.
- Full suite failing set unchanged vs baseline (28 items, list in
  `docs/handoff/AUDIT_findings_from_antigravity.md`).

## Why this outranks Contract B

Contract B improves how a finalist is CHOSEN. This defect determines what is available to choose
FROM. A better selection rule cannot help if every competitive family was removed upstream — so B
is untestable until A lands. This re-prioritisation is a change from the plan Claude Code was
given; it is flagged rather than assumed, and the owner may reverse it.
