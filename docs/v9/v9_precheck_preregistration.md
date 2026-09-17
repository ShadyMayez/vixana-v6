# V-9 — framing grammar capability pre-check

**Committed BEFORE the grammar is sampled.** Owner-ruled 2026-08-13.

## Why the pre-check exists

The framing experiment's null is only interpretable if the grammar can express something
that wins. Established by **search over the grammar, not by the agent**:

> **grammar capable ⇒ a null indicts the agent.**
> **grammar not capable ⇒ the experiment has no subject and does not run.**

This converts a structural confound into a pre-condition.

## Committed thresholds — OWNER, before any number is visible

Let `w` be the fraction of sampled framings that beat the default framing by more than
their own dispersion across seeds.

| `w` | ruling |
|---|---|
| **> 20%** | grammar TOO EASY. **Redesign, do not run.** A random draw winning one time in five makes the agent's win uninformative — luck measured against luck. |
| **< 2%** | grammar TOO HARD, or the default is near-optimal. **Do not run.** A null indicts nothing and a win is one lucky draw. |
| **2% – 20%** | **RUN.** The agent's task is real and a result either way carries information. |

> ⛔ **These numbers are somewhat arbitrary, which is exactly why they are committed before
> the measurement rather than chosen after it. If the observed fraction lands near a
> boundary, that is a FINDING TO REPORT, not a licence to nudge the boundary.**

## What the pre-check produces

A **distribution, not an existence proof**. Two numbers matter:

1. **is the grammar capable** — does any framing beat default beyond dispersion?
2. **how hard is the task** — what fraction do? This calibrates the agent's job and sets
   the random control's difficulty for free.

## The grammar

A framing is a triple; all three are parsed and validated, none is executed.

| component | vocabulary (closed) | open dimension |
|---|---|---|
| target transform | `identity`, `log1p`, `winsorize(p)`, `binarize_at(t)`, `rank` | `p`, `t` continuous |
| subpopulation restriction | conjunction of ≤2 predicates `col op value` | column, operator, threshold |
| metric | the legal set for the resulting task type | — |

The vocabulary is closed; **the parameterisation is not.** `winsorize(0.02)` and
`winsorize(0.15)` are different framings, and a restriction predicate is constructed rather
than selected.

## ⛔ The cross-type guard

`binarize_at(t)` on a regression target changes the task type, which changes the legal
metric set. A framing that silently converts a regression study to classification and then
reports a better-looking number is the most likely way this experiment fools itself.

> **A task-type change is LEGAL and must be DECLARED, and is scored ONLY against metrics
> legal for the NEW type. An attempted cross-type comparison RAISES — it is an error, not a
> filtered case.** Such framings are recorded as `INCOMPARABLE_TASK_TYPE_CHANGE` and counted
> in the report; they are never silently dropped, and never enter the win-rate.

## The experiment this gates (design fixed now, built only if `w` permits)

Three arms at **equal evaluation budget** — same number of framing evaluations, different
allocation policy:

| arm | policy |
|---|---|
| `agent_loop` | bounded propose → evaluate → revise, spending its budget adaptively |
| `random_best_of_n` | blind sampling, **best** of N at the same budget |
| `random_single` | one blind draw, for reference only |

⛔ **The claim under test is: does adaptive allocation over the framing space beat blind
sampling at equal budget?** The agent must beat the **best** framing blind sampling found
with the same number of evaluations, not the average one. That is the arm that nearly killed
the V-7b regression result, and it is the one that makes a win credible.

⛔ **One-shot proposal was rejected as the wrong task shape.** If the agent constructs a
framing with no feedback and loses, "bad at framing" and "framing without a loop is not a
task" are inseparable, and an experiment that cannot distinguish its own two explanations is
not an experiment.

---

# RESULT — 2026-08-13. Neither study runs, and the pre-check found a defect in this design.

| study | comparable | wins | **w** | ruling |
|---|---|---|---|---|
| v6_cls | 40 | 0 | **0.000** | `GRAMMAR_TOO_HARD_DO_NOT_RUN` |
| v6_reg | 40 | 15 | **0.375** | `GRAMMAR_TOO_EASY_REDESIGN` |

Both fall **outside** the committed band, in **opposite directions**. Neither is near a
boundary, so no boundary judgement is required — and per the pre-registration, **the
framing experiment does not run.**

## ⛔ The regression number is an ARTIFACT, not a measurement of the grammar

