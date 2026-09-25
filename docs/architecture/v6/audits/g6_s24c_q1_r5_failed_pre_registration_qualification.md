# G6-S24C-Q1-R5 FINAL RUNTIME QUALIFICATION REPORT

## A. Status

`STEP_STATUS = FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`.
`FINAL_CLASSIFICATION = GENUINE_FINAL_PREPARATION_PRE_REGISTRATION_QUALIFICATION_FAILURE`.
Q1-R5 stopped at the first production blocker. The fresh preparation graph is partial failed-qualification evidence and is **not** a qualified final runtime seal. The sealed failure receipt is `backend/outputs/successor_preparation/q1_r5/pre_registration_failure_receipt.json` (canonical digest `ef71c4a7e38707393b49085ea3530ec0efc47a4ab3e3b87546838259d45f16d8`, raw SHA-256 `3415d758ca774cd3dc13f0c98be8038e00761570196a5069a6d17846d8f2af1a`).

## B. Runtime

RuntimeSourceIdentityManifest/v2 remained `7a5bbe886a4e7afa4cc64e1f2ae6d4f79b4c7d497197c89fb89bad0142cef9b5`, with 72 bound files and zero production source modifications during Q1-R5. PRE6's separate scientific-input accounting, full-input preflight, scoped prelaunch check, and `/2.0` successor/resource contracts were present.

## C. Selected input ceiling

The prospective input ceiling was **734,003,200 bytes (700 MiB)**. The mechanical N58 floor and fresh maximum full Arrow size were **688,058,330 bytes**, tied at tasks 168337 and 168338. Exact headroom was **45,944,870 bytes**, 6.677467% of the maximum; all 58 freshly built full inputs fit. Both large SEARCH scopes were 619,314,330 bytes and independently reproduced. The ceiling is fixed for this qualification and does not permit any postseal byte drift. The qualification-only V2 resource-policy digest was `a95a5965a87cba17209ecc072b353794cec6812b27efa78b5ac6fb7a2808a52f`; its 600-second watchdog was **not** selected as a final protocol value.

## D. PRE5 precision regression

The Task146606 precision regression passed in the full V6 suite. Three fresh independent Task146606 rebuilds matched the Q1-R5 Arrow bytes and hash. Its fresh canonical parity attestation passed exact learner-input equality; no finite-value difference remained.

## E. Historical integrity

V4 remained `V4_CLOSED_INCOMPLETE`. Its closure digest was `2f5eab3dee0fe5ae7727dec02ce503504444226c8ea9ba8231d4309ab900515f`; a fresh 5,862-file, 1,683,068,693-byte tree hash matched the opening digest `8d73fda576a3d81e4369d617c68304a5541aa2f29f8dbe0a312383631431bb6b`. V4 modifications: **0**. Inventory V1 raw SHA-256 remained `22bc1fbd98332a956f901467e005c3a402882ffebc809be3aca9ea5828b1ae7f`. Earlier Q1-R3/Q1-R4 context and failed-evidence hashes matched their opening baseline; none was promoted or overwritten.

## F. Feature identity

The exact `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` order and digest `ebcbb066e52296640ad37502c6f0667f31877cc8febc4a7a7f23fdfe60c48b6b` were used. Fresh `vixana.v6.feature-identity/1.0` checks covered **28,932** features across 58 tasks, with zero source, prompt, execution, or storage name collisions and zero ambiguous resolutions.

## G. Task359994

The fresh prompt was **4,403 UTF-8 bytes**, **1,189 tokens**, SHA-256 `da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135`. The semantic names `X` and `Y` map to storage `f__X_` and `f__Y_`. Continuity classification: `STRONG_FORENSIC_SUPPORT_NOT_CRYPTOGRAPHIC_PROOF`.

## H. Final context projection

Fresh `FINAL_SUCCESSOR_CONTEXT`: `backend/outputs/successor_preparation/q1_r5/context_projection.json`; canonical digest `c1d5d6f024bdce4f6dfaad732663565ce1642a7794d011047935910e208b48a6`; raw SHA-256 `e5746e41391e64564bc4e13ff179baed5fb657038491129b90dd300219a6bb86`. All 58 payloads were archived. Routing was **37 model-admissible / 21 context fallback**, with zero changes. This projection remains part of the failed Q1-R5 graph.

