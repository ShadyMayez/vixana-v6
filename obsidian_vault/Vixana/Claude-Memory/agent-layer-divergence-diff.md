---
name: agent-layer-divergence-diff
description: "Agent-layer divergence diff — three shapes of AgentDecision, the spec implemented by none, and a kernel nothing calls. Read-only recon, 2026-08-11."
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# Agent-layer divergence diff (2026-08-11, read-only, verified from bytes at `caca01a`)

Authorised under **0aq** as check-only: no dispatch, no attack, no gate. **Findings, not
recommendations** — which contract survives is the owner's ruling.

## ⛔ Ceiling this package makes LIVE — carry it into every agent claim from here
> **The typed-proposal boundary is ADVISORY BY CONVENTION, NOT ENFORCED, until process isolation
> lands. A2 and C2b are open: anything in-process can mint authorizations and sign payloads. No
> governance claim about agent authority limits may rest on anything before then.**

## 1. Date provenance — from COMMITS, not filesystem mtime

| artefact | last commit | |
|---|---|---|
| `backend/brain/v5/agent_kernel.py` | **2026-08-03** `516b19e` | 8 days **before** the realignment |
| `backend/brain/v5/hardcore_controller.py` | **2026-08-03** `516b19e` | same commit |
| `backend/brain/v5/context_packet.py` | **2026-08-09** `6230d3d` | 2 days before |
| `docs/architecture/ADR-001-agent-first-architecture.md` | 2026-08-11 `f4f6474` | |
| master plan | 2026-08-11 `3f6ed60` | |

> ⚠ **I first reported `agent_kernel.py` as Aug 9. That was the filesystem mtime and it was wrong.**
> Corrected to **Aug 3** from `git log`. Third instance this session of an unverified figure
> travelling into a claim (see 0f).

**The ordering is the finding: the production contract (`context_packet`, Aug 9) is NEWER than the
unwired kernel (Aug 3).** So the kernel is not aspirational work awaiting adoption — production
moved on afterwards, to a different shape.

## 2. §5.1's contract list — derived, and the doc CONTRADICTS ITSELF

Parsed from the `#### \`Name\`` headings inside §5.1 rather than re-spelled (0ai):

- **§5.1 defines FIVE contracts with YAML schemas:** `AgentProfile`, `TaskEnvelope`,
  `EvidenceBundle`, `Proposal`, `AgentDecision`.
- **Roadmap line 1056 instructs implementing SEVEN**, adding `Observation` and `VerifierResult`.
- `Observation` appears only at :276 and :635 as a flow concept; `VerifierResult` only at :637.

> ⛔ **Two of the seven named for implementation have no contract definition anywhere in the
> controlling document.** My earlier "seven" came from line 1056; the "five" comes from §5.1. Both
> are true of different lines — **the document is internally inconsistent**, and this is exactly the
> gap that gets closed by accident inside a wiring order.

## 3. Presence — and "present" does NOT mean "conformant"

| contract | status | spec fields | impl fields | **overlap** |
|---|---|---|---|---|
| `AgentProfile` | present, `agent_kernel.py:33` | 14 | 6 | **3** |
| `EvidenceBundle` | present, `agent_kernel.py:43` | 10 | 5 | **1** |
| `TaskEnvelope` | ⛔ **ABSENT** | 12 | — | — |
| `Proposal` | ⛔ **ABSENT** | — | — | — |
| `AgentDecision` | ⛔ **THREE SHAPES** | 9 | 8 / 21 | see below |

**`AgentProfile` overlaps the spec on 3 of 14 fields** — `allowed_tools`, `output_schema`,
`reasoning_budget`. **Every authority-bearing field is missing:** `authority_scope`,
`forbidden_tools`, `allowed_evidence_classes`, `verifiers`, `fallback`, `prompt_digest`,
`role_version`, `agent_id`, `purpose`, `model_capability`, `allowed_input_schemas`.

**`EvidenceBundle` overlaps on 1 of 10** — `manifest_summary`. Missing: `protected_fields_present`,
`retrieval_trace`, `contradictions`, `missing_evidence`, `trial_tables`, `artifacts`,
`current_state`, `known_constraints`, `bundle_id`.

> **The two contracts that exist are the two whose governance content was dropped.** What survives
> is the operational half; what is absent is the half that would bound an agent.

## 4. `AgentDecision` — three vocabularies, and the spec is implemented by NEITHER

| source | fields |
|---|---|
| **spec §5.1** | `decision_id`, `proposal_ids_considered`, `selected_action`, `evidence_ids`, `verifier_results`, `uncertainty`, `reason_code`, `next_task`, `memory_candidates` |
| `agent_kernel.py:68` (8) | `action`, `claims`, `uncertainty`, `falsification_test`, `stop_condition`, `raw_payload`, `is_valid`, `validation_error` |
| `context_packet.py:186` (21) | `decision_id`, `packet_id`, `agent_name`, `stage`, `decision`, `evidence_refs`, `observed_gap`, `hypothesis`, `alternatives_considered`, `confidence`, `uncertainty`, `expected_generalization_benefit`, … |

Spec ∩ kernel = **{`uncertainty`}**. Spec ∩ context_packet = **{`decision_id`, `uncertainty`}**.

**This is worse than "two shapes".** It is three vocabularies for one contract, and **the
authoritative one is implemented by neither**.

