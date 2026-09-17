# V-9b — is there a COMPOSITIONAL winning set in the existing studies?

**Committed BEFORE any pair is sampled.** Owner-ruled 2026-08-14.

## 1. The admissibility criterion is REPLACED, not extended

Both previous criteria are **RETIRED**:

| retired criterion | what it asked |
|---|---|
| win-rate band 2%–20% (`44833bc`) | how RARE is a win? |
| enumerability pre-condition (`02d6b57`) | is the winning set ENUMERABLE? |

Both were approximating one question from different angles — *does blind search already solve
this?* — and each missed a case the other caught. `v6_reg` passed the band and failed
enumerability; `v6_cls` passed enumerability's wording and failed its purpose. Ask the
question directly:

> **ADMISSIBILITY: a study is admissible iff `P(blind best-of-N finds a winner) ≤ 0.20` at the
> agent's committed budget `N`, with the winning set non-empty.**

Stated in the units of the comparison actually being made: it *is* the agent's headroom. At
0.20, the agent has at least 80 points of room for a result in either direction.

### ⛔ What this costs, recorded because it is a real trade

The retired criteria were **cheap and independent of `N`**. This one is **budget-dependent**,
which makes `N` load-bearing: a smaller `N` makes any study look more admissible. Therefore
**`N` is fixed before the measurement and cannot move after it.**

> **`N = 40`, fixed 2026-08-14.** Chosen to match the pre-check's existing sample size so the
> new criterion is directly comparable to numbers already in hand.

Reference failures under this criterion at `N = 40`:

| study | P(blind best-of-40 wins) | admissible? |
|---|---|---|
| v6_reg | 1.000 | no |
| v6_cls | 0.871 | no |

## 2. What is being measured

Whether a **compositional** winning set exists: conjunctions `A ∧ B` that win while **neither
`A` nor `B` wins alone**. Motivated by the structural fact that closed the previous grammar:

> Any single-axis winner is by construction findable by sweeping that axis.

## 3. ⛔ Pairs are drawn ONLY from individually-non-winning predicates

A pair whose first element already wins alone is a **single-axis winner wearing a
conjunction**. Counting it would inflate the pair win-rate with precisely the thing the
compositional constraint exists to exclude, and the measurement would answer a different
question than the one asked.

Procedure: evaluate a pool of single predicates first, discard every predicate that wins
alone, and sample pairs only from the survivors. Cheap because single-predicate results on
both studies already exist.

## 4. ⛔ The winners' DISTRIBUTION is checked, not only their count

Searchability applies one level up. If every winner is some position-group crossed with some
era, a coarse sweep over *that neighbourhood* finds them all and the space is effectively
small again. The report records which column pairs the winners occupy and how concentrated
they are — a low count is not sufficient if it is a low count in one place.

## 5. The three branches, with consequences committed now

Let `q` be the fraction of sampled compositional pairs that win.

| branch | consequence |
|---|---|
| **`q` such that `P(best-of-40) ≤ 0.20`** (roughly `q ≤ 0.005`) | **ADMISSIBLE.** Build the agent arm on the existing, already custody-verified studies. No third study needed. |
| **`q` high enough that `P(best-of-40) > 0.20`** (roughly `q > 0.005`) | Blind search still saturates. **A third study is genuinely required**, designed against the compositional constraint. |
| **`q = 0`, no compositional winners at all** | The compositional hypothesis **has no subject in these studies**. Decisive, and worth two hours to learn. |

⛔ **The clustering check in §4 can override branch 1**: a passing `q` whose winners occupy one
narrow neighbourhood is not admissible, because the neighbourhood is sweepable.

## 6. Prediction, recorded before running

I expect **branch 2 or 3** — compositional winners either absent or too common — because
nothing in these two datasets was constructed to reward conjunctions. Recorded so that a
branch-1 result is visible as a surprise rather than presented as the expected outcome.

---

# RESULT — 2026-08-14

```
  v6_cls   pool 35 non-winning predicates (2 single-axis winners discarded)
           150 pairs, 1 win   q=0.0067   P(best-of-40)=0.235   BRANCH_2
  v6_reg   pool 29 non-winning predicates (0 discarded)
           150 pairs, 0 wins  q=0.0000   P(best-of-40)=0.000   BRANCH_3
```

The prediction recorded at §6 — branch 2 or 3 — held on both studies.

## ⛔ BUT NEITHER BRANCH ASSIGNMENT IS SUPPORTED BY THE DATA

| study | q 95% CI | P(best-of-40) CI | spans the 0.20 bar? |
|---|---|---|---|
| v6_cls | [0.0012, 0.0368] | **[0.046, 0.777]** | YES |
| v6_reg | [0.0000, 0.0250] | **[0.000, 0.636]** | YES |

At one win in 150, the interval on the admissibility quantity spans almost its entire range.
`v6_cls` is assigned BRANCH_2 by a point estimate of 0.235 against a bar of 0.20 — a
difference of 0.035 inside an interval 0.73 wide. **The verdict is arithmetic, not evidence.**

> **The pre-registered branches were written as though `q` would be measured precisely. At the
> rates that actually obtain — a fraction of a percent — 150 samples cannot place `P(best-of-N)`
> against a threshold, because the exponent amplifies the interval rather than shrinking it.**

This is the same defect as the n=40 pre-check straddling its band, one level worse: raising
`q` to a 40th power turns a modest uncertainty in `q` into an almost total uncertainty in the
criterion. **The criterion is more sample-hungry than the one it replaced**, and the
pre-registration did not account for that when it retired the cheaper proxies.

## What IS supported

**`v6_reg`: zero compositional winners in 150 draws.** Branch 3's condition is `q = 0`, which
is observed exactly, and the pre-registration made it decisive in its own direction without
reference to the threshold. **The compositional hypothesis has no subject in `v6_reg`.** That
conclusion stands.

**`v6_cls`: one winner exists**, so the winning set is non-empty:

```
  Δ=+0.00608 σ=0.00283
  identity | Position_Type != 'other_special' & Sprint_40yd >= 4.43 | balanced_accuracy
```

Both components were verified individually non-winning before the pair was drawn, so this is a
genuine compositional winner — and it is interpretable: exclude special-teams-adjacent players,
then exclude the fastest sprinters. Whether that is signal or one draw in 150 cannot be settled
here.

## ⛔ The concentration metric is vacuous at n=1

The report states "winners span 1 column pair, largest share 1.00". With a single winner this
is **true by construction and carries no information**. It must not be read as evidence that
the winners cluster. The §4 distribution check requires a winner count it did not get.

## What this costs, and the honest position

Two studies, 300 pair evaluations, ~3 hours: **`v6_reg` is decisively out; `v6_cls` is
undetermined.** Reaching a supported verdict on `v6_cls` needs roughly 1500–2000 pairs — 10×
the compute, ~30 hours — and would still only decide admissibility, not run the experiment.

⛔ **NO BRANCH CONSEQUENCE IS ENACTED ON `v6_cls`.** The pre-registration binds a branch to an
action; the branch is unsupported, so the action is not taken. Sourcing a third study on the
strength of a 0.235 point estimate would be acting on arithmetic.
