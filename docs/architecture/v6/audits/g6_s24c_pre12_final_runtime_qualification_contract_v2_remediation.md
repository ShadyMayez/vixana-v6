# G6-S24C-PRE12 FINAL RUNTIME QUALIFICATION CONTRACT V2 REMEDIATION REPORT

## A. Status

STEP_STATUS: FAIL  
FINAL_CLASSIFICATION: `SECURITY_BLOCKER_REMAINS`

PRE12 is an engineering contract change. It creates no real final qualification, scientific specification, treatment digest, or freeze record. Post-implementation review found a managed terminal-outcome reconciliation blocker after the runtime seal. The seal rule forbids further production source edits in PRE12, so the new contract is incomplete and the next qualification is not authorized to start.

## B. Q1-R10 Root Cause

`verify_scientific_bindings()` accepted a success-shaped qualification `/1.0` without PRE11 provenance or a physical-fit census. There was no production qualification builder/parser. Q1-R10 stopped before expensive work. The immutable early-stop evidence remains at canonical `09d6b3aef23a5b9badb31269da0fa78da5db1c60894f039301d4fd98ca3eed17`, raw SHA-256 `c3a032c48abfa6658b65465efc0c7098ff2cef585d02e25aa4d68ee98f29d49d`.

The pre-edit reader and artifact trace is in `g6_s24c_pre12_forensic_trace.md`.

## C. Qualification V1 Historical Contract

`vixana.v6.final-successor-runtime-qualification/1.0` remains historical. Q1-R8's 76-file qualification artifact and its `/1.0` scientific/freeze readers were not rewritten. V1's historical absence of PRE11 evidence is not reinterpreted as a new failure. Q1-R8 does not qualify the post-PRE12 runtime.

## D. Qualification V2 Architecture

SCHEMA: `vixana.v6.final-successor-runtime-qualification/2.0`.

PARSER: `parse_final_runtime_qualification_v2` and strict JSON parser enforce exact top-level/nested keys, types, version, fixed evidence-reference names, safe immutable paths, digests, counts and success invariants.

BUILDER: `build_final_runtime_qualification_v2` derives runtime identity/file count from the manifest and all census summaries from the parsed census. A final record requires trusted-root verification of the referenced files.

VERIFIER: `verify_final_runtime_qualification_v2` checks the bound manifest, census identity, every redundant census summary, all evidence raw/canonical references and the current runtime source. For final records it reads the actual census and independently rebuilds the census twice from preserved execution roots. The review blocker below shows a defect in the underlying PRE11 scan that independent identical scans do not detect.

## E. Qualification V2 Required Fields

V2 explicitly requires the step/classification/mode, source identity/count and zero source changes; clean pre-freeze state and zero confirmatory side effects; execution/authorization schemas; model generation, metadata, bundle, attestor and readiness policy identities; resource policy, roster identity/count, pre-registration schemas and references; context, inventory, feature identity, parity and materialization bindings; request slots, resource matrix parameters; fixed security, test, readiness, isolation, crash and historical evidence references; and the complete structured physical-fit section. The model name/digest/server are transitively bound through the required generation-semantics artifact and scientific V2 cross-check.

Historical Q1-R8 evidence keys are retained as fixed reference names, with new Q1-R9, Q1-R10 and PRE11 transition references. Evidence that was raw-only or lacked a JSON schema in Q1-R8 must be represented by a versioned JSON artifact for future V2 qualification; historical files are unchanged.

## F. Physical-Fit Census Binding

PRE11 had an unversioned summary, so PRE12 adds `vixana.v6.physical-fit-census/1.0`. It contains confined execution roots, sorted unique fit identities, one provenance class and purpose per fit, digest-bound STARTED and terminal evidence, purpose counts, and all PRE11 summary counters plus `unknown_artifacts`. Managed fault terminalization can bind the exact Gate6 terminal ledger receipt when the worker did not write a FINISHED record.

The parser rejects missing/extra fields, duplicate identities, dual/unknown provenance, unresolved outcomes, inconsistent class/purpose/outcome totals, and nonzero unresolved/duplicate/unprovenanced/unknown-artifact counts. The root verifier checks raw and canonical identities of physical records, including PRE11 nanosecond timestamps normalized to decimal strings for RFC 8785 digest calculation, then rescans the roots. The original record bytes are also SHA-256 bound. Qualification V2 must exactly equal the census for total, classes, purpose, completed, failed, fault terminal, unresolved, duplicate, unprovenanced and unknown-artifact values. However, the current census does not reconcile a managed physical FINISHED outcome with the corresponding authoritative Gate6 terminal ledger outcome; see P.

## G. Success Invariants

