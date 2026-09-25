# Gate 5 — migration and production dispatch

Status: **VERIFIED**
Architecture brief: `1.0.0`
Migration contract: `1.0.0`
Implemented: 2026-09-17
Verified: 2026-09-17

Gate 5 integrates the versioned V6 architecture identity into the production
request, admission, worker-dispatch, API/status, UI, artifact, rollback, and
observability surfaces. The implementation proves route reachability with a
scripted, non-deployable adapter. It does not authorize or perform V6 learner
fitting, training, protected evaluation, benchmarking, or live Ollama work.

Gate 5 is **VERIFIED** as migration and production-integration engineering
infrastructure. The final post-build review passed the frozen blueprint,
architecture integrity, V5 preservation, and full scripted acceptance matrix.

## Review history

The initial Gate 5 implementation passed 24 focused tests and 251 full V6
tests, but its first review kept the gate **IMPLEMENTED_UNVERIFIED**. The first
closure pass added authoritative ledger-membership proof, complete execution-
input verification, typed single-use policy activation, and stale-evaluation
rejection. That pass reached 49 focused tests, 60 Gate 5 plus V5 regression
tests, and 276 full V6 tests.

The second review still found seven production-lifecycle defects:

- lifecycle routes could re-resolve ownership from current container
  configuration instead of the admitted route;
- restart authority depended on incidental restored dictionary fields rather
  than a persisted Gate 5 custody artifact;
- synchronous post-admission setup exceptions were not uniformly contained;
- governance mode was not bound into the admitted input contract;
- exact registry lookup and adapter allocation were outside part of the
  dispatch failure boundary;
- normally returned failed, cancelled, degraded, blocked, paused, or
  incomplete adapter results could be recorded as completed; and
- the UI could infer selectability from a known architecture without an
  explicit server capability record.

The current closure candidate fixes those issues at their shared authority
boundaries. It passes 80 focused Gate 5 tests, 91 Gate 5 plus V5 regression
tests, 307 full V6 tests, and three dependency-free frontend capability tests.
The next review correctly kept Gate 5 **IMPLEMENTED_UNVERIFIED** because three
authority/lifecycle defects remained:

- post-custody resume mutations and task scheduling were outside one admitted-
  run failure boundary;
- a container worker could commit an admission before the orchestrator's
  best-effort run-to-project mapping, leaving the run unidentifiable if that
  write failed; and
- the frontend still inferred V4/V5 new-run selectability when server
  capability evidence was absent.

The current closure candidate contains all post-custody resume steps in one
typed lifecycle boundary, persists a prepared and remote-admitted route handoff
before mapping registration with restart reconciliation and no re-admission,
and makes frontend selectability fail closed while preserving historical
display identity. The same-class lifecycle audit also contained admitted
single-run and global cancellation failures and routed container improvement
children through the durable handoff. It passes 88 focused Gate 5 tests, 99
Gate 5 plus V5 regression tests, 315 full V6 tests, and six dependency-free
frontend capability tests.

The following review kept Gate 5 **IMPLEMENTED_UNVERIFIED** because three
narrow custody/lifecycle defects remained:

- an installed container mapping could be trusted without proving its exact
  agreement with durable remote-handoff custody;
- failure of primary remote-admission handoff persistence could leave the
  already-admitted remote run without independent restart evidence; and
- cancellation route and admission-custody reconstruction occurred outside
  the cancellation failure boundary.

The latest closure candidate fixes those defects at their shared authority
boundaries. Runtime mappings now bind and validate the exact handoff,
container/owner, admission receipt and digest, dispatch plan and digest,
architecture, admission sequence, and commitment event; stale mappings are
quarantined and rebuilt only from durable evidence. An independent,
digest-protected orphan-admission record preserves remote identity when primary
handoff persistence fails, and restart reconciliation repairs only routing
without another admission. Cancellation now contains route resolution,
custody reconstruction, target verification, remote transport, and local
mutation, with typed integrity or lifecycle evidence for every admitted-run
failure. The same-class audit found no additional route or handoff bypass.

This candidate passes 99 focused Gate 5 tests, 110 Gate 5 plus V5 regression
tests, 326 full V6 tests, and six dependency-free frontend capability tests.
The next review kept Gate 5 **IMPLEMENTED_UNVERIFIED** because durable
handoff conflict detection omitted `handoff_id` and
`orchestrator_request_id`. Two different handoffs carrying the same remote
admission evidence could therefore collapse into one apparent authority, with
the first record selected implicitly.

The narrow closure compares the complete serialized custody identity rather
than a partial field tuple. It includes handoff and orchestrator-request
identity, status, creation and schema identity, failure state, container and
route owner, receipt and plan identities/digests, architecture and migration
policy, admission sequence, and commitment event. Exact duplicate records may
coalesce; any semantic difference raises `AMBIGUOUS_DURABLE_HANDOFF`,
quarantines an installed mapping, emits typed integrity/run-failure evidence,
and prevents proxy or fallback. Primary and independent orphan records are now
created for mutually exclusive persistence cases, so differing lifecycle
statuses are never treated as implicit supersession.

