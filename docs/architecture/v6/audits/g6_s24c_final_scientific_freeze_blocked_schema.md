# G6-S24C FINAL SCIENTIFIC FREEZE REPORT

## A. Status

`STEP_STATUS: STOPPED`; `FINAL_CLASSIFICATION: SCIENTIFIC_SPECIFICATION_SCHEMA_INCOMPLETE`.

The freeze stopped at the final scientific specification schema gate. No S24C specification, treatment digest, or freeze record was created. This is a production contract blocker; source repair is outside this freeze step.

## B. Qualified Runtime

Recomputed `RuntimeSourceIdentityManifest/v2`: `2413a59edbc0316df597d4ae820f4f77df23b38e4699df3607811ba686bec021`, **76** files. Q1-R8 record: schema `vixana.v6.final-successor-runtime-qualification/1.0`, classification `FINAL_RUNTIME_QUALIFIED_PRE_S24C`, canonical digest `8a1c7042b6df69361a02d0fed28648e466ca769a69ab65e7ccded93f9dff1566`, raw SHA-256 `8ca3914be5f45c88b47dbdb230706a9aea6a36b3adaca51dedb8207b2fbad4aa`. All **31** evidence references rehashed; no mismatches. Its freeze readiness is true, `s24c_frozen` false, and its real specification, real authority, scientific commitment, and final treatment flags are false.

## C. Development Fit Accounting

`TOTAL: 60`; `RECONCILED: YES`. The resource matrix has **50** distinct Task/run paths: ten tasks, each with runs 1–5. The later v3 linked representative summary has **9** distinct run 6 paths. The initial representative summary's nine run 1 paths overlap the matrix in eight places; its remaining path is `resource/task_29/run_1/qualification_result.json`, the **one** extra fit. Thus `50 + 9 + 1 = 60`, with no double counting. All 60 paths have `qualification_result.json` and fit started and finished ledger receipts. Both representative summaries' row hashes match the existing files. No fit was run for this check.

## D. Experiment Identity

Approved ID: `TIER_C_ARM3_VS_ARM2_SUPERIORITY_V5_R6`. The scoped protocol and preparation artifact search found this ID only as a candidate in the C1 audit, not as a real frozen experiment. No ID was registered or migrated.

## E. Population / Splits

Required roster: `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1`, digest `ebcbb066e52296640ad37502c6f0667f31877cc8febc4a7a7f23fdfe60c48b6b`, N=58. Required split protocol: `TIER_C_NESTED_OPENML_SPLIT_V1`, official repeat 0/fold 0 outer split and 80/20 hash inner split with seed 20260917. **Not frozen by S24C.**

## F. Arms

Required control: `CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH`; treatment: `CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH`; primary comparison: Arm3−Arm2. **Not frozen by S24C.**

## G. Search Budget

Required K=8, logical max=6, physical max=6, repair max=0, successor context budget=6144. **Not frozen by S24C.**

## H. Routing / Context

Q1-R8 context canonical digest `aa174931a20b48e43724053c685c8008819ffca39a0f0d0c3e6e198dd2a6f83e`; routing 37 model admissible / 21 fallback. **Not frozen by S24C.**

## I. Model Treatment

