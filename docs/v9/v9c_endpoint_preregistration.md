# V-9c — resolving `v6_cls` admissibility. Endpoints committed BEFORE the run.

**Owner-ruled 2026-08-14, before any V-9c number exists.**

## Criterion

`q_max = 0.005563`, derived structurally at `9cf6e3f` from `N = 40` and the `0.20` bar, both
committed at `892d467` before any pair was sampled.

**ADMISSIBLE** iff the Wilson 95% upper bound on `q` is `≤ q_max`.

## ⛔ Hard stop, committed now

> **`n = 1000`. If admissibility is still undetermined at 1000 pairs, THAT IS THE ANSWER and
> the run stops.**
>
> An experiment whose sample size grows until it resolves is not measuring what it thinks it
> is. The stop is committed before the first pair so that "just a bit more data" is not
> available as a move.

Target `n = 700` (sufficient in the zero-win case); continue to at most 1000 only if wins
appear and the interval has not closed.

## Endpoints — ruled now, not after the number lands

| outcome | consequence |
|---|---|
| **ADMISSIBLE** | Build the agent arm on `v6_cls`. **Single study.** The ceiling is attached from the first line of its pre-registration: a win licenses *"framing helps on this classification study"* and nothing broader. Thinner than V-7b's claim — and still the first evidence in this project touching the agent hypothesis rather than selection within a set someone wrote. |
| **NOT ADMISSIBLE, or UNDETERMINED at n=1000** | **The cohort is closed for framing, reported as a FINDING, not a failure.** Two well-characterised studies, four independent design defects caught before publication, and no admissible subject for the compositional hypothesis. A real result about this data and this grammar, and the honest terminus. |

## ⛔ The pool had to grow, and that is a design necessity not a tweak

V-9b's surviving pool was **35** individually-non-winning predicates. Distinct unordered pairs
from 35 is **595** — fewer than the 700 target and far fewer than the 1000 stop. Sampling
beyond that would draw pairs already drawn, so `n` would count repeats and the interval would
be a lie.

The single-predicate pool is therefore widened from 60 draws to **120**, expected to yield
~70 survivors and ~2400 distinct pairs. Pairs are sampled **without replacement**.

⛔ **COST OF THAT, STATED: the RNG stream diverges after the larger single stage, so most of
V-9b's 150 cached pairs will not recur and are effectively lost.** The single-predicate
evaluations remain cache hits. This is accepted rather than worked around — reusing the old
pairs would mean sampling from a pool too small to reach the committed stop.

## What does NOT change

`q_max`, `N = 40`, the 0.20 bar, and the endpoints above are fixed. `v6_reg` is not re-run: it
is already decisively out via branch 3's structural trigger (`q = 0` observed exactly), which
required no comparison to any threshold and survives the criterion defect untouched.

---

# RESULT — 2026-08-14. NOT ADMISSIBLE. The cohort is closed for framing.

```
  v6_cls   pool 58 non-winning predicates -> 1653 distinct pairs available
           n=700  wins=13  q=0.01857  95% CI [0.01088, 0.03151]
           q_max = 0.005563
           -> NOT_ADMISSIBLE   (the ENTIRE interval lies above the threshold)
```

Interpretation, retained per `9cf6e3f`: **`P(blind best-of-40) = 0.528`.** At the agent's
committed budget, blind sampling finds a compositional winner **more than half the time**.
There is no headroom for an agent to demonstrate anything.

The run exited at 700 rather than 1000 because the interval had **already closed** — the
permitted early exit, taken because the answer was determined, not to chase one.

## ⛔ V-9b's estimate was not a less precise measurement of this quantity — it was a different one

| | pool | n | q |
|---|---|---|---|
| V-9b | 35 predicates | 150 | 0.00667 |
| V-9c | 58 predicates | 700 | 0.01857 |

**~2.8× higher.** The pool had to grow to reach the committed stop, and a different pool
induces a different pair distribution. So V-9b's `1/150` was not merely imprecise; it was
estimating the rate over a *different population of pairs*.

> **Widening a sampling frame to buy statistical power changes the estimand. The larger run is
> not a refinement of the smaller one and the two must not be pooled or read as a trend.**

## §4 concentration check — RUNNABLE at last, and it PASSES

Requeued at V-9b for having only one winner. With 13:

```
  13 winners across 10 distinct column pairs; maximum 2 per pair
```

**The winners are dispersed, not clustered.** Under §4 concentration would have been an
*additional* disqualifier — it is not triggered here. The winning set is genuinely spread
across the space; there are simply far too many of them.

## The ticketed `Id` defect appears directly in these results

2 of 13 winners are keyed partly on the row identifier:

```
  identity | Shuttle >= 4.07 & Id >= 254.227 | balanced_accuracy
  identity | Id >= 254.227 & Position != 'LS' | balanced_accuracy
```

A "compositional framing" partly selecting on a row identifier is not a framing at all. See
`docs/v6/TICKET-id-column-as-feature.md`. Excluding both:

```
  11/700  q=0.01571  CI [0.00880, 0.02792]   still NOT_ADMISSIBLE
```

**The verdict is unchanged either way**, so the defect did not produce it — but it did
contaminate two of the winners, which is the first time that ticket has visibly touched a
result rather than sitting as a theoretical concern.

## Endpoint fires — committed at `4ed61e9` before the number existed

> **The cohort is closed for framing, and it is reported as a FINDING, not a failure.**

Two well-characterised studies. **Five** independent design defects caught before publication
— the scale artifact, declared-vs-materialised task type, declared-vs-measured quantity,
restriction-shrinks-the-evaluated-set, and a criterion that could not be measured at reachable
`n`. No admissible subject for the compositional hypothesis in either study.

The framing hypothesis remains untested. **The honest summary of this project is unchanged:
deliberation improves selection within a closed set, on one study of two, with a thin margin —
and nothing has yet tested whether an agent can propose something the harness did not
contain.**
