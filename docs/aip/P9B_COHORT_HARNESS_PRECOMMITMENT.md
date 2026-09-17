# P9-b — cohort coverage check, root cause of P9-a's crash, and the generalized harness

**Written before any fix exists, before any new run launches.**

## Coverage check (requested before launching anything)

Searched the full repository (all JSON under `docs/`, `backend/outputs`, `runs/`, `docs/accuracy`,
`docs/aip`, `docs/studies`, `backend/studies`; all commits, all local refs — only one branch and
two rescue refs exist, none carry cohort data) for any prior full-pipeline score on any of the
ten AIP cohort datasets (bank-marketing, phishing-websites, wilt, kr-vs-kp, kc1,
steel-plates-fault, car, cmc, credit-g, blood-transfusion).

**Finding: zero usable prior scores exist for any of the ten.** The only prior artifact touching
any cohort dataset is `docs/aip/p6_result.json` (bank-marketing, P6, commit `3b96b47`, predates
both `aee2159` and `a673449`) — and it measures operator selection, one component, not a
full-pipeline score; not comparable to a P9-style paired benchmark under any commit. The accuracy
program's own artifacts (`docs/accuracy/phase*.json`) measure a different study entirely
(`breast_cancer`/`digits`, phase 18's "second dataset" — not an AIP cohort member).

**Coverage table:**

| dataset | best existing full-pipeline score | commit | predates corrections? | needs running |
|---|---|---|---|---|
| bank-marketing | none (P9-a attempted live, this session — crashed, see below, no score produced) | — | — | **yes** |
| phishing-websites | none found | — | — | **yes** |
| wilt | none found | — | — | **yes** |
| kr-vs-kp | none found | — | — | **yes** |
| kc1 | none found | — | — | **yes** |
| steel-plates-fault | none found | — | — | **yes** |
| car | none found | — | — | **yes** |
| cmc | none found | — | — | **yes** |
| credit-g | none found | — | — | **yes** |
| blood-transfusion | none found | — | — | **yes** |

**All ten, not two or three.** Reported as such rather than assumed otherwise.

## P9-a did not finish — it crashed, root cause confirmed from bytes

`/tmp/p9_live_run.log`: fold 0 raised `PartitionOverlapViolation` from
`split_policy.generate_three_way_split` before any agent score was produced. No output JSON
exists (`docs/aip/results/p9_k5_seed20260825.json` absent), only an empty fold-0 run dir. Not a
harness config bug — `decline_terminal_audit=True` was passed correctly at construction
(verified in source).

**Root cause, confirmed by direct measurement, not assumed:** `split_policy`'s disjointness check
hashes row *content*, not row id/index (`_row_content_digests`). Bank-marketing has **0** exact
duplicate rows over its full column set, but **16** duplicate rows once `V12`(`duration`) is
dropped — confirmed by fetching the live frame and counting `df.duplicated().sum()` before and
after dropping the column. The harness's own pre-registered leak exclusion (P9_PRECOMMITMENT.md,
correctly required) is what *creates* the 16 collisions: two originally-distinct rows become
content-identical once the leaking column that distinguished them is removed. With 45,211 rows
split three ways, the odds that both members of at least one duplicate pair land in different
partitions is ~certain. The guard is firing correctly on real duplicate content — this is not a
guard defect and **must not be weakened** (Trigger 7).

## Fix — data hygiene before the split, not a guard change

Drop exact-content duplicate rows (post-`V12`-exclusion, keep first) before folding, for every
dataset this harness touches. This satisfies the guard's actual invariant (partitions must not
share row content) rather than routing around it. Log the drop count per dataset — a dataset
that loses a large fraction of rows to this step is itself a finding, not a silent adjustment.

## Generalization — same fix serves all ten, one parameterized harness

Nine of ten datasets have no harness at all yet (P9's harness is bank-marketing-only,
hardcoded `data_id=1461`). Rather than writing nine one-off scripts, generalize
`p9_pipeline_benchmark_harness.py` to accept a `DatasetSpec` (openml id, target column, excluded
column or `None`, k) per the table already in `P9_COHORT_RECON.md`. Same ledger-safety,
`decline_terminal_audit`, duplicate-drop, and floor-reporting logic reused unmodified per
dataset. `k=5` for all ten (matches P9's own reduced-k precedent; per-dataset floors are already
computed in `P9_COHORT_RECON.md` and restated here at k=5 for the smaller datasets — floors
shrink at *smaller* k for a fixed dataset since minority-per-fold grows, same relationship P9
derived for bank-marketing, so k=5 floors are ≤ the already-published k-search-optimal floors,
never worse).

## Closed test list

1. Duplicate-drop unit test: a fixture with a known post-exclusion duplicate pair is reduced by
   exactly one row; a fixture with none is unchanged.
2. Regression proof: replay bank-marketing's real 16-row collision count (fixture derived from
   the live counts above, not re-fetched in the test) and confirm zero duplicates remain after
   the fix, for the exact column set P9 uses.
3. `DatasetSpec`-driven fold/duplicate/floor pipeline produces byte-identical output to the
   original hardcoded bank-marketing path when given bank-marketing's spec (no silent behavior
   change for the already-reviewed dataset).
4. Existing three P9 harness tests still pass unmodified (determinism, V12 exclusion, fold
   identity) — this package must not touch their contract.
5. One unattended batch entry point that runs all ten `DatasetSpec`s sequentially in a single
   process, each with its own `decline_terminal_audit=True` guard and its own ledger-mutation
   abort, writing one JSON per dataset plus a combined summary — no report requested between
   datasets, one report at the end.

## Predicted outcome

| observed | licenses |
|---|---|
| duplicate-drop fix + generalized harness pass all 5 closed tests, full gate stays at baseline (9/9, 0 new/fixed) | land, then launch the ten-dataset unattended batch |
| any dataset's duplicate-drop removes >10% of its rows | flag that dataset's result as running on a materially reduced sample — report inline, not silently |
| the batch run reproduces `PartitionOverlapViolation` on any dataset after the fix | stop that dataset only, report as an unresolved defect specific to it — not a license to weaken the guard further |
| any fold reaches the terminal/confirmation step | STOP — Trigger 8, same as P9's original guard |

## Evidence class

Fix + generalization: **GATED** (unit tests, no network/model calls). The eventual ten-dataset
batch run: **UNGATED** (real OpenML fetch, real Ollama calls), reported as such.
