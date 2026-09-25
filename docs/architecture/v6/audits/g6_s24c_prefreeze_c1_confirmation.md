# G6-S24C-PREFREEZE-C1 CONFIRMATION REPORT

Read-only, performance-blinded, non-confirmatory audit of qualified runtime `9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4`. No S24C freeze or scientific execution occurred.

## A. Status

- `STEP_STATUS: STOPPED_AT_PREFREEZE_BOUNDARY`
- `FINAL_CLASSIFICATION: MULTIPLE_PREFREEZE_BLOCKERS`
- Blockers: `MODEL_TREATMENT_IDENTITY_INCOMPLETE` and `AUTHORITY_COORDINATE_BINDING_INSUFFICIENT` for successor model requests. The public Gate 6 fit commitment itself uses exact ordered fit IDs; the successor request authority still has only count ceilings.

## B. Watchdog

- `FINAL_DECISION_SECONDS: 120` (prospective; not executed or serialized as the final policy).
- `RATIONALE_CLASSIFICATION: PROSPECTIVE_RESOURCE_DECISION`. Q1-R6's 50/50 isolated worker matrix measured maximum wall `10.039916628 s` ([qualification report](g6_s24c_q1_r6_final_runtime_qualification.md), [matrix](../../../../backend/outputs/successor_preparation/q1_r6/resource_matrix_summary.json)). The qualified Arrow path and lack of adaptive retry support a substantial margin and faster hung-fit detection. The 100 MB/s cold-read calculation is sensitivity analysis, not a guaranteed throughput floor or worst-case runtime.

## C. Crash Evidence

- `MID_FIT_INJECTION: YES`; `DID_REAL_CRASH_QUALIFICATION_INCLUDE_FAILURE_DURING_AN_IN_FLIGHT_FIT: YES`.
- `LIFECYCLE_POINTS: after_intent; after_popen_before_started; during_fit; before_finish; after_finish`.
- `CLEAN_BOUNDARY_ONLY: NO`.
- The [Q1-R6 copied test](../../../../backend/outputs/successor_preparation/q1_r6/test_q1_r6_outer_isolation.py) waits for `fit_started.json`, asserts `fit_completed.json` is absent, then kills the coordinator and reconstructs authority. The [sealed crash evidence](../../../../backend/outputs/successor_preparation/q1_r6/crash_outer_authority_evidence.json) records all five boundaries, four passing tests, zero duplicate physical launches, and zero reclaimed consumed authority; its [test log](../../../../backend/outputs/successor_preparation/q1_r6/q1_r6_isolated_crash_outer.log) reports 4 passed.

## D. Context

- `REGENERATED: YES`; `CONTEXT_PROJECTION_REGENERATED_UNDER_Q1_R6_RUNTIME: YES`.
- `REUSED: NO`; `CONTEXT_PROJECTION_REUSED_FROM_PREDECESSOR: NO`.
- `PROMPT_PAYLOAD_COUNT: 58`; 58 files exist in the Q1-R6 prompt directory, with routing 37 model admissible / 21 context fallback.
- `DIGESTS: canonical 67a7b5ed77cb267f4730831c43ad78533f8734b9ea996bf6e43401af68889da1; raw SHA-256 67626a4915c31c0d017f66d1a820f3cf8c3f3a79ef94507fb5242d8987a5fb57`. Both were checked against the [projection](../../../../backend/outputs/successor_preparation/q1_r6/context_projection.json). The [Q1-R6 builder](../../../../backend/outputs/successor_preparation/q1_r6/build_context.py) reads the fresh materialization journal and manifests, writes task prompt payloads, and refuses an existing projection. It compares routing with the predecessor but does not copy the predecessor projection.

## E. Authority

- `VALIDATION_LEVEL: EXACT_ORDERED_FIT_COORDINATES; MODEL_REQUEST_COORDINATES_COUNT_ONLY`.
- `NEGATIVE_CASES: count-equal wrong fit IDs, subset, superset, and reordered IDs fail in tests/v6/test_s24c_pre1_authority.py; duplicate commitment IDs are rejected by the ExecutionCommitment constructor; wrong task and forged/unregistered commitment fail; wrong experiment/specification digest and closed/consumed cases fail in backend/automl/v6/gate6_authority.py.` Exact ordered IDs pass in the public durable registration test and Q1-R6 evidence.
- `COUNT_ONLY: NO for Gate 6 planned fit membership; YES for successor model request authorization`. The [successor authority schema](../../../../backend/automl/v6/successor_execution_contract.py) enumerates `planned_fits` but exposes `logical_request_max`, `physical_send_max`, and `repair_request_max` only. [Successor preflight](../../../../backend/automl/v6/successor_runner.py) checks fit source/split coordinates, then compares those request counts to spec ceilings. It does not bind exact planned model request IDs or request coordinates. The requested combined fit/request confirmation therefore fails.

## F. Model Transport

