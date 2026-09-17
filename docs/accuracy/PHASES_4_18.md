# Vixana — Accuracy Program, Phases 4–18 (owner-issued 2026-08-23)

> PERSISTED VERBATIM. The 4–14 list was previously lost to context compaction because it
> lived only in chat. This file is the authority; memory notes point at it, never replace it.

Replaces phases 4–15 of the accuracy plan and adds three phases. Phases 0–3 stand.
Runs BEFORE the Agent Intelligence Plan; AIP attaches at Phase 13 and after Phase 18.

## Four corrections carried throughout
1. AUC/AP are threshold-free but NOT automatically lower-variance — dispersion measured, never assumed.
2. Confirmation data never feeds a development decision, including gap analysis. Gap diagnosis
   reads PROPERTIES of the confirmation partition (prevalence, missingness, category frequencies),
   never per-row outcomes, never in a way that could rank a candidate.
3. Threshold tuning and calibration are first-class phases, not appendices.
4. "Three GBDTs is ~50 lines" understates typed adapters, deterministic serialization,
   fold-safety proofs, custody receipts, OOF reproducibility.

## Standing constraints
Fixture context — DERIVED, NOT RECALLED; reconcile before use:
| quantity | value as issued |
|---|---|
| valid rows | 2,781 (target in {0,1}) |
| class balance | {1: 1803, 0: 978} = 1.84 : 1 |
| partitions | search 1,780 / confirmation 445 / sealed terminal 556 |
| majority-class accuracy | 0.6483 |
| raw pre-transform baseline | 0.6809 ± 0.0009 |
| last confirmation score | 0.8292 (confirmation, not terminal) |
| MDE at n=445, unpaired | 0.0664 |
| governance metric | balanced accuracy |
| tau optimisation gain | +0.0011 (0.8006 -> 0.8017) |

Two blockers gating the end:
- B-1 OPEN. `criterion_ref` is None on every production run => confirmation returns
  INCONCLUSIVE / CONFIRMATION_UNCOMPUTABLE. Phase 17 cannot run until B-1 lands.
- V-6 confirmation entitlement SPENT. Phase 17 requires a newly registered study with a
  fresh entitlement. `v6_finalists.json` cannot be regenerated.

GENERALITY RULE: nothing dataset-specific may enter `backend/` as architecture. Features and
slices are DATA, configured per study, never code. A column name in `backend/` fails the package
as surely as a hardcoded row count.

PAIRED-DELTA RULE: unpaired MDE at n=445 is 0.0664 — almost nothing would be detectable.
Development comparisons happen on the SEARCH partition, PAIRED across identical folds, removing
between-fold variance. Paired MDE is computed from the sd of per-fold DIFFERENCES. Every
promotion decision uses the paired MDE. Report both so the distinction stays visible.

## Phase 4 — Data and label audit
4.1 Identifier/leakage sweep — candidate identifiers by CARDINALITY RELATIVE TO ROW COUNT
    regardless of dtype (the rule that catches `Id`); post-outcome features; near-duplicate-of-
    target (correlation, MI, exact functional dependence); wire IdentifierQuarantine behind a
    snapshot boundary.
4.2 Duplicates/near-duplicates/label noise — exact dupes re-derived; feature-identical
    label-differing rows; measured noise ceiling via k-NN local label consistency (k=3,5,10)
    fold-safe with an interval; confidently-wrong rows across all folds/families.
4.3 Missingness structure — rate per column and per column x Position x Year; is missingness
    informative (indicator alone predicts target?); suspicious patterns correlated with target.
4.4 Rare categories — frequency distribution; singleton in a training fold is a memorised row;
    grouping policy + pooling threshold; category coverage across folds; unseen-category behaviour
    must be defined not incidental.
4.5 Negative controls — label permutation must fall to chance 0.50; identifier-only model must be
    chance; single-column OOF probes.
4.6 Learning curves — 10/25/50/75/100% of search, repeated, with dispersion. Flattening => model-
    limited; rising => data-limited and Phase 8 outranks 9–11.
EXIT: feature-availability contract (column, type, availability timestamp, missingness,
quarantine status); measured noise-ceiling band with interval or explicit "none measurable";
permutation control AT CHANCE — if not, THE PROGRAM STOPS HERE; learning curve with verdict.