Required model `qwen2.5-coder:3b-instruct-q4_K_M`; model digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`; metadata `36e41d41a2d34ae5653fbe6275a5a8e0d1d2e6731afbd570edca1bc1a2778ced`; bundle `edc70bc7f08bdc0626bdccac2049ca4ba07ea8aea628f9b8df6315d61434c51e`; generation semantics `df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21`. **Not frozen by S24C.**

## J. Fallback Rules

Required Arm2 deterministic cap fallback; Arm3 context budget and valid yield fallbacks only. Unknown or ambiguous references invalidate before AST acceptance; collisions stop for review. **Not frozen by S24C.**

## K. Resource / Readiness

Required resource policy `64012c1510cc08ac770b007e733a6767601db7434f885909e698da836da6317d`; readiness policy `caf3fac68fb4a69f61db6a606522b5cb66d949c9078cc963e66d57dde5fe3f08`; watchdog 120 seconds; model timeout 300 seconds. **Not frozen by S24C.**

## L. Materialization / Parity

Q1-R8 Inventory V2 canonical digest `1115ae11aa72d4b1d85bde77735375996104ea105375e511d7c8f21eba452a33`; Q1-R8 records 58/58 exact parity. **Not frozen by S24C.**

## M. Pre-Registration V2

Q1-R8 request canonical digest `e6a870ab8bc87118c56fd5ba024fa8f398e5ac57910711c9f0a26f319c44aebb`; result `8ff7db1657626507b6e836692b0747c6f78068f220ab399c393cbd813a25b1a8`. **Not frozen by S24C.**

## N. Statistical Protocol

Required paired task mean t evaluation; unweighted task mean; symmetric relative effect v1; one sided superiority with null mean effect ≤0; alpha 0.05; distinct practical threshold 0.05; power 0.80; planning SD 0.15; planning effect 0.05; N=58. Exact component identities were not resolved into a final specification because the schema gate failed. **Not frozen by S24C.**

## O. Missingness / Assumption Rules

Required: missing preregistered task evidence makes the result incomplete; no N57 rescue; zero between task variance means `METHOD_ASSUMPTIONS_UNSATISFIED`; no alternate test. **Not frozen by S24C.**

## P. Final Scientific Specification

Required successor schema: `vixana.v6.successor-execution-spec/3.0`. **No final specification, canonical digest, or raw SHA-256 exists.** Production `parse_successor_spec` enforces exact top level and nested fields. Its v3 fields omit explicit task/split/custody identity bindings, the exact control and treatment arm identities and lifecycle, fallback rules, pre-registration V2 request/result identities, authorization schema, and Q1-R8 qualification identity. Its `statistics` object has seven digest fields but no explicit hypothesis, alpha, practical threshold, power, planning SD/effect, or planned N fields. Adding those fields to a candidate is rejected as unknown; leaving them out fails the instruction that one final scientific specification bind all required frozen values. The separate legacy `ExperimentSpecification` dataclass also lacks these successor-specific fields and offers only general policy identity pairs and a statistical plan digest. Encoding the missing choices in new auxiliary artifacts or ad hoc identity keys would require a new contract decision, forbidden in this step.

Sources: `backend/automl/v6/successor_execution_contract.py` (`parse_successor_spec`, `exact`), `backend/automl/v6/gate6_types.py` (`ExperimentSpecification`).

## Q. Final Treatment Identity

`FINAL_TREATMENT_DIGEST: NOT_CREATED`. The treatment digest may only be computed after a complete validated final specification.

## R. S24C Freeze Record

`SCHEMA: NOT_CREATED`; `CANONICAL_DIGEST: NOT_CREATED`; `RAW_SHA256: NOT_CREATED`.

## S. Mutation / Consistency Matrix

Not run: there is no valid frozen S24C specification to copy and mutate.

## T. Tests

Read only checks passed: runtime manifest identity and file count; Q1-R8 record canonical/raw identity and all 31 evidence references; 60 distinct fit result paths with started and finished ledger receipts; initial and v3 representative row hashes. `git diff --check` passed. Focused freeze tests, full `tests/v6`, compileall, and optional scanners were not run after the mandatory schema stop.

## U. Side Effects

This freeze attempt made **0** live model generation requests, confirmatory learner fits, confirmatory evaluator invocations, new confirmatory metric/task effect/comparison evidence, real workload authorizations, scientific execution commitments, canary starts, and V4 artifact changes. Existing sealed Q1-R8 evidence was not modified. No production source was edited.

## V. Readiness

`S24C_FROZEN: NO`; `READY_TO_MINT_REAL_WORKLOAD_AUTHORIZATION: NO`; `REAL_WORKLOAD_AUTHORIZATION_CREATED: NO`; `READY_FOR_CANARY: NO`; `CANARY_STARTED: NO`.

## W. Stop

`NEXT_STEP_STARTED: NO`; `STOP_MARKER: READY_FOR_HUMAN_REVIEW`. Required next action is a separately authorized production specification contract remediation and renewed qualification of any changed runtime before a new S24C freeze attempt.
