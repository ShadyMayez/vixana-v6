# G6-S24C-PRE11 PHYSICAL FIT PROVENANCE REMEDIATION REPORT

## A. Status

STEP_STATUS: PASS

FINAL_CLASSIFICATION: PHYSICAL_FIT_PROVENANCE_REMEDIATED

## B. Q1-R9 Root Cause

Q1-R9 remains `FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`.
Its accounting identified at least 73 physical fits: 9 representative, 50
resource, and 14 test-only. Three direct child executions crossed a real learner
fit boundary without Gate6 receipt pairs. The old count was a minimum; the
forensic trace also found a direct real CatBoost adapter test that the prior
accounting did not enumerate. No Q1-R9 artifact or receipt was changed.

## C. Fit Choke-Point Map

The prior-to-edit trace is in
`docs/architecture/v6/audits/g6_s24c_pre11_fit_choke_point_map.md`.
Four real adapters share five concrete estimator fit branches. Managed worker
fits, direct child tests, direct real adapter tests, and fake/scripted paths
are separately classified. No UNKNOWN path remains in the reviewed V6 source
and test surface.

## D. Provenance Architecture

GATE6_PROVENANCE: The parent obtains a genuine Gate6 STARTED receipt before
creating a request-bound proof. The real child validates that proof, then
writes a physical STARTED record before the estimator call. It writes a
physical FINISHED record at a normal response. Gate6 authorization, commitment,
physical worker identity, and terminal receipts remain in the existing ledger.
Proof persistence failure kills the child and writes an INTEGRITY_FAILED
FINISHED receipt without fitting.

TEST_ONLY_PROVENANCE: A direct test parent writes a bound, immutable intent
before launch and uses the explicit `--test-only-direct` child mode. The child
validates request, nonce, model configuration, work directory, and test domain.
Its physical STARTED and FINISHED records are separate from Gate6 receipts.
Direct real adapter tests use the same physical record class in the test
process. A missing provenance context fails before a real backend `.fit()`.

SEPARATION: A worker refuses a test-only intent and Gate6 proof for the same
request. Test-only records do not grant scientific authority or satisfy any
Gate6 authorization or execution commitment. Production calls do not use the
direct test CLI mode.

## E. Test-Only Provenance Contract

SCHEMA: `vixana.v6.test-only-physical-fit-provenance/1.0`; direct parent intent
is `vixana.v6.test-only-physical-fit-intent/1.0`. Gate6 physical execution
records and parent proofs use distinct versioned schemas.

FIELDS: The strict parser rejects unknown/missing fields. Records bind fit
identity, nonce, test run/identity, purpose, execution mode, worker source SHA,
request/input/model configuration identity, learner, work directory, PID,
Linux process start token, start and finish timestamps, outcome, failure class,
model and prediction path/raw SHA when emitted, and explicit
`nonconfirmatory=true`, `scientific_authority=false`,
`scientific_evidence=false` for test-only provenance.

DURABILITY_ORDER: Atomic exclusive, fsynced intent precedes child launch;
atomic exclusive physical STARTED precedes backend `.fit()`; immutable
FINISHED follows response/artifact verification. The test parent may
terminalize a verified dead direct child only as `FAULT_INJECTED_TERMINAL`;
it cannot claim success. A Gate6 killed child can be classified from its
linked terminal ledger receipt. Started records are never deleted or reclaimed.

## F. Gate6 Preservation

The managed path still requires registered authorization, exact commitment
membership, launch intent, physical identity, STARTED receipt, and terminal
FINISHED receipt. The new proof references the actual STARTED receipt digest;
it is not a replacement for that receipt. Managed isolation tests and the
S20C regression test passed. Proof-write failure has a dedicated regression
that checks terminal FINISHED and zero fit.

## G. Exhaustive Fit Census Contract

`census_physical_fits` scans physical STARTED/FINISHED records, Gate6 start and
finish ledger entries, Gate6 proofs, and model/prediction artifacts. It reports
`total_real_physical_fits`, `gate6_managed_fits`, `test_only_direct_fits`,
`by_purpose`, `completed`, `failed`, `fault_injected_terminal`, `unresolved`,
`duplicates`, and `unprovenanced`. A clean qualification requires the last
three counts to be zero. Missing or mismatched artifact hashes and unknown
model/prediction artifacts fail census. Gate6 fault terminalization requires a
matching real STARTED receipt and a non-success FINISHED receipt. The mixed
synthetic census verifies managed completion, managed fault terminal, and
direct completion, plus duplicate/missing/unknown negative cases.

## H. Three Known Direct Tests

NEW_FITS: 3 prospective direct child physical fits, one reference worker and
two independent invocations of the synthetic outer test. The final sealed
census is `backend/outputs/successor_preparation/pre11/direct_fit_reexecution_census_final_verified.json`.

PROVENANCE: 3 unique test-only identities, 3 immutable STARTED records,
3 immutable FINISHED records, 3 verified model SHAs, 3 verified prediction
SHAs. Direct work directories contain zero Gate6 proofs, authorizations, or
scientific commitments. Each outer test also runs three *separate* managed
isolation fits; across all three invocations the census counts 9 physical
fits: 3 direct and 6 managed. Every invocation has zero duplicates,
unresolved fits, or unprovenanced artifacts.

RESULT: All three direct tests passed. These are new PRE11 executions and do
not repair Q1-R9 historically.

## I. Direct Adapter Audit