## Phase 5 — Development-gap diagnosis
Confirmation per-row outcomes NEVER read. Distributional properties only.
5.1 Adversarial validation (search vs confirmation, features only, no labels): AUC ~0.5 =>
    exchangeable; >>0.5 => shift, importances name which columns.
5.2 Covariate shift decomposition — KS numeric / PSI or chi2 categorical, FDR-corrected. Check
    Year, School frequency, Position mix, per-column missingness.
5.3 Winner's-curse simulation — expected optimism of max-of-N from the observed OOF distribution.
    Needs no confirmation data. Report alongside every finalist score.
5.4 Confirmation sampling uncertainty — binomial SE ~0.018 at n=445, 95% interval ~ +/-0.035.
5.5 Attribution — every gap resolves to covariate shift / sampling variance / selection optimism /
    UNRESOLVED, with required evidence. Unresolved must remain available.
EXIT: every historical gap attributed with evidence or recorded unresolved. No narrative attribution.

## Phase 6 — Strong model baselines
6.1 A typed adapter requires: typed config schema; deterministic seeding (model seed, folds,
    subsampling, thread nondeterminism — pin and verify n_jobs/thread_count); deterministic
    serialization (round-trip to identical predictions); OOF prediction contract with row
    identities; fold-safety proof as a TEST; custody receipt; resource envelope (memory ceiling,
    wall-clock timeout). 1–2 days per family.
6.2 Families: LightGBM (native categoricals must not see validation-fold rows), XGBoost (encode
    upstream, fold-local), CatBoost (PRESERVE the native categorical path — ordered target
    statistics are the point). Plus RandomForest, ExtraTrees, regularised linear floor.
6.3 Defaults before tuning — every family at library defaults on frozen folds, before any HPO.
EXIT: deterministic OOF verified by two identical runs byte-identical; leakage/custody/
serialization checks per family; default table with mean, sigma, CI, paired deltas vs current.
If a default GBDT beats the current pipeline by > paired MDE, THAT IS THE HEADLINE FINDING.

## Phase 7 — Feature engineering
7.1 Pass A (global, row-wise; no statistic crosses rows) vs Pass B (fold-local, estimates a
    parameter). KNOWN DEFECT: data_transforms.py:623 docstring says frequency encoding is not
    performed there, seven lines above `freq_map = self.df[c_col].value_counts()` doing exactly
    that. FIX BEFORE ADDING ANYTHING.
7.2 Groups in expected-value order: missing indicators (A); rare-category grouping (B, threshold
    tuned in inner CV); count/frequency encoding (B); OOF target encoding (B, NESTED within the
    training fold, smoothed, noise-regularised — assert the nesting); numeric transforms (A when
    parameters fixed, B when a quantile/percentile is estimated — winsorisation at a data-derived
    percentile is B; this caused a 54% phantom improvement in V-9); ratios/rate-like (A);
    interactions (proposal-driven, not exhaustive); domain features (Phase 8).
7.3 Counterfactual ablation, not before/after: with vs without on identical folds and seeds;
    paired per-fold delta distribution, mean, CI; promote only if paired mean > paired MDE AND
    direction consistent; RECORD EVERY REJECTED GROUP with its measured delta.
7.4 Stability — repeat across the repeated-CV schedule; below ~70% directional consistency, do not
    promote.
EXIT: every promoted group survived ablation with paired delta > paired MDE and >=70% consistency;
every rejection recorded with its delta.

## Phase 8 — Data enrichment (point-in-time)
8.1 Availability contract — stated availability timestamp per enriched feature, proven to precede
    the label. Cuts are PER-ROW, not global; a global historical average includes the future.
8.2 Candidates (CONFIGURATION, NOT ARCHITECTURE): historical production by school with strict
    prior-seasons-only per-row cut smoothed toward a global prior; cohort strength (rank-within-
    year); positional context (normalise within position group); age at measurement; composite
    physical indices.
