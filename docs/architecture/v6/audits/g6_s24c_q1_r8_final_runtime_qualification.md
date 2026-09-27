# G6-S24C-Q1-R8 FINAL RUNTIME QUALIFICATION REPORT

## A. Status

`STEP_STATUS: PASS`; `FINAL_CLASSIFICATION: FINAL_RUNTIME_QUALIFIED_PRE_S24C`. Performance blinded, non-confirmatory.

## B. Runtime

Identity `2413a59edbc0316df597d4ae820f4f77df23b38e4699df3607811ba686bec021`; file count **76**; production source modifications **0**. Fresh manifest equals the PRE9 seal byte for byte at the source-entry level.

## C. PRE9 Transition

Canonical digest `d1fde7bd8b7ccf2f269a03d91422e702d504041c3eff3644413fc85423001de0`; reason `PRE_REGISTRATION_CONTRACT_V2_REMEDIATION`. PRE8-R2 remains valid; Q1-R7 remains failed; scientific treatment behavior unchanged.

## D. External Attestor

Installed root-owned attestor SHA-256 `1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850`. It is outside the 76-file source manifest.

## E. Genuine Runtime Readiness

Production ordinary-user verifier **PASS** using the fixed root receipt. Receipt age at verification start **8.404 seconds**, at completion **11.465 seconds**. Readiness-policy binding `caf3fac68fb4a69f61db6a606522b5cb66d949c9078cc963e66d57dde5fe3f08`. Installed bundle rehash and live version/tags/show checks were enabled. This observation does not remain fresh for later execution. Temporary-copy negatives: **15/15 rejected**.

## F. Generation Semantics

A: `{'num_ctx': 8192, 'num_predict': 2048, 'seed': 20260922, 'temperature': 0.0, 'top_k': 1, 'top_p': 1.0}`, `stream=false`, structured format digest `a53ee68dc922b4df85b39a6ce9f0df77bce577f8751f7ab29ffb2af4cf7f515f`. B: **22 identity-bound omitted behaviors**. C: **[]**. Model treatment identity complete; no option, prompt, or live generation change.

## G. Successor Contracts

Spec `vixana.v6.successor-execution-spec/3.0`; authorization `vixana.v6.successor-workload-authorization/2.0`; pre-registration request `vixana.v6.pre-registration-qualification-request/2.0`; result `vixana.v6.pre-registration-qualification-result/2.0`. V1 remains historical and strict.

## H. Exact Request Authority

37 model-admissible tasks; **222 logical** and **222 physical** slots; **0 repair**. 14 synthetic membership/reuse mutations rejected. No real authority minted.

## I. Send Durability

Fake local HTTP and crash/restart tests passed. Ambiguous replay, fallback, next-request and next-task counts are **0**; unauthorized slot network transmissions **0**. No live `/api/generate` call.

## J. Split Contract

**58/58** frozen manifests validated. Generic JSON cap **8,388,608 bytes**; dedicated frozen split cap **67,108,864 bytes**. Tasks 189354, 189356, 359994, and 360113 used the dedicated reader. Task359994 parser RSS is operational, not learner RSS.

## K. Feature Identity

**58 maps**, **28,932 features**; source, display, execution, storage, and ambiguous-reference collisions all **0**. A copied qualification-tooling schema label was corrected by a new sealed attestation with explicit supersession; the original file remains intact.

## L. Task359994 Prompt

Semantic names `X`, `Y`; storage names `f__X_`, `f__Y_`. **4403 UTF-8 bytes**, **1189 tokens**, SHA-256 `da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135`.

## M. Task146606 Precision

PRE5 finite-value round-trip regression passed; fresh canonical parity is exact. Three independent rebuilds match Arrow SHA-256 `03ce372ce965ddfeb5f086868e3b2d376d87c5e1460a0dea2978eb80c665022a` with no finite-value mismatch.

## N. Final Context

Fresh Q1-R8 context canonical digest `aa174931a20b48e43724053c685c8008819ffca39a0f0d0c3e6e198dd2a6f83e`; raw SHA-256 `9684cd4befdb71fb13a53acf9bd7eb999b0e8e74b060181acbbbf559f96496ec`. Routing **37 model-admissible / 21 fallback**, delta **0**. All 58 prompt payloads are archived and rehashed; model-visible semantics unchanged. The V2 request jointly binds context and the runtime/model/policy identities.

## O. Fresh Materializations

**58/58** built from frozen custody ARFF and read back. Maximum Arrow **688,058,330 bytes** on Tasks168337/168338, below **734,003,200 bytes**. Fresh source, snapshot, task and split identities match.

## P. Fresh Canonical Parity

**58/58 EXACT_EQUALITY** using independent no-cache reconstruction, including Tasks189356 and 146606. Diagnostic cache used: **NO**.

## Q. Inventory V2

Fresh `vixana.v6.n58-materialization-inventory/2.0` class `FINAL_SUCCESSOR_MATERIALIZATION`; canonical digest `1115ae11aa72d4b1d85bde77735375996104ea105375e511d7c8f21eba452a33`; raw SHA-256 `5df4ad537710132984b6bdbc6957f9f8ce997cfc6858f5b7e64ecd95ace6e5b1`. It binds fresh materializations, parity, runtime, context, materializer, checker, roster, and splits.

## R. Genuine Pre-Registration V2

