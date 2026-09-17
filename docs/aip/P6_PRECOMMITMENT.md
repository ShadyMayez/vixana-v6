# P6 pre-commitment — does agent operator selection beat blind sampling?

**Written BEFORE any number exists.** Committed before the run.

## Recon
**Q1** — nothing in `gate-baseline-9.txt` names operator selection or prompts.
**Q2** — π_op does not exist. `selection_policy` (`c7c38b0`) exposes
`build_derived_operator_proposal` / `parse_derived_operator` — the seam π_op plugs into.
`feature_operator_vocabulary` (`adcd2dc`) is the operator space. **No random-operator control
exists; P6 builds one.**

## Subject — verified frame, not metadata
`bank-marketing`, OpenML id **1461** (name match confirmed by query). **Frame LOADED and
verified: 45,211 × 17**, target `Class`, balance **88.3 / 11.7**.

⛔ **EXCLUDED: `V12` (`duration`)** — post-outcome. Call length is known only AFTER the call that
produced the outcome. Excluded on **documented semantics, not on magnitude**.
**Retained, with reasons:** `V16` poutcome (prior campaign's result — known BEFORE this
campaign), `V11` month (temporal, not post-outcome), `V13` campaign (contemporaneous contact
count — standard practice retains).

⛔ An agent proposing operators over a feature set containing `duration` **will find it**, and the
improvement would be real, large, and entirely an artifact — sailing past the floor. **The most
dangerous possible false positive for this package.**

## ⛔ DETECTION FLOOR — the headline, not a caveat

**Floor = 0.0103, and it is INVARIANT TO FOLD COUNT.** For balanced accuracy on imbalanced data
the minority class drives the variance; more folds shrink `1/(k−1)` and shrink minority-per-fold
at exactly the same rate. The binding quantity is **5,290 minority rows**.

> **P6 detects paired effects ≥ 0.015. A null licenses NOTHING about effects below that.**
> If the agent's true advantage is 0.01, P6 will not see it. Stated before the run.

Metric: **balanced accuracy** (imbalance 7.5:1, past `MetricPolicy`'s 1.5 threshold).

## Design
Three arms, **equal EVALUATIONS** (not equal wall-clock — holding wall-clock equal would hand the
random arms more candidates and measure the wrong thing). Wall-clock reported **alongside as a
cost**, never folded in.

1. **agent π_op** — chooses operators from `FeatureOperatorKind` at **temperature 0.4** (the
   measured operating point, `c995224`: dominance on both axes).
2. **random-average** — uniform draws from **the same vocabulary**. If the arms drew from
   different spaces the comparison would measure vocabulary, not choice.
3. **random best-of-N** — same budget, best draw kept. ⛔ **The agent must beat the best blind
   draw, not the average one.** A win over average-random is not a win (V-7b's control structure).

**Rejection reported PER ARM.** If the agent's proposals reject at a different rate than random
ones, that is a real difference affecting both arms' yield; a single pooled rate hides it.
**The prompt is versioned and hashed, with its text in the artifact** — a measured agent result
whose prompt is not recorded is not reproducible even ungated.

**Class: UNGATED.** Real model `qwen3:4b-q4_K_M`, host network, not gate-verifiable, environment
stated inline with every number.

## ⛔ Pre-registered branches — fixed before any number

| outcome | licenses |
|---|---|
| agent beats **both** controls by ≥0.015 | operator choice adds value beyond sampling |
| agent beats **neither** | no detectable advantage **above 0.015**; says nothing below it |
| agent beats **average but NOT best-of-N** | ⛔ **"operator choice adds nothing beyond sampling"** — NOT "the agent helps". The likely branch, and the one with no natural home unless written first |
| differences **below 0.015** | **structurally undetectable — MORE RUNS DO NOT HELP.** Only more minority data, a different metric, or accepting the bound |

## ⛔ SECONDARY DELIVERABLES — pre-registered, NOT consolation

The primary probably returns the bounded null: the plausible band for a second-order choice
effect is 0.005–0.015 and the floor is 0.0103. **These three are registered as DELIVERABLES
before the run, so they cannot be read afterwards as consolation for a disappointing primary.**

> **A pre-registered secondary is a RESULT. A secondary discovered after a null is a STORY.**

They resolve at this n even when the score delta does not:

1. **Rejection rate PER ARM** — if the agent's proposals reject at a materially different rate
   than random ones, that is a real finding about proposal quality, **independent of whether the
   score comparison clears the floor.**
2. **Structural diversity PER ARM** — normalised-AST fingerprints, reported alongside surface
   diversity. An agent that proposes a narrower space than random is a finding; so is the reverse.
3. **Wall-clock cost PER ARM** — reported alongside, **never folded into the comparison**, since
   the arms are equalised on evaluations.

Each carries its own resolution: rate differences need ~0.26 at n=60/arm (two-proportion), so
state what each secondary can and cannot distinguish, with the number.

## Close checks (run at close, not only at recon)
- **Semantic, not procedural:** ⛔ a prompt naming a fixture column is dataset coupling in the
  agent layer — the `0b497bf` defect one layer up. This is the package most likely to introduce
  one, since `age`/`income`/`position` slip in as examples.
- Both recon questions re-run on P6's own subject.


---

# RESULTS — appended AFTER the run, pre-commitment above unaltered

**UNGATED.** `qwen3:4b-q4_K_M`, temperature 0.4, host network, `bank-marketing` id 1461
(45,211x17, `V12`/`duration` excluded), k=20, harness `a200562`, python 3.12.13, sklearn 1.8.0.
Artifact: `docs/aip/p6_result.json`. Not gate-verifiable.

## PRIMARY — the pre-registered branch fired, `post_hoc=false`

    agent-best-of-N minus random-best-of-N : -0.00016
    paired MDE (k=20, n=20)                :  0.00704
    pre-run detection floor                :  0.01052
    decision threshold                     :  0.015
    BRANCH: differences_below_0_015_structurally_undetectable

The resolution gate fired **before** direction, as ruled. Mean-vs-mean also below floor.

## ⛔ THE FINDING IS THE SECONDARY

| arm | requested | achieved | invalid instances | rejection rate |
|---|---|---|---|---|
| **agent π_op** | 20 | **17** | **0** | 0.150 |
| random-average | 20 | 5 | 15 | 0.750 |
| random best-of-N | 20 | 2 | 16 | 0.900 |

> **Operator choice adds nothing detectable to the SCORE. It adds almost everything to
> VALIDITY.** The agent's contribution is producing usable proposals at all, not picking better
> ones among usable proposals.

Registered as a deliverable BEFORE the run — surfaced after a null it would have been a story.

## ⛔ DESIGN DEFECT, and it STRENGTHENS the null
"Equal evaluations" held at the PROPOSAL level and collapsed at the CANDIDATE level: the agent
got **17** scored candidates, random best-of-N got **2**. The primary compared best-of-17
against best-of-2 — **in the agent's favour** — and still returned −0.00016.
⛔ **Nobody should later read that imbalance as an excuse.** → `P6-EQUAL-BUDGET-COLLAPSE-001`.

## Wall-clock — cost, never folded in
agent **4,330s** vs random **36s** / **15s** — 120–290×. The agent's one measurable advantage
costs two orders of magnitude. That trade is the honest headline for whether to run π_op.

## Diversity per arm (descriptive at achieved n)
structural/surface: agent 4/4, random-average 3/5, random best-of-N 1/2.