A success-shaped V2 record structurally requires ready=true; frozen=false; no real final spec, treatment digest, authority, commitment or canary; zero live generation, confirmatory fits, evaluator calls, new confirmatory evidence and source modifications; zero reported census defects; and census reproduction. A final artifact additionally requires a trusted root, N=58 materialization/parity counts, 222 logical/physical slots, zero repair slots and at least 50 resource workers. Synthetic development fixtures cannot qualify a frozen scientific specification. The managed terminal reconciliation blocker means these checks are insufficient for final success.

## H. Scientific Specification Versioning

V1: `vixana.v6.final-scientific-experiment-specification/1.0` still requires qualification `/1.0`.

V2: `vixana.v6.final-scientific-experiment-specification/2.0` uses the same exact PRE10 scientific field tree and checks; its runtime qualification reference must be `/2.0`. No population, treatment, statistical, missingness or resource choice changed.

QUALIFICATION_REQUIREMENT: The V2 binding verifier parses/verifies qualification V2 before checking runtime, roster, context, inventory, pre-registration, model/generation, execution/authorization, parity and resource cross-bindings. A frozen V2 spec requires a final, root-verified qualification.

## I. Freeze Record Versioning

V1: `vixana.v6.s24c-scientific-freeze-record/1.0` remains tied to spec/qualification V1.

V2: `vixana.v6.s24c-scientific-freeze-record/2.0` requires spec/qualification V2, the full-spec treatment digest, the inherited pre-registration/runtime/transition/state fields, and active scientific graph verification. A final freeze requires trusted-root reading of the exact bound spec and evidence graph. PRE12 created no real freeze record.

## J. Scientific Binding Verification

The V2 branch of `verify_scientific_bindings` requires a complete graph including runtime manifest and physical-fit census, calls the strict qualification verifier, then performs the existing PRE10 cross-artifact checks and V2 roster/resource/generation bindings. `verify_scientific_bindings_from_root` reads raw/canonical-bound artifacts through confined paths and invokes trusted-root qualification verification. V1 dispatch remains explicit.

## K. Treatment Digest Preservation

`scientific_treatment_digest_v2` hashes the complete validated V2 scientific specification. Only synthetic development fixtures were hashed. No real Tier-C treatment digest was minted.

## L. Version Compatibility Matrix

Historical qualification V1 plus scientific spec V1 and freeze V1 remains accepted in synthetic/historical tests. Qualification V2 is rejected by spec V1; qualification V1 is rejected by spec V2. Freeze V1 rejects V2 references and freeze V2 rejects V1 references. No auto-upgrade or downgrade path exists.

## M. Negative Matrix

Tests reject missing PRE11/census sections, changed census count/class/outcome values, nonzero defects, false reproduction, wrong source count, execution/authorization schemas, roster/resource and context/inventory/pre-registration bindings, success-field spoofing, version mixing, duplicate JSON keys, nonfinite JSON, unknown nested keys, unsafe/mutable paths, duplicate fit IDs and raw/canonical substitution. The root-backed test detects a changed source file after qualification construction.

## N. Builder Round-Trip

The production builder constructs a complete synthetic V2 fixture. JSON parse, canonical bytes and digest round-trip identically. A separate root-backed synthetic build writes digest-bound test-only fit census and runtime artifacts, verifies all bound evidence, and rejects changed census raw/canonical hashes and changed source. The mixed census test reconstructs direct, managed completion and managed fault-terminal fits.

## O. Scientific Behavior Preservation

SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED: NO  
STATISTICAL_METHOD_CHANGED: NO  
DATASET_POPULATION_CHANGED: NO  
MODEL_GENERATION_BEHAVIOR_CHANGED: NO  
RESOURCE_POLICY_CHANGED: NO  
AUTHORITY_BUDGET_CHANGED: NO

Changes are restricted to evidence-contract/versioning logic and synthetic tests.

## P. Security

Reviewed V1/V2 confusion, success-field/count spoofing, census and sidecar substitution, duplicate keys, nonfinite data, symlink/path traversal, mutable references, provenance-class confusion, missing census and runtime/pre-registration substitution. Fixed schema dispatch, exact fields, digest-bound reads, trusted-root reconstruction and cross-binding reject the tested cases.