Request digest `e6a870ab8bc87118c56fd5ba024fa8f398e5ac57910711c9f0a26f319c44aebb`; raw SHA-256 `e86361df8dae3003e8b9d8c5967cefd936656a2c8cf1e1b278ef455838ec1a71`. Result digest `8ff7db1657626507b6e836692b0747c6f78068f220ab399c393cbd813a25b1a8`; raw SHA-256 `b5d7fd1a4d0f7acd742ed49265f3c4a4f2019caf26ef4c83ad7a1d558d9e85d2`. **READ_ONLY_VALIDATION_PASS**, 58 parity tasks, non-executable and non-scientific. The result records the 76-file runtime, v3/v2 capability, stable-model source, bundle, metadata, semantics, attestor, readiness and resource bindings, and legacy preparation graph.

## S. Final-Graph / V2 Mutation Tests

**38/38 rejected** on temporary copies, including runtime/file count, contract schemas, model and policy identities, stable source, roster, context, inventory, parity, split, materializer, checker, feature identity, tokenizer, unknown/missing fields, duplicate JSON, nonfinite JSON, and V1/V2 confusion. Sealed Q1-R8 evidence was not mutated.

## T. Isolation

Fresh `/usr/bin/bwrap` SHA-256 `6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`; version `bubblewrap 0.12.0`. All nine namespace, bind, inner/outer, scratch, host, network, environment, and exit checks passed.

## U. Outer Barrier / Fit Authority

Synthetic DEVELOPMENT checks deny outer access before freeze and require the correct frozen treatment, authorization, commitment and exact membership afterward. Wrong IDs, subset, superset, duplicate, task, experiment, and consumed/closed authority are rejected. Coordinator physical fits: **0**.

## V. Crash / Restart

Full-suite cases cover after intent, after Popen before started, during active fit, before finish and after finish. Duplicate physical fits, authority reclamation/transfer, and failed-attempt repair into success: **0/0/0/0**.

## W. Isolated Development Execution

The production v3/v2 structural contract check was bound to the genuine V2 result before **9 representative DEVELOPMENT fits** in dedicated authorized Gate6 children. Coordinator fits **0**; full-matrix IPC **0 bytes**.

## X. Reproducibility

**10 independent rebuilds** across eight tasks, including three Task146606 repeats; Arrow hash, size, materializer and feature identity matched fresh evidence.

## Y. Resource Policy

Prospective binding `64012c1510cc08ac770b007e733a6767601db7434f885909e698da836da6317d`. Input **734,003,200**, control **33,554,432**, residual **524,288,000**, artifact **104,857,600** bytes; worker memory **8,589,934,592** bytes; watchdog **120 seconds**; model request timeout **300 seconds**. The initial unsealed copied-driver policy was replaced before inventory sealing or worker launch, as recorded in `resource_policy_selection_audit_final.json`.

## Z. Resource Matrix

**50 distinct fresh workers** over ten tasks, five per task. Maximum measured worker wall **11.576 seconds**. Full/scoped input, control, residual, artifact, process-tree RSS and fit/predict/serialize/reload milestones are in the journal. Cache state: warm page cache with fresh processes; no true cold-cache claim.

## AA. Watchdog Validation

Frozen **120-second** watchdog retained; measured maximum **11.576 seconds**, margin **108.424 seconds**. No valid worker exceeded it.

## AB. Security

Manual source review and dynamic negatives found **0 reachable high/blocker findings**. Local root/custody trust assumptions are recorded. Optional ruff, mypy, pyright, bandit and semgrep were unavailable.

## AC. Tests

PRE2–PRE9 focused group **159 passed**; request/send group **41 passed**; precision/split **21 passed**; outer/authority **14 passed**; fresh isolated outer test **4 passed**. Full `tests/v6`: **1447 passed**, 0 unexplained failures. `compileall` and `git diff --check`: PASS.

## AD. Test-Cache Hygiene

Disposable `/tmp/bench_materialized_s24a_r` was a test fixture only; the final context, materializations, parity, inventory, request, and result contain no reference to it.

## AE. Side Effects

DEVELOPMENT physical fits: **60**. Confirmatory fits, live generation, confirmatory evaluator invocations, new metric/task-effect/comparison evidence, real authorization, scientific specification/commitment, and V4 modifications: **0**.

## AF. Historical Dispositions

Q1-R6 remains superseded by PRE8-R2 (`b135e5c723fcc2a42d7108149aa03f2f3517af1db3d04a93bd76c6b4c274db5e`). Q1-R7 remains `FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED` (`04e66fbc40920831ef134d3914692d0cf408f8a6d6f30191261844bc95012a00`). PRE8-R2 remains valid; PRE9 transition is `d1fde7bd8b7ccf2f269a03d91422e702d504041c3eff3644413fc85423001de0`.

## AG. Final Runtime Qualification Record

Schema `vixana.v6.final-successor-runtime-qualification/1.0`; canonical digest `8a1c7042b6df69361a02d0fed28648e466ca769a69ab65e7ccded93f9dff1566`; raw SHA-256 `8ca3914be5f45c88b47dbdb230706a9aea6a36b3adaca51dedb8207b2fbad4aa`. It binds the evidence listed in the sealed record.

## AH. Readiness

`READY_FOR_FINAL_S24C_FREEZE: YES`; `S24C_FROZEN: NO`. A fresh root receipt is required at eventual scientific execution.

## AI. Stop

`NEXT_STEP_STARTED: NO`; `STOP_MARKER: READY_FOR_HUMAN_REVIEW`.
