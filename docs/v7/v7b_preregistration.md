# V-7b — does deliberation beat an arbitrary shortlist when choosing is hard?

**Written and committed BEFORE the expanded space is run.** This document exists so
the decision rule cannot be chosen after the numbers are visible.

## The question V-7 could not answer

V-7 found that an arbitrary three-candidate shortlist, selected with **zero model
calls**, exactly matched the full six-role team on both studies. It also recorded
why that result is bounded:

> Three of five candidates are evaluated, so any two shortlists overlap heavily and
> best-of-shortlist hides most of the difference. This shows deliberation buys
> nothing HERE, not that it buys nothing.

With 3 of 5 chosen, an arbitrary shortlist already contains 60% of the space. The
team was not being asked to make a decision. **V-7b makes choosing hard.**

## Design

| | V-7 | **V-7b** |
|---|---|---|
| candidate space | 5 | **20** |
| shortlist size | 3 | **3** |
| arbitrary shortlist covers | 60% of the space | **15%** |
| seeds | 5 | 5 |
| studies | v6_cls, v6_reg | v6_cls, v6_reg |

⛔ **THE V-6 CANDIDATE SPACE IS NOT MODIFIED.** V-6 is confirmed, its entitlement is
spent, and its eight finalists reference `v6.candidates.1.0.0`. The expanded space is
a NEW version used only here. Retroactively changing the space V-6 ran on would
invalidate a record that cannot be regenerated.

## Conditions

- `full_team` — six roles nominate from 20, deterministic aggregation, best-of-3
- `arbitrary_three_shortlist` — first three of the space, **no model call**
- `consolidated_single_agent` — one call, one pick, no search
- `random_three_shortlist` — three drawn by seeded RNG, **no model call**

⛔ `random_three_shortlist` **is the control that V-7 lacked.** "First three" is a
single fixed shortlist; if it happens to contain a strong candidate, the comparison
flatters it. A seeded random draw varies per seed and makes the arbitrary baseline an
honest distribution rather than one lucky triple.

## The decision rule — COMMITTED NOW

Let `Δ = mean(full_team − arbitrary)` under the metric's direction, normalised so
**positive means the team did better**, over 5 seeds, per study. Let `σ` be the
standard deviation of that per-seed difference.

> **DELIBERATION HELPS** on a study iff `Δ > σ` — the team's advantage exceeds its own
> run-to-run dispersion.
>
> **DELIBERATION DOES NOT HELP** iff `|Δ| ≤ σ`.
>
> **DELIBERATION HURTS** iff `Δ < −σ`.

Compared against **both** arbitrary baselines. The team must beat both to claim the
first; beating only the fixed one is a coincidence of which triple was fixed.

⛔ **NO OTHER OUTCOME COUNTS AS SUPPORT.** Not "the team was ahead on average", not
"the team won on one seed", not "the team led on the study where it happened to
lead". V-6 demonstrated that fold assignment alone flips conclusions on these
studies; anything inside dispersion is noise.

## What this cannot settle

- Two studies, one synthetic. A pilot.
- A larger space makes selection matter more, but the space is still **closed and
  hyperparameter-only**. A role whose value lies in proposing something outside the
  space — a feature, a transform, a different problem framing — still cannot show it.
- A null result bounds the value of *this* deliberation mechanism over *this* space.
  It does not establish that agent deliberation is worthless in general.

## Prediction, recorded before the run

On V-7's evidence I expect **DOES NOT HELP** on at least one study. Recording the
prediction so that a confirmation of it cannot later be presented as a surprise, and
so that a contradiction of it is visible as one.
