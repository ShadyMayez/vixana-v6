# Gate 1 — contracts and isolated vertical slice

Status: **VERIFIED**  
Architecture brief: `1.0.0`  
Verified: 2026-09-17

This gate implements the isolated V6 contract layer and a scripted
API-to-export path under `backend/automl/v6/`. It does not add production HTTP
dispatch, fit an estimator, contact Ollama, or run an experiment.

## Delivered contracts

- Exact completion states: `COMPLETED`, `COMPLETED_DEGRADED`,
  `INCOMPLETE_FINALIZATION`, `CANCELLED`, and `FAILED`.
- Separate agent availability and execution status.
- Immutable `TaskSpec`, `MetricSpec`, `FeatureProgram`, `PredictionBlock`,
  `TrialOutcome`, `AgentArtifact`, `FittedLearner`, and `ModelBundle` contracts.
- A `LearnerAdapter` protocol with explicit availability, fit, prediction, and
  persistence boundaries. Requested and actual learner identities must match.
- Typed feature programs are forward-only graphs. They contain no executable
  Python source field.
- Failed/rejected/timed-out trials cannot carry numeric scores. Failed agent
  calls cannot carry successful proposal identities.

## Immutable policy set

The manifest requires exactly these six frozen, versioned policies:

1. `SplitPolicy`
2. `ShortlistPolicy`
3. `ProbabilityPolicy`
4. `ResourcePolicy`
5. `PromotionPolicy`
6. `ProvenancePolicy`

Every policy has RFC 8785 canonical content and a SHA-256 identity. The default
split is the versioned 64/16/20 starting policy. The probability floor is
disabled by default. Promotion and Terminal access limits are one each.

## Execution guard

`ExecutionGuard` refuses work before the adapter boundary when authorization is
missing, belongs to another run, has a mismatched scope digest, or does not name
the workload. The ordinary implementation authorization permits only
`SCRIPTED_TEST`; it cannot authorize real fitting, a training worker, benchmark,
comparative experiment, or live Ollama.

Material authorization records must state explicit user authorization evidence.
This is an auditable application contract, not a claim of adversarial isolation.

## Scripted vertical path

```text
V6Application.execute_scripted
  -> ExecutionGuard.require(SCRIPTED_TEST)
  -> immutable run manifest
  -> manifest checkpoint
  -> ScriptedLearnerAdapter boundary (no estimator constructed)
  -> indexed PredictionBlock validation
  -> typed TrialOutcome
  -> non-deployable checkpoint ModelBundle
  -> export checkpoint
```

The result is deliberately `INCOMPLETE_FINALIZATION` with `SCRIPTED` evidence
scope. The exported adapter artifact states `contains_fitted_model=false`, the
bundle states `deployable=false`, and omitted work names Promotion, refit, and
Terminal. This prevents the wiring proof from appearing to be a completed model
run or scientific result.

Manifests, checkpoints, adapter evidence, and bundle metadata are created
exclusively and cannot be overwritten. A failure after manifest commitment adds
a `FAILED` checkpoint before the exception is returned.

## Verification

| Command | Result |
|---|---|
| `python -m pytest tests/v6/test_gate1_contracts.py tests/v6/test_gate1_policies.py tests/v6/test_gate1_authorization.py tests/v6/test_gate1_vertical_slice.py tests/v6/test_gate1_import_boundaries.py -q` | `27 passed in 0.16s` |
| `python -m pytest tests/v6 -q` | `34 passed in 0.16s` |
| `python -m compileall -q backend/automl/v6 tests/v6` | Exit 0, no output |
| `git diff --check` | Exit 0, no output |
| `python -m ruff check backend/automl/v6 tests/v6` | Not executed: Ruff is not installed (`No module named ruff`). |

Static import tests prove that `backend/automl/v6/` imports no legacy brain,
legacy agent, or legacy LLM package. The V6 implementation tree contains no
AutoGluon reference.

The test suite covers scripted binary, multiclass, and regression paths,
authorization refusal before files or adapter calls, policy immutability and
digest changes, class/row/completeness contracts, learner substitution refusal,
agent provenance failures, immutable artifacts, and failure checkpoints.
The suite also resolves every path named by the Gate 1 evidence record.

## Review

- Plan alignment: **PASS** — every Gate 1 deliverable is present; protected
  evaluation and production dispatch remain correctly deferred.
- System integrity: **PASS** — the implementation is isolated under
  `backend/automl/v6/` and does not import the legacy agent graph.
- Production readiness for Gate 1 scope: **PASS** — scripted failures are
  explicit, artifacts are immutable, and evidence cannot claim deployability or
  scientific validity.

No review issues were found.

## Remaining verification boundaries

- No real learner adapter has been executed; real-fit verification requires
  separate authorization.
- Gate 2 owns actual preprocessing, CPU learners, scheduling, prediction-store
  consumption, selection, ensembling, and calibration.
- Gate 3 owns protected Promotion/refit/Terminal authority.
- Gate 4 owns the live Ollama adapter and typed feature evaluator.
- Gate 5 owns production `v6_pipeline` dispatch.
