# Vixana Accuracy Program — result

This branch contains implementations and partial measurements for Phases 0–16 and 18.
It is **not evidence that every Phase 4–18 exit gate closed**. The closeout status below
separates executed measurements from unexecuted required work so the next study does not
inherit a false completion claim.

## The headline, after correction

A default GBDT appeared to beat the current pipeline by **+0.1253**. That was wrong.
**78% of it was the `Age` post-outcome leak** — a column present for 99.3% of positives,
which LightGBM consumed through native NaN handling without needing an indicator.

| | with `Age` | without `Age` |
|---|---|---|
| lightgbm | 0.7200 | **0.6216** |
| linear (current) | 0.5947 | 0.5962 |

## What actually moved the number

All comparisons with every arm at its own cross-fitted threshold, 5–10 seeds.

| change | delta | paired MDE | verdict |
|---|---|---|---|
| **cross-fitted threshold** (on linear) | **+0.0381** | 0.0054 | **the lever — 7× MDE** |
| catboost vs current pipeline | +0.0102 | 0.0078 | exceeds, 8/10 seeds |
| lightgbm vs current pipeline | −0.0000 | 0.0089 | none |
| random_forest / xgboost | +0.0002 / −0.0073 | — | none |
| HPO, 30 trials | −0.0013 | 0.0104 | none |
| ensembling | +0.0195 | 0.0214 | none |
| missing indicators | ~0.0000 | — | inert |
| enrichment: cohort rank + positional z | −0.0014 | 0.0204 | none |
| enrichment: prior-period group rate | −0.0031 | 0.0104 | none |
| specialists | — | — | none promoted |

**FINALIST: the current pipeline with a cross-fitted threshold. No family change.**

An external review found that `paired_mde()` applied no variance correction while
`phase3_metric_policy.json` declared Nadeau-Bengio. The naive form understates variance on
overlapping folds by 2.2–3.7×, and a too-small MDE makes noise read as a gain. Re-judged:

| comparison | delta | naive MDE | corrected MDE | verdict |
|---|---|---|---|---|
| cross-fitted threshold | +0.0381 | 0.0054 | 0.0198 | **survives** |
| catboost vs current | +0.0102 | 0.0078 | 0.0287 | **does not survive** |
| lightgbm vs linear | +0.0254 | 0.0169 | 0.0368 | **does not survive** |

**The cross-fitted threshold is the only surviving finding in the program.** Catboost was a
false positive from an under-corrected MDE and had been reported as the finalist.

Total honest gain over the incumbent at τ=0.5: **+0.0381, entirely from the threshold.**

The cheapest listed intervention was the only large one. Families, HPO, ensembling and
enrichment were all noise. Against majority-class 0.6483 plain accuracy and a k-NN implied
error floor of ~0.406, this dataset supports far less than the earlier 0.8292 suggested.

## Execution status and remaining work

The following requirements remain open; they cannot be repaired by reconstructing results
after the fact:

1. **Phase 7:** only missing-indicator ablations were measured. Rare-category pooling,
   frequency and target encoding, numeric transforms, ratios, and proposal-driven
   interactions need pre-registered counterfactual ablations or an explicit prospective
   non-run record.
2. **Phase 9:** only LightGBM's HPO budget was run. The other eligible family defaults
   have no per-family HPO disposition.
3. **Phase 12/14:** the original receipt lacks school-frequency, missingness-count and
   probability-decile slices, plus temporal-shift and row-subsampling perturbations.
   Generic tools now exist, but new measurements must be ledgered before they run.
4. **Phase 15:** the historical program has no pre-run ledger. `ExperimentLedger.begin()`
   and `complete()` now enforce that ordering prospectively; no historical entry is
   labelled pre-registered without contemporaneous evidence.
5. **Phase 16:** the prior readiness artifact has a null model-bytes digest. A valid future
   manifest now requires a SHA-256 digest of the serialized fitted model.

