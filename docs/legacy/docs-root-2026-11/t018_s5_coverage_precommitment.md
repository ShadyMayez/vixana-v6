# Pre-commitment — T-018 §5 coverage, reopened

**Written before dispatch.** §5's acceptance was reopened because it was granted on a *selection*
(`tests/backend/test_v5_pipeline.py`) after the full gate aborted at collection. The abort was the
addressing defect, not an environment problem, and substituting a narrower run is what kept three
failures invisible. The addressing package landed at `1ec1e69`; a verified-subject gate now exists.

> ⛔ **The earlier ruling — "these tests encode the pre-§5 contract, bring them to it" — is NOT
> applied by analogy.** It rested on the premise *three regressions, known and enumerated*, which is
> void. Every finding below was re-derived from scratch.

## The three

| test | file |
|---|---|
| `test_evaluate_holdout_with_control_columns` | `test_holdout_evaluation_with_sample_weight.py` |
| `test_touchless_holdout_evaluation` | `test_v5_stages_modular.py` |
| `test_stage5_tier_b_holdout_gate` | `test_stage_combination_framework.py` |

All three construct `V5Pipeline` directly, never call `run()`, build a result dict with **no
`metric_name`**, call `_evaluate_holdout` directly, and assert `err is None`. **None asserts anything
about metric identity.** Their actual propositions are control-column handling and holdout scoring.

## FINDING 1 — no production path reaches `_evaluate_holdout` without a committed metric

Derived by AST, not by reading:

- `_evaluate_holdout` has exactly **three** call sites: `1386` (`_evaluate_confirmation`),
  `1615` (`_terminal_audit_and_export`), `1659` (`_export`).
- All three are reachable only via `_confirm_finalist_and_terminal_audit`, called at `730` and `876`
  — **both inside `run()`**.
- `build_manifest` is at `465`, **also inside `run()`**, and has **no conditional ancestor** —
  unconditional.
- `self.benchmark_manifest` is assigned at **exactly one site**, `488`. There is no resume path in
  the module.

**So `465` precedes `730`/`876` on every production route.** The three tests are the only callers
that reach `_evaluate_holdout` without a manifest, and they do it by skipping `run()`.

⇒ **§5 broke nothing real.** Failing closed on absent metric identity is correct.

## FINDING 2 — the pre-§5 behaviour was not merely different, it was VACUOUS for two of the three

Measured on `main` (which lacks §5) with a read-only spy:

```
metric='balanced_accuracy'  score=1.0  err=None  candidate_metric_name=None  manifest=NONE
metric='balanced_accuracy'  score=0.5  err=None  candidate_metric_name=None  manifest=NONE
metric='balanced_accuracy'  score=0.5  err=None  candidate_metric_name=None  manifest=NONE
```

The metric was **invented** — `getattr` default plus the silent `accuracy`→`balanced_accuracy`
rewrite that §5 removed. Both `DummyClassifier(strategy="most_frequent")` tests scored **exactly
0.5**, because the balanced accuracy of a constant predictor is 0.5 **by construction, whatever the
data**. Their assertion `0.0 <= score <= 1.0` could not have failed.

> **Two of these tests verified "touchless holdout evaluation works" against a constant.** §5 did not
> break them; it stopped inventing the number that made them vacuous.

## FINDING 3 — committing a derived metric at the call site restores every original assertion

Verified **by me, before dispatch**, by injecting `metric_name` derived from
`MetricPolicy.for_target(df[target_col], "binary").primary` — no test file edited:

```
INJECTED metric='accuracy' -> err=None score=1.0    (was 1.0)
INJECTED metric='accuracy' -> err=None score=0.3    (was 0.5, constant)
INJECTED metric='accuracy' -> err=None score=0.65   (was 0.5, constant)
3 passed
```

**The scores become data-dependent.** That is the discrimination these tests never had.

## The change

For each of the three: add `"metric_name": MetricPolicy.for_target(df[target_col], "binary").primary`
to the result dict passed to `_evaluate_holdout`. **Derived, never the literal `"accuracy"`.**
**Every existing assertion stays byte-identical.** Nothing is deleted, loosened, or softened.

## PRE-COMMITTED GATE EXPECTATION

Baseline is the verified-subject gate at `1ec1e69`: **841 passed, 17 failed, 3 skipped, 2 deselected.**

**Expected after: 844 passed, 14 failed, 3 skipped, 2 deselected** — the three named tests move
fail→pass, nothing else moves.

- The failing set must become **byte-identical to main's 14** (`/tmp/baseline_main_failing.txt`).
- The skip count stays **3** — the third is `test_stage2_tier_b_from_boundary_fixture`, T-063, a
  gitignored fixture absent from every worktree. It is expected and named, not tolerated.

Any other movement is a finding about this package. **Full gate, not a selection** — that is the
whole lesson of the last two packages.

## Close conditions

1. Full `pytest tests/` completes; result matches the expectation above exactly.
2. Frozen instruments unchanged and green: t018 7/7, t051 9/9, t051-coverage 6/6.
3. `docs/instrument_absolute_root_detector.py` exits 0.
4. The mechanical claim proved mechanically: diff filtered for any line not adding a `metric_name`
   or its import; residue reported.
