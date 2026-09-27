# G6-S24C-PRE9 PRE-REGISTRATION CONTRACT REMEDIATION REPORT

Performance-blinded, non-confirmatory engineering remediation. This report describes a versioned read-only qualification contract. No Q1 restart, final preparation graph, scientific specification, real authority, or live generation occurred.

## A. Status

- `STEP_STATUS: PASS`
- `FINAL_CLASSIFICATION: PRE_REGISTRATION_CONTRACT_REMEDIATED`

## B. Root Cause

- `OLD_REQUEST_SCHEMA: vixana.v6.pre-registration-qualification-request/1.0`; `OLD_RESULT_SCHEMA: vixana.v6.pre-registration-qualification-result/1.0`.
- `EXACT_GAP`: the V1 parser rejects post-PRE8 fields, and the V1 qualifier validates roster/runtime/context/inventory/parity but cannot bind spec-v3, authority-v2, model/runtime, attestor, readiness-policy, or prospective resource identities. The failed Q1-R7 report remains historical evidence.
- Forensic trace before editing covered the parser/result/qualifier, its Q1-R6 driver and test call sites, canonical digests, successor v3/v2 parsers, PRE8 identity builders, readiness verifier, and resource policy. Production changes were confined to `successor_qualification.py` and new `successor_qualification_v2.py`.

## C. Legacy V1

- `V1_CHANGED: NO` in accepted field set and result dataclass. V1 does not accept V2 fields. Production V1 qualification is confined to its historical runtime domain; synthetic V1 fixtures retain their development-only path.
- `HISTORICAL_Q1_R6_COMPATIBILITY: V1 request parses; V1 result remains constructible under its original fields`.
- `HISTORICAL_DIGESTS_CHANGED: NO`. Q1-R6 V1 request canonical digest `82fb93590f1c7fd953b3dd0146c808c9b6f68b5b63f09e7a4e9661d3e3fdcf42`, raw SHA `4d6f01d3da7b835f26d192e663ef6076a334686b203873cc749c6a444f5a8664`; result canonical digest `ba099126cb13ec40db2d03cafeac7aef26038f11e45262e3bdf7150dd551c20c`, raw SHA `f1ad7e310c49b22a2f92b18a2a4741d05b22e3a77fa2889f194ea85bebc059a5`.

## D. Request V2

- `SCHEMA: vixana.v6.pre-registration-qualification-request/2.0`.
- `MANDATORY_FIELDS`: all V1 final-preparation fields plus runtime source file count, successor spec-v3 schema, workload authorization-v2 schema, runtime-bundle identity, model-metadata identity, generation-semantics identity, external attestor identity, model-readiness policy identity, resource-policy identity, and a sealed stable-model-identity source reference. The source reference is inside the cryptographically bound request and is checked in the qualifier.
- `DEFAULTS: 0`. Exact field sets reject unknowns and omissions. The request carries stable identities only: no boot ID, PID, process start ticks, receipt timestamp, or receipt age.

## E. Result Contract

- `OLD_SCHEMA: vixana.v6.pre-registration-qualification-result/1.0`.
- `NEW_SCHEMA: vixana.v6.pre-registration-qualification-result/2.0`.
- `VERSIONING_DECISION`: V2 result has an explicit new dataclass and records every new verified identity, runtime file count, stable source digest, and synthetic structural capability digest. V1 result shape and historical artifact remain unchanged.

## F. Spec Contract

- `SPEC_SCHEMA: vixana.v6.successor-execution-spec/3.0`.
- `STRUCTURAL_VERIFICATION`: the V2 qualifier builds an in-memory `DEVELOPMENT_TEST` synthetic spec from the read-only graph and stable source, invokes the production parser, and confirms omission of each required post-PRE8, worker, and timeout field is rejected. It creates no final ExperimentSpecification or final treatment digest.

## G. Authorization Contract

- `AUTH_SCHEMA: vixana.v6.successor-workload-authorization/2.0`.
- `STRUCTURAL_VERIFICATION`: an in-memory synthetic development authorization lists one planned fit per task and exact logical/physical Arm3 slots for the projection's model-admissible tasks, with an empty repair set. The production authority parser and runner binding validator check it; missing required fields and a count-equal wrong physical slot are rejected. No real authority is minted.

## H. Runtime / Model Bindings

- `RUNTIME_BUNDLE: edc70bc7f08bdc0626bdccac2049ca4ba07ea8aea628f9b8df6315d61434c51e`.
- `MODEL_METADATA: 36e41d41a2d34ae5653fbe6275a5a8e0d1d2e6731afbd570edca1bc1a2778ced`.
- `GENERATION_SEMANTICS: df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21`.
- `ATTESTOR_IDENTITY: 1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850`.
- Production source verification passed against installed attestor bytes, installed Ollama bundle, and local version/tags/show metadata APIs. It does not rely on a short-lived root receipt; execution readiness remains a separate gate.

## I. Readiness Policy

- `SCHEMA_OR_IDENTITY: vixana.v6.model-runtime-readiness-policy-binding/1.0` wrapping existing `vixana.v6.ollama-runtime-readiness-policy/1.0` semantics.
- `DIGEST: caf3fac68fb4a69f61db6a606522b5cb66d949c9078cc963e66d57dde5fe3f08`.
- `BOUND_SEMANTICS`: fixed `/var/lib/vixana/ollama_runtime_readiness.json` path, root ownership and non-writability, exact attestor SHA, boot/PID/starttime binding, fixed service/listener/executable/library paths, empty behavior-relevant environment, installed bundle rehash, live version/tags/show rechecks, and maximum age 120 seconds. No volatile receipt instance is included.