## I. Isolation

Fresh bubblewrap readiness and repeat verification passed all nine checks, including outer denial, network isolation, read-only bind, and environment scrub. Primitive: `/usr/bin/bwrap`, version 0.12.0, raw SHA-256 `6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`. Readiness canonical digest: `9453c5001da87b4f258dcb5460729c3c59fb45f31e7ea04b7ae3b9482054d230`. No unisolated fallback occurred.

## J. Execution / outer barrier

The strict `/2.0` runner and PRE2/PRE4 regressions passed. A real isolated DEVELOPMENT fit on task 29 completed with a scoped Arrow and typed FeatureProgram; full-matrix IPC bytes were zero. The real isolated DEVELOPMENT outer-barrier matrix passed four tests at the 700 MiB candidate ceiling, covering denial before the synthetic freeze and guarded capability after it. No locked evaluation or confirmatory execution occurred.

## K. Authority

The targeted authority/custody tests passed, including exact public commitment membership and wrong/forged cases. The isolated DEVELOPMENT crash matrix observed zero duplicate launches, zero reclaimed consumed authority, zero transferred unused authority, and zero failed attempts repaired to success. No real successor scientific authority was created.

## L. Model send

The fake local HTTP durability matrix passed **13 tests**. Ambiguous-send replay, fallback, next-request, and next-task counts were each **0**. Live model sends were **0**.

## M. Crash / restart

The four real isolated DEVELOPMENT crash/outer tests covered coordinator kill during fit, after intent, after `Popen` before started, before finish, and after finish. No duplicate physical launch or authority reclaim was observed. The direct evidence is `backend/outputs/successor_preparation/q1_r5/crash_isolation_700mib_evidence.json`.

## N. Fresh materializations

**58/58** full Arrows and manifests were freshly rebuilt from frozen custody under `q1_r5/materializations`, with source/snapshot/task/split identities checked before build and Arrow/manifest readback after publication. No Q1-R3/R4 or PRE5/PRE6 artifact was substituted. All 58 fit the selected 700 MiB ceiling.

## O. Fresh canonical parity

**58/58 PASS, EXACT_EQUALITY**, using the unmodified canonical independent checker, including task 189356. Diagnostic cache used: **NO**. Parity checker source SHA-256: `11e7d72257fb51b5258707a7eb62e48c950c9229cfbd3772f87c1ba5f4a0d25a`; independent reference source SHA-256: `95f5bc421732b624673fd24f8c4872f9a218bf1fff1bce646842bf776174b449`. Sealed attestations are under `backend/outputs/successor_preparation/parity_attestations/q1_r5/` and remain failed-qualification evidence because the later validator failed.

## P. Inventory V2

`backend/outputs/successor_preparation/n58_materialization_inventory_v2.json` was sealed as `vixana.v6.n58-materialization-inventory/2.0`, class `FINAL_SUCCESSOR_MATERIALIZATION`, bound to runtime `7a5bbe...`, the exact roster, new context, 58 fresh materializations, and 58 fresh parity attestations. Canonical digest: `1789292af980dfe20ab984b5bbd6690a9b4da9838a58163f5a3acad6993ab72d`; raw SHA-256: `8b2145693c86bb23bedddcd18bce81d2a376bb3f45413853e72cb092e6695d2f`. A separate qualification resource binding records the 700 MiB candidate. This inventory is **not qualified for promotion**.

## Q. Pre-registration qualification

The genuine read-only request was sealed at `backend/outputs/successor_preparation/qualification_requests/q1_r5_final_n58.json` (canonical digest `c6337b82c47c319e21faf1cd4965d9fa98cb8980b970c44fea3e083441618b4c`). Validation **failed** in `SuccessorRunner._verify_inventory` when its `_read_json` default 8 MiB cap rejected the first oversized frozen split manifest. Task 189354's split manifest is **14,138,032 bytes**, exceeding 8,388,608 by 5,749,424 bytes. Its canonical digest `352791e9acf4f8dcf5caad223c4fdb78d6bd82f4c7c3a86c2b4d30df269a7dad` matches the frozen roster, so the input is genuine. Frozen split manifests for tasks 189356 (11,101,888 bytes), 359994 (61,018,430), and 360113 (15,623,085) also exceed the cap. No pre-registration PASS result was created. The request was non-executable and non-scientific; it allocated no scientific run or authority and invoked no fit, send, or evaluator.

