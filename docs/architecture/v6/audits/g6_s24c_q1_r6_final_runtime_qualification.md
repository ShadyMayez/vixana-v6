# G6-S24C-Q1-R6 FINAL RUNTIME QUALIFICATION REPORT

## A. Status

- `STEP_STATUS: PASS`
- `FINAL_CLASSIFICATION: FINAL_RUNTIME_QUALIFIED_PRE_S24C`
- Scientific mode: performance-blinded, non-confirmatory qualification.
- Final runtime record: `backend/outputs/successor_preparation/q1_r6/final_successor_runtime_qualification_v1.json`.

## B. Runtime

- `IDENTITY: 9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4`
- `FILE_COUNT: 72`
- Every bound path and raw SHA-256 matched the PRE7 RuntimeSourceIdentityManifest/v2 file; its raw SHA-256 is `464575e3fc9aefafdf4fbb0b7a6fe6d660a7f1100aa79901455d42972df7c1ad`.
- `PRODUCTION_SOURCE_MODIFICATIONS_DURING_Q1_R6: 0`. The existing unrelated worktree changes were preserved.

## C. Split-Manifest Contract

- `GENERIC_JSON_LIMIT: 8,388,608 bytes`
- `FROZEN_CUSTODY_SPLIT_LIMIT: 67,108,864 bytes`
- `N58_PASS_COUNT: 58/58` under the dedicated custody split reader. The generic reader remained unchanged.
- Large split results: Task 189354 `14,138,032`, Task 189356 `11,101,888`, Task 359994 `61,018,430`, and Task 360113 `15,623,085` bytes; all passed. Task 359994 remained below 64 MiB.
- Evidence: `q1_r6/n58_split_validation.json`. The PRE7 negative suite passed 20/20, including size, root, symlink, schema, duplicate-key, and malformed-structure cases.

## D. Split Parser Operational Resource

- `TASK359994_BYTES: 61,018,430`
- `PARSE_AND_VALIDATION_SECONDS: 9.045365792`
- `PARSER_PROCESS_VM_HWM / PEAK_RSS: 756,932,608 bytes`
- This fresh-process observation belongs to the operational validator. It is excluded from scientific learner worker RSS and the 8 GiB worker comparison.
- Evidence: `q1_r6/task_359994_parser_telemetry.json`.

## E. 700 MiB Input Ceiling

- Selected `max_input_materialization_bytes: 734,003,200` remained fixed.
- `MAX_FINAL_INPUT_BYTES: 688,058,330`; `MAX_TASKS: 168337, 168338`.
- `HEADROOM: 45,944,870 bytes`; `ALL_N58_ADMITTED: YES`.
- Fresh Arrow size and raw hash readback passed for all 58. Evidence: `q1_r6/input_ceiling_attestation.json` and `q1_r6/materialization_journal.jsonl`.

## F. Historical Integrity

- V4 remained `V4_CLOSED_INCOMPLETE`; closure digest `2f5eab3dee0fe5ae7727dec02ce503504444226c8ea9ba8231d4309ab900515f`.
- Fresh final V4 tree: 5,862 files, 1,683,068,693 bytes, digest `8d73fda576a3d81e4369d617c68304a5541aa2f29f8dbe0a312383631431bb6b`. `V4_ARTIFACT_MODIFICATIONS: 0`.
- Inventory V1 raw SHA-256 remained `22bc1fbd98332a956f901467e005c3a402882ffebc809be3aca9ea5828b1ae7f`. Earlier Q1-R3/R4/R5 failure evidence remained in place and was not promoted.
- Evidence: `q1_r6/final_integrity_audit.json`.

## G. Feature Identity

- `vixana.v6.feature-identity/1.0`; 58 maps, 28,932 features.
- Source, prompt-display, execution-ID, storage, and ambiguous-reference collision counts: zero.
- Evidence: `q1_r6/feature_identity_attestation.json`.

## H. Task359994 Prompt

- `4,403` UTF-8 bytes; `1,189` tokens; SHA-256 `da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135`.
- Display names `X`, `Y`; storage names `f__X_`, `f__Y_`.
- Classification: `STRONG_FORENSIC_SUPPORT_NOT_CRYPTOGRAPHIC_PROOF`.

## I. Task146606 Precision

- The PRE5 production ARFF round-trip path remained active. Task 146606 passed fresh canonical no-cache learner-input parity, the targeted precision test, and three independent raw Arrow rebuilds with the same SHA-256 `03ce372ce965ddfeb5f086868e3b2d376d87c5e1460a0dea2978eb80c665022a`.
- No finite-value difference was observed.

