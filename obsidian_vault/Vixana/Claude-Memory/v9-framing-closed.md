---
name: v9-framing-closed
description: V-9 closed the cohort for framing at 6017a7c — no admissible subject, five design defects caught pre-publication, and the framing hypothesis remains untested
metadata:
  type: project
---

**V-9 CLOSED 2026-08-14, commit `6017a7c`.** The framing experiment was never built,
and that is the result.

## The verdict

```
v6_cls  n=700  wins=13  q=0.01857  CI [0.01088, 0.03151]  vs q_max=0.005563
        NOT_ADMISSIBLE — the entire interval lies above the threshold
        P(blind best-of-40) = 0.528
```

At the agent's committed budget, **blind sampling finds a compositional winner more
than half the time**. No headroom. `v6_reg` was already out via branch 3's structural
trigger (`q = 0` observed exactly).

## Five design defects, all caught before publication

1. **Scale artifact** — v1 scored each framing against its own transformed target;
   `winsorize` "won" by +6.77 RMSE because it compressed the ruler. Same framing under
   v2: −1.48, a loss. An 8.25 swing from fixing the measurement alone.
2. **Declared vs materialised task type** — `induced_task_type` read the transform's
   *name* before data existed.
3. **Declared vs measured quantity** — `assert_comparable` guarded task type, blind to
   scale.
4. **Restriction shrinks the evaluated set** — an easier subpopulation scores better for
   free. Found while implementing the fix for 1–3, would have shipped.
5. **A criterion that could not be measured** — blind-best-of-N raises `q` to the 40th
   power, *amplifying* uncertainty. Proposed by me, adopted by the owner, and neither
   checked estimability before binding it to a branch action.

Defects 1–4 share one shape: **a check keyed to a declaration or a proxy while the
underlying reality went unchecked.** Three were fixed by *eliminating the gap* rather
than widening the guard — see [[v6-custody-policy-unbound]] for the same move.

## The transferable lessons

- **Widening a sampling frame to buy power changes the estimand.** V-9b's pool of 35
  gave q=0.0067; V-9c's pool of 58 gave q=0.0186, ~2.8× higher. The larger run is *not*
  a refinement of the smaller one and they must not be pooled.
- **Write at least one branch whose trigger doesn't depend on the contested number.**
  Branch 3 fired on `q = 0` — an observation, not a comparison — and survived a criterion
  defect that invalidated everything around it. That was shape, not luck.
- **A win-rate says how rare a win is, not whether finding one requires anything the
  experiment is trying to measure.**
- **Any single-axis winner is by construction findable by sweeping that axis.** Structural,
  not heuristic — it is why a hostable grammar needs winners whose parts are individually
  unremarkable.
- **Holding the discipline when it BLOCKS the action you want is worth more than holding
  it when it permits one.** The unsupported branch consequence was not enacted.

## Where the project actually stands

**Unchanged, and this is the honest summary:** deliberation improves selection within a
closed set, on one study of two, with a thin margin (see [[v7b-deliberation]] — 1.58× its
dispersion against the honest control). **Nothing has yet tested whether an agent can
propose something the harness did not contain.**

Open tickets: `TICKET-id-column-as-feature` (now visibly contaminated 2 of 13 V-9c
winners), `TICKET-arm-d-nondeterminism` (closed via option C at `61c11b4`).

See [[v8-authority-boundary]], [[v6-cohort-result]].