## R. Reproducibility

Independent fresh rebuilds matched full Arrow bytes and SHA for tasks 29, 146606 (three repeats), 168337, 168338, 189356, 190412, 359994, and 360113. The two large SEARCH scopes also reproduced their scoped byte counts and SHA exactly, with zero outer rows.

## S. Resource measurements

The required ten-task × five-worker matrix was **not started**, in accordance with the first-blocker stop. One prior representative task-29 DEVELOPMENT `/2.0` run completed: full-matrix IPC 0, scoped input 79,546 bytes, control bundle 6,227 bytes, residual 10,498 bytes, model 991 bytes, process-tree peak RSS 206,131,200 bytes, and coordinator wall 1.212 seconds. The 168337/168338 full and scoped byte ceilings were checked by fresh builds and scope reproductions; repeated worker measurements for them were not reached. No final resource claim is made.

## T. Watchdog evidence

The 120/300/600-second comparison was **not reached** because the ten-task measurement matrix did not start. No worker watchdog was selected; 150-second telemetry remains observational only.

## U. Security

The pre-blocker ECC-guided manual PRE6 boundary checks verified a positive signed 64-bit input limit, separate sealed input and residual accounting, rejection of a same-size unsealed extra file, rejection of a symlinked excluded input, disk-space preflight, and no adaptive quota or decompression fallback. The full final Q1-R5 security review was **not completed** after the mandatory stop. No reachable HIGH/BLOCKER finding was established in the completed checks; this is not a final security clearance. The known local filesystem check/use interval still requires fresh preflight and child digest verification.

## V. Tests

Targeted PRE5 precision, PRE6 resource, strict runner/PRE4, isolation, model-send, durability, authority, and custody tests passed. Full `python -m pytest tests/v6 -q`: **1,373 passed** in 378.48 seconds. The 700 MiB isolated crash/outer copy: **4 passed**. `compileall` and `git diff --check` passed. Ruff, mypy, pyright, bandit, and semgrep were unavailable, so no scan result is claimed.

## W. Qualification record

No `vixana.v6.final-successor-runtime-qualification/1.0` record was created. Path, canonical digest, and raw SHA-256: **none**. The sealed failed-qualification receipt is identified in section A.

## X. Scientific side effects

`CONFIRMATORY_LEARNER_FITS = 0`; `LIVE_MODEL_SENDS = 0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS = 0`; `NEW_CONFIRMATORY_METRIC_EVIDENCE = 0`; `NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE = 0`; `NEW_CONFIRMATORY_COMPARISON_EVIDENCE = 0`; `V4_ARTIFACT_MODIFICATIONS = 0`. Preparation, parity, test fixtures, and one DEVELOPMENT fit were non-confirmatory.

## Y. Remaining blockers

The production pre-registration validator's 8 MiB structured JSON cap is incompatible with four frozen N58 split manifests. A separately reviewed engineering remediation must define safe split-manifest handling, preserve the existing custody bytes and scientific semantics, and then restart final qualification under a new runtime identity. Q1-R5 artifacts remain historical failed-qualification evidence. The final resource matrix, graph mutation tests, complete security review, and final runtime seal were not reached.

## Z. Readiness

`READY_FOR_FINAL_SCIENTIFIC_PROTOCOL_REVIEW = NO`.
`READY_FOR_S24C_FREEZE = NO`.

## AA. Stop

`NEXT_STEP_STARTED = NO`.
`STOP_MARKER = READY_FOR_HUMAN_REVIEW`.
No production source repair, final watchdog selection, real experiment specification, real workload authorization, scientific execution commitment, S24C freeze, or full Claude protocol review was started.