8.3 Leakage probes: temporal probe (shuffling the row's own label must not change the feature);
    future-cut probe (a deliberately later cut must IMPROVE the score, else the cut does nothing);
    group-leak probe (group statistic must not encode the other fold's labels).
EXIT: every enriched feature has a proven availability timestamp, passes all three probes, gain >
paired MDE. Gains that appear only under a looser cut are REJECTED OUTRIGHT.

## Phase 9 — Budgeted HPO
9.1 Nested, non-negotiable: outer folds (frozen, 5xN repeats) judge; inner 3-fold optimises;
    nested target encoding/threshold/calibration inside. Outer folds NEVER visible to the optimiser.
9.2 Conditional per-family spaces (num_leaves is meaningless to XGBoost). Include the
    regularisation that matters at n=1,780: min_child_samples, lambda_l1/l2, subsample, colsample,
    categorical smoothing. Regularisation moves the score more than tree count here.
9.3 Fixed trial budget per family committed before the run; median/successive-halving pruning;
    per-trial timeout (a hung trial is killed and recorded); plateau stop at inner MDE over K trials.
9.4 Finalist re-evaluation on ALL frozen outer folds and seeds. Report OUTER, not inner best; the
    difference is the optimism. The gain that counts is outer, paired, vs the Phase 6 default.
EXIT: tuned beats its own default by > paired MDE on untouched outer folds, or the default is
retained and the budget is recorded as spent without gain.

## Phase 10 — Ensembling
10.1 Order, stopping when the next fails to exceed paired MDE: simple average; rank average;
     weighted average (weights fitted OOF inside nested validation); greedy selection with
     replacement (Caruana — can overfit the selection set, needs its own boundary); OOF stacking
     with a regularised meta-learner only if 1–4 plateau.
10.2 Blend weights are FITTED PARAMETERS — same discipline as model parameters. Weights fitted
     inside the inner split; ensemble judged on untouched outer folds. Greedy iteration count is
     itself a hyperparameter — bound it, select it inside.
10.3 Select for complementarity: pairwise error disagreement; a weaker model with high disagreement
     often adds more. Report the diversity matrix; 97% agreement means ensembling buys nothing.
EXIT: ensemble delta over best single model > paired MDE on outer folds with weights provably
inside the nested boundary; otherwise the best single model is the finalist and that is legitimate.

## Phase 11 — Calibration and operating policy
11.1 Threshold tuning cross-fitted. Fitted inside the inner split on inner validation folds. A
     SINGLE FROZEN cross-fitted threshold carried forward — not a per-fold threshold, which cannot
     be applied at inference. Judged on outer folds against tau=0.5. At 1.84:1 under balanced
     accuracy the optimum is usually well below 0.5.
11.2 Calibration: sigmoid (Platt, 2 params, robust small-n) vs isotonic (flexible, can overfit at
     n=1,780) vs uncalibrated, on Brier and log-loss, outer folds. Fitted inside the inner split.
11.3 Fit calibration FIRST, then the threshold on calibrated probabilities, both inside the inner
     split, and FREEZE THE PAIR TOGETHER. Freezing independently gives a mismatched operating point.
11.4 Calibration must improve held-out Brier/log-loss without harming governed balanced accuracy by
     more than the paired MDE. If it improves probability quality but costs accuracy, THE OWNER RULES.
EXIT: frozen (calibrator, threshold) pair fitted inside nested validation, beating (identity, 0.5)
on outer folds by > paired MDE on balanced accuracy, with Brier and log-loss alongside.

## Phase 12 — Error-driven specialization
12.1 Per-slice balanced accuracy with n and CI: Position and position group; Year; School frequency
     band (singleton/rare/common); missingness count per row; predicted-probability decile.
     A slice with n<50 has an interval wide enough to hide anything — report n and CI, refuse to act
     on slices too small to resolve.
12.2 Specialist test: fit on the slice with pooled fallback; compare against pooled ON THAT SLICE,
     paired, repeated. Promote only if it beats pooled on its slice by > paired MDE AND the combined
     model beats pooled overall.
12.3 Prior against specialists — at 1,780 rows the default answer is NO. Record rejections.
12.4 Slicing drives Phase 7's next round: a persistent slice deficit is a FEATURE hypothesis before
     it is a model hypothesis.
EXIT: slice table with n and CI; every promoted specialist justified by both conditions; every
rejection recorded with its measured delta.

## Phase 13 — Agent contribution (AIP attachment point)
13.1 Proposal space: typed feature proposals, interaction hypotheses, search-space proposals — NOT
     choosing among known model families (settled by V-7/V-7b: deliberation on a closed shortlist
     gives a thin margin on one study of two; search breadth carries the benefit).
13.2 Three controls: random proposal at equal budget; BEST-OF-N random at equal budget; manual/
     heuristic list.
13.3 Authorship provable: recorded as a typed Proposal with agent identity BEFORE evaluation, with
     hypothesis and falsification_test populated. Reconstructed after the fact is not authorship.
13.4 Contribution bar, both required: proposals CHANGED THE SELECTION; and the improvement is a
     stable paired gain > paired MDE with directional consistency. A null is a real result.
EXIT: agent vs all three controls at equal budget, authorship proven separately from contribution.

## Phase 14 — Robustness
14.1 Perturbations: seed sweep (>=10); missingness injection (5/10/20% MCAR); category drift
     (unseen categories); numeric outliers; temporal shift (train early, test late); row
     subsampling (90/75%).
14.2 Worst-slice balanced accuracy alongside the mean under every perturbation. A model whose mean
     holds while one slice collapses has moved its errors somewhere less visible.
14.3 Brittleness veto: a finalist whose advantage over the runner-up disappears under seed variation
     is not a finalist. Select on seed-averaged score with dispersion, never the best seed.
EXIT: no unacceptable slice collapse; the advantage survives the seed sweep; worst-slice recorded.

## Phase 15 (new) — Experiment ledger and promotion protocol
Runs CONTINUOUSLY alongside 4–14; its exit gate is checked before the freeze.
15.1 Ledger entry fields: experiment_id (content hash of the full specification), phase, hypothesis
     (written before the run), specification (features, family, hyperparameters, validation scheme,
     seeds), fold_digest (byte-identical across compared experiments), result (per-fold, mean,
     sigma, CI), paired_delta (against a NAMED comparator), verdict, reason.
15.2 Promotion ladder: Screening frozen 5-fold 1 seed (every proposal) -> Survivors 5x3 (anything
     positive) -> Finalists 5x10 + realistic temporal/group split (top ~5) -> HPO inner 3-fold,
     outer untouched (finalists only) -> Promotion: paired delta > paired MDE, directionally
     consistent across seeds.
15.3 Rejections permanent and queryable — never re-run without a stated new reason. The ledger is
     queried before any proposal is evaluated.
15.4 FUTILITY EXIT: if after the full 6–12 sweep nothing exceeds the Phase 6 default GBDT by more
     than the paired MDE, RECORD THAT AS THE RESULT AND STOP. "Strong tree baselines are at the
     achievable ceiling for this data and feature set; the remaining lever is data, not modelling."
EXIT: every experiment has a ledger entry; queryable by specification hash; nothing run twice
without a stated reason.

## Phase 16 (new) — Pre-confirmation freeze and dry run
16.1 Freeze manifest, one content-hashed artifact committed before any confirmation access:
     dataset digest; feature recipe (exact Pass A/B spec with Pass B state fitted from search only);
     fold definition; model family + hyperparameters; serialized fitted model bytes; ensemble
     weights; calibrator (search only); decision threshold (cross-fitted, frozen with the
     calibrator); CONFIRMATION CRITERION (floor, direction, metric — REQUIRES B-1); budget;
     environment digest (library versions, seeds, thread counts).
16.2 Dry run against a RESAMPLED SLICE OF SEARCH, never confirmation. Exercises manifest read,
     criterion evaluation, transform application, scoring, receipt writing, with a spendable input.
     The first real confirmation must not be the first execution of that path.
16.3 Predictions on the record before the event: expected score with interval; expected gap
     decomposed into Phase 5 attributions; whether PASS is expected against the committed floor;
     WHAT WOULD SURPRISE YOU and what each surprise would mean.
16.4 Reserve-then-evaluate hazard: record_evaluation(key, None, outcome="success") fires BEFORE
     _evaluate_holdout runs; an evaluation that raises after reservation spends the one-shot on
     nothing. The dry run is what reduces that to near zero.
EXIT: freeze manifest content-hashed and committed; dry run end to end on resampled search;
predictions recorded.

## Phase 17 — Fresh confirmation
17.1 Preconditions, all required: B-1 CLOSED with a registered criterion and non-null
     criterion_ref; NEW STUDY registered with a FRESH ENTITLEMENT (V-6's is spent,
     v6_finalists.json cannot be regenerated); Phase 16 manifest committed with derivation_method =
     operator_preregistered; terminal partition untouched and sealed.
17.2 The event: single atomic evaluation; score against the committed criterion; record verdict,
     reason code, receipt. STOP. Terminal is not touched.
17.3 After the verdict, confirmation-derived analysis is admissible ONLY as post-hoc, recorded as
     such. NONE of it may inform a subsequent candidate selection on this study; an improvement it
     suggests is a hypothesis for a NEW study with a NEW entitlement.
EXIT: one atomic confirmation with a recorded verdict against a committed criterion; terminal
sealed; post-hoc marked post-hoc and quarantined from selection.

## Phase 18 (new) — Result consolidation and generalisation check
18.1 Transferable (-> backend/): the Pass A/B rule and its enforcement; the nested threshold/
     calibration protocol; the ablation and promotion protocol; the paired-MDE promotion rule; the
     ledger and rejection query; the availability-timestamp contract.
     Fixture-specific (-> config/data): which columns got missing indicators; the chosen threshold
     value; which feature groups were promoted; the measured MDE; the ledger contents; the specific
     timestamps.
     RUN THE DATASET-CONSTANT DETECTOR AT CLOSE. A column name from this fixture anywhere in
     backend/ is a generality failure.
18.2 Second-dataset check on the two or three highest-value transferable findings, on a
     substantially different dataset. Transfers => capability. Doesn't => FIXTURE FACT, relabelled,
     not quietly retained as a general rule.
18.3 Hand the AIP: the measured ceiling band; the surviving feature grammar; the ledger as episodic-
     memory seed corpus; the paired-MDE machinery; EVERY REJECTED EXPERIMENT WITH ITS DELTA.
EXIT: transferable separated from fixture-specific and located correctly; dataset-constant detector
clean; second-dataset check run with its verdict recorded.

## Priority ordering by expected gain per unit effort
1. Phase 4.5 negative controls + 4.1 identifier sweep (hours; a permutation test above chance
   invalidates everything downstream)
2. Phase 11 threshold (cheapest real gain)
3. Phase 6 defaults (often the whole gap)
4. Phase 4.6 learning curve (tells you whether 8 or 9 is the lever)
5. Phase 7 fold-safe features (missing indicators, frequency encoding first)
6. Phase 8 point-in-time enrichment (largest lever if the curve is flat)
7. Phase 9 HPO (smaller than expected once defaults are strong)
8. Phase 10 ensembling (simple average first)
9. Phase 13 agents (after a stable pipeline exists)
Phases 1–5, 15 and 16 will not increase the score. They prevent another +0.0009 from being
mistaken for progress, and make any real gain attributable when it arrives.

---
# RECONCILIATION ADDENDUM — 2026-08-23, derived from bytes before any phase ran

The plan instructs "derived, not recalled — reconcile before use". Result:

| quantity | plan as issued | DERIVED | verdict |
|---|---|---|---|
| valid rows | 2,781 | 2,781 | MATCH |
| class balance | {1:1803, 0:978} | {1:1803, 0:978} | MATCH (1.8436:1) |
| majority-class accuracy | 0.6483 | 0.6483 | MATCH |
| **search** | **1,780** | **1,820** | **DIVERGES** |
| **confirmation** | **445** | **534** | **DIVERGES** |
| **sealed terminal** | **556** | **427** | **DIVERGES** |

Both triples sum to 2,781. Source of truth is the committed custody artifact
`docs/v6/custody/v6_cls_search_membership.json`, whose counts have been re-derived
independently many times across Phases 2, 2.5 and 3 and are bound into every Phase 2/3
receipt and into `split_hash`.

⇒ **THE DERIVED TRIPLE 1820 / 534 / 427 GOVERNS.** The plan's 1780/445/556 is not used
anywhere. Consequences that follow:

- Confirmation n is **534**, not 445.
- Binomial SE near p=0.83 is **0.0163**; 95% half-width **0.0319** (plan said ~0.018 / ~0.035).
- Unpaired MDE: my two-proportion formula
  `(z_{0.975}+z_{0.80}) * sqrt(2p(1-p)/n)` gives **0.0644 at n=534** and **0.0705 at n=445**.
  ⚠ It does NOT reproduce the plan's 0.0664 at n=445, so the plan used a different
  formulation. The DERIVED figure used downstream is **0.0644 at n=534**, and the formula is
  stated here so the difference is visible rather than silently absorbed.
- Phase 5.4 must quote the n=534 figures.

Everything else in the plan stands unchanged.