## J. Final Context

- `PATH: backend/outputs/successor_preparation/q1_r6/context_projection.json`
- `CANONICAL_DIGEST: 67a7b5ed77cb267f4730831c43ad78533f8734b9ea996bf6e43401af68889da1`
- `RAW_SHA256: 67626a4915c31c0d017f66d1a820f3cf8c3f3a79ef94507fb5242d8987a5fb57`
- `ROUTING: 37 MODEL_ADMISSIBLE / 21 FALLBACK_MODEL_CONTEXT_BUDGET`; routing differences from the frozen predecessor: zero. All 58 prompt payloads were freshly archived.
- Context metadata depends on materialization metadata, so it was built after the fresh Arrow set and before parity/inventory publication.

## K. Isolation

- Fresh `/usr/bin/bwrap` capability probe: version `bubblewrap 0.12.0`, raw SHA-256 `6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`.
- Nine checks passed: namespace, read-only bind, inner access, outer denial, scratch write, host-path denial, network isolation, environment scrub, and normal child exit.
- Evidence: `q1_r6/isolation_readiness.json`; readiness must be freshly reproved at future execution.

## L. Fresh Materializations

- `58/58` freshly built from custody ARFF and read back under `FINAL_SUCCESSOR_MATERIALIZATION`. All source, snapshot, task, split, Arrow, and manifest identities matched. Publication and durability tests passed.
- Evidence: `q1_r6/materialization_journal.jsonl` and `q1_r6/materializations/`.

## M. Fresh Canonical Parity

- `58/58 EXACT_EQUALITY`, including Task 189356, on the independent canonical no-cache checker.
- `CHECKER_IDENTITY: 11e7d72257fb51b5258707a7eb62e48c950c9229cfbd3772f87c1ba5f4a0d25a`
- `DIAGNOSTIC_CACHE_USED: NO`. All 58 new attestation raw hashes and canonical digests were reverified against the ordered journal.
- Evidence: `q1_r6/parity_journal.jsonl` and `parity_attestations/q1_r6/`.

## N. Inventory V2

- `PATH: backend/outputs/successor_preparation/q1_r6/n58_materialization_inventory_v2.json`
- Schema `vixana.v6.n58-materialization-inventory/2.0`; class `FINAL_SUCCESSOR_MATERIALIZATION`.
- `CANONICAL_DIGEST: 8dbb18d58cbf7398b87b6afa3ed5f7595b6d7cd1257aab7afe9a33f1073e1a29`
- `RAW_SHA256: b775938b96b472babd14e4e7b44743ecbb60f88e99ed2931c8e874a1ad7a5dd1`
- The separate qualification resource binding links this inventory to policy v2 and the 700 MiB ceiling; the worker watchdog remains pending protocol review.

## O. Genuine Pre-Registration

- `RESULT: READ_ONLY_VALIDATION_PASS`, with all 58 inventory entries, split manifests, parity attestations, context, runtime, and component identities verified. The four splits above 8 MiB were accepted through the dedicated reader.
- `RESULT_PATH: backend/outputs/successor_preparation/q1_r6/pre_registration_qualification_result.json`
- `CANONICAL_DIGEST: ba099126cb13ec40db2d03cafeac7aef26038f11e45262e3bdf7150dd551c20c`
- `RAW_SHA256: f1ad7e310c49b22a2f92b18a2a4741d05b22e3a77fa2889f194ea85bebc059a5`
- `EXECUTABLE: NO`; `SCIENTIFIC: NO`; side effects: no run ID, scientific namespace, authority consumption, fit, model send, or evaluator.

## P. Final-Graph Negative Tests

- All 18 temporary-copy graph/resource-binding mutations were rejected: runtime, roster, order, inventory reference/content, context, source, split, parity, tokenizer, prompt builder, feature grammar/schema, isolation source, fixture provenance, input ceiling, and resource binding.
- PRE7's 20 negative/positive tests covered split >64 MiB, ordinary JSON >8 MiB, wrong root, symlink, wrong schema, malformed rows, and duplicate JSON keys.
- Evidence: `q1_r6/final_graph_mutation_results.json` and targeted test log.

## Q. Isolated Execution

