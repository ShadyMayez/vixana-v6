# P6 resolution screening — which datasets can resolve a 0.01 effect?

⛔ **THESE FLOORS ARE LOWER BOUNDS. EVERY NUMBER IN THE FLOOR COLUMN IS OPTIMISTIC.**
They assume `sd ≈ 0.5/√(n/k)`, the binomial ideal for balanced accuracy. Real per-fold sd on a
modelled task runs **higher**, so the true floor is worse than shown. Margin is what survives a
worse-than-ideal sd.

⛔ **Row counts are OpenML METADATA — a claim about the dataset, not about a frame anyone has
measured.** This project has already had seven datasets where declared identity and loaded
frame disagreed. **This is a SCREENING instrument.** Whichever dataset it selects gets its
frame verified before P6 runs on it.

## Why a floor exists at all

Nadeau-Bengio's correction is `1/n + 1/(k−1)`. As repetitions → ∞ it converges to `1/(k−1)`,
which depends **only on fold count**. So:

> **More repetitions cannot lower the detection floor. Only more folds can.**

`floor = z·sd·√(1/(k−1))`, with `k` capped by keeping ≥30 rows per fold.

## The cohort (10 identity-holding datasets of 19)

| dataset | n_rows | best k | floor (optimistic) | resolves 0.01? |
|---|---|---|---|---|
| **bank-marketing** | **45,211** | any | **0.0103** ⛔ CORRECTED | **MARGINAL** — see below |
| phishing-websites | 11,055 | 100 | 0.0134 | no — marginal even at best case |
| wilt | 4,839 | 100 | 0.0202 | no |
| kr-vs-kp | 3,196 | 100 | 0.0249 | no |
| kc1 | 2,109 | 70 | 0.0307 | no |
| steel-plates-fault | 1,941 | 64 | 0.0320 | no |
| car | 1,728 | 57 | 0.0340 | no |
| cmc | 1,473 | 49 | 0.0369 | no |
| credit-g | 1,000 | 33 | 0.0450 | no |
| blood-transfusion | 748 | 24 | 0.0523 | no |

**Resolving 0.01: ZERO of 10.** `bank-marketing` is MARGINAL, not resolving.

## ⛔ CORRECTION — the caveat fired on the one row that mattered

The header says *"every number in the floor column is optimistic."* It applied hardest to the
single YES. My floor used `sd ≈ 0.5/√(n/k)` — the **p=0.5** binomial ideal. `bank-marketing` is
**88.3 / 11.7**, and for BALANCED accuracy the **minority class drives the variance**:

| k | minority/fold | sd(bal-acc) | floor |
|---|---|---|---|
| 20 | 264 | 0.0164 | 0.0105 |
| 50 | 106 | 0.0259 | 0.0104 |
| 100 | 53 | 0.0366 | 0.0103 |
| 200 | 26 | 0.0517 | 0.0103 |

⛔ **THE FLOOR IS INVARIANT TO k.** More folds shrink `1/(k−1)` and shrink minority-per-fold at
**exactly the same rate**; the two cancel. **The binding quantity is the 5,290 minority rows, and
no partitioning of them changes it.**

**Corrected floor: 0.0103**, not 0.0066 — *just above* the 0.01 target. Owner-ruled: **P6's
target moves to ≥0.015.** A target one thousandth above the floor is uninterpretable either way,
and the floor itself rests on a variance model that has already been wrong once here, optimistically.

**The other nine rows stay rejected** — imbalance correction only moves floors UP, and they were
rejected at 0.02–0.05.

## What this licenses

**P6 MOVES, it does not die.** The question — does agent operator selection beat blind sampling
— is answerable, on `bank-marketing`, and nowhere else in this cohort. **The cohort is the
binding constraint, not the design.**

⛔ **`blood-transfusion`'s floor is 0.0523** — 748 rows support only 24 folds at 30 rows each,
so it is hopeless by nearly DOUBLE the margin the conventional k=5 figure (0.028) implied. Any
future instinct to "just test it on blood-transfusion because it's small and fast" now has a
number attached. (The operating-point work at `c995224` still stands: it measured PROPOSAL
BEHAVIOUR, not dataset behaviour, and loaded no dataset at all.)

## Retroactive consequence for the accuracy program

Its only surviving finding was **+0.0381** against a k=5 floor of **0.028**. That is not a
coincidence — at k=5, +0.0381 is close to the smallest effect that COULD have survived.
**Everything smaller was structurally undetectable, not absent.** Nulls in that program are not
evidence of absence below ~0.028 and must be worded as *"no effect above the detection floor."*
