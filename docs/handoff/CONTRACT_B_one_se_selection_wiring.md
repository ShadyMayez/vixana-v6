# CONTRACT B — wire dispersion-aware finalist selection

**For antigravity to implement. Claude Code does not edit backend/.**
Implement AFTER Contract A (see its closing section for why).

## What exists already

`backend/brain/v5/one_se_selection.py` — written, 7 tests passing
(`tests/backend/test_one_se_selection.py`), **zero production callers**. Deliberate debt, logged
with a deadline in `docs/handoff/DEBT_one_se_selection_unwired.md`. This contract discharges it.

Public API:
```python
select_one_se(candidates, *, score_key="val_score", std_key="fold_std",
              n_folds=5, tie_breaker=None) -> dict | None
```
Selects the most stable candidate whose score is within one standard error of the best, preferring
lower `fold_std` then simpler family. Falls back to argmax and logs a WARNING when no candidate
carries dispersion — that warning is deliberate and must not be silenced.

## The five call sites to replace

| file | line | current expression |
|---|---|---|
| `backend/brain/v5/v5_pipeline.py` | 1245 | `all_best = max(all_candidates, key=lambda r: r.get("val_score", 0) if r else 0)` |
| `backend/brain/v5/v5_pipeline.py` | 1353 | `valid_candidates = sorted(valid_candidates, key=lambda c: c["val_score"], reverse=True)` |
| `backend/brain/v5/stage2_model_council.py` | 1012 | `best = max(valid_with_pipe if valid_with_pipe else valid_results, key=lambda r: r["val_score"])` |
| `backend/brain/v5/stage2_model_council.py` | 1121 | `best = max(valid, key=lambda r: r["val_score"]) if valid else None` |
| `backend/brain/v5/stage2_model_council.py` | 1460 | `best_finalist = max(valid_finalists, key=lambda name: valid_finalists[name]["val_score"])` |

Line 1353 SORTS rather than takes a max; preserve the ordering contract its callers rely on — put
the one-SE winner first and leave the remainder in descending score order. Do not change it to
return a single candidate.

## Required change

1. Route all five through `select_one_se`, behind config flag
   `one_se_selection_enabled`, **defaulting to False**. The flag exists so the A/B measurement is
   clean; do not default it on.
2. **Populate `fold_std` on the candidate dicts.** The dispersion already exists — Stage 2 logs
   `RandomForest trial 1 finished: score=0.7297 (std=0.0282)` and stores `trial.set_user_attr("val_std", ...)`
   at `stage2_model_council.py:1968`. Carry that value onto the candidate dict as `fold_std`.
   Without it `select_one_se` degrades to argmax and the wiring is cosmetic — this step is the
   substance of the contract, not an detail.
3. Where a site lacks dispersion entirely, leave the argmax path and log once at INFO naming the
   site, so the gap is visible rather than silent.

## Acceptance (pre-registered — do not amend after seeing results)

- Unit: a candidate leading by less than one SE loses to a stabler rival; a candidate leading by
  more than one SE still wins. (Both already exist in `tests/backend/test_one_se_selection.py`.)
- Unit: with `one_se_selection_enabled=False` the selected finalist is byte-identical to today's
  argmax choice on the same candidate list.
- Wiring test that starts from a REAL caller, not the callee — construct the pipeline entry point
  and assert what it passed, rather than constructing the selector directly. A prior defect in this
  repo was a wiring claim verified by a test that built the callee itself.
- Full suite failing set unchanged vs the 28-item baseline.

## Measurement (Claude Code runs this, not antigravity)

`scripts/paired_arm_evaluation.py`, seeds 42-46, identical partitions.

**Pre-registered prediction:** Vixana's holdout sd falls from **0.0475**. Mean may or may not move;
the registered primary is DISPERSION, not mean. Baseline to beat:

| arm | mean | sd |
|---|---|---|
| Vixana (argmax, current) | 0.7649 | 0.0475 |
| RandomForest untuned | 0.8091 | 0.0173 |

Registered branches: (i) sd falls materially -> the mechanism is confirmed; (ii) sd unchanged ->
selection was not the dispersion source and Contract B is not the fix; (iii) sd rises -> revert.
n=5 is small; treat any of these as provisional and let seeds accumulate.
