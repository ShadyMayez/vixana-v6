# Descriptive figures for the paper: rules fixed before computing (2026-11-20)

This is the reviewer's ruling of 2026-11-20 (items 4 and 5), written down and committed **before** any rank or
normalised score below is computed. Both figures are **post hoc and descriptive**. They are not part of any
registered beat rule and change no registered result. They are presentations of existing records only: v2's 300 s
cells, the v2_budget 60 s cells and the v2_budget 1 h cells. Scores come from each cell's `receipt.json`
(`independent_score.value`), walls from `resources.wall_seconds`, and verdicts from `cell_env`.

## Figure A: average rank (critical-difference style)

- **Cells:** v2 at 300 s, 30 tables × 3 folds × 8 systems.
- **Rank per task and fold.** The 8 systems are ranked on the fold's score: rank 1 is best, and the metric
  direction comes from the task (ROC AUC higher is better; log loss and MAE lower is better).
  - A failed run, a machine-limited run, or a Vixana run over 1.2 B (the registered time rule) ranks last on that
    fold.
  - Ties, including ties among failures, get the average of the ranks they span.
- **Per task:** the mean of its 3 fold ranks. **Per system:** the mean over the 30 tasks.
- **Second view, failures excluded:** the same, computed only on the tasks where every cell of every system is
  valid, has a score and is within the time rule. The number of such tasks is printed.
- **Drawing:** a critical-difference bar of length q(0.05, k = 8) × sqrt(k(k + 1) / (6N)), with q = 3.031 (Demšar
  2006), is drawn as a **plotting convention only**. No Friedman or Nemenyi p-value is reported or claimed.
- **Caption must say:** "post hoc, descriptive; not part of the registered beat rule; does not change any registered
  result".

## Figure B: score against wall time

- **Normalised score per task.** Within a panel, each task's runs are scaled to [0, 1] over **all runs in that panel**
  (every system and budget in it): 1 is the best fold-mean score, 0 the worst. The metric direction comes from the
  task.
  - A failed or machine-limited run counts as the panel's worst value (0) on that fold before the fold mean is taken.
  - Completed runs keep their real score, including Vixana runs over 1.2 B. Their wall time is on the x-axis, so
    the overrun is shown, not hidden.
- **Panel (a):** 30 tables, 3 folds, 8 systems, at 60 s and 300 s. One point per system and budget:
  - x is the median wall over its 90 runs (log scale);
  - y is the mean normalised score over the 30 tables.

  A system's 60 s and 300 s points may be joined, because they come from the same tables.
- **Panel (b):** 10 tables, fold 0, 5 systems (G-final, V5.7.1, AutoGluon best, AutoGluon extreme, MLJAR), at 300 s
  (the v2 fold-0 cells of these tables) and 1 h. The same definitions apply within this panel.
- **Panels (a) and (b) are separate and never joined by a line.** They are labelled "different table sets".
- **No significance claim**, and no budget other than 60 s, 300 s and 1 h.

## Order

This file is committed first. Then the script `docs/research/analysis/v2_descriptive_figures.py` computes both
figures, and its output JSON goes to the reviewer for an independent recompute before either figure enters the paper.

## Note, 2026-11-20: panel (b) withdrawn

Panel (b) was withdrawn on 2026-11-20, after the owner read the draft and before review (reviewer ruling, option 1).
The reason: min-max scaling over 10 tables and 5 systems cannot be read correctly, because a few large gaps decide the
levels. For example, V5.7.1 sits at 0.50 and AutoGluon best at 0.43, although their wins and losses are 5/5.

The 1 h result is in the paper's `tab:budget1h`, with wins, losses, ties and the median: the registered measures.
Panel (b)'s numbers stay in `docs/research/analysis/v2_descriptive_figures.json` as `B_b`; the record is not deleted.
No replacement figure is made. Panel (a) is unchanged.