Negative tests cover different handoff IDs, different orchestrator request
IDs, conflicting container identity, status/failure identity, migration-policy
identity, admission sequence, exact duplicates, one exact authority, stale
mapping plus ambiguity, and ambiguity surviving restart without proxy,
fallback, or duplicate admission. This candidate passes 107 focused Gate 5
tests, 118 Gate 5 plus V5 regression tests, 334 full V6 tests, six frontend
capability tests, and three selected session-container integration tests. Gate
5 became **VERIFIED** only after the repeated final `/review` accepted all
three layers.

## Authoritative invariants

- Request identity, admitted architecture identity, executed architecture
  identity, and reported architecture identity always agree.
- A run executes under the immutable migration-policy snapshot committed at
  admission unless a separately authorized cancellation action terminates it.
- One admission receipt yields one immutable dispatch plan and one exact
  adapter. Failure may end the execution but may never change its architecture.
- No downstream component re-resolves architecture or rollout policy.
- Run location and owner are committed at admission. Later lifecycle routes
  use persisted run custody, never a current global routing default. The
  container-run mapping is a validated cache only and cannot override durable
  handoff evidence.
- A remotely admitted container run is durably identifiable before route
  registration. Registration failure preserves the exact remote receipt, plan,
  run, container, owner, and orchestrator request for restart reconciliation;
  reconciliation never creates a second admission.
- Durable handoff authority is unique by the complete custody record. Exact
  duplicates may coalesce, but any difference in handoff, request, lifecycle,
  owner, receipt, plan, architecture, policy, sequence, or commitment identity
  is ambiguous custody and fails closed without heuristic winner selection.
- If primary remote-handoff persistence fails after remote admission, an
  independent digest-protected orphan record preserves the request, container,
  receipt, plan, run, architecture, sequence, failure stage, and recovery
  status.
- Restart reconstructs receipt, plan, input, adapter, architecture, policy,
  ledger position, and route authority from immutable persisted Gate 5
  custody.
- Admission refusal occurs before any run lifecycle or production-side effect.
- Every failure after commitment is an admitted-run failure with a typed stage;
  it can never become a refusal or an architecture fallback.
- Cancellation is an admitted-run lifecycle operation. Route, custody, target,
  transport, and mutation failures are contained and receipted without
  architecture fallback or mutation of original admission evidence.
- Gate 5 verifies architecture identity and production integration, not model
  capability.

## Rollout and admission

The versioned rollout states are:

- `V5_DEFAULT_V6_DISABLED`;
- `V5_DEFAULT_V6_OPT_IN`; and
- `V6_DEFAULT_V5_AVAILABLE`.

The initial policy is `V5_DEFAULT_V6_OPT_IN` with
`ALLOW_ADMITTED_TO_FINISH`. V5 remains explicitly selectable in every state.
Policy activation and rollback affect future admissions only. They create new
append-only receipts and never rewrite an existing admission.

`MigrationAdmissionAuthority` performs a deterministic, side-effect-free
evaluation before commitment. It separately represents request/contract
refusals and operational readiness refusals. A refusal produces typed evidence
but no run ID, `RUNS` state, runtime directory, background task, model artifact,
or adapter allocation. After commitment, setup or capability loss is a failure
of the admitted run rather than a retroactive refusal.

Canonical request identity records whether architecture was explicit or
omitted, the resolved default, the policy identity, and the input-contract
identity. Omitted and explicit requests that resolve to the same architecture
remain distinguishable.

## Dispatch and V5 preservation

`ArchitectureDispatchPlan` binds the admission receipt, architecture, adapter
implementation identity, and adapter contract version. Workers verify the
receipt and plan together before allocating an adapter. Registry lookup is
exact and fails closed: no aliases, prefix matching, nearest-version routing,
or V6-to-V5 fallback exist.

Registry lookup, capability verification, adapter construction, optional
adapter start, adapter execution, and result classification share one typed
failure boundary. Terminal migration events are selected from the adapter's
declared completion state; a normal function return does not imply successful
completion.

The V4 and V5 adapters are observational wrappers over their existing runner
functions. Gate 5 does not alter their call arguments, defaults, result
semantics, or fallback behavior. Child and retry runs receive fresh admission
rather than inheriting parent architecture authority.

The real V6 adapter is registered as known but unauthorized and runtime-
incapable for training. A real V6 request is refused before commitment. The
scripted V6 adapter exercises the same API, admission, plan, registry, worker,
and reporting surfaces while returning `scientific_evidence=false` and
`deployable=false`.

## API, UI, and artifacts

API/status changes are additive. The architecture envelope stores `requested`,
nullable `admitted`, nullable `executed`, and nullable `reported` identities,
plus receipt, plan, policy, and adapter identities. Refusal codes are stable
machine contracts independent of HTTP status; diagnostics remain explanatory
text only.

`GET /architecture/capabilities` is descriptive, never authoritative. It
distinguishes `known`, `rollout_eligible`, `authorized`, `runtime_capable`, and
server-derived `selectable`. The UI uses this to present availability, but the
server runs admission again for every request. Stored architecture identities
remain literal and are never coerced when old sessions reopen.

