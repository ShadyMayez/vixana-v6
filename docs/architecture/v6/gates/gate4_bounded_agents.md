# Gate 4 — bounded agents

Status: **VERIFIED**
Architecture brief: `1.0.0`
Grammar and bounded-agent policy: `1.0.0`
Verified: 2026-09-17

Gate 4 implements an optional, Search-only feature-discovery path under
`backend/automl/v6/`. The implementation is static or scripted. It executes a
closed typed grammar over synthetic data and consumes explicitly fake feature
evaluation outcomes; it does not fit a learner, calculate empirical feature
value, access Promotion or Terminal evidence, or contact Ollama.

## Review history

The first implementation passed 46 focused Gate 4 tests and 189 full V6 tests,
but remained **IMPLEMENTED_UNVERIFIED**. Review found two critical and several
important defects:

- fitted operator state with semantics different from the compiled
  `FittedStateRequirement` could be accepted;
- optional-path exceptions could escape instead of preserving the valid CPU
  incumbent under `COMPLETED_DEGRADED`;
- a caller-supplied cache key could mask inconsistent stored model provenance;
- failed repair attempts did not persist enough typed ancestry for restart
  reconstruction;
- duplicate values broke `PERCENTILE_RANK` fitted-state construction; and
- null-success completion reasons and parts of the acceptance matrix were
  incomplete.

Gate 4 was not marked verified until the defects were closed at their shared
authority boundaries and covered by positive and negative tests. The final
focused suite passes 84 tests and the full V6 suite passes 227 tests.

## Authoritative invariant

No model-authored content can affect execution, scoring, Search retention, or
run state without first passing the exact deterministic authority that owns
that transition.

The enforced chain is:

`Attempt → Proposal → Admission → Compiled Artifact → Execution Request →`
`Execution Evidence → Evaluation Evidence → Deterministic Search Policy`

Each handoff has an immutable identity and append-only receipt. Semantic and
proposal roles are prompt roles only. They have no direct execution, scoring,
selection, protected-evidence, custody, or run-success authority.

## Delivered components

- Four immutable Gate 4 policies for grammar, Search context, generation, and
  feature evaluation. Their identities are bound alongside the unchanged six
  base V6 policies in the Gate 4 manifest.
- A single-output, target-blind typed DAG with bounded node count, depth,
  cardinality, fitted groups, and a closed operator registry. There is no
  Python, arbitrary function, import, filesystem, or network execution field.
- Deterministic schema binding, type checking, capability/resource admission,
  compilation, synthetic execution, and finite-output validation.
- Explicit row-local versus fitted operator requirements. Fitted state binds
  operator/version, fitted-state schema, dataset/schema, exact Search and fit
  membership, exclusion lineage, key/grouping semantics, unseen/missing rules,
  statistic/normalization semantics, and operator configuration.
- Canonical datetime behavior and versioned numeric-domain behavior.
- Deterministic duplicate-safe percentile rank using average tie ranks over
  unique sorted numeric values and a committed nearest-value/lower-tie replay
  rule.
- A one-way, versioned Search-context reducer with target-value exclusion,
  minimum-support suppression, clipping/bucketing, bounded category sketches,
  trusted-template separation, and raw examples disabled by default.
- Orthogonal `Origin` and `ExecutionMode` contracts, typed attempt/admission/
  execution/evaluation outcomes, exact cache/replay provenance, a two-service-
  failure breaker, and generation budget accounting.
- A V6-local `OllamaAgentTransport` whose authorization check occurs before
  client creation, discovery, health checks, model listing, metadata lookup, or
  any other service interaction. No legacy shared Ollama client is imported.
- Receipt-first independent proposal processing, immutable repair children,
  and restart-reconstructable repair ancestry including rejection, prompt,
  context, schema, model/config, policy, budget, and outcome identities.
- Agent-blind scripted feature evaluation and an append-only, exactly
  comparable width-three feature beam. The no-agent CPU incumbent remains
  outside the beam and immutable.
- Optional-path exception containment. Agent-only context, transport, parser,
  admission, compiler, execution, evaluation, beam, budget, cache/replay, and
  receipt failures cannot invalidate a valid CPU incumbent.

## Closure of the first-review defects

### Compiled and execution semantics

The executor now compares every compiled fitted-state commitment with the
supplied state before executing. It rejects wrong unseen or missing behavior,
operator/version, fitted-state schema, dataset/schema, exact Search or fitting
membership, exclusion proof, grouping/key policy, statistic semantics,
operator configuration, or fitted-state identity. Compatibility is semantic,
not shape-based.

### Optional-path containment and completion

Core authorization remains outside the optional containment boundary and still
fails closed. After core authorization succeeds, optional subsystem exceptions
produce typed failure evidence, preserve the CPU incumbent, and complete as
`COMPLETED_DEGRADED`. Modeled service outage and breaker-open states report
`AgentAvailability.UNAVAILABLE`; contained internal failures report `FAILED`.

Clean null outcomes remain `COMPLETED` and distinguish:

- `NO_PARSED_PROPOSALS`;
- `NO_ADMITTED_FEATURES`;
- `NO_EXECUTED_FEATURES`;
- `NO_SCORED_FEATURES`; and
- `NO_RETAINED_FEATURES`.

### Replay provenance

