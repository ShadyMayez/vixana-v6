# Criterion amendment — bound `q` directly

**Owner-ruled 2026-08-14, after the V-9b result.** Option 2 of three.

## The finding this records, against the RULING not the proposal

> **The blind-best-of-N criterion asks the right question in the right units, and is more
> sample-hungry than the two proxies it retired.**

Raising a fraction-of-a-percent rate to the 40th power **amplifies** uncertainty rather than
shrinking it. At V-9b's observed rates, 150 samples put `P(best-of-40)` inside an interval
0.73 wide against a bar of 0.20 — the verdict was arithmetic.

It was proposed by the reviewer and adopted by the owner, and **neither checked whether it
could be measured at reachable `n` before it was bound to a branch action.** That is precisely
what a pre-registration exists to catch. Recorded against the ruling.

## The amendment

**Admissibility keys on `q`** — the compositional pair win-rate — **with its own interval.**
`P(best-of-N)` is retained as the *interpretation* and stays in all reporting, because it is
what the number means. It is no longer the quantity a threshold is applied to.

> ⛔ **THIS IS A PROXY AGAIN, AND IT IS LABELLED ONE.** The retirement of the previous two
> proxies was justified by preferring the directly-meaningful quantity. That preference was
> correct and is being traded away deliberately for estimability, not quietly reversed.

### The threshold is derived from structure, not chosen after the fact

⛔ **`v6_cls`'s observed `q = 0.0067` was already known when this was written, so the threshold
must not be selected by looking at it.** It is derived from two quantities committed at
`892d467`, *before* any pair was sampled — the budget `N = 40` and the headroom bar `0.20`:

```
  q_max = 1 - (1 - 0.20)^(1/40) = 0.005563
```

This is **the same commitment re-expressed in an estimable coordinate**, not a new number. Any
`q` at or below it satisfies the original `P(best-of-40) ≤ 0.20` exactly.

> **`q_max = 0.00556`, fixed 2026-08-14.**

## What it costs, stated up front this time

Deciding admissibility against a threshold this small still needs samples — the amendment buys
a factor, not a free pass. Best case (**zero** wins observed):

| n | q 95% CI at 0 wins | verdict |
|---|---|---|
| 150 | [0, 0.02497] | undetermined |
| 300 | [0, 0.01264] | undetermined |
| 500 | [0, 0.00762] | undetermined |
| 680 | [0, 0.00562] | undetermined |
| **700** | **[0, 0.00546]** | **ADMISSIBLE** |

**~700 pairs (~5 hours)** to declare a study admissible, and only if the result is clean. That
is against ~30 hours under the retired criterion — a 6× reduction, not an elimination. **If
wins appear, the required `n` rises.**

## Applying it to what already exists — letting `v6_cls` fall where it falls

| study | k/n | q | 95% CI | vs `q_max = 0.00556` |
|---|---|---|---|---|
| v6_cls | 1/150 | 0.00667 | [0.00118, 0.03679] | point estimate ABOVE; interval STRADDLES — **undetermined** |
| v6_reg | 0/150 | 0.00000 | [0.00000, 0.02497] | interval upper ABOVE — **undetermined by this criterion** |

Both remain undetermined at `n = 150`. The amendment did not rescue the existing data; it made
the cost of resolving it computable and much smaller.

⛔ **`v6_reg` is still decisively out, and NOT by this criterion.** Branch 3's trigger was
`q = 0` observed exactly — structural, requiring no comparison to a contested threshold. It
survives the criterion's defect untouched.

## Three things kept from the V-9b run

**1. A branch whose trigger is structural survives a defect in the criterion.** `v6_reg` is
clean because branch 3 fired on `q = 0` — an observation, not a comparison. **Design property
to reuse: where possible, write at least one branch whose trigger does not depend on the
contested number.**

**2. Not enacting the unsupported branch was correct.** Sourcing a third study on a 0.235 point
estimate inside a 0.73-wide interval would have been acting on arithmetic. **Holding the
discipline when it blocks the action you want is worth more than holding it when it permits
one.**

**3. The §4 concentration check is REQUEUED, not reported.** "Largest share 1.00" at a single
winner is true by construction and carries no information. It was a good check that needs a
winner count it did not get; it is not a null result and must not be cited as one.

## The single `v6_cls` winner — hypothesis-consistent OBSERVATION, not evidence

```
  Δ=+0.00608 σ=0.00283
  identity | Position_Type != 'other_special' & Sprint_40yd >= 4.43 | balanced_accuracy
```

Exclude special-teams-adjacent players, then the fastest sprinters. Both components verified
individually non-winning before the pair was drawn, so it is a genuine conjunction — and it is
**exactly the shape the compositional hypothesis predicts**.

⛔ **It is also one draw in 150.** Recorded as a hypothesis-consistent observation. It is not
evidence, it does not support a branch, and it must not be cited as the compositional
hypothesis having found support.