14 of the 15 regression wins are `winsorize`, with deltas up to **+6.77 RMSE against a
12.56 baseline** — a 54% "improvement".

```
raw target        sd = 21.54   range [-87.6, 344.0]
winsorize(0.186)  sd = 12.94   range [ 59.4,  93.9]    variance compressed 40%
```

**RMSE is measured against the target itself, so compressing the target's variance lowers
RMSE mechanically.** The win is a smaller ruler, not a better model. `rank` fails for the
mirror-image reason: it inflates the target's scale, so its RMSE loses trivially.

**So `w = 0.375` measures an unguarded scale change, not the grammar's capability.** The
true regression win-rate is **unknown**.

## The defect this exposes, and where it sits

`assert_comparable` guards **task-type** changes and is blind to **scale** changes within a
task type. That is the same category error one level subtler than the cross-type guard —
and it was reachable *around* the guard, because the guard checks the *declared* type while
this corrupts the *measured quantity*.

> **A target transform changes what is being measured. Two RMSEs computed against different
> targets are not two scores of one quantity.**

## The classification result may be real

`w = 0.000` is not obviously an artifact. On a fixed binary target the grammar has almost no
expressive room: `binarize_at` on an already-binary target is `identity`, `winsorize` is
`identity`, and a restriction can only remove rows. The best delta was `+0.0063` against
`σ=0.0104` — inside noise. Classification framing may genuinely be a near-empty space **under
this grammar**.

## Proposed redesign — OWNER DECISION, not taken here

Treat a target transform as a **training-time device, evaluated on the original scale**:
fit on the transformed target, invert the prediction, and score against the **untransformed**
target every time. That is how a practitioner actually uses a log-transform, it makes every
framing comparable by construction, and it makes `winsorize` a real question — clip during
training and it may or may not help on the true target — rather than a free win.

It requires every transform to be invertible (`log1p`→`expm1`, `rank`→drop, `winsorize`→
identity on the prediction, `binarize_at`→remains a genuine task-type change and stays under
the existing guard).

⛔ **The pre-check must then be re-run before the agent arm is designed.** The band ruling
stands on the numbers this design produced, and this design has been shown to be measuring
the wrong thing on one of two studies.

---

# The win-rate band does not capture whether the winning set is EASY TO HIT

Measured after the v2 pre-check returned `RUN`/`RUN`, because the regression grammar
looked like a single continuous knob and that suspicion was cheap to test.

## The v6_reg response surface is smooth, unimodal, and wide

`winsorize(p)` swept on a 12-point grid, 5 seeds each, default RMSE 12.5621:

```
     p      mean rmse    Δ vs default     σ     win?
  0.005      12.2312        +0.3308    0.0527   WIN
  0.010      12.2096        +0.3525    0.0542   WIN   <- optimum
  0.015      12.2207        +0.3413    0.0503   WIN
  0.020      12.2350        +0.3271    0.0425   WIN
  0.030      12.2592        +0.3028    0.0400   WIN
  0.050      12.3750        +0.1871    0.0356   WIN
  0.070      12.5564        +0.0056    0.0361    -
  0.100      12.8552        -0.2932    0.0358    -
  0.150      13.5362        -0.9742    0.0395    -
  0.200      14.2997        -1.7377    0.0415    -
  0.300      16.2936        -3.7315    0.0368    -
  0.400      18.6795        -6.1174    0.0519    -
```

**Six of twelve grid points win, in one contiguous interval.** A crude 1-D sweep — the
least intelligent search available — finds the optimum. There is no structure here for an
agent to be clever about.

## What that does to the planned comparison

The sampler draws `p ~ uniform(0.01, 0.2)`, and one transform in four is `winsorize`, so:

```
  P(a blind draw wins)            0.053
  best-of-10  random finds a winner   0.418
  best-of-20  random finds a winner   0.661
  best-of-40  random finds a winner   0.885
```

At the budgets the agent arm would use, **blind sampling already finds a winner most of the
time.** The agent's headroom over `random_best_of_n` is small and shrinking in N, and any win
it does record is 1-D numerical optimisation on a smooth curve — not a claim about what the
data means.

## ⛔ The defect this exposes in the pre-check itself

The committed band measures **how often** a blind draw wins. It does not measure **how the
winning set is shaped**. A grammar can pass the band while being trivially searchable, and
`v6_reg` at `w=0.175` is exactly that case: inside the band, and useless as a test of
deliberation.