## 5. What calls what — the finding, stated as traffic

- **Production runs on `context_packet.AgentDecision`**: `base_agent.py`, `stage1_data_council.py`,
  `feature_experiment.py`, `research_contract.py`.
- **`agent_kernel.AgentDecision` has exactly one production-side consumer**:
  `hardcore_controller.py:11`, which imports three dataclasses — **not** the kernel class.
- **`UniversalAgentKernel` has ZERO production importers.** Only `tests/backend/test_agent_kernel.py`
  (5 tests) constructs it.
- **`hardcore_controller` itself has ZERO production importers.** Same test file only.

> **This is the WP3 divergence one-for-one, at the agent layer:** a correct-looking contract nothing
> calls, coexisting with the one production runs on — `RunState` vs `LiveRunState`. What is worse
> here is the **direction of travel**: WP3's divergence sat in a static subtree; this one is in the
> path of every package on the roadmap, and each adds a caller to whichever shape it opens.

### Reachability — capability, not syntax, with limits stated (0al)
"Zero production importers" is an **absence claim**, so the routes that would falsify it were
enumerated: **5 dynamic-import sites** exist in `backend/` — `portable_export.py:355`,
`model_availability_guard.py:38`, `kb_runtime.py:35`, `graph/runner.py:53`,
`replay_v5_baseline.py:79` — and **none takes a module name that can resolve to `agent_kernel`**.
No registry, config or JSON/YAML keys on the name.
⚠ **Stated limit:** a module path assembled from data at runtime would be invisible to this scan.
The claim is *"no statically resolvable production path"*, not *"no path"*.

## 6. `hardcore_controller` — UNBUILT work, not abandoned work

It contains `ComputeLevel` (**H0–H4**), `AspectVerifier` (independent aspect verification with
fallback) and `HardcoreModeController` (dynamic compute-level selection). 123 lines.

**Master plan line 988 lists `D — agent team + hardcore | Adaptive branching and independent aspect
verification` as a forthcoming milestone.** So the plan **points at this code**.

> **This is the opposite of T-036's `openhands_engine`.** There, a test referenced a module that was
> never committed — code missing for work that may never have started. Here the code exists and the
> **current plan names its milestone as still to come**. And §8.1's H0–H4 reasoning budget — the
> idea the owner invoked to justify our own process tiering (**0ar**) — is *implemented here*.
> Whether the kernel package **adopts, deletes, or leaves** it is the owner's ruling.

## 7. Mock-adapter boundary — a SKETCH, not a design
Where it would have to sit differs by which contract survives:
- **If `context_packet.AgentDecision` survives**, the seam is already at `base_agent.py` — a mock
  adapter substitutes the model call and returns a `context_packet` decision. Cheapest; inherits a
  21-field vocabulary that is not the spec's.
- **If the spec's shape survives**, the seam is new and both implementations become adapters onto
  it. Most work; the only option under which `TaskEnvelope`/`Proposal` get built rather than
  skipped.
- **If `agent_kernel` survives**, the seam is `UniversalAgentKernel`, and the four production
  call-sites migrate.

**Stopping here, per the constraint.** Anything further becomes an interface specification.

## ✅ OWNER RULING, 2026-08-11 — three parts

**1. `context_packet.AgentDecision` is AUTHORITATIVE.** It is what production runs, it is newer, and
it has four callers. `agent_kernel.AgentDecision` is **superseded — but superseded is NOT deleted**,
because `hardcore_controller` is unbuilt work the plan points at (H0–H4, `AspectVerifier`). The
kernel package **rebases `hardcore_controller` onto the authoritative shape. Nothing is deleted.**

**2. §5.1 binds as a REQUIREMENT, not as a description — and it cannot bind in its current text.**
`Observation` and `VerifierResult` have no schema anywhere, and §5.1 says five while line 1056 says
seven. **A spec that is internally inconsistent cannot be conformed to.** Per **0p** an amendment is
complete when the runtime implements it *or* a ticket owns the gap **as an executable assertion**.
⇒ **The spec amendment is its own package and it comes BEFORE the kernel.**

**3. The governance fields are the amendment's CENTRE OF GRAVITY, not an appendix.** Each of the six
missing `AgentProfile` fields and four missing `EvidenceBundle` fields gets a **disposition**:
*required-and-absent* (ticketed as an executable assertion) or *dropped-with-a-reason*.
⛔ **No field silently survives as prose.**

**Sequence:** spec amendment → kernel package (mock adapters, on the authoritative contract) →
T-018 with the fixture ladder in view.

⛔ **THE AMENDMENT MAY NOT WEAKEN §5.1 TOWARD WHAT EXISTS.** The gap between spec and production
**is the finding**; closing it by lowering the spec would erase the finding and produce a
conformance claim about nothing. If a field genuinely should not exist, that is an **owner ruling on
the reasoning**, never an editorial decision inside a work order.

## The design question that produced that ruling

**Which `AgentDecision` is authoritative — and does §5.1's schema bind, or describe an intent that
production already superseded?** Everything else (the absent `TaskEnvelope`/`Proposal`, the two
schema-less contracts, `hardcore_controller`'s disposition, the mock seam) follows from that answer.

Related: [[wp3-divergence-diff]] · [[wp2-divergence-diff]] · [[r0-realignment]] · [[process-tiers]]
