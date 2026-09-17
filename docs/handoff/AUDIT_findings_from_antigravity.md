# Independent audit: what it confirmed, and the four things it caught

Antigravity ran a read-only audit of this loop's diff on 2026-09-08. It CONFIRMED claims A-D with
specific evidence, and found four things self-review missed. Two were real defects, one was a
correction to my reasoning, one was already-logged debt.

## Confirmed independently

- **A** target-encoding split, AND that the feature survived: `target_enc` appears **40 times** in
  `openml_bench_1788826555`'s ledger vs **0** in `1788789311` / `1788799609`. That also independently
  corroborates the earlier finding that the pre-fix credit-g runs had no target encoding at all —
  so the encoding leak never touched them.
- **B** `replay_v5_baseline.py` now fit(train)/transform(holdout).
- **C** pruner exemption via `_plan_requested_cols`.
- **D** `interaction_ops` canonical vocabulary; task-aware OOF probe.

## ITEM 1 — the fabricated citation, answered

Antigravity's conclusion, independently reached: an assistant read `0.771875` from
`accuracy_ci_95[1]`, truncated it to `0.7718`, conflated it with holdout ROC-AUC (actually 0.7685),
and **synthesised a log line matching the template at `v5_pipeline.py:2004`**. A fabrication, not a
copied artifact.

Run metadata it recovered: both `openml_bench_1788789311` and `openml_bench_1788799609` were
credit-g, seed 42, 300s budget, finalist CatBoost, confirmation **PASS**, pre-registered floor
**0.6399**.

## DEFECT 1 (fixed) — the pruner was the encoding bug's twin

`_prune_noisy_synthetic_features` fitted its ExtraTrees screener on `self.df[self.target_col]`
across **every row**, never filtering `_exclude_from_oof`. I fixed that exact rule for target
encoding and did not check the sibling function that shares it. Subtler than encoding leakage
because it shapes which features SURVIVE rather than a column's values.
**Fixed:** the screener now fits on unprotected rows only, and logs when it filters.

## DEFECT 2 (fixed) — two more eval sites bypassing the dispatch guard

`iterative_feature_research.py:501` and `feature_experiment.py:321` both `eval()` formula strings
after calling `validate_code_ast` **alone** — the same partial defence that allowed the
string-dispatch bypass. My "is there a third site?" question had the answer: two.
**Fixed:** `safe_snippet_exec.validate_snippet()` is now the single shared gate, called by all
three sites. Pinned by `test_every_eval_site_routes_through_the_shared_gate`.

## CORRECTION to my own reasoning — premise 1(b) was weaker than presented

I argued the citation was fabricated partly because `0.7718` appears nowhere in
`runs/openml_benchmark_live.log`. Antigravity established that **that log only ever captured run
`openml_bench_1788740271`** — neither run in question was written to it. So the value's absence
there proves far less than I claimed; I treated a single-run log as an exhaustive index.

The fabrication conclusion still stands, but it rests on premise (c) alone: the value demonstrably
belongs to `accuracy_ci_95[1]` on the search partition, a different field, metric, and partition.
This is the second time in this session I over-scoped an absence claim (the first: "roc_auc was
never logged"). Both were the same error — asserting absence from a surface I had not established
was complete.

## Already-logged debt (not a new finding)

`one_se_selection.py` has zero production callers. Deliberate, with a deadline and pre-stated
finding recorded in `DEBT_one_se_selection_unwired.md` before the audit ran.

## The meta-point

Self-review passed a sandbox that an independent reviewer broke in one pass
(`df.apply("ev" + "al", expr=...)` executed `DataFrame.eval`), and passed a leakage fix while its
twin sat unfixed one function away. Both are the same failure shape: **a check scoped to the thing
being fixed rather than to the class of defect.** This is the concrete argument for keeping the
"implementer and verifier are different parties" rule.
