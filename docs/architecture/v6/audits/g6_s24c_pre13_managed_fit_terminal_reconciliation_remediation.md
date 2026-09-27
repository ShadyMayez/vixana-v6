# G6-S24C-PRE13 managed fit terminal reconciliation remediation report

## A. Status

**MANAGED_FIT_TERMINAL_RECONCILIATION_REMEDIATED.** PRE13 passed its engineering and security gates. This report does not qualify the runtime or freeze S24C.

## B. PRE12 root cause

`census_physical_fits` verified that a managed Gate6 terminal receipt existed, then counted physical `FINISHED=COMPLETED` without checking the receipt's outcome. A physical completion paired with authoritative `INTEGRITY_FAILED` was counted as clean success. PRE12 stopped with `SECURITY_BLOCKER_REMAINS`; that historical stop remains unchanged.

## C. Outcome domain trace

The pre-edit trace is `g6_s24c_pre13_outcome_trace.md`. Physical outcomes are `COMPLETED`, `FAILED`, and test-parent `FAULT_INJECTED_TERMINAL`. Gate6 attempt outcomes are `STARTED`, `COMPLETED`, `FIT_FAILED`, `TIMED_OUT`, `CANCELLED`, `RESOURCE_LIMIT_EXCEEDED`, `INTEGRITY_FAILED`, and `WORKER_LAUNCH_FAILED`. Only Gate6 `COMPLETED` is success-compatible; `STARTED` is unresolved, and `WORKER_LAUNCH_FAILED` contradicts a real physical STARTED.

## D. Authority of record

Physical STARTED/FINISHED records attest worker execution. The Gate6 FIT_ATTEMPT_STARTED proof and FIT_ATTEMPT_FINISHED receipt attest managed custody and terminal acceptance. A physical FINISHED never overrides a non-success Gate6 terminal. Physical execution remains visible through the physical record references and total fit count.

## E. Reconciliation algorithm

`reconcile_managed_fit_outcome` is the single managed classification rule. The scanner validates full Gate6 receipt wrappers, canonical payload digests, proof and receipt linkages, attempt/planned-fit/commitment IDs, launch nonce, worker identity, PID/start token, physical phases, and terminal reporter before deriving `completed`, `failed`, `fault_injected_terminal`, or `unresolved`. Duplicate or conflicting start/terminal receipts and physical records fail closed. For isolated SEARCH workers, Gate6 records the host PID while bubblewrap's worker reports namespace PID 2; the start token and nonce still must agree. Custody paths reject symlink components and a physical record stored outside its claimed work directory.

## F. Census schema disposition

**V1_PRESERVED.** `vixana.v6.physical-fit-census/1.0` already binds physical STARTED/FINISHED or a fault terminal reference, carries the accepted terminal classification, and requires zero unresolved, duplicate, and unprovenanced defects. The repair enforces those existing acceptance semantics. No mandatory serialized field changed. A physical COMPLETED with Gate6 failure is counted as a physical fit and a managed failure, with an integrity defect that prevents a successful census.

## G. Qualification contract disposition

`vixana.v6.final-successor-runtime-qualification/2.0` is preserved. Its final builder/verifier reconstructs and verifies the V1 census against execution roots. The PRE12 contradictory corpus now fails census construction; a previously clean census also fails verification after a Gate6 terminal changes. A final qualification cannot use the contradictory corpus.

## H. Scientific / freeze contract disposition

`vixana.v6.final-scientific-experiment-specification/2.0` and `vixana.v6.s24c-scientific-freeze-record/2.0` are preserved. No real specification, treatment digest, or freeze record was created.

## I. PRE12 exact security regression

The new test constructs a managed physical `FINISHED=COMPLETED` and changes the authoritative terminal to `INTEGRITY_FAILED`, recomputing receipt digests. Before the production fix it failed at `assert completed == 1` because the scanner returned 2 completed fits. After the fix it returns 1 completed direct fit, 1 failed managed fit, and an integrity defect. Census construction and verification of the previously clean census both reject the altered corpus.

## J. Outcome cross-product matrix

| Physical state | Gate6 state | Reconciled result |
|---|---|---|
| COMPLETED | COMPLETED | clean completed |
| COMPLETED | FIT_FAILED, TIMED_OUT, CANCELLED, RESOURCE_LIMIT_EXCEEDED, or INTEGRITY_FAILED | failed plus integrity defect; never completed |
| FAILED | compatible non-success | failed |
| FAILED | COMPLETED | failed plus integrity defect |
| STARTED without FINISHED | verified non-success terminal | fault terminal |
| STARTED without FINISHED | COMPLETED | unresolved plus integrity defect |
| Any managed physical state | missing/invalid terminal or proof | unresolved / rejected |
| Claimed launch failure | real physical STARTED | unresolved plus integrity defect |

The negative suite also covers wrong fit/attempt IDs, wrong namespace PID or start token, terminal and physical substitutions, missing receipts, duplicated/conflicting terminals, conflicting starts, and an orphan successful terminal.

