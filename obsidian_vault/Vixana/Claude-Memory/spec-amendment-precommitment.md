---
name: spec-amendment-precommitment
description: "Pre-commitment for the agent-contract spec amendment — routing first, count follows; spec text only, no backend/"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# Spec amendment — agent contracts (pre-commitment, written BEFORE implementation, 2026-08-11)

**Tier A.** Touches the controlling document, produces claims. Package 1 of 2; the **conformance
registry is the next package** and is built against the *reconciled document*, not this conversation.

## ⛔ Header the amendment must carry, verbatim
> **The typed-proposal boundary is ADVISORY BY CONVENTION, NOT ENFORCED, until process isolation
> lands. A2 and C2b are open: anything in-process can mint authorizations and sign payloads. No
> governance claim about agent authority limits may rest on anything before then.**
>
> **Routing the critic to the supervisor is a DESIGN that resists agent-mediated verification. It is
> NOT enforcement.** Anything in-process can still construct a `VerifierResult` and hand it to the
> supervisor directly. The routing decision makes the honest shape *available*; **isolation is what
> makes it binding.**
>
> **`context_packet.AgentDecision` being AUTHORITATIVE settles which shape wins. It does NOT make it
> conformant** — it is missing **7 of the spec's 9** fields, including `verifier_results`,
> `evidence_ids`, `proposal_ids_considered` and `reason_code`, making the authoritative contract the
> **second-least conformant of the three**. Reading "authoritative" as "conformant" is the exact
> false impression the divergence diff exists to prevent.

## The sequencing correction that opened the package
The owner's instruction was to reconcile 5-vs-7 first. **The count is downstream of the routing
ruling, not independent of it** — if §8.1 governs, `VerifierResult` is a first-class handoff
artifact and the answer is seven; if §5.1 governed, it would be a field and arguably five. Deciding
the count first would have fixed the wrong variable.

## The four inconsistencies (all derived, none recalled)
1. **§5.1 defines 5 contracts; roadmap line 1056 instructs implementing 7.**
2. **`Observation` and `VerifierResult` have no schema anywhere** — :276, :635, :637 are flow
   mentions only.
3. **§8.2's universal artifact rule is satisfied by NONE of §5.1's schemas.** `TaskEnvelope` 4/5,
   `AgentProfile` 2/5, `EvidenceBundle` 1/5, **`Proposal` 0/5, `AgentDecision` 0/5.**
4. **`VerifierResult` has two routes** — §8.1 `C-->>S` (critic→supervisor) vs §5.1's
   `AgentDecision.verifier_results` (agent→supervisor).

## Owner rulings folded in
- **§8.1 governs.** Rule 0 at the architecture level: if the agent carries its own verification, then
  *"verification passed"* is satisfiable without verification having been adversarial, because the
  agent sits between critic and supervisor and can filter, reorder or summarise. §5.1 described **a
  scientist grading their own experiment**. §5.1's field shape is the defect. ⇒ **count is SEVEN.**
- **`AgentDecision.verifier_results` becomes REFERENCES.** Encoded as **`verifier_result_ids`** so
  the change is structurally checkable rather than a prose qualifier.
- **`Observation.outcome` is an OWNER RULING ADDING A FIELD**, recorded as such with its reasoning:
  a tool that times out still produces an artifact, and without it a failure is indistinguishable
  from a missing observation — `NOT_EXERCISED` reading as fine. Finite enum
  `succeeded | failed | timed_out | refused`, therefore checkable. **Provenance must be visible so
  it never reads as having always been there.**
- **§8.2 binds §5.1 retroactively** — a universal rule that exempts the objects it was written for
  is not a rule. `Proposal` and `AgentDecision` gain the five envelope fields.
- **`AgentProfile` is EXEMPT, explicitly and with its reason** — a role definition, not a handoff
  artifact, so `study`, `stage`, `parent_decision_id` are **category errors on it, not omissions**.
  ⛔ Encoded as a machine-readable key **`envelope_exempt: true`** in its own YAML block, **not as
  prose**: an exemption that must be inferred (e.g. from absence in the sequence diagram) decays.

## Scope — spec text ONLY
`Vixana_Agent_First_Architecture_and_Execution_Master_Plan_2026-08-11.md`.
⛔ **Does not touch `backend/`. Does not touch `tests/`.** The registry that measures production
against this text is the **next** package.
⛔ **May NOT weaken §5.1 toward what exists.** The gap is the finding; closing it by lowering the
spec erases the finding and produces a conformance claim about nothing.

## Failure signal — re-derived (0an)
- The attack goes from **red to green**; no other instrument moves.
- **No gate run.** Only a `.md` file changes, so `pytest tests/` cannot observe it — verified by
  `git status` before the claim is made, not assumed (0ar).
- The **field counts rise**: `Proposal` 11→16, `AgentDecision` 9→14 (5 envelope fields each), plus
  two new contracts. **The registry's entry count therefore moves, which is why it is a separate
  package built afterwards.**

## Discrimination
By **injection** (0ap option 3): the attack parses a **synthetic markdown fragment** carrying the
old shape (5 contracts, `verifier_results`, no envelope fields) and must report it red, and the
reconciled shape green. **No repo byte mutated.**

## Stated limit (0-NAME)
This attack reads a **markdown document**, so it cannot be fully AST-structural. It parses the YAML
blocks and asserts on **extracted keys**, never on raw document substrings — a key is a parsed
datum, a mention in prose is not. Where a claim can only be prose (the exemption's *reason*), it is
encoded as a **machine-readable key** instead so it can be asserted.

## Dispatch
Codex writes the spec text. **Claude writes only the attack and this note** — Claude does not edit
the controlling document. Contains a dispatch, so **0aq** needs no separate authorisation.

Related: [[agent-layer-divergence-diff]] · [[decisions]] 0p/0ah/0ap/0-NAME · [[process-tiers]]
