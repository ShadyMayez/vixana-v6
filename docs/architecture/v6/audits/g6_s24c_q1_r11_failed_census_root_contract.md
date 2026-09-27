# G6-S24C-Q1-R11 final runtime qualification report

## A. Status

STEP_STATUS: **FAIL**. FINAL_CLASSIFICATION: **FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED**. The production Qualification V2 census cannot include required persistent fit-producing test roots under `/tmp` while its verifier is bound to the repository root. No production source repair was made in Q1-R11.

## B. Runtime

IDENTITY: `ec7da8f4602755ea46fb7cd96c7f018eec32c16345ce684253350d9b9520bcdb`. FILE_COUNT: 79. SOURCE_MODIFICATIONS: 0. Recomputed at entry and at stop; both matched PRE13.

## C. PRE13 transition

Verified the immutable transition digest `8c47efe579ef7b1561a519e6224f21f8e5e2a29b330c74309923aaefd699edbf`, verification digest `fe3e6740e1fa960e068feb923705b4f7309f0be3e2d73e206d33fe9df2e886a1`, manifest raw SHA-256 `31373914274424355774cae7a67ef19b41b0d5f2789cd34cef137b6443efec72`, and runtime identity. The transition preserves PRE12 failure and Q1-R10 failure.

## D. Qualification V2 capability

The PRE11/PRE12/PRE13 synthetic parser, builder, verifier, census, and scientific contract tests passed (81 tests). A later concrete root check exposed the missing production capability: `build_physical_fit_census_v1(repo_root, execution_roots)` rejects absolute and parent-traversal paths, and `verify_final_runtime_qualification_v2(..., repo_root=repo)` reconstructs the census using that same repository root. A preserved physical STARTED record at `/tmp/vixana-q1-r11-early-tests/test_direct_adapter_fit_has_du0/direct/test_only_fit_started.json` is outside the repository. Both direct probes returned `ValueError: path: unsafe/mutable path`. A copy under the repository would violate physical record custody path equality. This requires source repair, which Q1-R11 prohibits.

## E. Managed terminal reconciliation

PRE13 exact contradiction and managed outcome tests passed. Physical `COMPLETED` plus Gate6 `INTEGRITY_FAILED` did not become a clean completion; missing and conflicting terminals failed closed.

## F. Namespace PID identity rule

In-memory checks using the preserved synthetic receipt fixture accepted the exact isolated PID-namespace case and the exact ordinary host-PID case. Wrong isolated PID, wrong start token, wrong nonce, wrong attempt ID, and ordinary-mode PID mismatch were rejected.

## G. Genuine runtime readiness

RESULT: **PASS_AT_OBSERVATION_ONLY** using the ordinary-user production verifier on `/var/lib/vixana/ollama_runtime_readiness.json`, including bundle rehash and metadata API rechecks. RECEIPT_AGE_START: 54.982 seconds. RECEIPT_AGE_END: 58.032 seconds. This does not assert later freshness. No sudo or privileged attestor was invoked.

## H. Generation semantics

Identity `df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21` recomputed from the stable source. Seed 20260922, context 8192, predict 2048, temperature 0.0, top-p 1.0, top-k 1, stream false. Historical identity-bound omitted behaviors: 22; unbound behaviors: none. No live generation.

## I. Contract matrix

Confirmed execution `/3.0`, authorization `/2.0`, pre-registration request/result `/2.0`, qualification `/2.0`, census `/1.0`, scientific specification `/2.0`, and freeze record `/2.0`. The focused tests exercised downgrade rejection. No real scientific or freeze instance was created.

## J. Exact request authority

Using a synthetic specification and the frozen routing set: 37 model-admissible, 21 fallback, 222 logical slots, 222 physical slots, zero repair. Fourteen set, identity, forgery, reuse, and transfer mutations were rejected. No real authority was minted.

## K. Send durability

The fake-send suite passed 17 tests. No live `/api/generate` request was sent.

## L. Roster / splits

Frozen roster `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1`, digest `ebcbb066e52296640ad37502c6f0667f31877cc8febc4a7a7f23fdfe60c48b6b`, N=58. All 58 frozen split manifests passed the production reader with the 67,108,864-byte dedicated cap; the maximum split file was 61,018,430 bytes.

## M. Feature identity

Fifty-eight maps covered 28,932 features with no map collisions detected by the builder. The maps were recomputed from read-only source metadata for the early gate; the final fresh graph was not completed.

## N. Task359994 prompt

`X`/`Y` mapped to storage `f__X_`/`f__Y_`; the prompt was 4,403 UTF-8 bytes, 1,189 tokens, SHA-256 `da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135`.

## O. Task146606 precision

The finite-value parsing test passed. Fresh no-cache parity was `EXACT_EQUALITY`; three independent 22,361,546-byte Arrow rebuilds shared SHA-256 `03ce372ce965ddfeb5f086868e3b2d376d87c5e1460a0dea2978eb80c665022a`.

## P. Fresh context

The Q1-R11 prompt preflight archived 58 prompts with 37/21 unchanged routing. The later context projection bound the new materialization manifests: CANONICAL_DIGEST `4969969be98063073e451fedb6178c6cfde2feb823be54f5787439b127347df9`; RAW_SHA256 `22b78721bc2c04f058b0e2618fd89b981fb89b086a74392bd74e3d68b39742be`. It was not promoted into a final qualification.

## Q. Fresh materializations

58/58 were built and read back from frozen custody. The largest Arrow file was 688,058,330 bytes on Tasks168337 and 168338, below the 734,003,200-byte input ceiling. Journal SHA-256: `383287b390b712818cecd0f5e99fa377d14b7974a1100538e7c0895703235cfa`.

