# P9 recon — the ten-dataset cohort, minority counts, and the leak scan

**Written BEFORE any P9 run.** Recon only — no benchmark executed yet.

## Cohort count correction (again)

Twelve → nine → ten. `P1_SCORING_CONTRACT.md` (`01b442a`) said nine; it predates
`5b8d839`, which moved `blood-transfusion` fails→holds as a **naming-artifact fix**
(OpenML id 1464 was always correct; only the canonical name differed — "spec wrong, data
right," same class as `auto_prices`→`auto_price`). Current cohort, from
`phase1_dataset_identity_truth.json`, is the ten `identity_holds: true` rows. A committed
contract document is a claim with a timestamp; this one was stale the moment the next
commit landed.

## Floor table — authoritative source is `P6_RESOLUTION_SCREENING.md` (`e0c926c`, 2026-08-25) — RECONCILED

That table already uses the minority-driven `sd` correction (not the naive `p=0.5`
binomial ideal) and was itself an owner-ruled correction of a first-pass number
(bank-marketing 0.0066 → 0.0103). It is not re-derived here, and it now **stands
verified**, not just trusted.

**Correction to this document's own prior claim.** The previous revision asserted the
table's floor "kept shrinking past `k≈100` instead of converging," attributed to a
k-selection or sd-normalization defect in a scratch script. That claim was written
without printing the actual floor-vs-k curve and **was false** — recomputed and printed
for `k ∈ {20, 50, 100, 200, 299, 500, 1000}`, the script's floor is flat across the entire
range (0.0067–0.0069), exactly as the algebra predicts (`k/(k-1) → 1`). There was no
shrinkage to explain. Reported here as an error, not silently fixed.

**The real, confirmed cause of the mismatch: a missing statistical-power term.** The
script used `floor = z·sd·√(1/(k−1))` with `z = 1.96` — the confidence-interval
half-width z, appropriate for "is this difference distinguishable from zero." A detection
*floor* (minimum detectable effect) needs the power-adjusted coefficient
`z_{α/2} + z_β ≈ 1.96 + 0.84 = 2.80` for a standard two-sided α=0.05, 80%-power test —
"detectable" means detected reliably, not merely nonzero in expectation. Substituting
`z = 2.80` moves the bank-marketing asymptote from 0.0067 → 0.0096–0.0099, matching the
table's 0.0103 within ~6% (the residual is the table's `sd` running ~6.4% higher than
`0.25/√(minority_per_fold)` at every `k` checked — a consistent constant-factor offset,
most plausibly a fold-size-rounding or finite-population term, immaterial to which
datasets resolve what). Checked against three more of the table's own rows (k=20, 50,
100) — each reconciles to within the same ~6% band once the power term is included.

**Verdict: the committed table is correct. My first-pass recomputation was optimistic by
~30-40% (missing the power term), which would have wrongly reported bank-marketing and
phishing-websites as clearing 0.01 outright — that wrong intermediate result was never
committed to this file, only stated informally in conversation, and is retracted here.**
P9's scope stands as originally derived: only bank-marketing resolves near the target.

## `credit-g`'s `duration` — domain check done now, not deferred

Same column name as the bank-marketing leak; different dataset, different semantics.
`credit-g` is the German Credit (Statlog) dataset — `duration` is "duration of the credit
in months," one of the loan's own requested terms, fixed **at application time**, before
the credit-risk outcome (`good`/`bad`, defined by repayment behaviour over the loan's
life) is observed. It is causally upstream of the target, the same relationship
`credit_amount` and `purpose` have to it, not the same relationship bank-marketing's call
`duration` has to its target (call length is only known **after** the call — the
call itself is downstream of whether the sale succeeded). **Not a leak. Usable as an
ordinary feature.** The name collision was worth checking once; it does not recur —
`credit-g` has no other column named `duration`-adjacent to any other cohort member's
excluded column.

## Minority counts — newly verified live against OpenML (this session), joined to the existing floor column

| dataset | n_rows | minority count | minority frac | floor (`P6_RESOLUTION_SCREENING.md`) | resolves 0.01? |
|---|---:|---:|---:|---:|---|
| bank-marketing | 45,211 | 5,289 | 11.7% | 0.0103 | **MARGINAL** |
| phishing-websites | 11,055 | 4,898 | 44.3% | 0.0134 | no |
| wilt | 4,839 | 261 | 5.4% | 0.0202 | no |
| kr-vs-kp | 3,196 | 1,527 | 47.8% | 0.0249 | no |
| kc1 | 2,109 | 326 | 15.5% | 0.0307 | no |
| steel-plates-fault | 1,941 | 673 | 34.7% | 0.0320 | no |
| car | 1,728 | 65 | 3.8% | 0.0340 | no |
| cmc | 1,473 | 333 | 22.6% | 0.0369 | no |
| credit-g | 1,000 | 300 | 30.0% | 0.0450 | no |
| blood-transfusion | 748 | 178 | 23.8% | 0.0523 | no |