REACHABLE_HIGH_OR_BLOCKER_FINDINGS: 1. A synthetic managed fit with physical FINISHED=`COMPLETED` and authoritative Gate6 terminal ledger outcome=`INTEGRITY_FAILED` was accepted by both `census_physical_fits` and `build_physical_fit_census_v1` as completed with zero unresolved/unprovenanced defects. The probe changed a synthetic terminal ledger payload and recomputed its digest; it did not touch historical evidence. The root cause is that the completed-fit branch checks the existence of the terminal receipt but does not compare its outcome to the physical FINISHED outcome. Repeating the scan returns the same incorrect answer. This blocks final qualification. Sealed stop evidence: `backend/outputs/successor_preparation/pre12/pre12_security_review_stop.json`, canonical `64b3721f6f7bcae924a42cbc1ef882ace82643fc0313bc893f08d8c42bd44f2a`, raw SHA-256 `01a9621d2805073631e1e4fb4ac50acd5286d2127599eeb2d326391c0c2da712`. PRE11's authority and fit choke points were not edited in PRE12.

## Q. Tests

TARGETED: 121 PRE10/PRE11/PRE12 tests passed after the final source edit. The later review probe exposed a missing negative case; the passing suite does not close that defect.

FULL_V6: 1,569 passed, 0 failed, 24 sklearn FutureWarnings in 369.06 s. Final log: `backend/outputs/successor_preparation/pre12/full_v6_pytest_final.log`; preserved basetemp at `/tmp/vixana-pre12-test-execution-final`. An earlier full run used an in-repository basetemp and had 101 setup errors because development fixture mode explicitly requires `/tmp`; it was rerun successfully with the correct root.

COMPILE: `python -m compileall -q backend/automl/v6 tests/v6` passed.

DIFF: `git diff --check` passed.

OPTIONAL_TOOLS: Ruff, mypy and Bandit were unavailable; targeted negative tests and source review were used.

Verification artifact: `backend/outputs/successor_preparation/pre12/pre12_verification.json`, canonical `f9e18132026975fd8e9b6c47090400ff6a166f2ee8ad91b8f5ac51e8a8100e20`, raw `825310120079189e72657c2b5b0f2c39f3ec8460d24f98b95ac285eaf65d5b37`.

## R. Q1-R10 Historical Disposition

Q1-R10 remains `FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`. It is neither invalidated nor converted to pass. PRE11 remains valid. PRE12 implements the versioned contract but does not close its security review; it is not another qualification attempt.

## S. Runtime Transition

OLD_RUNTIME: `0b5271a244b074e29cca98b31d5bc37603957a2f71f7abefffda9b1e665764c6` (78 files).

NEW_RUNTIME: `3114a5e94cc9aa73c1ebf8743bbf3285bc1de3dd3e91bdd0fdb5c83407e439ee`.

NEW_FILE_COUNT: 79.

The sealed v2 manifest is `backend/outputs/successor_preparation/pre12/post_pre12_runtime_source_identity_manifest_v2.json`, raw SHA-256 `14fb174299cce72c6bcbab1e6cb8124a714959a3377064ce7754633660d675b7`. Its internal source identity differs from the canonical hash of the whole JSON including the embedded identity; the transition records both.

TRANSITION_DIGEST: `07fd7408fb69a8b1222af2e873ef326ae13df58ebb3404af170d46663764a974` (raw SHA-256 `328d9a9144a6db5325947d8ac8f0f291bc6ef65257df62c0354c69b3f95973b6`), sealed at `backend/outputs/successor_preparation/pre12/pre12_runtime_transition.json`. No production source edit followed the seal.

## T. Side Effects

CONFIRMATORY_FITS: 0  
LIVE_MODEL_GENERATION_REQUESTS: 0  
CONFIRMATORY_EVALUATOR_INVOCATIONS: 0  
NEW_CONFIRMATORY_METRIC_EVIDENCE: 0  
NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE: 0  
NEW_CONFIRMATORY_COMPARISON_EVIDENCE: 0  
REAL_FINAL_RUNTIME_QUALIFICATION_CREATED: 0  
REAL_FINAL_SCIENTIFIC_SPECIFICATION_CREATED: 0  
REAL_FINAL_TREATMENT_DIGEST_CREATED: 0  
REAL_S24C_FREEZE_RECORD_CREATED: 0  
REAL_WORKLOAD_AUTHORIZATION_CREATED: 0  
SCIENTIFIC_EXECUTION_COMMITMENT_CREATED: 0  
CANARY_STARTED: 0  
V4_ARTIFACT_MODIFICATIONS: 0

Automated tests exercised TEST_ONLY real fits with PRE11 provenance; these are nonconfirmatory.

## U. Readiness

READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: NO; the managed terminal-outcome reconciliation blocker remains.  
READY_FOR_S24C_FREEZE: NO.

## V. Stop

NEXT_STEP_STARTED: NO  
STOP_MARKER: `READY_FOR_HUMAN_REVIEW`

The sealed 79-file runtime remains a historical PRE12 candidate. Resolving the blocker requires a separate production-source remediation and a new runtime identity; PRE12 makes no source edit after its seal.
