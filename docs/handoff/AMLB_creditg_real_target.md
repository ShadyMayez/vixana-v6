# The real credit-g target, traced to source

**Source: JMLR 22-0493 (arXiv 2207.12560), "AMLB: an AutoML Benchmark", Table 6, page 37 —
"Results for binary classification (in AUC) on a four hour budget", task id 168757, credit-g.**
Local copy: /home/shady/22-0493.pdf. Values are mean(std) over the paper's resampling.

| framework (4h budget) | credit-g AUC |
|---|---|
| **TunedRandomForest** | **0.802 (0.034)** |
| **RandomForest** | **0.801 (0.038)** |
| lightautoml | 0.797 (0.043) |
| AutoGluon(B) | 0.796 (0.041) |
| autosklearn2 | 0.796 (0.041) |
| GAMA(B) | 0.794 (0.033) |
| flaml | 0.788 (0.039) |
| AutoGluon(HQ) | 0.788 (0.044) |
| TPOT | 0.787 (0.034) |
| H2OAutoML | 0.779 (0.048) |
| autosklearn | 0.778 (0.030) |
| AutoGluon(HQIL) | 0.763 (0.053) |
| constantpredictor | 0.500 (0.000) |

## What this settles

**A plain RandomForest beats all nine AutoML frameworks on credit-g in the benchmark's own paper.**
"0.78-0.80" was never a bar to clear — it is the band the AutoML frameworks land in, and the
RandomForest baseline sits above it.

This independently corroborates the measurement taken here: untuned
`RandomForestClassifier(n_estimators=300)` scored **0.8091** mean across seeds 42-46, within noise
of AMLB's 0.801(0.038). Two independent measurements, same conclusion.

Note also the published spread: 0.030-0.053 std across frameworks. Vixana's 0.0475 is inside that
range, so its instability is not exotic for this dataset — but the RandomForest arm measured here
(sd 0.0173) is tighter than any of them, which is what made the 5/5 loss visible.

## Consequence

Any goal phrased as "break 0.80 on credit-g" is asking an AutoML system to beat every framework in
AMLB on a task where the paper's own tree baseline already wins. That is not a good primary target.

Recommended: pick datasets from the suite where AutoML frameworks demonstrably beat the
RandomForest baseline, and carry the primary claim there. credit-g should be demoted to a
plumbing/regression check — it is small, noisy, near its ceiling, and adversarial to the very
class of system being built.
