# V6 / G6 lever 10 (proposal): segment router over Level 1 models

Status: **proposal only**. Owner asked for it to be written up on 2026-12-10. Not registered, not reviewed, not built,
not tested. All numbers marked [proposed] need reviewer sign-off before any cell. No code or run starts while D0 runs.

## Idea

Different Level 1 models may be best on different groups of rows (for example, one for young customers and another for
older ones; the example is illustrative). A router learns a small rule over the original columns and sends each row to
the model, or mix of models, that is best for its group.

## What already exists

- The `l2~lgbxt` and `l2~mlp` stackers read the original columns beside the Level 1 predictions, so they can already
  learn this softly. The router must beat them, not only Level 1.
- Close known families: mixture of experts, model trees, dynamic ensemble selection. This is not a novelty claim; no
  literature check has been made.

## Design

A new candidate `l2~router`, off by default (a switch in `backend/vixana_engine`, no edit to frozen V5.7.1 / G-final).

1. Inputs: the original columns and the stored out-of-fold predictions of the same Level 1 candidates the stackers use.
   No Level 1 model is retrained.
2. Rule: a tree of depth 1 or 2 [proposed: 2], so 2 to 4 groups. Splits are chosen to lower the task metric's per-row
   loss (log loss for classification, squared error for regression), not label purity.
3. Each group gets a mix of Level 1 models chosen by the existing greedy selection on that group's rows.
4. Group weights are shrunk toward the global weights, `w = a*w_group + (1-a)*w_global`, `a = n_group/(n_group + s)`
   [proposed: s = 200].
5. Guards: at least 300 rows per group [proposed]; classification groups need every class present; below that, no split.
6. **Nested scoring:** the splits and group weights are fitted on all folds but one and scored on the held-out fold.
   The router's out-of-fold predictions are these held-out ones. Without this the final selection would reward luck.
7. The router then enters the final selection like any other candidate and gets weight only if it helps.
8. Saved model: the rule, the group weights and every Level 1 model with non-zero weight in any group.

Missing values and unseen categories at prediction time fall back to the global weights.

## Cost

No new Level 1 training. Extra time is the tree search plus greedy selection per group and fold. Extra prediction cost
and model size come from keeping more models; both must be measured and reported.

## Risks

- **Chance splits:** many columns and thresholds make a lucky split likely. Nesting, depth limit and shrinkage reduce
  this; they do not remove it.
- **Small tables:** the row guard means the lever does nothing there.
- **No real segments:** the stackers may already capture everything, so the expected gain may be zero.
- **Selection optimism:** one more candidate competes on the same out-of-fold rows.

## Test (after D0)

1. Offline screen on design tables from saved out-of-fold predictions, if a run's receipts hold them (not checked).
   Compare final selection with and without `l2~router`. A screen decides only whether to build, never a claim.
2. Keep test under the V6 rule for levers: arms router-on and router-off, same time budget, memory cap and seeds, one
   cell at a time. [proposed: keep only if the paired win/loss test over tables is significant, the median change is not
   negative, and no time or memory limit is broken.]
3. Also report: how often the router gets non-zero weight, the group sizes, and any table where it hurts.
4. Any claim needs tables not used above.

## Order

Proposed after levers 8 and 9, which the owner put first on 2026-12-08. The owner decides whether it moves up.