The real S20C CatBoost regression adapter test now uses test-only provenance.
Other direct adapter tests patch estimator classes with plain mocks and do not
run physical backend fits. A mock wrapper or side effect capable of reaching a
real fit is rejected. The manual large-data direct child tool now creates a
test-only intent and invokes explicit direct mode.

## J. Crash / Terminalization Semantics

Managed crashes use the authoritative parent/reconstructed Gate6 terminal
receipt. A physical STARTED record without a worker FINISHED record is a
fault terminal only when the matching Gate6 receipt proves a non-success
terminal outcome. Otherwise it is unresolved. Direct test crashes require the
test parent to prove child death, exact PID, and nonzero exit; parent-written
finish states are visibly marked `TEST_PARENT` and can only be fault terminal.

## K. Negative Matrix

Tests cover missing provenance before backend fit; unknown class/schema and
fields; duplicate start/finish; finish without start; wrong PID, process start
token, nonce, request and input identity; wrong model and prediction SHA; path
traversal; symlink work directory; locked evaluation; Gate6/test-only class
collision; one fit in both classes; and an unrecognized model artifact. All
fail closed or produce nonzero census defects.

## L. Scientific / Authority Isolation

Direct mode is explicit, request-bound, `DEVELOPMENT_TEST` only, and rejects
LOCKED_EVALUATION or confirmatory scope. The synthetic outer fixture exception
is confined to the outer-isolation test module and local fixture paths. Test-only
records cannot create or substitute for WorkloadAuthorization,
ExecutionCommitment, MetricEvidence, TaskEffectEvidence, ComparisonEvidence,
or a final scientific artifact.

## M. Scientific Behavior Preservation

SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED: NO

STATISTICAL_METHOD_CHANGED: NO

DATASET_POPULATION_CHANGED: NO

MODEL_GENERATION_BEHAVIOR_CHANGED: NO

RESOURCE_POLICY_CHANGED: NO

AUTHORITY_BUDGET_CHANGED: NO

Only fit provenance, accounting, worker entry validation, and test tooling
changed. Estimator parameters and scientific execution paths are unchanged.

## N. Q1-R9 Historical Disposition

`backend/outputs/successor_preparation/pre11/q1_r9_historical_transition_final_verified.json`
records: Q1_R9_CLASSIFICATION =
`FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`;
Q1_R9_INVALIDATED = false; Q1_R9_CONVERTED_TO_PASS = false;
Q1_R9_HISTORICAL_MINIMUM_FIT_COUNT = 73;
Q1_R9_UNPROVENANCED_DIRECT_FITS = 3;
RETROACTIVE_RECEIPTS_CREATED = false. Reason:
`TEST_ONLY_DIRECT_FIT_PROVENANCE_REMEDIATION`.

## O. Tests

TARGETED: Provenance negative/mixed matrix, managed worker, direct reference,
outer isolation, S20C real CatBoost, and proof-write failure regressions pass.
The final three direct cases each passed independently.

FULL_V6: 1,539 passed, 0 failed, 22 sklearn FutureWarnings in 372.33 s.
The log and test identity are sealed in
`backend/outputs/successor_preparation/pre11/pre11_verification_final.json`.

COMPILE: `python -m compileall -q backend/automl/v6 tests/v6` passed.

DIFF_CHECK: `git diff --check` passed.

OPTIONAL_TOOLS: Ruff, mypy, and Bandit are not installed. The targeted
security negative matrix and source review were used.

## P. Runtime Identity

OLD_RUNTIME: `8b8357e4442e98ca20eb5f274156497f44240b117f14bc909a0cdf866c605f1a`
(77 files; historical Q1-R9 runtime).

RUNTIME_CHANGED: YES. Three existing production source files changed and the
new provenance module enters the source set.

NEW_RUNTIME: `0b5271a244b074e29cca98b31d5bc37603957a2f71f7abefffda9b1e665764c6`.
NEW_FILE_COUNT: 78. The sealed v2 manifest is
`backend/outputs/successor_preparation/pre11/post_pre11_runtime_source_identity_manifest_v2_final_verified.json`.
A fresh Q1 qualification is required.

## Q. Side Effects

TEST_ONLY_REAL_FITS: 3 in the definitive direct-case evidence, plus the
real CatBoost direct adapter fit and other targeted test executions; each is
test-only and nonconfirmatory. The full V6 test gate creates additional
synthetic fits that are governed by the same provenance rules.

CONFIRMATORY_FITS: 0. LIVE_MODEL_GENERATION_REQUESTS: 0.
CONFIRMATORY_EVALUATOR_INVOCATIONS: 0.
NEW_CONFIRMATORY_METRIC_EVIDENCE: 0.
NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE: 0.
NEW_CONFIRMATORY_COMPARISON_EVIDENCE: 0.
REAL_FINAL_SCIENTIFIC_SPECIFICATION_CREATED: 0.
REAL_FINAL_TREATMENT_DIGEST_CREATED: 0.
REAL_WORKLOAD_AUTHORIZATION_CREATED: 0.
SCIENTIFIC_EXECUTION_COMMITMENT_CREATED: 0.
S24C_FREEZE_RECORD_CREATED: 0. CANARY_STARTED: 0.
V4_ARTIFACT_MODIFICATIONS: 0.

## R. Readiness

READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: YES

READY_FOR_S24C_FREEZE: NO

## S. Stop

NEXT_STEP_STARTED: NO

STOP_MARKER: READY_FOR_HUMAN_REVIEW