- Real isolated `/2.0` DEVELOPMENT fits passed for Tasks 29, 37, 146606, 168337, 168338, 189356, 190412, 359994, and 360113.
- `FULL_MATRIX_IPC_BYTES: 0`; coordinator model fits: zero. Each retained run has a distinct physical worker PID, sealed scoped Arrow/reference bundle, FeatureProgram, learner adapter, fit, serialization, reload, and completion result.
- Evidence: `q1_r6/isolated_execution_summary.json`.

## R. Outer Barrier

- Search could not access the unmounted outer file before treatment freeze. Missing or forged freeze/capability/commitment cases failed; a valid synthetic DEVELOPMENT freeze and authorization enabled an outer scope only afterward.
- The isolated outer/crash test copy passed 4/4. Evidence: `q1_r6/crash_outer_authority_evidence.json`.

## S. Authority

- Exact public commitment membership passed. Wrong IDs, subset, superset, duplicates, wrong task/experiment, forged objects, and closed/consumed cases failed in the public authority tests. No private authority map was mutated for qualification.

## T. Model Send

- Fake local HTTP durability matrix passed. Known accepted fake POSTs: 24 across three executions of the 13-case send suite; no live model send.
- Ambiguous-send replay, fallback, next-request, and next-task counts: all zero. Ambiguity caused a durable systemic halt.
- Evidence: `q1_r6/model_send_durability_evidence.json`.

## U. Crash / Restart

- Real isolated DEVELOPMENT coordinator/child crash checks covered during fit, after intent, after `Popen` before started, before finish, and after finish.
- Duplicate physical launches, consumed authority reclaimed, unused authority transferred, and failed attempt repaired into success: all zero.
- Evidence: `q1_r6/crash_outer_authority_evidence.json` and `q1_r6_isolated_crash_outer.log`.

## V. Reproducibility

- Ten fresh rebuilds passed across Tasks 29, 146606, 168337, 168338, 189356, 190412, 359994, and 360113. Task 146606 had three repeats. Raw Arrow SHA-256, size, materializer source, and feature identity matched the new Q1-R6 artifacts.
- Evidence: `q1_r6/reproducibility_summary.json`.

## W. Resource Matrix

- `50/50` real isolated `/2.0` DEVELOPMENT worker runs passed: five distinct OS workers for each of ten tasks. All are classified `WARM_PAGE_CACHE_FRESH_PROCESS`; true cold cache is not claimed.
- Full scientific Arrow input remained a separate policy domain from scoped input, control/reference bundle, worker residual, model artifact, and process-tree RSS. Maximum control bundle: `2,138,762` bytes; maximum model artifact: `80,879` bytes.

| Task | Full Arrow bytes | Scoped Arrow bytes | Max residual bytes | Max RSS bytes | Max worker wall seconds |
|---:|---:|---:|---:|---:|---:|
| 37 | 53,850 | 48,618 | 11,623 | 209,088,512 | 1.306 |
| 3543 | 23,258 | 21,058 | 8,012 | 206,925,824 | 1.144 |
| 7592 | 5,668,306 | 5,101,650 | 681,273 | 225,206,272 | 1.336 |
| 146606 | 22,361,546 | 20,126,010 | 1,365,460 | 264,138,752 | 1.586 |
| 168337 | 688,058,330 | 619,314,330 | 279,255 | 2,659,012,608 | 7.355 |
| 168338 | 688,058,330 | 619,314,330 | 279,880 | 2,654,711,808 | 6.449 |
| 189356 | 267,085,290 | 240,376,306 | 5,991,893 | 1,241,915,392 | 6.520 |
| 190412 | 9,440,106 | 8,640,066 | 2,589 | 237,989,888 | 2.236 |
| 359994 | 168,363,370 | 151,527,338 | 31,748,435 | 1,070,141,440 | 10.040 |
| 360113 | 273,833,058 | 246,450,034 | 8,465,945 | 1,212,489,728 | 5.322 |

- `GLOBAL_MAX_WORKER_WALL_SECONDS: 10.039916628` (Task 359994 run 5). Production child milestones separate fit, prediction, serialization, and reload. Its pre-fit milestone combines Arrow reconstruction, FeatureProgram transformation, and learner construction; those three subphase times are not individually exposed by the sealed runtime.
- Evidence: `q1_r6/resource_matrix_journal.jsonl` and `q1_r6/resource_matrix_summary.json`.

## X. Watchdog Evidence