See `phase15_ledger_status.json` and `phase16_closeout_status.json` for the machine-readable
closeout record.

## Measured negative results

1. **Learning curve is flat** (tail gain −0.0022). More rows are not the lever. Phase 8
   enrichment was nevertheless run; both recorded enrichment groups were rejected.
2. **HPO buys nothing** once defaults are strong, exactly as the plan predicted.
3. **Ensembling buys nothing.** The apparent +0.0336 from rank-averaging was an operating
   point artefact — thresholding rank-averaged scores at 0.5 forces a 50/50 split, which
   flatters balanced accuracy under 1.84:1 imbalance. Both arms at their own cross-fitted
   threshold: within noise.
4. **There is no finalist.** Across 10 seeds lightgbm's advantage over catboost is
   **−0.0102** with only 2/10 seeds positive. The brittleness veto fires.

## Robustness

Baseline 0.6462. Under 20% MCAR the mean degrades gently to 0.6087 while the **worst
slice falls to 0.4659, below chance** — the model moves its errors somewhere less visible
rather than failing loudly.

## Phase 17 — NOT EXECUTABLE

The recorded dry run completed without protected rows, and the criterion is now registered.
The remaining governance blocker is a fresh entitlement; V-6's is consumed and must never
be reused or reset. A new study registration is required. In addition, the valid new freeze
must bind serialized model bytes before confirmation can be requested.

Readiness dossier: `phase16_freeze_readiness.json`, manifest digest `16938e67…`.

## Phase 13 — harness built, agent arm NOT RUN

Authorship and contribution are measured separately, and the bar is best-of-N random at
equal budget. The agent arm is not run because four consecutive phases — features, HPO,
ensembling, enrichment — found nothing that beats the baseline. The bar an agent proposal
would have to clear is one no proposal from any source has cleared, so the measurement
would characterise the search space rather than the agent.

## Phase 18 — generalisation

Dataset-constant detector: **0 code-level fixture constants** across all eleven modules
added by this program. Every rule is expressed against the study manifest or against
ratios, never a column name.

**Transferable** (in `backend/accuracy/`): the Pass A/B rule and its enforcement; the
nested threshold/calibration protocol; counterfactual ablation and the promotion rule;
paired-MDE machinery; the ledger and rejection query; the post-outcome detector; the
identifier rule (cardinality **and** integrality).

**Fixture-specific** (in `docs/accuracy/*.json`): which columns were quarantined, the
measured MDEs, the chosen thresholds, the slice table, the ledger contents.

### Second-dataset check — RUN

Claim under test: *a cross-fitted threshold beats τ=0.5 by more than the paired MDE* — the
one large finding this program produced.

| dataset | positive rate | τ=0.5 | cross-fitted | delta | transfers |
|---|---|---|---|---|---|
| breast_cancer (linear) | 0.627 | 0.9452 | 0.9461 | +0.0009 | no |
| breast_cancer (catboost) | 0.627 | 0.9637 | 0.9602 | −0.0035 | no |
| digits_8_vs_rest (linear) | 0.097 | 0.8644 | 0.9157 | +0.0512 | **yes** |
| digits_8_vs_rest (catboost) | 0.097 | 0.9277 | 0.9747 | +0.0470 | **yes** |

**CONDITIONAL TRANSFER — 2 of 4 arms.** It transferred to the imbalanced, harder dataset
and not to the near-balanced, easy one.

**A mechanism I proposed and had to reject.** I hypothesised the gain tracks
|optimal τ − 0.5|. `breast_cancer` refutes it: |τ−0.5| = 0.24, comparable to v6_cls's 0.20,
yet it gains +0.0034 against v6_cls's +0.0465. Correlation r=0.53 on three datasets is not
evidence. Recorded as rejected rather than reported as a finding.

**Honest scope:** the *protocol* is worth running on any study — it is cheap and its own
paired MDE reports whether it helped. The *gain* is not general.
