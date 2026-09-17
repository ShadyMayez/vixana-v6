---
name: kernel-package-precommitment
description: "Kernel package pre-commitment — TaskEnvelope + Proposal to spec, deterministic mock brain at the existing seam, §8.1 loop, divergence guard"
metadata:
  node_type: memory
  type: project
---

# Kernel package — pre-commitment (BEFORE implementation, 2026-08-11)

**Tier A. Gate returns** — this is the first package to touch `backend/` in a while, so the 0ar
no-gate lever does **not** apply.

## ⛔ Ceiling, verbatim, and the pressure is highest HERE
> **The typed-proposal boundary is ADVISORY BY CONVENTION, NOT ENFORCED, until process isolation
> lands. A2 and C2b are open: anything in-process can mint authorizations and sign payloads. No
> governance claim about agent authority limits may rest on anything before then.**

**Building `Proposal` with `authority_scope`-adjacent fields makes the SHAPE AVAILABLE AND NOTHING
MORE.** A package that builds the authority-bearing fields is the single most likely place in this
project for that to slip. **No closing claim may say the boundary constrains anything.**

## Scope — four items
1. **`TaskEnvelope` (13 fields) and `Proposal` (15 fields), built to the reconciled §5.1.**
   Not for registry-discharge reasons — **because §8.1's loop is defined in terms of them.** A
   kernel taking something other than a `TaskEnvelope` and emitting something other than a
   `Proposal` is a *different* loop that would need rebasing later. `agent_kernel.py` exists because
   someone built beside the spec on Aug 3.
2. **Deterministic mock brain**, at the **existing injection seam**.
3. **Wire the §8.1 loop.**
4. **Divergence guard** (replaces the dropped rebase).

⛔ **`hardcore_controller` is UNTOUCHED.** Owner withdrew constraint 3: it has **zero production
importers** and `agent_kernel.AgentDecision` has exactly one consumer — `hardcore_controller`
itself. **Nothing is accreting**, so the rebase bought a design decision with no urgency, and both
questions it raised would have been answered inside a wiring order. → **T-049, T-050.**

## The seam already exists — build exactly that, nothing more
`BaseStageAgent.__init__(self, brain: OllamaBrain, ...)` takes the brain **by injection**;
`_reason()` is a thin wrapper over `self.brain.reason(**kwargs)`. **The mock adapter is an object
exposing `.reason`.** No new abstraction, no refactor of the call path.
⛔ **If the mock brain grows a configuration surface or a factory, it has stopped being the smallest
change that satisfies the constraint** and the package has changed shape.

## Determinism — the binding constraint on item 2
Roadmap item 1: mock adapters first **so orchestration is testable without model variability**.
⛔ **If a real model call appears anywhere in this package, the package has changed shape and comes
back to the owner.** Same input twice ⇒ byte-identical output, asserted behaviourally.

## Divergence guard — what the rebase was actually for
`agent_kernel`'s importer set is a **maintained commitment (0k)**, **derived by AST (0ai)**:

| module | imports |
|---|---|
| `backend/brain/v5/hardcore_controller.py` | `AgentDecision`, `EvidenceBundle`, `VerifierResult` |
| `tests/backend/test_agent_kernel.py` | 7 symbols |

**2 modules.** A new importer **fails by name**. An **unresolvable dynamic import fails by name
too** — it may not pass as absence.

> ⚠ **My first derivation said 1 module.** The exclusion filter dropped any path ending
> `agent_kernel.py`, which also matched `test_agent_kernel.py`. Corrected to an exact path
> comparison. **Second time this session a detector's own filter was broader than intended** — the
> vault detector's positional-root bug was the first.

## Partial ⇒ no ticket closes
T-042 (`Proposal`) and T-044 (`TaskEnvelope`) discharge **only when every specified field is
present**, and the conformance registry's own assertion already enforces that. ⛔ **The closing claim
states which entries actually discharged, DERIVED from the registry — never counted by hand.**

## Failure signal — re-derived (0an)
- Gate on `tests/`: failing set **byte-identical** to [[gate-baseline-14.txt]] (`5d439c07`), 0d
  first. **Passed count rises by exactly the number of new tests.**
- Registry entry count **falls from 87 by exactly 28** if both contracts land complete (15 + 13),
  and the conformance attack must still exit 0 with T-D consistent — i.e. those tickets **CLOSED**
  and the fields **present**. If either lands partial, its ticket stays OPEN and the count falls by
  less. **Both outcomes are acceptable; silently closing a ticket on a partial is not.**
- All nine existing instruments unchanged.

## Discrimination
- **Determinism** — by injection: run the mock twice, compare bytes.
- **Divergence guard** — by injection into a synthetic tree containing a new importer; the guard
  must name it. No repo mutation.
- **Loop** — behavioural: a `TaskEnvelope` in, an `AgentDecision` out, with the mock brain.

## Out of scope
`hardcore_controller` (**T-049/T-050**), milestone D, real model adapters, process isolation,
T-018, anything under `docs/v6_governance_wp0/`.

Related: [[agent-layer-divergence-diff]] · [[conformance-registry-precommitment]] · [[process-tiers]]