| Candidate seconds | Margin above measured max | Ratio to measured max | Maximum failure-detection latency |
|---:|---:|---:|---:|
| 120 | 109.960 | 11.952 | 120 s |
| 300 | 289.960 | 29.881 | 300 s |
| 600 | 589.960 | 59.761 | 600 s |

- `FINAL_WATCHDOG_SELECTED: NO`. The 600-second qualification policy and earlier 150-second observation do not freeze the scientific watchdog. Warm page cache and the combined pre-fit telemetry limit extrapolation.

## Y. Security

- Reviewed strict schemas, duplicate-key and nonfinite JSON rejection, size/nesting limits, split reader confinement and fd checks, trusted roots, symlinks, TOCTOU assumptions, fixture provenance, digest domains, OpenML HTTPS host restrictions and redirect denial, no-shell subprocess use, credential handling, Arrow/manifest corruption, signed integer policy bounds, disk preflight, fixed quotas, isolation fail-closed behavior, and the non-executable qualification result.
- `REACHABLE_HIGH_OR_BLOCKER_FINDINGS: 0`. Local artifact roots must remain controlled and quiescent during preflight. Optional `ruff`, `mypy`, `pyright`, `bandit`, and `semgrep` were unavailable on PATH; no scanner result is claimed.
- Evidence: `q1_r6/security_review.json`.

## Z. Tests

- Targeted groups: 156 passed across PRE2 (14), PRE3/PRE4 (71), PRE5 (1), PRE6 (3), PRE7 (20), materialization/parity (10), authority/durability/security (33), and Q1-R6 isolated outer/crash (4).
- Full `tests/v6`: `1,393 passed in 374.96s`.
- `compileall: PASS`; `git diff --check: PASS`; unexplained failures: zero.
- Evidence: `q1_r6/test_gate_evidence.json`, canonical digest `154586fe3b8e3b7d314f18422889ac8221c6be31ba157dc700ad9c93d595ddcc`.

## AA. Side Effects

- Retained direct Q1-R6 products: 58 final materializations, 58 final parity attestations, one pre-registration qualification, 59 DEVELOPMENT learner fits (nine representative and 50 resource runs), 50 resource workers, at least 60 direct isolation probes, and 117 direct split validations. The model-send matrix asserted 24 accepted fake local HTTP POSTs across its three test-suite executions.
- Targeted/full pytest also created temporary DEVELOPMENT fixtures; those extra fit/probe/validation counts were not centrally instrumented and are excluded from the retained direct counts.
- `CONFIRMATORY_LEARNER_FITS: 0`; `LIVE_MODEL_SENDS: 0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS: 0`; new confirmatory MetricEvidence, TaskEffectEvidence, and ComparisonEvidence: zero; V4 modifications: zero.
- Evidence: `q1_r6/side_effect_accounting.json` and `q1_r6/final_integrity_audit.json`.

## AB. Final Runtime Qualification Record

- `PATH: backend/outputs/successor_preparation/q1_r6/final_successor_runtime_qualification_v1.json`
- Schema `vixana.v6.final-successor-runtime-qualification/1.0`.
- `CANONICAL_DIGEST: e61b7a49bc21340ff4f01501466d9bf523e49d3c77b62a4dd4dc19cab2c92184`
- `RAW_SHA256: f88813cf385c70a813c71ac886a39216d2139d6717f823998ea61013d18ff64b`
- The record binds the PRE7 runtime, roster, feature map, new context and inventory, 58-parity set, materializer/checker, read-only qualification, isolation, split policy, fixed input ceiling, resource matrix, model-send/crash evidence, security review, full test gate, and side-effect audit.

## AC. Future Mandatory Gate

- `ACTUAL_LOCKED_EVALUATION_POSITIVE_PREFLIGHT_REQUIRED_BEFORE_CANARY: YES`, after a prospective S24C freeze and real authority exist. Fresh host isolation readiness is required at execution.

## AD. Remaining Blockers

- Q1-R6 engineering blockers: none.
- Final scientific protocol review must select the worker watchdog and assemble the prospective S24C specification. No real ExperimentSpecification, final experiment ID, WorkloadAuthorization, scientific ExecutionCommitment, or confirmatory evidence was created.

## AE. Readiness

- `READY_FOR_FINAL_SCIENTIFIC_PROTOCOL_REVIEW: YES`
- `READY_FOR_S24C_FREEZE: NO`

## AF. Stop

- `NEXT_STEP_STARTED: NO`
- `STOP_MARKER: READY_FOR_HUMAN_REVIEW`
