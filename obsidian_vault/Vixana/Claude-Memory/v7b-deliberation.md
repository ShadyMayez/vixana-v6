---
name: v7b-deliberation
description: V-7b at 2fbe2fb — with a 20-candidate space, deliberation HELPS on regression and does NOT help on classification; the first positive evidence for agent deliberation
metadata:
  type: project
---

**V-7b LANDED `2fbe2fb`.** The follow-up V-7 named, with the decision rule
committed at `390fd71` **before any number was visible**.

Space widened 5 → 20 candidates so a shortlist of three covers **15% instead of
60%** — making *which* three a real decision.

| condition | v6_cls | v6_reg |
|---|---|---|
| full_team | 0.6551 | **11.8435** |
| arbitrary_three_shortlist | 0.6562 | 12.4545 |
| random_three_shortlist | **0.6566** | 12.2994 |
| consolidated_single_agent | 0.6424 | 12.4908 |

| study | verdict | vs arbitrary | vs random |
|---|---|---|---|
| v6_cls | DOES NOT HELP | Δ=−0.0012 σ=0.0027 | Δ=−0.0015 σ=0.0102 |
| v6_reg | **HELPS** | Δ=+0.6110 σ=0.0432 | Δ=+0.4559 σ=0.2877 |

## ⛔ The verdict rests on the THINNER margin

| baseline | Δ | σ | margin |
|---|---|---|---|
| arbitrary_three_shortlist | +0.6110 | 0.0432 | **14.1×** |
| random_three_shortlist | +0.4559 | 0.2877 | **1.58×** |

The rule required beating **both**, so the verdict is carried entirely by the
thinner one — and the thinner one is against the *random* control, the honest
baseline and the one V-7 lacked. Five seeds at 1.6× dispersion is a real result
and a thin one.

**Report it as:** *deliberation helps on regression, with the margin over the
random control at roughly 1.6× its dispersion over five seeds.*
**Never as:** *helps, Δ=+0.61.*

## ⛔ Scope the positive result never travels without

V-7b licenses exactly this: **deliberation improves selection within a FIXED
CANDIDATE SET**, on one study of two, thinly. It says nothing about proposing a
feature, a transform, or a different problem framing — the case the architecture
actually rests on. "First positive evidence for deliberation" is the sentence
most likely to be quoted alone; the qualifier must be attached to it.

## Why this matters

**First positive evidence for deliberation in the project** — and it only
appeared once choosing was hard. My pre-registered prediction ("DOES NOT HELP on
at least one study") held on classification and was **contradicted on
regression**. Recording the prediction is what made the contradiction visible
rather than absorbable.

**It does not overturn [[v7-role-ablation]].** V-7's null was correct *for its
space* and said so: with 3 of 5 evaluated, the team was never asked to decide.
The effect appears only when the bound is lifted. That is a documented bound
working, not a result being revised.

**Search breadth still carries most of the benefit.** The consolidated single
agent is worst on both studies. V-7b's addition is that deliberation contributes
*on top of* search — on one study of two.

On classification the team was fractionally **worse** than both arbitrary
baselines. Inside dispersion, so the verdict is "does not help" — but recorded
rather than rounded to zero, because a mechanism costing six generative calls and
returning nothing measurable on half the studies is a real cost/benefit finding.

## Method points

- `random_three_shortlist` was the control V-7 lacked. "First three" is one fixed
  triple; if it happens to hold a strong candidate the comparison flatters it. The
  seeded random draw makes the arbitrary baseline a *distribution* — and its large
  σ on regression (0.2877) is exactly that working.
- The pre-registration required beating **both** baselines. Beating only the fixed
  one would be a coincidence of which triple was fixed.

## Bounds

Two studies, one synthetic. The space is larger but still **closed and
hyperparameter-only** — a role whose value lies in proposing a feature, a
transform, or a different framing still cannot show it here.

See [[v6-cohort-result]], [[v8-authority-boundary]].