Stored-response artifacts carry an independent immutable original-request
identity. Cache/replay checks the exact role, context, feature schema, prompt
and template, grammar, response schema, parser, model name and digest,
generation configuration, generation policy, logical call, retry, and repair
parent. A stale or forged cache key cannot override mismatched stored fields.

### Repair ancestry

Repair eligibility is checked before transport or budget consumption. Attempt
receipts persist the rejected parent, admission digest, rejection reason and
stage, role, context, feature and response schemas, prompt/template, grammar,
model/config, generation policy, physical/logical budget state, token/time
accounting, outcome, and failure classification. Restart tests reconstruct both
successful and failed repair attempts from serialized receipts.

## Caller, consumer, and proof map

| Capability | Implementation | Intended caller | Consumer | Verification |
|---|---|---|---|---|
| Gate 4 policies/manifest | `gate4_policies.py`, `gate4_manifest.py` | future V6 coordinator | audit/replay | policy and manifest tests |
| Search context reduction | `agent_context.py` | future Search coordinator | agent transport | suppression and raw-row refusal tests |
| Grammar/admission/compiler | `feature_programs.py` | proposal authority | executor | type, resource, semantic-custody tests |
| Synthetic execution | `feature_programs.py` | Gate 4 scripted engine | scripted evaluator | row-local/fitted replay tests |
| Transport/cache/replay | `agent_transport.py` | future agent coordinator | proposal authority | authorization, breaker, budget, spoofing tests |
| Proposal lifecycle | `feature_proposals.py` | Gate 4 engine | compiler/executor | malformed, repair, receipt, restart tests |
| Evaluation and beam | `feature_search.py` | executor/evaluator | Search-only beam | exact custody/comparability tests |
| Scripted vertical path | `gate4_engine.py` | authorized scripted caller | Gate 4 result | integration and containment tests |

## Acceptance matrix

Positive and negative tests cover:

- valid row-local and fitted programs, exact fitted-state replay, finite
  synthetic execution, canonical datetime behavior, and duplicate/all-equal/
  missing/unseen percentile cases;
- protected references, wrong types, wrong output declarations, unknown
  operators, depth/node/cardinality limits, unavailable capability, wrong fit
  membership, wrong lineage, and every committed fitted semantic field;
- malformed/truncated content, independent multi-proposal splitting, fifth
  proposal rejection, immutable repair children, failed repair restart, third
  repair refusal, and a proposal round beyond the limit;
- exact model/config/parser/schema/prompt/context/grammar/policy cache and replay
  identity, plus same-key spoof attempts;
- authorization before Ollama client construction, content-versus-service
  breaker classification, two-failure breaker behavior, refusal, cancellation,
  breaker-open short-circuit, cumulative-time exhaustion, and exact attempt,
  elapsed-time, and token accounting;
- cache/replay/scripted modes neither opening nor resetting the live breaker;
- exact execution-to-evaluation custody, fidelity/resource comparability,
  typed timeout/failure outcomes, one-standard-error evidence requirements,
  append-only beam transitions, and the CPU incumbent outside the beam;
- containment of context, transport, parser, admission, compiler, executor,
  evaluator, beam, budget, and receipt exceptions; and
- clean disabled/null completion, typed degraded completion, preserved CPU
  evidence, and core authorization failure remaining a core failure.

## Verification

| Command | Result |
|---|---|
| `python -m pytest tests/v6/test_gate4_policies_manifest.py tests/v6/test_gate4_feature_programs.py tests/v6/test_gate4_agent_context.py tests/v6/test_gate4_transport.py tests/v6/test_gate4_proposals_receipts.py tests/v6/test_gate4_feature_search.py tests/v6/test_gate4_scripted_engine.py tests/v6/test_gate4_authority_boundaries.py -q` | `84 passed` |
| `python -m pytest tests/v6 -q` | `227 passed` |
| `python -m compileall -q backend/automl/v6 tests/v6` | Exit 0, no output |
| `git diff --check` | Exit 0, no output |
| `python -m ruff check backend/automl/v6 tests/v6` | Not executed: Ruff is not installed. |

## Focused closure review

- Plan alignment: **PASS**. The implementation covers the frozen grammar,
  context, generation/breaker, lifecycle, evaluator/beam, adapter, provenance,
  receipt, and completion contracts without widening into real experiments.
- System integrity: **PASS**. Model output has proposal authority only;
  deterministic admission, execution, evaluation, and Search policy remain
  separate. V5, production dispatch, Gate 3 custody, and the six base policy
  identities are unchanged.
- Scripted-scope readiness: **PASS**. All first-review defects and their
  invariant-level duplicates are closed by negative tests.

Focused question: can model-authored content affect execution, scoring, Search
retention, or run state without first passing the exact deterministic authority
responsible for that transition? **No.**

## Limitations and authorization boundary

Gate 4 is verified as engineering infrastructure only. Every scripted result
has `scientific_evidence=false`. No real learner fitting, training, protected
scientific evaluation, benchmark, comparative experiment, or live Ollama call
or probe occurred. The live adapter has only been tested at the authorization
boundary with client creation proven unreachable when authorization is absent.

Raw row examples remain disabled and no separately authorized raw-example
envelope is implemented. Real feature value, live-model behavior, resource
feasibility, and model quality remain Gate 6 experimental questions requiring
separate explicit authorization.

No AutoGluon dependency, import, wrapper, invocation, or benchmark was added.
Production dispatch and V5 behavior are unchanged. No commit or push was
performed.
