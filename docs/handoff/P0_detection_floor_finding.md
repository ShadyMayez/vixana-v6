# P0 finding: the credit-g holdout cannot measure the effect being chased

Derived 2026-09-08, identical production partitions (`generate_three_way_split`, seed 42,
search=640 / confirmation=160 / holdout=200, disjointness asserted).

| arm | holdout roc_auc |
|---|---|
| `HistGradientBoostingClassifier(random_state=42)`, untuned, one line | **0.7682** |
| Vixana full agent pipeline (openml_bench_1788799609, seed 42) | **0.7837** |
| TabPFN forward pass | BLOCKED — needs `TABPFN_TOKEN` license acceptance |

Bootstrap 95% CI on the GBDT holdout AUC (2000 resamples, n=200, 140 pos / 60 neg):
**[0.6979, 0.8343], half-width 0.0682.**

- Vixana - GBDT gap = **+0.0155**
- Detection floor (CI half-width) = **0.0682**
- **The gap is ~4.4x smaller than the noise. It is not measurable on this holdout.**

## Consequences

1. The entire "break 0.80 on credit-g" goal chases an effect (0.7837 -> 0.80 = +0.016) that a
   200-row holdout cannot resolve. Every single-seed credit-g holdout claim in this project is
   noise-dominated, including the 0.7684 vs 0.7837 difference between the two recorded runs —
   those two runs are statistically indistinguishable from each other AND from a default GBDT.
2. This is skill escalation trigger 6: "a measurement whose detection floor is above the effect
   worth detecting — the design cannot answer its own question and the subject may need to change."
3. It does NOT show Vixana is worthless. It shows the instrument cannot tell. Claiming absence
   ("the pipeline adds nothing") would be the same error in the other direction.

## Required change to the measurement, not the pipeline

Per the standing rule: *paired comparisons on identical folds remove between-fold variance and
have a far smaller MDE than unpaired ones.* Single-split holdout AUC on n=200 is the wrong
instrument. Future comparisons need:

- The same arms evaluated on identical folds across many seeds, compared pairwise.
- The MDE stated with every promotion decision.
- Larger datasets from the 20-dataset suite carrying the primary claim, with credit-g used for
  plumbing checks only — it is too small to arbitrate accuracy.

Until that exists, no credit-g accuracy claim should be promoted in either direction.
