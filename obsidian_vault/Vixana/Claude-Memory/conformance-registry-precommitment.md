---
name: conformance-registry-precommitment
description: "Pre-commitment for the agent-contract conformance registry — 87 entries, 7 tickets, derived field sets, two-direction assertion"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# Agent-contract conformance registry — pre-commitment (BEFORE implementation, 2026-08-11)

**Tier A.** Package 2 of 2. Built against the **reconciled document** (`c8deebd`), not the
conversation that preceded it.

## 0. A correction to my own arithmetic, recorded because the number survived by luck
I reported **87** entries and said `VerifierResult` was absent. **It is not** — it exists in
`agent_kernel.py` with 4 fields (`approved`, `aspect_scores`, `critic_notes`, `reason`). The total is
**still 87 only because none of those 4 overlaps the 13 specified**, so its missing count is 13
either way. **A right answer from a wrong derivation is not evidence.** Fifth figure this session to
need re-derivation, and the first that was mine rather than inherited.

**Consequence: the registry has THREE contract states, not two.**

| state | contracts | meaning |
|---|---|---|
| **class absent** | `TaskEnvelope`, `Proposal`, `Observation` | nothing to conform; every field missing |
| **present, partial** | `AgentProfile` (6/14), `EvidenceBundle` (5/14) | some specified fields exist |
| **present, DIFFERENTLY BUILT** | `AgentDecision` (21 impl, 10 missing), `VerifierResult` (4 impl, **0 overlap**) | rich implementations that answer a different question |

`VerifierResult` is the sharpest case: **4 implemented fields, zero specified.** Like `AgentDecision`
it is not under-built — it is built to a different contract.

## 1. Entry count, derived at check time — NEVER transcribed

| contract | spec | impl | **missing** |
|---|---|---|---|
| `Proposal` | 15 | 0 | **15** |
| `EvidenceBundle` | 14 | 5 | **13** |
| `TaskEnvelope` | 13 | 0 | **13** |
| `VerifierResult` | 13 | 4 | **13** |
| `Observation` | 12 | 0 | **12** |
| `AgentProfile` | 14 | 6 | **11** |
| `AgentDecision` | 13 | 21 | **10** |
| | | | **87** |

⛔ **Per rule 0k and the owner's ruling:** the **field sets are DERIVED from §5.1 at check time**; the
**per-contract counts are hardcoded as maintained commitments**. A registry that re-spells field
names is one amendment away from being wrong — this project just watched a number move **50 → 87**
inside a single package. `envelope_exempt` is excluded: it is a directive, not a contract field.

## 2. Scope — the registry answers ONE question
> **Which fields specified in §5.1 are absent from the authoritative implementation?**

⛔ **An implemented field that is not specified is NEITHER REQUIRED NOR FORBIDDEN — it is outside the
registry entirely.** `AgentDecision` has 21 implemented fields; only its 10 missing *specified* ones
generate entries. The 0ah assertion only works if the question is single-valued.

**Authoritative implementation module per contract** (`AgentDecision` → `context_packet` by ruling;
the rest have exactly one site): `AgentProfile`, `EvidenceBundle`, `VerifierResult` →
`agent_kernel.py`; `AgentDecision` → `context_packet.py`; three are absent.

## 3. Seven tickets — T-042 … T-048, one per contract
One-ticket-for-87 **fails 0ah on its own terms**: *ticket closed ⇒ field present* could only discharge
when all 87 land, making it undischargeable for the life of the project and turning the assertion
into **scenery**. Seven tickets track seven contracts built at different times — `Proposal` and
`TaskEnvelope` with the kernel, `VerifierResult` when the critic role lands — and **each can
actually close.**

⛔ **DO NOT ticket beyond the seven.** All 87 default to **required-and-absent**. Drops are separate
owner rulings against a registry that already exists. The temptation with 87 entries is to start
dispositioning the interesting ones (`authority_scope`, `forbidden_tools`, `evidence_ids`) while
building it — that is the editorial drift the ruling exists to prevent.

## 4. Location — `docs/agent_contracts/agent_contract_conformance.json`

- **NOT `wp0_deferred_obligations.json`.** That governs `LEGAL_TRANSITIONS` **edge reachability**;
  conflating spec-field conformance with transition reachability puts two notions in one file. Same
  argument I made for T-035, same conclusion.
- **Custody constraint satisfied:** verified that **no module under `backend/` writes into `docs/`**
  at all — no `write_text`, `open(...,'w')`, `mkdir` or `dump` targeting that path. The runtime
  cannot rewrite the registry it is measured against.

### Is this the same question as T-018's preregistration custody? **Related instinct, different
lifetime — so no, and solving one will not solve the other.**
Both say *the thing being constrained must not be able to rewrite its constraint*. But T-018's
`absolute_floor` is **per-study runtime data**, fixed before a run and read by the run — custody
there is a **runtime** problem needing a signed/committed artefact. This registry is a **build-time
repository artefact** read only by a checker that the runtime never invokes. **Saying they are the
same would import a runtime-custody problem into a file that has none.**

## 5. The assertion — BOTH directions, because either side can drift
1. **spec → registry:** every field specified in §5.1 has an entry. *A new spec field cannot silently
   escape the registry.*
2. **registry → spec:** every entry names a field that still exists in §5.1. *A deleted spec field
   cannot leave a zombie entry asserting a gap that no longer exists.*
3. **registry → runtime, TWO-PART (0ah):** entry open ⇒ the field is **absent** from the
   authoritative implementation; **ticket CLOSED ⇒ the field is PRESENT.** *Closing a ticket without
   implementing fails the check.*
4. **counts:** per-contract missing counts equal the hardcoded commitments (0k).

## 6. Failure signal — re-derived (0an)
- The attack goes red → green; no other instrument moves.
- **No gate run** if only `docs/` changes — verified by `git status`, not assumed (0ar). **If any
  `backend/` or `tests/` file is touched, that ruling is void and the gate runs.**
- All 87 entries land with `ticket_status: OPEN`; **zero entries may be created CLOSED.**

## 7. Discrimination — by injection (0ap option 3)
Against synthetic registry/spec pairs, no repo byte mutated:
- an entry naming a field **not** in §5.1 ⇒ direction 2 fails
- a specified field with **no** entry ⇒ direction 1 fails
- an entry marked **CLOSED** while the field is still absent ⇒ direction 3 fails
- a **CONTROL** pair that is fully consistent ⇒ all green

## 8. Dispatch
Codex writes the registry JSON and the checker. **Claude writes only the attack and this note.**
Contains a dispatch, so 0aq needs no separate authorisation.

Related: [[spec-amendment-precommitment]] · [[agent-layer-divergence-diff]] · [[decisions]] 0ah/0k/0ai
