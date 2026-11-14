# v2 odds estimate for the owner (written 2026-11-12, before any v2 cell)

Judgement, not a computed result. Inputs are contaminated: the reserve was seen with its loss review, and the v1 S/M/L
margins came from a contended 4-lane regime (about 4× larger than the serial reserve). Wide bands on purpose.

What a pair needs (registration §5, Amendments 3-4): every stratum S, M and L passes (more wins than losses and a positive
median, 10 tasks each, none undecidable), pooled Wilcoxon p < 0.05 on 30 tasks, the Vixana time rule (max ≤ 360 s,
median ≤ 315 s), and for extreme and the four added systems the same rule on the tasks they completed (≥ 8). "All five
systems" needs all six pairs of a line.

| Claim | My odds | Why |
|---|---|---|
| G-final beats AutoGluon best_quality on every stratum, p < 0.05 | 25-40% | Reserve says +0.57% (p 0.008), but 10 tasks per stratum has low power, and the true edge is probably +0.2 to +0.5%. Three strata must all be positive and M and L are mostly regression (MAE), where AutoGluon's stacking led before. |
| G-final beats extreme_quality | 30-45% | Extreme is built for large GPUs and is weaker on a 4 GB card; reserve margin was larger (+0.89%). |
| CPU V5.7.1 beats best_quality | 10-20% | Reserve +0.40% with p 0.11, a tie by the evidence. |
| G-final vs each of FLAML, H2O, LightAutoML, MLJAR (each alone) | 55-80% each | They are usually behind AutoGluon; correlated, so the four together are likelier than the product. |
| **G-final beats all five systems (6 pairs)** | **10-20%** | Bounded by the two AutoGluon pairs, times about 0.6 for the other four, with some correlation. |
| **CPU V5.7.1 beats all five systems** | **4-10%** | Bounded by the best_quality pair. |

Counting rules: ties (difference within 1e-12) count for neither side. A failed run takes the other system's score
worsened by 10% and counts as a failure. A machine-limited or runner-fault task is excluded from that pair whole, and more
than 2 of 10 in a stratum makes it undecidable. Both finals and every comparator are held to the same cell caps (6 GiB in
S and M, 8 GiB in L).

Risks that cut the odds: a Vixana time-rule failure (V5.7.1 ran 355.5 s on a 50k-row table, 4.5 s under the limit); the
finals have no memory guard and the L stratum has tables of 83,943 and 88,588 rows under an 8 GiB cap; OOMPolicy=continue
can leave an OOM cell running to the 1,800 s wall; H2O on Java 25 is outside its documented range.

Most likely honest outcome: G-final ahead of the weaker systems and level with or slightly ahead of AutoGluon, with at
least one stratum or pair not passing, reported as it falls. A failed pair is a result, not a rerun.

Machine: the 9 GiB free-memory gate stops a cell from starting while apps such as Brave hold memory (it did at stage B and twice today). The machine must stay quiet for the run.

Cost: about 720 cells, about 3 days serial with the machine quiet, more if OOM cells run to the wall (up to 1,800 s each).