New-run selectability comes only from an explicit server capability entry with
`selectable=true`. `known_architectures` controls display/recognition only.
When capability evidence is loading, absent, or unavailable, every new-run
architecture choice fails closed. Historical V4/V5/unknown sessions remain
displayable under their stored identity, but displayability never grants launch
authority. A pure TypeScript helper verifies these rules without installing
frontend dependencies.

Artifact identity binds architecture, artifact type, and schema version into
the digest. Cross-architecture or cross-schema loading fails unless an explicit
compatibility adapter exists.

## Ledger, observability, and rollback

`MigrationEventLedger` is an append-only sequence-and-timestamp hash chain for
migration events. It references run/scientific evidence by identity rather than
duplicating or reinterpreting it. Architecture-integrity failure is a first-
class event. Restart reconstructs active policy from committed activation
history.

Derived health views and `ROLLBACK_RECOMMENDED` events are advisory. They carry
rule and evidence identities but cannot mutate admission. Rollback requires an
explicit authorized policy activation committed atomically with the new policy
identity.

## Implementation and proof map

| Capability | Implementation | Verification |
|---|---|---|
| Migration contracts/policy | `gate5_types.py` | policy, identity, status-envelope tests |
| Side-effect-free admission | `migration.py` | omission, refusal, commitment, stale-policy tests |
| Migration ledger/rollback | `migration_ledger.py` | hash-chain, replay, activation tests |
| Exact worker dispatch | `production_dispatch.py` | detached/mismatched plan, exact registry, no-fallback tests |
| Persisted run custody | `gate5_custody.py` | restart-only custody, missing/tampered evidence tests |
| Container route handoff | `backend/session_containers.py`, `backend/main.py` | exact mapping-custody linkage, quarantine/rebuild, orphan recovery, restart, and no-duplicate-admission tests |
| Cancellation lifecycle | `backend/main.py` | missing/corrupt custody, stale route, reconstruction, transport, target, local, and remote tests |
| Strict artifacts | `gate5_artifacts.py` | architecture/schema mismatch tests |
| Production API integration | `backend/main.py` | refusal-side-effect, scripted route, V5 snapshot tests |
| Architecture resolver | `backend/runtime/architecture_mode.py` | explicit-invalid refusal and compatibility tests |
| Additive UI | `vixana/src/app/` | capability-driven selection and identity-preserving status surfaces |

## Current implementation validation

| Command | Result |
|---|---|
| `python -m pytest tests/v6/test_gate5_*.py -q` | `107 passed` |
| `python -m pytest tests/v6/test_gate5_*.py tests/backend/test_architecture_mode.py tests/backend/test_hybrid_v3_dispatcher.py tests/backend/test_gate_resident_controls.py -q` | `118 passed` |
| `python -m pytest tests/v6 -q` | `334 passed` |
| `node --experimental-strip-types --test vixana/src/app/lib/architecture-capabilities.test.mts` | `6 passed` |
| `python -m pytest tests/backend/test_sherlock_integration.py -k 'session_container_manager_records_project_and_run or orchestrator_run_proxies_to_project_worker or orchestrator_status_proxies_by_run_mapping' -q` | `3 passed, 138 deselected` |
| `python -m compileall -q backend/automl/v6 backend/main.py backend/session_containers.py tests/v6` | Exit 0, no output |
| Architecture JSON parsing | PASS |
| `git diff --check` | Exit 0, no output |
| `python -m ruff check ...` | Not executed: Ruff is not installed. |
| `npm test -- --runInBand` in `vixana/` | Not executed: local `vitest` is unavailable because frontend dependencies are not installed. |

The pre-change V5 regression snapshot command was:

`python -m pytest tests/backend/test_architecture_mode.py tests/backend/test_hybrid_v3_dispatcher.py tests/backend/test_gate_resident_controls.py -q`

It passed `11` tests before the production integration changes and still
passes the same `11` tests afterward.

## Final closure review

- Plan alignment: **PASS**. The implementation matches the frozen migration,
  admission, dispatch, compatibility, rollback, observability, durable-handoff,
  cancellation, and scripted-reachability contract without widening into real
  model execution.
- System integrity: **PASS**. Complete custody identity is compared at both the
  durable-record and mapping boundaries. Conflicts fail closed with typed
  evidence; no heuristic winner, architecture substitution, V5 fallback, or
  duplicate admission exists.
- Scripted production readiness: **PASS**. Refusal remains side-effect-free,
  admitted failures remain lifecycle failures, V5 regressions are unchanged,
  and all required negative, restart, frontend, and integration checks pass.

Focused question: can two different durable handoffs for the same admitted
remote run ever be silently treated as one authoritative custody record?
**No.**

## Restrictions and unverified claims

- V6 real fitting/training is unauthorized and unverified.
- Production deployment capability and scientific validity are not claimed.
- Every Gate 5 scripted V6 result has `scientific_evidence=false` and is
  non-deployable.
- No live Ollama call or probe, protected scientific evaluation, benchmark,
  comparative experiment, or AutoGluon use occurred.
- No commit or push was performed.
