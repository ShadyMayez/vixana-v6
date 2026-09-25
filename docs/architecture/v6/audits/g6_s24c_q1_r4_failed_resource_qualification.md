# G6-S24C-Q1-R4 final runtime qualification report

## A. Status

- `STEP_ID`: `G6-S24C-Q1-R4`
- `STEP_STATUS`: `FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`
- `FINAL_CLASSIFICATION`: `RESOURCE_QUALIFICATION_FAILURE`
- Qualification stopped at the first real `/2.0` resource failure. Partial Q1-R4 artifacts are **unqualified** and cannot be promoted.

## B. Immutable runtime

- Runtime source identity: `0dbc7cac275407a82eec1f5c902d5479f3fc018fd2c4f042005a563656c6aab1`
- Bound files: 72. The repaired `materialization.py` is bound with raw SHA-256 `702eb490fdf84a0d49655a2ec45d4c7b9182f463e27d0f86e75921f037c85153`.
- Production source modifications during Q1-R4: **0**. Identity was recomputed after the stop and still matched exactly.
- The actual `materialize_dataset` ARFF data-body `pd.read_csv` call uses `float_precision="round_trip"`.

## C. PRE5 precision repair

- Task 146606 was rebuilt directly from its custody ARFF in a separate Q1-R4 preflight namespace and passed exact SEARCH and outer parity.
- Former first difference: custody row 10002, `lepton_eta`, old Arrow `-0.0039500310085713` versus ARFF `-0.00395003100857139`.
- Current Arrow worker and independent source reconstruction both produce `-0.00395003100857139` exactly. `SCIENTIFIC_INPUT_DIFF_REMAINS = NO` for this regression.

## D. Historical integrity

- V4 remains `V4_CLOSED_INCOMPLETE_NO_CONFIRMATORY_CONCLUSION`; closure canonical digest `2f5eab3dee0fe5ae7727dec02ce503504444226c8ea9ba8231d4309ab900515f`. V4 modifications: **0**.
- Inventory V1 raw SHA-256 remains `22bc1fbd98332a956f901467e005c3a402882ffebc809be3aca9ea5828b1ae7f`.
- Q1-R3 context raw SHA-256 remains `ffff2a84f66c10f1dfac9a46d6901315925fd9be98c5c28e5c1b22bb26b6c738`. Q1-R3 context, Arrow, prompts, and 30 partial attestations were not reused or modified.

## E. Feature identity

58 frozen, unique roster task IDs were used under roster digest `ebcbb066e52296640ad37502c6f0667f31877cc8febc4a7a7f23fdfe60c48b6b`. Fresh mappings contained 28,932 source features. Source, prompt, execution, and storage name collisions: **0** under the production mapping checks.

## F. Task 359994

The fresh prompt is 4,403 UTF-8 bytes and 1,189 tokens, SHA-256 `da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135`. Semantic/display features `X` and `Y` map to storage `f__X_` and `f__Y_`. Classification: `STRONG_FORENSIC_SUPPORT_NOT_CRYPTOGRAPHIC_PROOF`.

## G. New context projection

- Path: `backend/outputs/successor_preparation/successor_context_projection_v2_final_q1_r4.json`
- Schema/class: `vixana.v6.successor-context-projection/1.0`, `FINAL_SUCCESSOR_CONTEXT`.
- Canonical digest: `e05e1805e37a7914a7ef7539faccdf77d48ddfc575d439beee256d117d249dcb`; raw SHA-256: `6a574f33bf6cc7c5d141e0cb575b5a1325c506bf21dceab7ccd99010ac40e4b0`.
- All 58 prompt payloads were freshly rendered and archived under `prompt_payloads_v2_final_q1_r4`. Tokenizer and builder identities are bound by the sealed projection. Routing: 37 admissible, 21 budget fallback, zero changes from approved routing.
- This sealed candidate is **unqualified** because Q1-R4 failed later.

## H. Isolation

Fresh bubblewrap capability probe and repeat readback passed nine checks: namespace, read-only bind, inner access, outer denial, scratch, host denial, network isolation, environment scrub, and clean child exit. Readiness receipt canonical digest: `59b0b362287de24421dd0e396ef4f7ad181d3a49151a10399afbd525f255ad8a`. No unisolated successor fallback was used. The receipt is boot-specific operational evidence, not permanent scientific identity.

## I. Runner and qualification contracts

PRE2/PRE3 and related targeted tests passed 122/122; full V6 tests passed 1,367/1,367. No scientific fields were defaulted by this qualification run. The 79 missing-field and 31 wrong-binding cases were covered only to the extent present in the executed test suite; Q1-R4 did not issue a separate case-count receipt before the mandatory stop. No pre-registration qualification result was created.

## J. Isolated `/2.0` execution

The production coordinator, registered synthetic development authority, qualified bubblewrap path, scoped inner-only Arrow, `/2.0` reference, feature identities, typed ADD FeatureProgram, logistic-regression child, and durable receipts were exercised on real roster tasks. Tasks 29, 37, 3543, 7592, and 146606 completed. Control bundles were 4,336–9,357 bytes for the measured successful tasks; full matrix IPC bytes were **0**. Task 168337 failed resource qualification before a fit.

## K. Outer barrier

The fresh isolation probe proved actual outer denial, and scoped search workspaces contained no outer rows. Task-specific post-freeze positive and negative capability exercises were not completed after the resource stop.

## L. Authority

Public `register_execution_commitment` succeeded for development probes. The full negative membership and forged-object matrix was not separately rerun after the stop. No private authority map was mutated by the qualification script.

## M. Model send