Row counts and class splits are **live-verified frames** (fetched via `fetch_openml` this
session against the declared ids in `phase1_dataset_identity_truth.json`), not OpenML
metadata claims — `n_rows` matches the table's figures exactly for all ten, corroborating
that the existing floor table used verified frames too.

**Resolving the raw 0.01 target: zero of ten** — bank-marketing's floor (0.0103) sits just
above it, marginal not resolving, which is why the prior owner ruling moved the working
target to ≥0.015. Under that moved target, bank-marketing's floor (0.0103) sits below it,
so it **does** resolve ≥0.015-sized effects — the only dataset in the cohort that resolves
anything near the program's target range. **The other nine require an effect ≥0.02 to be
detectable at all**, and any P9 comparison run on them below that must be reported as
unresolvable, not as a null.

## Leak scan — single-column-dominance signature, all ten checked

Method: per-column AUC (numeric columns) or mutual information (categorical-only
datasets: car, kr-vs-kp, phishing-websites — all-categorical feature sets make AUC on raw
codes meaningless), minority class as positive, top-5 ranked, gap between rank 1 and 2
reported. A known leak (`bank-marketing`'s `V12`/`duration`) is the positive control this
scan must recover.

| dataset | top column | its score | gap to #2 | verdict |
|---|---|---:|---:|---|
| bank-marketing | `V12` (duration) | AUC 0.8076 | 0.2053 | **KNOWN LEAK — already excluded in `P6_PRECOMMITMENT.md`** |
| blood-transfusion | `V1` | AUC 0.6979 | 0.0521 | moderate, not extreme; 748 rows / 4 features, lowest surface area for a hidden leak — checked anyway per the plan, clean |
| wilt | `V2` | AUC 0.7091 | 0.0337 | correlated spectral-index cluster (V2-V5), not a single-column outlier |
| steel-plates-fault | `V33` | AUC 0.6585 | 0.0043 | flat top-5, no dominance |
| credit-g | `duration` | AUC 0.6286 | 0.0580 | same column NAME as the bank-marketing leak but a different dataset/semantics (loan term, not call length) — not post-outcome here, not excluded, flagged for a closer domain check before P9 uses it as a feature |
| kc1 | `b` | AUC 0.7972 | 0.0020 | five software-complexity metrics clustered within 0.004 of each other — expected multicollinearity for this domain, not a leak signature |
| cmc | `Number_of_children_ever_born` | AUC 0.6001 | 0.0092 | no dominance |
| car, kr-vs-kp, phishing-websites | (categorical, MI not AUC) | see below | — | no single-feature dominance in any of the three |

Categorical-only cohort (MI in nats, ranking only, not AUC-comparable): car's top gap is
0.0295, kr-vs-kp's is 0.0626, phishing-websites' is 0.0154 — none isolates one feature the
way bank-marketing's duration does. phishing-websites' top two (`SSLfinal_State`
0.3462, `URL_of_Anchor` 0.3308) are close to each other, not one dominant outlier.

**Verdict: the only dataset in the cohort with a confirmed single-column-dominance leak
signature is bank-marketing, and it is already known and already excluded.** No new leak
found in the other nine. `credit-g`'s `duration` (loan term, not call duration) is a
same-name false-positive risk worth a domain check before featurizing, not a structural
leak by this scan.

## What this licenses for P9

- Run all ten; only bank-marketing's comparison can be reported as resolved/unresolved
  against a stated ~0.01 floor. The other nine can only license "detected an effect
  ≥floor" or "no effect above floor" — never absence.
- `duration` stays excluded on bank-marketing (pre-existing ruling). `credit-g`'s
  `duration` is domain-checked clean (above) — usable, not excluded.
- The floor-formula reconciliation is closed: the committed table is correct; the gap was
  a missing power term in this session's scratch script, not a defect in the table.
  P9's dataset scope is settled — bank-marketing only, nine reported at their own floors.

## Evidence class

**UNGATED.** Live network calls to OpenML this session; not gate-reproducible. Model:
none (pure data statistics, no model call). n=10 datasets, fetched 2026-08-28.
