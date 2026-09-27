# G6-S24C-Q1-R12 final runtime qualification report

## A. Status

**FAIL — FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED.** Stopped at `EARLY_CONTRACT_CAPABILITY_GATE`, before fresh N58 work. Sealed failure: `backend/outputs/successor_preparation/q1_r12/early_qualification_v3_evidence_contract_failure.json`, canonical `05a69743227d243c47bd272644022400cda27801936aa0dcf0b8be965c3df04d`, raw SHA-256 `362982dd2b6344ec1e56e8b48ace2529a255c189515d81feb58bcde859024bda`.

## B. Runtime

Recomputed `b02cc921ccc84eecd9d1939350a06c618fe6dae80c3126f0e25e4da9d2fbb83d`, exactly 82 files, at entry and stop. Production source modifications: 0.

## C. PRE14 transition

Verified canonical `a7ee33d17d5cc56fa7e05c5619abba02f64129ba0ff5aef8d5432a6e518c55d6`; old runtime `ec7da8f4602755ea46fb7cd96c7f018eec32c16345ce684253350d9b9520bcdb`, new 82-file runtime as above, reason `EXTERNAL_QUALIFICATION_EXECUTION_ROOT_CUSTODY_REMEDIATION`, Q1-R11 not invalidated or converted to pass, PRE13 not invalidated, no scientific treatment/statistical change, new Q1 required, S24C unfrozen.

## D. Contract capability

**BLOCKED.** The Qualification V3 parser inherits V2's exact `evidence` name set. It has no `pre14_transition` or `q1_r11_failure_report` reference. A V3 fixture without those references parses; adding the actual sealed PRE14 transition reference fails with `final runtime qualification.evidence: missing=[] unknown=['pre14_transition']`. Thus a success-shaped V3 record cannot structurally bind the mandatory PRE14 transition, nor the historical Q1-R11 failure, as schema-qualified evidence. Using an unrelated evidence slot would misstate its meaning and would not make the production verifier enforce the missing binding. Production repair is required; none was made in Q1-R12. The PRE14 snapshot/Census V2/Qualification V3 synthetic tests themselves passed, but that does not cure this final evidence graph omission.

## E. External root capture security

PRE14 targeted security tests passed in the early 125-test gate. A final Q1-R12 capture security certification was not run after the contract stop.

## F. Live/snapshot detached verification

PRE14 regression tests passed. A new dedicated Q1-R12 detached fixture and final qualification were not constructed after the stop.

## G. Gate6 attempt-ID binding

PRE14 regression tests passed. The full Q1-R12 authority negative matrix was not run.

## H. Namespace PID identity

PRE13/PRE14 regressions passed. The full Q1-R12 PID matrix was not run.

## I. Managed terminal reconciliation

PRE13 regression tests passed. No final Q1-R12 census was constructed.

## J. Genuine runtime readiness

The ordinary-user production verifier passed, with bundle rehash and metadata API checks, at receipt ages **28.665–31.702 seconds**. This is `PASS_AT_OBSERVATION_ONLY`, not an assertion of later freshness. No sudo, privileged attestor, synthesized receipt, or live `/api/generate` call was used.

## K. Generation semantics

Not independently requalified after the hard stop. No generation request was made.

## L. Contract matrix

Census V2, Qualification V3, Scientific Specification V3, Freeze V3, and Snapshot V1 synthetic contract tests passed. The missing final Qualification V3 evidence fields are the blocking matrix result.

## M. Exact request authority

Not run beyond prior synthetic tests; no real authority minted.

## N. Send durability

Not run for Q1-R12; no live send.

## O. Roster / splits

Not revalidated for Q1-R12.

## P. Feature identity

Not freshly attested for Q1-R12.

## Q. Task359994 prompt

Not rebuilt for Q1-R12.

## R. Task146606 precision

Not rerun for Q1-R12.

## S. Fresh context

CANONICAL/RAW/ROUTING: **NOT CREATED**. No FINAL_SUCCESSOR_CONTEXT graph was built.

## T. Materializations

0/58 Q1-R12 materializations. Q1-R11's partial 58 remain failed-run evidence only.

## U. Canonical parity

0/58 Q1-R12 attestations. Q1-R11's partial 37 remain failed-run evidence only.

## V. Inventory V2