No live model send occurred. The independent Q1-R4 fake HTTP fault matrix was not completed after the stop; no replay or next-task claim is made for this run.

## N. Crash and restart

The requested real isolated crash/restart fault matrix was not reached. Duplicate-launch and authority-transfer conclusions remain unqualified.

## O. Fresh N58 materializations

Exactly **58/58** Arrow artifacts and manifests were freshly built from custody ARFF under `q1_r4_materializations_v2`, with task/snapshot/split/source digests checked before each build and Arrow/manifest readback checked after publication. Build runtime identity: `0dbc7cac275407a82eec1f5c902d5479f3fc018fd2c4f042005a563656c6aab1`. They remain unqualified partial Q1-R4 evidence.

## P. Fresh canonical N58 parity

**57/58** new canonical parity attestations were sealed under `parity_attestations/q1_r4`, all PASS. Task 189356 was running the unmodified SciPy reference parser when the resource stop occurred; it was interrupted and has **no** Q1-R4 attestation. No process-local cache or monkeypatch was used in any Q1-R4 attestation. Reference reconstruction source SHA-256 `95f5bc421732b624673fd24f8c4872f9a218bf1fff1bce646842bf776174b449`; parity checker source SHA-256 `11e7d72257fb51b5258707a7eb62e48c950c9229cfbd3772f87c1ba5f4a0d25a`. There is no observed parity failure, but 58/58 was not achieved.

## Q. Inventory V2 and R. Pre-registration qualification

Neither was created. No inventory canonical/raw digest, qualification request/result, or executable/scientific result is claimed. Qualification, authority consumption, commitment, model sends, and evaluator calls from this gate: **0**.

## S. Final-graph negative validation

No final graph existed; the negative case matrix was not run.

## T. Reproducibility

Fresh temporary rebuilds of 29, 146606, 168337, 189356, 190412, 359994, and 360113 matched their Q1-R4 Arrow hashes and feature mapping identities. Task 146606 had three additional identical rebuilds. Full manifest hashes differ by path/time as declared by the manifest contract.

## U. Resources — blocking result

`ResourceExecutionPolicy.default_policy()` has `max_cache_bytes = 524,288,000` (500 MiB). The real isolated task-168337 SEARCH workspace produced a scoped Arrow of **619,314,330 bytes**. The production coordinator observed **620,954,140 cache bytes**, 96,666,140 above the policy limit, and returned `RESOURCE_LIMIT_EXCEEDED / CACHE_SIZE_EXCEEDED`. The child reported `fit_called = false`; observed process-tree peak RSS was 2,645,925,888 bytes and wall time about 6.06 seconds. Evidence: `backend/outputs/successor_preparation/q1_r4_resource/task_168337/run_10/qualification_result.json`.

One successful measured run each completed for tasks 37, 3543, 7592, and 146606 before this failure. The required five fresh processes per task and per-task min/p50/p95/max were not completed. Changing the cache limit or resource policy requires a separate reviewed remediation/qualification step; Q1-R4 did not alter production code or configuration.

## V. Watchdog candidates

The 120/300/600-second comparison cannot be qualified from an incomplete resource sample. No timeout was selected or frozen; 150 seconds remains observational telemetry only.

## W. Security

Bubblewrap fail-closed capability passed, and the targeted/full V6 security regressions passed. The complete Q1-R4 security review and final-graph corruption matrix were not reached. No reachable HIGH/BLOCKER security finding was established; the blocker is the resource policy limit. Ruff and mypy were unavailable in the environment. PRE5 numeric parsing was rechecked at the exact finite source cell.

## X. Tests

Targeted: **122 passed**. Full `tests/v6`: **1,367 passed** in 424.65 seconds. Compile and diff checks from PRE5 remain historical; Q1-R4 stopped before its final compile/lint/type/security gate. No result is claimed for unavailable tools.

## Y. Side effects

Direct Q1-R4 activity, excluding synthetic pytest fixtures: about 118 source reconstruction attempts (including the interrupted task-189356 reference read); 58 final-candidate materializations plus one precision preflight and nine temporary repeat builds; 57 final-candidate parity attestations; 0 pre-registration qualifications; **6 development learner fits** (one intentionally failed class-order harness probe and five completed task probes); 0 fake model requests; 0 synthetic evaluator calls; at least 16 direct isolation probes including readiness and per-worker checks. Confirmatory fits, live model sends, confirmatory evaluator calls, new confirmatory MetricEvidence/TaskEffectEvidence/ComparisonEvidence, and V4 modifications: **all 0**.

## Z. Final qualification record

Not created. No final record path, digest, or seal exists.

## AA. Future mandatory gate

Actual `LOCKED_EVALUATION` positive preflight remains mandatory after an S24C frozen spec and real authority exist, before any canary. None was created here.

## AB. Remaining blockers

1. Task 168337 exceeds the current production default cache policy before a fit; resource bounds need separate review and qualification.
2. Task 189356 lacks a final canonical parity attestation because Q1-R4 stopped. The current 57-attestation set, context candidate, and 58 materializations cannot be promoted.
3. Inventory V2, pre-registration validation, final-graph negatives, complete resource/crash/security evidence, and final runtime seal were not reached.

## AC. Readiness and AD. Stop

`READY_FOR_FINAL_SCIENTIFIC_PROTOCOL_REVIEW = NO`; `READY_FOR_S24C_FREEZE = NO`; `NEXT_STEP_STARTED = NO`; `STOP_MARKER = READY_FOR_HUMAN_REVIEW`. Q1-R4 remains a failed, partial qualification namespace. No production source or configuration was changed.
