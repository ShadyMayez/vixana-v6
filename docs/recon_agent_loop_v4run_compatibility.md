# RECON — can `v4_run.run_connected_development` be re-expressed as an `agent_loop` driver?

**Read-only recon, 2026-08-14. Authorised under 0aq. No bridge designed; no code changed.**
**Finding: STRUCTURALLY INCOMPATIBLE at one seam, disjoint at three more.**

## The decisive incompatibility — the loop's tool seam is role-blind

```python
# agent_loop.py:685
tool_runner: Callable[[TaskEnvelope, Proposal], list[dict[str, Any]]] | None = None

# v4_gateway.py:340-346
def call_tool(name, *, role: str, request: dict, envelope_path=None):
    if role not in spec.role_allowlist:
        return _refusal(name, role, "UNAUTHORISED_ROLE", ...)
```

**Role is the gateway's primary authorization check.** `v4_run` makes **15 calls across 7
declared roles** — `data_split_risk`, `framing`, `feature_scientist`,
`model_experiment_strategist`, `independent_critic`, `workflow_supervisor`,
`deterministic_service`. A `Callable[[TaskEnvelope, Proposal], …]` can express **none** of them.

Everything else below is plumbing. This one is a signature change, and it is why the answer is
*incompatible* rather than *awkward*.

## ⛔ The finding underneath the finding — cardinality generates a FALSE CEILING

`tool_runner` is invoked **once** per proposal and returns a flat list. `v4_run` makes **15**
distinct gateway calls.

To express that through the loop, one injected callable would have to perform all 15 internally.
Then:

> **C-2's claim — "all 15 tools exercised through the canonical gateway" — becomes true of the
> INJECTED FUNCTION rather than of the governed path.** The loop is a pass-through, the gate
> still reads green, and the governance it certifies has moved somewhere the gate cannot see.

This is a false-ceiling generator, and it is precisely what would have been built had this recon
gone straight to a bridge. **Recorded as the reason the recon was scoped read-only.**

## Two further disjunctions, derived

**`agent_loop` touches nothing governed.** Token counts over the file:

```
v4_gateway 0 · call_tool 0 · resource_lease 0 · lease_id 0 · receipt 0
custody 0 · row_ids 0 · content_digest 0 · envelope_path 0
```

**Neither result type carries the acceptance evidence.** All **20**
`ConnectedDevelopmentResult` fields are absent from both `AgentDecision` (31 fields) and
`DeterministicLoopResult` (10 fields):

```
status · adapter_invocations · admitted_feature_decisions · admitted_experiment_decisions
feature_counterfactual · experiment_counterfactual · protected_refusals · development_bundle
gateway_call_log · partition_reads · committed_search_row_ids · search_row_ids_seen
oof_row_ids · sealed_row_ids · search_content_digest · search_rows_seen
search_membership_digest · sealed_id_usage · lease_ledger · configured_model_artifact
```

C-2 reads `gateway_call_log`; C-3/C-6 read `development_bundle`; C-7 reads the custody identity
set; C-5 reads the bundle's `no_protected_event_proof`. **None is reachable from a loop return.**

## Neither entry point is a study driver

| entry point | shape |
|---|---|
| `run_agent_loop` | its own docstring: *"Legacy §8.1 entry point retained for existing callers."* One `brain.reason`, one `Proposal`, one tool call, one verifier, one `AgentDecision`. No critique, repair or budget. |
| `run_deterministic_loop` | takes `scenario` + **15 injection flags**; returns `DeterministicLoopResult`, whose 10 fields are entirely proposal-lifecycle and replay determinism. **A conformance harness.** |

Only `agent_loop.py` itself and `tests/backend/test_agent_kernel_package.py` reference either.

## ⛔ SEVENTH declaration-vs-reality instance, found inside this recon

`agent_loop.py:440` — `run_deterministic_loop`'s docstring:

> *"Run the complete deterministic V-3 handoff through a single gateway."*

The module has **zero gateway tokens**. The word describes a loop-internal concept and reads as
the governed gateway. Found in the module at the centre of this question, while investigating it.
Catalogue in `docs/agent_contracts/TICKET-duplicate-contract-shapes.md` and
`docs/v6/TICKET-id-column-as-feature.md`.

## What the two modules actually govern

| | governs |
|---|---|
| `agent_loop` | proposal lifecycle — schema validation, admission, critique, repair, replay determinism |
| `v4_run` + `v4_gateway` | tool authorization and custody — role allowlists, lease ledger, row identity, bundle integrity |

They share contract **types** and no **behaviour**. V-3 governs how a proposal is validated; V-4
governs what a tool may do and to which rows. The V-4 gate measures only the second.

## ⛔ NOT CONCLUDED: that the contracts are documentation

They are used. `Proposal` has 4 production caller modules, `AgentDecision` 5, `EvidenceBundle` 4,
and `run_agent_loop` genuinely constructs and validates a typed `Proposal` through
`_validate_proposal_schema`. **What is unused is the LOOP, not the CONTRACTS.**

## OWNER RULING (2026-08-14) — option (b)

> **Teach `v4_run` to source its proposal from the loop's `brain.reason` channel, while keeping
> its own gateway calls.**

Reasons, recorded:

1. It **does not change the loop's signature**, so it does not touch the seam just proved
   incompatible.
2. It **preserves `v4_run` as the governed path** — C-2 through C-7 keep measuring what they
   measure, because the 20 `ConnectedDevelopmentResult` fields keep being produced by the thing
   that produces them today.
3. It targets **the only thing actually missing**: a proposal channel where the agent supplies
   content rather than an index into a list.

Option (a) — teaching the loop to carry a role — is the more architecturally satisfying answer
and is **the wrong next move**: a signature change to an unused module, justified by a plan whose
ordering was established false at `0dc1ed5`.

### Two constraints on that package when it opens

**1. The proposal is typed and validated BEFORE any gateway call.**
`_proposal_from_reasoning` → `_validate_proposal_schema` → then `v4_run`'s existing role-carrying
calls. ⛔ **A free-form dict reaching `call_tool` would route around the authorization surface,
which is the failure mode this architecture exists to prevent.**

**2. The ceiling attaches from line one.**
> **The agent supplies PROPOSAL CONTENT. It does not supply role, tool selection, or custody.**
> Those stay with `v4_run`. **A proposal channel is not an authority channel.**

A2/C2b remain open regardless: V-8's `Z-G` is red by design and the canary still recovers from
service memory.

## Why this matters for the only untested hypothesis

`run_agent_loop` **does** have the channel `v6_arms` lacks: `brain.reason(...)` returns a
free-form dict which `_proposal_from_reasoning` turns into a typed `Proposal` carrying
`hypothesis`, `falsification_test`, `tool_requests`, `expected_observation`. The agent supplies
content, not an index.

So V-9's closing — *nothing has yet tested whether an agent can propose something the harness did
not contain* — may reflect a **harness** limitation rather than a **data** limitation. That
remains live, and it is a materially different conclusion from the one on record.