## J. Resource Policy

- `SCHEMA: vixana.v6.successor-prospective-resource-binding/1.0`, wrapping the existing worker `vixana.v6.resource-execution-policy/2.0`.
- `DIGEST: 64012c1510cc08ac770b007e733a6767601db7434f885909e698da836da6317d`; underlying worker policy digest `069b74e4cdfe86ec7a730d3d4f1bd686ef47bbacf0ab57f4a3d0e6865fd2028e`.
- `FROZEN_VALUES`: input 734003200, control 33554432, residual 524288000, model artifact 104857600, memory 8589934592 bytes; worker watchdog 120 seconds; model request timeout 300 seconds. Existing CPU, batch, reserve, memory mode and thread controls are included in the canonical worker policy. No value was selected or changed.

## K. Qualifier Enforcement

- `VERIFIED_FIELDS`: runtime digest and file count; all legacy graph references and underlying source/split/parity identities; exact V2 stable source reference; fixed PRE8 model/bundle/metadata/semantics/attestor candidates; installed attestor/bundle and local metadata in production; deterministic readiness/resource bindings; synthetic spec-v3/authority-v2 parser capability and exact slots.
- `SIDE_CAR_REQUIRED: NO`. Request and result directly carry the post-PRE8 digests; the referenced stable source is itself a request-bound artifact.

## L. Negative Matrix

- V2 rejects missing new fields, unknown fields, wrong field types, wrong spec/auth schema, changed runtime/file count, changed bundle/metadata/semantics/attestor/readiness/resource identities, changed roster/context/inventory/parity/split binding, changed or misreferenced stable source, duplicate JSON keys, nonfinite JSON, and V1 augmented with a V2-only field. Synthetic capability checks reject missing spec/authority fields and count-equal wrong slots. The full result is recorded in the test gate below.

## M. Scientific Behavior

- `SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED: NO`. Prompt, feature identity, routing, generation request, materialization, split, learner, statistics, and existing worker policy source files were not edited. The new resource descriptor represents the already-selected values.

## N. Security

- V1/V2 dispatch is exact. Production V1 cannot qualify a new runtime. V2's referenced source stays within the trusted preparation root and has a canonical/raw digest. Production qualification compares it with fixed PRE8 candidates, root-owned installed attestor bytes, actual installed bundle and loopback metadata APIs. A mutable sidecar cannot silently substitute identity. The trusted-root and trusted-root-administrator assumptions remain; active serving-process readiness is checked separately at execution.
- `REACHABLE_HIGH_OR_BLOCKER_FINDINGS: 0` in the reviewed V2 request/result and stable-source boundary. The local metadata API is a stable-identity check; fresh privileged process/listener readiness remains a separate execution check.

## O. Tests

- `TARGETED: 138 passed` across successor runner/pre-registration, PRE9, PRE8 identity/slots and model-send durability; `FULL_V6: 1447 passed in 365.44 seconds`; `COMPILE: PASS`; `DIFF_CHECK: PASS`.
- `LINT/TYPECHECK/SECURITY SCANNERS: ruff, mypy, pyright, bandit, semgrep unavailable on PATH`.

## P. Q1-R7 Disposition

- `Q1_R7_CLASSIFICATION: FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`; `Q1_R7_MODIFIED: NO`. Its report raw SHA was `04e66fbc40920831ef134d3914692d0cf408f8a6d6f30191261844bc95012a00` before PRE9 and remains a historical failure record.

## Q. Runtime Transition

- `OLD_RUNTIME: 4167f686b1915ca5119bcf4c42234a47acb675acf2c3192939755b8c188821b2`.
- `NEW_RUNTIME: 2413a59edbc0316df597d4ae820f4f77df23b38e4699df3607811ba686bec021`; `NEW_FILE_COUNT: 76`. The sealed RuntimeSourceIdentityManifest/v2 is `backend/outputs/successor_preparation/pre9/post_pre9_runtime_source_manifest.json`, raw SHA `9e69185e6241bc8f47dfddb7c82e2054cf867cf34a4dc410e056739d104ac0ec`.
- `TRANSITION_RECORD_DIGEST: d1fde7bd8b7ccf2f269a03d91422e702d504041c3eff3644413fc85423001de0` at `backend/outputs/successor_preparation/pre9/runtime_transition.json`. It records that PRE8-R2 was not invalidated and Q1-R7 remains failed.

## R. Side Effects

- `LIVE_MODEL_GENERATION_REQUESTS=0`; `CONFIRMATORY_FITS=0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS=0`; new confirmatory MetricEvidence, TaskEffectEvidence and ComparisonEvidence `=0`; `REAL_WORKLOAD_AUTHORIZATION_CREATED=0`; `SCIENTIFIC_EXPERIMENT_SPECIFICATION_CREATED=0`; `V4_ARTIFACT_MODIFICATIONS=0`.
- Metadata-only local APIs and synthetic temporary test fixtures were used. The installed root helper was not invoked.

## S. Readiness

- `READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: YES`, under the new 76-file runtime and a new Q1 attempt.
- `READY_FOR_S24C_FREEZE: NO`.

## T. Stop

- `NEXT_STEP_STARTED: NO`
- `STOP_MARKER: READY_FOR_HUMAN_REVIEW`.
