# Diagnostic result: the collapse is in the Layer-2 INFERENCE path, not the method

Measured 2026-09-08 via `scripts/diagnose_layer2_optimism.py`, seeds 42-46, identical production
partitions. No `backend/` changes; this is a clean re-implementation used as a reference.

`optimism = val - holdout`. Positive means validation OVERSTATES generalisation.

| layer | model | val | holdout | optimism |
|---|---|---|---|---|
| L1 | RandomForest | 0.7716 | 0.8091 | -0.0375 |
| L1 | HistGBDT | 0.7451 | 0.7911 | -0.0460 |
| L1 | LogisticRegression | 0.7214 | 0.7310 | -0.0096 |
| L2 | Layer2_RandomForest | 0.7479 | 0.7926 | -0.0447 |
| L2 | Layer2_LightGBM | 0.7175 | 0.7784 | -0.0609 |
| **L2** | **Layer2_LogisticRegression** | **0.8197** | 0.7987 | **+0.0211** |

## Finding 1 — stacking as a class is NOT the problem

L1 optimism mean **-0.0310** (n=15) vs L2 optimism mean **-0.0282** (n=15); difference **+0.0029**.
Statistically indistinguishable. **This refutes "stacking inflates scores" as a general claim** —
the fourth hypothesis to fall.

## Finding 2 — exactly one model is optimistic, and it is the one that wins selection

`Layer2_LogisticRegression` is the ONLY model of six with POSITIVE optimism (+0.0211). Every other
model, L1 and L2 alike, has NEGATIVE optimism — holdout better than val, which is normal for a
640-row validation partition.

It also carries the **highest validation score of all six** (0.8197 vs RandomForest's 0.7716), so it
wins the argmax. The selection defect is real, but it is specific to ONE meta-learner, not to
stacking and not to argmax generally.

## Finding 3 — the decisive one: a clean re-implementation does NOT collapse

In this reference implementation `Layer2_LogisticRegression` reaches holdout **0.7987** — second
best of six, no collapse.

The production pipeline running the same meta-learner on the same partitions produced holdout
**0.7094** on seed 42, with a fully degenerate confusion matrix `[[0,60],[0,140]]`.

**Same method, same data, same partitions: 0.7987 clean vs 0.7094 in production.** The collapse is
therefore NOT a property of logistic-regression stacking. It is something the pipeline's own
Layer-2 code does that this reference implementation does not.

## Where to look next (a hypothesis, explicitly NOT yet established)

Differences between this reference and the production path, any of which could account for it:

1. `v5_pipeline.py:1616-1620` appends LOGIT-transformed copies of every base probability, doubling
   the meta-feature block and making it strongly collinear. Not done here.
2. Production stacks OOF predictions from ALL surviving candidates, not three.
3. `Layer2PipelineWrapper._get_meta_features` RECONSTRUCTS raw features at inference using stored
   `cat_mappings` / `num_fill_values`. If that reconstruction differs at all from the training-time
   encoding, the meta-features are silently corrupted — which would explain BOTH the AUC drop and
   the degenerate all-one-class prediction. This reference uses one consistent encoding for train
   and holdout, and does not collapse.

Item 3 is the strongest candidate because it is the only one that naturally explains a DEGENERATE
confusion matrix, which an ordinary overfitting story does not.

## Discipline note

**No contract is being written from this.** Three prior hypotheses were written up as established
and all three failed their own measurement. The next step is to test item 3 directly — compare the
meta-feature matrix the wrapper builds at inference against the one built at training, on the same
rows, and look for disagreement — and only then contract a fix.

---

# Round 2: three more mechanisms tested, all refuted

Continued 2026-09-08. Every reconstruction below uses the real production partitions.

| # | hypothesis | test | result |
|---|---|---|---|
| 4 | raw-feature encoding diverges between training and `Layer2PipelineWrapper` inference | built both encodings on the same rows and diffed | **REFUTED** — max abs diff **0** on every column |
| 5 | OOF -> full-fit meta-feature distribution shift causes it | measured the shift, then trained L2 on OOF and applied to full-fit features | shift is REAL and large (**sd ratio 1.86**, 0.1767 -> 0.3284) but does NOT collapse: AUC **0.7960**, predictions [45,155], non-degenerate |
| 6 | the meta-learner itself is fragile | clean reconstruction of Layer2_LogisticRegression | **REFUTED** — holdout **0.7987**, second best of six |

**Three faithful reconstructions, none of which collapse, against a production run that scores
0.7094 with `[[0,60],[0,140]]`.** The failure is not reproducible from the method, the encoding, or
the OOF/full-fit shift.

## New finding: the Layer-2 finalist is not persisted

`runs/openml_bench_1788863925/credit-g_seed42/models/` contains ONLY Layer-1 candidate joblibs
(CatBoost, ExtraTrees, LightGBM, RandomForest, XGBoost). There is no saved Layer-2 meta-model or
`Layer2PipelineWrapper`.

**The model that produced the reported touchless holdout score cannot be loaded, reproduced, or
audited from the run artifacts.** That is an auditability gap independent of the accuracy question,
and it is the reason this diagnostic had to work from reconstructions at all.

## Leading remaining hypothesis — explicitly NOT established

Production's `meta_X` raw block is built from the PROCESSED frame, so it contains ~18
pipeline-engineered columns (`*_target_enc`, `*_freq_tier`, `*_pct_by_*`, `*_z_by_*`), not the 20
raw CSV columns used in these reconstructions. Those engineered columns are computed one way at
training (OOF target encoding) and another at inference (replayed `mapping_full`) — the same class
of train/inference shift as hypothesis 5, but applied to ~18 columns instead of 3.

This is a hypothesis. Six have now been falsified by measurement; this one gets tested before it
gets a fix contract.

## Recommended next contract — DIAGNOSTIC, not corrective

Instrument the production Layer-2 path to persist, for a single run:
- `meta_X` as built at training, and as built at inference for the holdout rows;
- the fitted meta-model and its coefficients;
- the column identities of both matrices.

Then diff them. That converts the remaining question from argument into measurement, and it also
closes the auditability gap above. **Do not pair it with a fix** — the fix should be written only
after the diff names the mechanism.
