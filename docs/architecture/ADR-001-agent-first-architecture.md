# ADR-001 — Agents are the reasoning plane; deterministic services are the authority plane

- **Status:** Accepted
- **Date:** 2026-08-11
- **Supersedes:** the WP0–WP17 sequencing that placed agents at WP11
- **Gate:** R0 (reconcile, do not re-derive)

## Context

The prior roadmap built a complete agent-free spine and introduced agents at WP11. That ordering
encoded a misreading: it treated the governance mechanisms as the product and agents as late,
optional decoration.

Vixana is an agentic system. Agents are the reasoning, hypothesis, diagnosis, critique, research and
coordination brain. Deterministic services are their governed tools, validators, actuators and
authority boundary. An agent-free path survives only as a **control arm, fallback, and
infrastructure test** — not as the primary product path.

## Decision

**Agent-first in reasoning. Deterministic-first in authority.**

- **Agents propose.** Hypotheses, diagnoses, critiques, plans, research, coordination.
- **Deterministic services commit.** Partition custody, confirmation, terminal evaluation, signing,
  state transitions, evidence emission.

Nothing built in WP0–WP3 is discarded. It is retained as the **safety skeleton** the reasoning plane
operates inside. Authority separation is not relaxed by this ADR; it is the reason the ADR can be
accepted at all.

## ⛔ Consequence that must accompany every claim made under this ADR

> **The typed-proposal boundary is advisory by convention, not enforced, until isolation lands.**

Agents enter at the kernel package; process isolation comes much later. **A2** (no caller-identity
gate — agent-context code obtained a valid signature) and **C2b** are open, so anything in-process
can mint authorizations and sign payloads. An agent that calls the signer directly gets a valid
signature, and nothing rejects it for being an agent.

**No governance claim about agent authority limits may rest on anything before isolation lands.**
Owner: WP7 (A2 and C2b must close together).

## Consequences

1. **Mock adapters first.** The agent kernel and prompt registry begin with mock adapters so
   orchestration is testable without model variability. Determinism in the harness is a
   precondition for the existing evidence discipline to keep working.
2. **Evidence retrieval and memory are separated** before the supervisor lands, so reasoning inputs
   are auditable independently of reasoning.
3. **T-018 blocks dataset independence.** Confirmation compares against `target_metric`. No
   generality claim survives while a study on another dataset dies at confirmation for missing an
   accuracy target this project refuses to promise. It closes before Stage 0 goes agentic.
4. **The agent-free path is kept green** as the control arm. If it dies, the comparison that
   justifies the agentic path dies with it.

## ⛔ Conformance moves to the COMMIT gate

The runtime conformance check becomes **more** load-bearing under agent-first, not less: it is the
mechanism keeping spec and runtime honest **while agents churn the runtime**. The thing that was
missing when `BL21-CLAUSE-27` drifted for two packages is exactly the thing about to come under the
most pressure.

> **Every agent-proposed change touching a governed vocabulary, state, or transition MUST pass the
> bidirectional conformance check before commit — not at package close.**

Scope: `RunState`, `LEGAL_TRANSITIONS`, `TERMINAL_STATES`, the `RunStage` vocabulary, and
`invariants.yaml`.

Rationale: agents generate more churn per unit time than a single implementer does. A check that
runs at package close catches drift **after several layers have been built on it** — which is the
observed failure mode, not a hypothetical one. Package-close is the right cadence for the shape
detectors (0y, 0ae); it is the wrong cadence for conformance.

## Alternatives rejected

- **Keep agents at WP11.** Rejected: it defers the product's central mechanism behind infrastructure
  that exists to serve it, and every deterministic decision made meanwhile is made without knowing
  what the reasoning plane needs.
- **Relax authority separation to let agents act directly.** Rejected: the separation is the only
  reason an unverified reasoning plane is safe to introduce at all.