> **A win-rate says how rare a win is. It says nothing about whether finding one requires
> anything the experiment is trying to measure.**

The band is **not** amended — it was committed and it did its job on the question it asks.
This is an additional pre-condition that the pre-registration lacked, recorded here rather
than applied retroactively:

> **PROPOSED, REQUIRES OWNER RULING — a study is admissible for the framing experiment only
> if its winning set is not reachable by a coarse 1-D sweep of a single parameter.**

## Consequence

**`v6_reg` should not carry the framing claim**, whatever its win-rate. That leaves `v6_cls`,
whose two winners were both `identity` plus a subpopulation restriction — a discrete choice
about which rows belong to the problem, which is the shape the agent hypothesis is actually
about. It is also the thinner study, and a one-study result carries the ceiling already
recorded: it would license *"framing helps on this classification study"*, never *"framing
helps"*.

---

# `v6_cls` searchability check — and the grammar has no admissible study

A coarse, deterministic, unintelligent enumeration: every `!=` restriction over the three
low-cardinality categorical columns (`Player_Type`, `Position_Type`, `Position` — 27 values)
plus `>=` at three quantiles on four numeric columns. 40 candidates, 39 legal, 5 seeds each.
Default balanced accuracy 0.6424.

```
  tested 39, wins 3  -> coarse-sweep win rate 0.077
     Δ=+0.0053 σ=0.0021   identity | Position != 'DE'
     Δ=+0.0041 σ=0.0039   identity | Player_Type != 'special_teams'
     Δ=+0.0029 σ=0.0018   identity | Position != 'SS'
```

**The enumeration found winners, including one of the two the random sampler found.**

## Saturation, on consistent denominators

Both rates below are over COMPARABLE draws only, which is the denominator the band uses.

| | blind win rate | best-of-10 | best-of-20 | best-of-40 |
|---|---|---|---|---|
| v6_reg | 0.175 | 0.854 | 0.979 | 1.000 |
| v6_cls | 0.050 | 0.401 | 0.642 | 0.871 |

`v6_cls` is less saturated than `v6_reg` — but at the budgets the agent arm would use, blind
sampling still finds a winner most of the time.

## The precise reason `v6_cls` fails, which is NOT the literal wording of the pre-condition

The committed pre-condition says *"not reachable by a coarse 1-D sweep of a single
parameter"*. `v6_cls` has no continuous parameter to sweep, so it passes that sentence
literally. It fails the thing the sentence was written to protect:

> The full restriction space is NOT enumerable — `School` alone has 200 values and the
> numeric thresholds are continuous. **But the winners live entirely in the small, cheap,
> fully enumerable part of it.** Twenty-seven categorical values contain every winner the
> coarse sweep found and one of the two the random sampler found. There is nothing to be
> clever about: you try all twenty-seven.

⛔ **REPORTED AS A WORDING GAP, NOT SILENTLY GENERALISED.** Reading the pre-condition's
intent rather than its text is exactly the move that lets a failing study be argued through —
and it would have been argued through in the direction that gave a runnable experiment, which
is what makes not doing it worth recording.

> **ADOPTED (owner, 2026-08-14) — a study is inadmissible if its winning set is contained in
> a subspace small enough to enumerate exhaustively, whether that subspace is a 1-D continuum
> or a discrete set.**

## Consequence — the finding is about the GRAMMAR

Under either reading, no study in this cohort is admissible:

| study | disqualifier |
|---|---|
| v6_reg | 6/12 points on a smooth unimodal 1-D curve; best-of-20 blind wins 97.9% |
| v6_cls | every winner inside 27 enumerable categorical values; best-of-40 blind wins 87.1% |

**This grammar cannot host the framing experiment.** Not because it is incapable — both
studies contain genuine winners that beat their default beyond dispersion — but because its
winners are cheap to find, and an agent cannot demonstrate anything by finding them.

That is a finding about the grammar's shape, established before any agent was built, at the
cost of two sweeps. The framing hypothesis remains untested.

## What a hostable grammar would need

Stated as a design constraint for a third study rather than a solution:

- a winning set that is **sparse in a space too large to enumerate**, so that finding one
  requires prior knowledge about what the columns MEAN rather than exhaustive trial;
- and therefore, probably, **compositional** framings — conjunctions whose parts are
  individually unremarkable and jointly meaningful — since any single-axis winner is by
  construction findable by sweeping that axis.
