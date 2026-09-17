---
name: v6-cohort-result
description: "V-6 atomic cohort CONFIRMED at c67687f — entitlement consumed, and development scores did not predict confirmation"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

**V-6 CONFIRMED 2026-08-13, commit `c67687f`, cohort digest `ca017e1f…`.**
Owner authorized the event and accepted the §10 ordering amendment. One event,
both studies, released together. Terminal partitions untouched. **Entitlement is
CONSUMED and is not resettable** — a second cohort is refused, verified after the
fact.

| v6_cls (baseline 0.5000, accept ≥ baseline+0.10) | | v6_reg (baseline 23.1753, accept ≤ baseline×0.92) | |
|---|---|---|---|
| C_agent_team | **0.6240** ACCEPT | D_external_automl | **12.8645** ACCEPT |
| A_deterministic | 0.6168 ACCEPT | C_agent_team | 12.8903 ACCEPT |
| D_external_automl | 0.6074 ACCEPT | B_single_agent | 12.9562 ACCEPT |
| B_single_agent | 0.5907 **deny** | A_deterministic | 15.3222 ACCEPT |

## The finding that generalises

**Development did not predict confirmation.** On v6_reg, `A_deterministic` went
from 12.5727 (3rd) to 15.3222 (last, by a wide margin) while `B_single_agent`
improved from 14.0123 to 12.9562. On v6_cls, arm D rose from 0.5647 — which
**would have been denied** on development evidence — to 0.6074, an accept.

Out-of-fold SEARCH scores and out-of-time / out-of-group CONFIRMATION scores
measure different things. This cohort is direct evidence of how far apart they
can be. **Any future reading that treats a development score as a forecast of
confirmation is contradicted by this result.**

## What V-6 does NOT establish

- **V6-REG yields no ranking evidence.** Its criterion accepted all four arms,
  exactly as its frozen `discrimination_note` predicted *before* the event. It
  separates a finalist from a degenerate predictor, not the arms from each other.
- Arm C accepts on both and leads on classification, but **one classification
  study is thin evidence** for "the six-role team is better".
- Per §7 and §9: no production-readiness claim, no agent-authority claim, and
  **no claim at all about the incumbent V5 pipeline** — Arm D is an external
  AutoML baseline, so no arm represents the incumbent.

## Open defect

**Arm D is not bit-reproducible.** Its development score moved between two freeze
runs (12.3906 → 12.3989) despite a fixed seed, because FLAML's `time_budget`
makes it wall-clock dependent. A frozen finalist whose recorded score varies
run-to-run is not fully frozen. It did not affect the verdict — confirmation
refits from the candidate id, never from a stored score — but it is a real gap.

Also fixed en route: finalists now record `chosen_candidate`, because `planning`
carries what an arm *considered*, not what it *chose*, and `fitted_model_digest`
commits to the winner without being invertible. Without it a frozen finalist
could not be refit at confirmation time.

See [[v6-freeze]], [[v6-arm-capability]], [[v6-custody-policy-unbound]].
Next: V-7, then V-8 (the authority boundary, still open).
