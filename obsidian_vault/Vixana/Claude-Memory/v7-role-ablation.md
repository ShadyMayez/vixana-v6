---
name: v7-role-ablation
description: "V-7 ablation at e1fdbfd — an arbitrary 3-candidate shortlist with zero model calls exactly matches the six-role team; the advantage is search breadth, not deliberation"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

**V-7 LANDED `e1fdbfd`, 7/7.** Eight conditions × two studies × five seeds.
Deltas normalised so **positive always means the full team did better**.

| condition | v6_cls | v6_reg |
|---|---|---|
| full_team | +0.0000±0.0000 | +0.0000±0.0000 |
| drop_framing | +0.0000±0.0000 | +0.0000±0.0000 |
| drop_data_split_risk | +0.0000±0.0000 | +0.0000±0.0000 |
| drop_feature_scientist | +0.0000±0.0000 | +0.0000±0.0000 |
| drop_model_experiment_strategist | +0.0126±0.0127 | −0.6473±0.0217 |
| drop_independent_critic | +0.0000±0.0000 | +0.0000±0.0000 |
| consolidated_single_agent | +0.0736±0.0140 | +1.4086±0.0814 |
| **arbitrary_three_shortlist** | **+0.0000±0.0000** | **+0.0000±0.0000** |
| drop_memory_retrieval | MECHANISM_ABSENT | |

## The finding

**An arbitrary shortlist of the first three candidates, chosen with ZERO model
calls, exactly matches the full six-role team on both studies.** The team's real
and large advantage over the consolidated agent (+0.0736 balanced accuracy,
+1.4086 RMSE) comes from evaluating **three candidates instead of one** — from
the *search*, not the *deliberation*. Six generative calls bought nothing over
taking the first three items in a list.

**This re-reads V-6.** Arm C beat arm B there; on this evidence that is a
search-breadth effect, not an agent-team effect. **The V-6 result must not be
cited as evidence for multi-role agents.**

Four of five role drops changed *nothing* — exact zeros, zero dispersion, because
the evaluated shortlist was identical. Under top-three-by-vote over five
candidates, one vote rarely moves the top three. That is a property of the
**aggregation**, not proof the roles are worthless.

## Method points worth reusing

- **The control was missing from the first run.** The exact zeros made a
  competing explanation visible, and the honest response was to add the
  no-deliberation control rather than interpret the zeros. *When several
  conditions produce identical results, suspect the mechanism that maps
  conditions to outcomes, not the conditions.*
- **Five seeds, because V-6 proved fold noise flips conclusions on these very
  studies.** Any delta smaller than its own dispersion is no effect.
- **`drop_memory_retrieval` reports MECHANISM_ABSENT, not 0.0.** Publishing a
  zero for something that was never built reads as "it doesn't help". A
  fabricated null is worse than a missing one.

## Bound on the claim

Three of five candidates are evaluated, so any two shortlists overlap heavily and
best-of-shortlist hides most of the difference. **This shows deliberation buys
nothing HERE, not that it buys nothing.** The decisive follow-up is a candidate
space large enough that choosing three of it is a real decision. Proposal is
`further_study`; no role may be retired on this evidence.

## Third 0-NAME instance this session

W-F first failed on the substring "permanently remove" appearing in the
*limitations* text saying no role may be permanently removed — failing the table
for stating the constraint it enforced. Same shape as Y-F ("reset" in a docstring
promising no reset). **Recommendations are now typed actions from a closed set
that excludes removal.** Prose matching keeps producing this; structure does not.

See [[v6-cohort-result]], [[v6-arm-capability]]. Next: V-8, the authority
boundary (A2/C2b), still open.