- `MODEL: qwen2.5-coder:3b-instruct-q4_K_M` in the qualified production [campaign driver](../../../../backend/automl/v6/tier_c_campaign.py) and [V4 treatment record](../../../../backend/outputs/protocol/tier_c_v4_treatment_identity.json). S24C has no frozen successor model specification yet.
- `FULL_MODEL_DIGEST: f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225` for that production model, per the V4 treatment record. This is a historical model artifact identity, not a new successor treatment digest.
- `RUNTIME_IDENTITY: production driver probes Ollama /api/version, /api/tags, and /api/show and compares a ModelRuntimeIdentity digest with its campaign manifest; an older inventory records runtime digest 39984eee3f391281bc589d25c6034386b9417c8b1af3226d19d3d762ebd5e687. The installed Ollama CLI reports 0.24.0, but this read-only audit did not probe the running server, and CLI version alone does not bind the serving process. Successor specification has no server version/build field and successor preflight only requires a resolved ModelRuntimeIdentity matching model/tokenizer/num_ctx/seed/generation digest; it does not compare server_runtime_identity to a frozen specification value.`
- `REQUEST_SCHEMA: HTTP POST http://127.0.0.1:11434/api/generate; JSON keys model, prompt, stream=false, format=<structured proposal schema>, options=<generation object>.` [DurableModelSender](../../../../backend/automl/v6/model_send_ledger.py) serializes with `json.dumps(payload, sort_keys=True, allow_nan=False)` and sets `Content-Type: application/json`.
- `EXPLICIT_GENERATION_PARAMETERS: seed=20260922, num_ctx=8192, temperature=0.0, top_p=1.0, top_k=1, num_predict=2048; stream=false and structured format are explicit top-level request fields.`
- `IMPLICIT_GENERATION_PARAMETERS: stop, repeat_penalty, repeat_last_n, min_p, typical_p, tfs_z, mirostat, mirostat_eta, mirostat_tau, num_keep, penalize_newline, plus any other server/model defaults supported by the actual serving runtime.` None appears in the production `options` object or the successor `generation_options` schema. A complete default inventory cannot be established from the sealed runtime artifacts without binding the serving runtime implementation and its effective model defaults.

## G. Model Default Binding

- `PARAMETER_CLASSIFICATION: A (explicitly serialized and eligible for spec binding): num_ctx, num_predict, seed, temperature, top_p, top_k, stream, format schema identity. B (implicit but fixed by already-bound runtime identity): none proven. C (implicit and not fully identity-bound): stop, repeat_penalty, repeat_last_n, min_p, typical_p, tfs_z, mirostat, mirostat_eta, mirostat_tau, num_keep, penalize_newline, and any further serving-runtime generation defaults.`
- `UNBOUND_GENERATION_PARAMETERS: the C group above`. The [successor model schema](../../../../backend/automl/v6/successor_execution_contract.py) accepts only the six numeric generation options plus stream and format schema digest. It has no frozen server-runtime identity field. [Successor preflight](../../../../backend/automl/v6/successor_runner.py) does not match the runtime server identity to a spec value. Thus omitted behavior cannot be justified as B. This is a blocking identity finding; no repair was attempted.

## H. Request Timeout

- `MODEL_REQUEST_TIMEOUT_SECONDS: 300` as the exact qualified production send candidate: `QUALIFIED_REQUEST_TIMEOUT_SECONDS = 300` in `tier_c_campaign.py`, passed directly to `DurableModelSender.send(..., timeout=...)`. The [V4 treatment record](../../../../backend/outputs/protocol/tier_c_v4_treatment_identity.json) also records 300. [Successor spec validation](../../../../backend/automl/v6/successor_execution_contract.py) requires a separate numeric `model_request_timeout_seconds`; no successor specification exists yet to freeze it.
- `DISTINCT_FROM_WORKER_WATCHDOG: YES`; the worker's prospectively selected 120 s is a separate resource-policy field. No timeout was changed or inherited in this audit.

## I. Experiment ID

- `CANDIDATE: TIER_C_ARM3_VS_ARM2_SUPERIORITY_V5_R6`.
- `COLLISION: NO known use found` in repository source, docs, tests, protocol/authorization artifacts, or matching output namespace paths. `CLOSED_NAMESPACE_COLLISION: NO`; `V4_NAMESPACE_ALIAS: NO`. The successor preflight specifically rejects V4 and closed `v4`/`n65` names.
- `CONFIRMED: provisionally available; no namespace created`. This is a name availability result, not treatment identity authority.

## J. Resource Policy Values

- `INPUT: 734003200 bytes`; `RESIDUAL: 524288000 bytes`; `MODEL_ARTIFACT: 104857600 bytes`; `CONTROL_BUNDLE: 33554432 bytes`; `MEMORY: 8589934592 bytes`; `WATCHDOG: 120 seconds`; `MODEL_REQUEST_TIMEOUT: 300 seconds candidate, independently sourced`.
- [ResourceExecutionPolicy/v2](../../../../backend/automl/v6/gate6_resources.py) has separate fields for input, residual/cache, model artifact, control bundle, memory, and per-attempt wall. The [Q1-R6 policy](../../../../backend/outputs/successor_preparation/q1_r6/qualification_resource_policy.json) already carries the listed byte values at qualification-only watchdog 600 s. Its validation permits a positive 120 s wall against the 18000 s batch and 60 s reserve. The model request timeout belongs to the separate successor spec field. No final policy or digest was generated.

## K. Statistical Edge Case

- `ZERO_VARIANCE_RULE: zero between-task sample variance -> METHOD_ASSUMPTIONS_UNSATISFIED`, with `SAMPLE_VARIANCE_ZERO` diagnostic and no inferential result, as implemented in [gate6_statistics.py](../../../../backend/automl/v6/gate6_statistics.py). No assurance that zero variance is impossible or unlikely is adopted.

## L. Source Changes

- `PRODUCTION_SOURCE_MODIFICATIONS: 0` during this audit. Existing unrelated worktree changes were preserved. This report is the only new file from this step.

## M. Readiness

- `READY_FOR_S24C_FREEZE: NO`. Both exact successor model request authority and complete model/default runtime identity require resolution before the freeze act. No remediation is authorized in C1.

## N. Stop

- `NEXT_STEP_STARTED: NO`
- `STOP_MARKER: READY_FOR_HUMAN_REVIEW`