CANONICAL/RAW: **NOT CREATED**.

## W. Pre-registration V2

REQUEST_CANONICAL/REQUEST_RAW/RESULT_CANONICAL/RESULT_RAW: **NOT CREATED**.

## X. Scientific Spec V3 capability

Synthetic version and freeze contract tests passed in the early gate. A fresh-graph-shaped Q1-R12 capability fixture was not built. No real scientific specification or treatment digest was created.

## Y. Isolation

Not freshly requalified for Q1-R12.

## Z. Outer barrier / authority

Not run after the stop. No protected access.

## AA. Representative fits

Not run for the nine requested tasks. Early PRE10/PRE12/PRE13/PRE14 tests used `/tmp/vixana-q1-r12-early-tests`, which is preserved. It contains intentional adversarial fixtures and is not a clean final census source. The physical scanner observed 86 STARTED and 56 FINISHED files; its provisional aggregate has defects by design and is **not** a qualification census. No further fit-producing action was run after the contract stop.

## AB. Crash / restart

Only existing early regression fixtures ran; the Q1-R12 crash matrix was not run.

## AC. Resource policy

No policy value changed. A Q1-R12 selection/verification artifact was not made.

## AD. Resource matrix

0/50 Q1-R12 resource workers.

## AE. External test roots

Preserved `/tmp/vixana-q1-r12-early-tests`; no full-suite root was created. Its intentional malformed fixture records prevent promotion as a final clean source.

## AF. Sealed execution root snapshots

COUNT: 0 final Q1-R12 snapshots. DIGESTS: not applicable. ORIGINAL_ROOTS_REMOVED: **NO**, early root preserved as failed-attempt evidence.

## AG. Physical fit census V2

TOTAL/GATE6_MANAGED/TEST_ONLY/BY_PURPOSE/COMPLETED/FAILED/FAULT_TERMINAL/UNRESOLVED/DUPLICATES/UNPROVENANCED/UNKNOWN_ARTIFACTS/CANONICAL/RAW/REPRODUCED: **NOT DETERMINED**. No final census was sealed.

## AH. Adversarial security review

The exact-field parser correctly rejected the missing PRE14 binding attempt. Q1-R12 final adversarial review was not reached. One reachable qualification contract blocker remains; no success declaration is made.

## AI. Tests

Early PRE10/PRE12/PRE13/PRE14 gate: **125 passed, 0 failed**. Full V6, final compile, final diff and optional-tool gates were not run after the hard stop. PRE14's 1,600-test pass is historical evidence for a different runtime step, not Q1-R12's final gate.

## AJ. Side effects

CONFIRMATORY_FITS = 0; LIVE_MODEL_GENERATION_REQUESTS = 0; CONFIRMATORY_EVALUATOR_INVOCATIONS = 0; NEW_CONFIRMATORY_METRIC/TASK_EFFECT/COMPARISON_EVIDENCE = 0; REAL_FINAL_SCIENTIFIC_SPECIFICATION/TREATMENT_DIGEST/S24C_FREEZE/WORKLOAD_AUTHORIZATION/SCIENTIFIC_EXECUTION_COMMITMENT = 0; CANARY_STARTED = 0; V4_ARTIFACT_MODIFICATIONS = 0. Early DEVELOPMENT_TEST fits remain in the preserved test root and have no scientific authority.

## AK. Historical dispositions

Q1-R9, Q1-R10, Q1-R11 remain failed. PRE12 remains `SECURITY_BLOCKER_REMAINS`. PRE13 and PRE14 passes remain intact. Q1-R11 sealed failure raw SHA-256 remains `2519fa5275f42dfcdde704931f93b723d73fc0bd4a9e5b5ad0cba06a3ba2dddb`.

## AL. Final Qualification V3

SCHEMA: `vixana.v6.final-successor-runtime-qualification/3.0`. CANONICAL/RAW: **NOT CREATED**. The contract blocker prevents a complete success record.

## AM. Readiness

READY_FOR_FINAL_S24C_FREEZE: **NO**. S24C_FROZEN: **NO**. A separate production contract remediation and fresh qualification are required.

## AN. Stop

NEXT_STEP_STARTED: **NO**. STOP_MARKER: **READY_FOR_HUMAN_REVIEW**. No production source was edited, and no Q1-R13 or S24C step was started.