## K. Test-only provenance regression

PRE11 direct completed and fault-terminal semantics remain separate. Test-only fits require no Gate6 terminal and cannot carry a Gate6 started digest. Dual provenance still fails. The PRE11 suite passed after the fixture was upgraded to production-shaped Gate6 receipts.

## L. Census accounting

The scanner increments outcome counters only from reconciled classifications. A physical `COMPLETED` paired with Gate6 failure increments `failed`, not `completed`, and sets a defect. Duplicate managed terminal receipts cannot leave a fit counted as clean completion. `by_purpose` and total real physical fits retain physical execution accounting.

## M. Reproducibility

Independent scans of the exact PRE12 contradiction return the same corrected result. A rehashed `INTEGRITY_FAILED` terminal yielded `completed=1`, `failed=1`, `unprovenanced=1`; both census builder and verifier rejected it.

## N. Security review

Post-test adversarial probes tested rehashed integrity failure, namespace PID substitution, conflicting start receipt, and symlinked proof directory. Each reproduced a non-success census and was rejected by builder and verifier. Source review additionally checked terminal omission/substitution, duplicate terminal states, proof linkage, PID reuse via start token, physical phase identity, and qualification field spoofing. **REACHABLE_HIGH_OR_BLOCKER_FINDINGS = 0** within this PRE13 scope. The review found and fixed the conflicting-start and isolated PID namespace cases before final verification.

## O. Scientific behavior preservation

SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED = NO; STATISTICAL_METHOD_CHANGED = NO; DATASET_POPULATION_CHANGED = NO; MODEL_GENERATION_BEHAVIOR_CHANGED = NO; RESOURCE_POLICY_CHANGED = NO; AUTHORITY_BUDGET_CHANGED = NO. Production edits were confined to physical provenance reconciliation and the V2 terminal receipt reader.

## P. Historical dispositions

Q1-R9 and Q1-R10 remain failed. PRE11 remains historical pass. PRE12 remains `SECURITY_BLOCKER_REMAINS`; it was neither invalidated nor converted to pass. The PRE12 runtime manifest, transition, and stop evidence SHA-256 values remained `14fb174299cce72c6bcbab1e6cb8124a714959a3377064ce7754633660d675b7`, `328d9a9144a6db5325947d8ac8f0f291bc6ef65257df62c0354c69b3f95973b6`, and `01a9621d2805073631e1e4fb4ac50acd5286d2127599eeb2d326391c0c2da712` respectively.

## Q. Tests

Targeted PRE11/PRE12/PRE13: **81 passed**. Full `tests/v6`: **1,593 passed, 0 failed, 48 sklearn FutureWarnings**, log SHA-256 `32c98d999f33c7243a3f3adda756fa77aac212eaff277ed93394ea7d4958e408`. `python -m compileall -q backend/automl/v6 tests/v6` and `git diff --check` passed. Ruff, mypy, and bandit were unavailable; no optional-tool result is claimed.

## R. Runtime transition

OLD_RUNTIME = `3114a5e94cc9aa73c1ebf8743bbf3285bc1de3dd3e91bdd0fdb5c83407e439ee` (79 files). NEW_RUNTIME = `ec7da8f4602755ea46fb7cd96c7f018eec32c16345ce684253350d9b9520bcdb` (79 files). The append-only PRE13 manifest and verification are under `backend/outputs/successor_preparation/pre13/`. TRANSITION_DIGEST = `8c47efe579ef7b1561a519e6224f21f8e5e2a29b330c74309923aaefd699edbf`. No production source was edited after sealing.

## S. Side effects

CONFIRMATORY_FITS = 0; LIVE_MODEL_GENERATION_REQUESTS = 0; CONFIRMATORY_EVALUATOR_INVOCATIONS = 0; NEW_CONFIRMATORY_METRIC_EVIDENCE = 0; NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE = 0; NEW_CONFIRMATORY_COMPARISON_EVIDENCE = 0; REAL_FINAL_RUNTIME_QUALIFICATION_CREATED = 0; REAL_FINAL_SCIENTIFIC_SPECIFICATION_CREATED = 0; REAL_FINAL_TREATMENT_DIGEST_CREATED = 0; REAL_S24C_FREEZE_RECORD_CREATED = 0; REAL_WORKLOAD_AUTHORIZATION_CREATED = 0; SCIENTIFIC_EXECUTION_COMMITMENT_CREATED = 0; CANARY_STARTED = 0; V4_ARTIFACT_MODIFICATIONS = 0. Real fits performed by tests remained DEVELOPMENT_TEST / PRE11 provenance.

## T. Readiness

READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: **YES**. READY_FOR_S24C_FREEZE: **NO**. A fresh Q1 qualification must bind the PRE13 runtime.

## U. Stop

NEXT_STEP_STARTED: **NO**. STOP_MARKER: **READY_FOR_HUMAN_REVIEW**.