## R. Fresh canonical parity

37/58 completed with `EXACT_EQUALITY` before the hard stop. The parity process was interrupted during the next task solely to stop Q1-R11; its log traceback is a `KeyboardInterrupt`, not a parity mismatch. No diagnostic cache was used. Journal SHA-256: `37c8b109e34d5a134ada0e58238b292dce99d7f088b4909d53ad9de3b8035c72`.

## S. Inventory V2

NOT CREATED. The full 58/58 parity prerequisite and executable census-root capability were absent.

## T. Pre-registration V2

REQUEST_CANONICAL/RAW and RESULT_CANONICAL/RAW: NOT CREATED. No read-only production request was issued.

## U. Scientific specification V2 capability

Synthetic parser/binding tests passed in the early 81-test gate. A fresh-graph-shaped final capability fixture was not run after the hard stop. No real scientific specification or treatment digest was created.

## V. Isolation

The isolated PID identity rule was checked in memory. Fresh bubblewrap isolation readiness and representative worker execution were not reached.

## W. Outer barrier / authority

NOT RUN after the hard stop. No protected scientific outer capability was granted.

## X. Representative DEVELOPMENT fits

NOT RUN. No success-required representative fit was performed.

## Y. Crash / restart

PRE11/PRE13 synthetic regression tests ran in the early gate. The full Q1-R11 crash/restart matrix was not run.

## Z. Resource policy

The frozen prospective resource binding identity remained `64012c1510cc08ac770b007e733a6767601db7434f885909e698da836da6317d`. A Q1-R11 selected-policy descriptor was sealed; no policy values changed. Worker resource qualification was not performed.

## AA. Resource matrix

NOT RUN. Zero of the required 50 Q1-R11 resource workers were started.

## AB. Persistent test root

Early fit-producing PRE11/PRE12/PRE13 tests used the preserved `/tmp/vixana-q1-r11-early-tests` root. The fake-send and precision test roots were also under `/tmp`. No full-suite root was created. The `/tmp` placement exposed the production census contract blocker.

## AC. Tests

TARGETED: 81 PRE11/PRE12/PRE13, 17 fake-send, and 1 Task146606 precision test passed. FULL_V6: NOT RUN after hard stop. COMPILE/DIFF/OPTIONAL_TOOLS: NOT RUN as final gates. PRE13's earlier 1,593-test pass remains historical evidence for a different step and is not claimed as Q1-R11's full gate.

## AD. Physical-fit census

SCHEMA: `vixana.v6.physical-fit-census/1.0`. FINAL TOTAL, GATE6_MANAGED, TEST_ONLY, BY_PURPOSE, COMPLETED, FAILED, FAULT_TERMINAL, UNRESOLVED, DUPLICATES, UNPROVENANCED, UNKNOWN_ARTIFACTS, CANONICAL_DIGEST, RAW_SHA256, REPRODUCED: **NOT DETERMINED**. No final census was created or sealed. Partial tests and their `/tmp` fit records remain preserved.

## AE. PRE13 adversarial regression

The early 81-test gate covered the exact PRE12 contradiction and adjacent managed mutations. The separate final adversarial pass after a complete census was not reached.

## AF. Security

REACHABLE_HIGH_OR_BLOCKER_FINDINGS: **1** — production Qualification V2 cannot exhaustively bind required `/tmp` physical-fit test roots while preserving custody and repository runtime verification. No pass declaration is made.

## AG. Side effects

CONFIRMATORY_LEARNER_FITS = 0; LIVE_MODEL_GENERATION_REQUESTS = 0; CONFIRMATORY_EVALUATOR_INVOCATIONS = 0; NEW_CONFIRMATORY_METRIC/TASK_EFFECT/COMPARISON_EVIDENCE = 0; REAL_FINAL_SCIENTIFIC_SPECIFICATION_CREATED = NO; REAL_FINAL_TREATMENT_DIGEST_CREATED = NO; REAL_S24C_FREEZE_RECORD_CREATED = NO; REAL_WORKLOAD_AUTHORIZATION_CREATED = NO; SCIENTIFIC_EXECUTION_COMMITMENT_CREATED = NO; CANARY_STARTED = NO; V4_ARTIFACT_MODIFICATIONS = 0. DEVELOPMENT_TEST fits from early tests remain under their preserved `/tmp` root and were not sealed into a final census.

## AH. Historical dispositions

Q1_R9 = FAILED; Q1_R10 = FAILED; PRE12 = SECURITY_BLOCKER_REMAINS; PRE13 = MANAGED_FIT_TERMINAL_RECONCILIATION_REMEDIATED. None was changed or promoted.

## AI. Final runtime qualification V2

SCHEMA: `vixana.v6.final-successor-runtime-qualification/2.0`. CANONICAL_DIGEST/RAW_SHA256: **NOT CREATED**.

## AJ. Readiness

READY_FOR_FINAL_S24C_FREEZE: **NO**. S24C_FROZEN: **NO**. Production-source repair is required in a separate remediation step before restarting qualification.

## AK. Stop

NEXT_STEP_STARTED: **NO**. STOP_MARKER: **READY_FOR_HUMAN_REVIEW**. Sealed failure evidence: `backend/outputs/successor_preparation/q1_r11/early_census_root_contract_failure.json`, canonical digest `9844ad1da1f7f7c1bcd682f9e2f4820a7b47c129715c73a9d6280d96a316cec1`, raw SHA-256 `2519fa5275f42dfcdde704931f93b723d73fc0bd4a9e5b5ad0cba06a3ba2dddb`.
