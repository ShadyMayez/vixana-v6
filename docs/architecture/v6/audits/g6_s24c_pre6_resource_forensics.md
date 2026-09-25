# G6-S24C-PRE6 resource forensics and remediation

## A. Status

STEP_ID: `G6-S24C-PRE6`

STEP_STATUS: COMPLETE_FOR_PRE6_HUMAN_REVIEW.

FINAL_CLASSIFICATION: `RESOURCE_POLICY_ENGINEERING_SUPPORT_COMPLETE_POLICY_VALUE_PENDING`

## B. Q1-R4 failure

Task 168337 (dataset 41159) produced a 619,314,330-byte scoped SEARCH Arrow. The historical `max_cache_bytes` was 524,288,000 bytes. The Q1-R4 coordinator measured 620,954,140 bytes in the nonmodel work directory and emitted `RESOURCE_LIMIT_EXCEEDED / CACHE_SIZE_EXCEEDED`; `fit_called=false`. The original receipt is `backend/outputs/successor_preparation/q1_r4_resource/task_168337/run_10/qualification_result.json`.

## C. 500 MiB semantics

`ResourceExecutionPolicy.max_cache_bytes` is declared in `backend/automl/v6/gate6_resources.py`. The S8 resource tests establish the historical behavior: recursively count regular files in the worker directory, excluding only the model artifact. That is a worker residual footprint, covering scratch and prediction output. Git history does not contain the V6 source, so earlier design intent cannot be recovered beyond source/tests. `_measure_cache_bytes` charged all five sealed isolated SEARCH inputs, including `search.arrow`, to this residual limit. This is a semantic mismatch for an immutable input. The only `CACHE_SIZE_EXCEEDED` emitter is the final coordinator residual check in `gate6_worker.py`.

## D. Resource taxonomy

| Class | Accounting after PRE6 |
|---|---|
| Control/reference bundle | Sealed `/2.0` JSON; explicit 32 MiB structural ceiling in version 2 policy/spec. |
| Scientific input | Full sealed Arrow at preflight; inner-only SHA-bound `search.arrow` at isolated launch; separate prospective input ceiling. |
| Transient cache and scratch | Nonsealed, nonmodel work-directory files, charged to the historical 500 MiB residual ceiling. |
| Model artifact | Excluded from residual bytes; separate historical 100 MiB model limit. |
| Prediction artifact | Distinct output class, currently charged to the explicitly shared worker residual ceiling. |
| Process memory | Process-tree peak RSS; separate historical 8 GiB policy. |
| Model transport/prompt | Separate model request and prompt budgets; not charged as worker filesystem input. |

The historical `max_cache_bytes` name remains for V1 compatibility. The V2 successor spec calls its actual enforced domain `worker_residual_ceiling_bytes`.

## E. Task 168337 size analysis

Source ARFF bytes: 445,181,997; SHA-256: `665d07af5d502e4819088259cc00cbe10dbd748dec88615f952ea8ead2822d0f`. Task manifest digest: `617d7d646c8589e5f3dc40df28a2341decd3cafe17873c62e322e099b51c0480`. Feature map digest: `8b2bd13275c478d213e25dd03b0b72d3a8b7feb14ee7ce52b9697aeab1b52dad`. Full materialization manifest digest: `54a07943d551ed88ccf44313859c4e84a7e6aff94ce6a2d1f639faf2ae31af6e`. Full Arrow SHA-256: `77e623c208f339bbe97ea0bfc4fdfdbbc07e8a6df974bd3aa77a666e1003981d`.

The full Arrow is 688,058,330 bytes for 20,000 rows. The inner-only Arrow has 18,000 rows, 4,296 unique numeric float64 features, and one int32 target. It has one IPC record batch, no categorical strings, no index/helper column, no schema metadata, and uncompressed Feather encoding as specified. Its buffers require exactly `18,000 × (4,296 × 8 + 4) = 618,696,000` bytes. The file is 619,314,330 bytes; 618,330 bytes are IPC schema/container overhead. The full file has the same 618,330-byte overhead. No materialization bloat defect was found. Float64 and uncompressed IPC are the existing scientific representation; PRE6 did not change them.

The fresh PRE6 reproduction has the exact Q1-R4 scoped size and SHA-256 `a4cbf6713b842fbb54fff5024e6298f03abf8c3ec796fe5600bedd23458ff83c`.

## F. Scope integrity

Inner fit has 14,401 rows; inner search validation has 3,599; scoped expected and actual rows are 18,000. Outer evaluation has 2,000 rows and is disjoint from the scope. Expected and actual feature count are 4,296. The sealed scope proof states zero outer rows. Ordered inner-row digest: `4b4fcc2bc7620b6b435e29212aa8bcb3cbb650286cbc52f7e7948f0b44908f1a`; source split digest: `27d3cd0bb26a9cc161565d347b8e286b5ab9ba6f71031cbf433367fbede85b45`.

## G. N58 size distribution

Bytes, nearest-rank quantiles (`ceil(p × 58)`). SEARCH is inner fit plus validation; LOCKED_REFIT is outer train. They have the same row membership and count for all 58 tasks, but different row order. OUTER_EVAL is the distinct outer evaluation projection. These are physical probe files, not final artifacts. Full per-task data is in `backend/outputs/successor_preparation/pre6_resource/n58_inventory.json` and its summary JSON.

| Class | Min | P50 | P90 | P95 | P99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| Source ARFF | 14,143 | 1,826,609 | 78,399,357 | 229,288,006 | 445,181,997 | 445,181,997 |
| Full Arrow | 23,258 | 3,082,890 | 103,697,298 | 273,833,058 | 688,058,330 | 688,058,330 |
| SEARCH | 21,058 | 2,774,714 | 93,330,898 | 246,450,034 | 619,314,330 | 619,314,330 |
| LOCKED_REFIT | 21,058 | 2,774,714 | 93,330,898 | 246,450,034 | 619,314,330 | 619,314,330 |
| OUTER_EVAL | 3,458 | 309,850 | 10,391,370 | 27,389,522 | 69,362,330 | 69,362,330 |

Threshold counts are strictly greater than the named MiB threshold:

| Class | 100 | 250 | 500 | 750 | 1,024 | 2,048 |
|---|---:|---:|---:|---:|---:|---:|
| Source ARFF | 5 | 2 | 0 | 0 | 0 | 0 |
| Full Arrow | 5 | 4 | 2 | 0 | 0 | 0 |
| SEARCH / LOCKED_REFIT | 5 | 2 | 2 | 0 | 0 | 0 |
| OUTER_EVAL | 0 | 0 | 0 | 0 | 0 | 0 |

Largest SEARCH tasks, descending: 168338 and 168337 (619,314,330 each), 360113 (246,450,034), 189356 (240,376,306), 359994 (151,527,338), 168868 (93,330,898), 3945 (83,013,610), 168908 (64,071,882), 9910 (48,220,954), 168335 (47,302,090). Full Arrow also ties at 688,058,330 for 168337/168338. No unique maximum task exists; both are reported.

## H. Disk and memory

| Task | SEARCH Arrow on disk | Process-tree worker peak RSS | Separate Arrow scope-take peak RSS | Residual bytes after repair |
|---|---:|---:|---:|---:|
| 168337 | 619,314,330 | 2,648,580,096 | 1,447,751,680 | 279,251 |
| 189356 | 240,376,306 | 1,235,869,696 | 692,666,368 | 5,991,889 |
| 190412 | 8,640,066 | 237,834,240 | 149,188,608 | 2,585 |

The read-only `memory_probe.py` maps the full Arrow and takes inner rows in a separate process. For task 168337, mapping increased virtual address space by about 692 MiB while resident memory rose only about 6 MiB; the row take then raised resident memory. Linux `/proc/self/io` reported zero physical `read_bytes` during these hot-cache probes, so it does not measure logical Arrow bytes consumed; the measured scoped table buffer was 618,696,000 bytes. File size is neither process RSS nor a reliable physical disk-read count.

## I. Failure ordering

In Q1-R4, the harness had already created a development run ID and registered an execution commitment. The coordinator prepared launch intent, called `Popen`, and consumed the planned attempt. The child returned without fit; only then did the coordinator measure the whole work directory and emit `CACHE_SIZE_EXCEEDED`. Thus the failure was before learner fit but **after physical launch and authority consumption**.

PRE6 checks full sealed Arrow sizes in `SuccessorRunner.preflight` before approval, run namespace allocation, commitment, or authority consumption. The isolated coordinator also checks the scoped Arrow before preparing launch intent. Unexpected postlaunch failures continue to consume authority.

## J. Spec and resource contract

The strict successor spec is now `vixana.v6.successor-execution-spec/2.0`; the resource policy V2 is `vixana.v6.resource-execution-policy/2.0`. Its worker section explicitly binds input materialization, 32 MiB control bundle, worker residual, model artifact, memory, watchdog, thread environment, and the whole policy digest. V1 policy digests remain unchanged for historical evidence (`eed8ff09d6f7036cea41d66718f0b5a786b4dc1e53b53ad31bb78d9f454e0c07` for the default). The 1 GiB development V2 policy digest is `96abcd02197b354b05048407997dac5c730bc1631141162bf985156863238a85`. The worker request timeout stays separate. Structured JSON parser caps and the split manifest cap remain source-identity-bound safety limits; they are not runtime quota adaptations.

## K. Root cause

`MULTIPLE_RESOURCE_CONTRACT_BUGS`: the sealed scoped Arrow was charged as worker residual, a task-size ceiling was absent from the strict prospective spec, and the known oversize was detected after launch. Exact reproduction and buffer accounting reject a materialization bloat explanation. Final numeric input ceiling selection remains a prospective policy decision.

## L. Repair

Production files: `gate6_resources.py`, `gate6_worker.py`, `successor_execution_contract.py`, `successor_runner.py`. Regression files: `test_s24c_pre6_resource_boundary.py`, `test_s24c_pre3_runner.py`. Resource policy and successor spec are versioned to `/2.0`; old V1 policy digests are preserved. The coordinator excludes only five named sealed SEARCH inputs from residual measurement, still counts unsealed extra files, and verifies the explicit scoped input ceiling before launch intent. The runner rejects oversized full Arrow inputs before hashing, checks disk free space for one scoped copy plus the configured worker residual and model ceilings, and returns no approval on failure. Materialization and learner reconstruction source, artifact bytes, and scientific semantics did not change; 58/58 parity rebuild is therefore unnecessary inside PRE6.

## M. Task 168337 after repair

The side-effect-free size preflight on all 58 Q1-R4-derived candidate paths rejects task 168337 at 500 MiB and admits all 58 at 1 GiB, with exact largest full Arrow 688,058,330 bytes (`pre6_resource/preflight_size_probe.json`). This is a development size probe, not a final inventory or strict scientific preflight. With that deliberately sufficient 1 GiB **development** input policy, the real isolated `/2.0` worker completed a development fit (`REAL_FIT_SUCCESS`) with the unchanged 619,314,330-byte Arrow, 279,251 residual bytes, and a 35,247-byte model. Receipt: `backend/outputs/successor_preparation/pre6_resource/task_168337/run_3/qualification_result.json`. This does not freeze the successor input limit.

## N. N58 mechanical feasibility

All 58 full sealed Arrows and scoped SEARCH/LOCKED_REFIT views fit under the explicitly configured 1 GiB development policy. The maximum required full sealed input is **688,058,330 bytes**, tied at tasks 168337 and 168338; the maximum child-visible scoped Arrow is 619,314,330 bytes. Since preflight bounds the full sealed Arrow, `MINIMUM_INPUT_LIMIT_REQUIRED_BYTES = 688,058,330`. No headroom or final numeric policy was selected.

## O. Task 189356 parity diagnostic

`RESULT = EXACT_EQUALITY` across SEARCH and OUTER_EVALUATION. Engineering diagnostic attestation digest: `17c34a0c5589b1189b2339cfc13c5f7f3eb5968049d62b2c0de2e37e43e845a0`. Canonical checker source SHA-256: `11e7d72257fb51b5258707a7eb62e48c950c9229cfbd3772f87c1ba5f4a0d25a`; independent reference reconstruction SHA-256: `95f5bc421732b624673fd24f8c4872f9a218bf1fff1bce646842bf776174b449`. `DIAGNOSTIC_CACHE_USED = NO`. Elapsed time: 3,444.29 seconds. Diagnostic receipt: `backend/outputs/successor_preparation/pre6_resource/task_189356_parity_diagnostic.json`. This is not a final Q1 attestation.

## P. Security and denial of service

The full Arrow is confined to the preparation root and digest-checked after a size check; the scoped Arrow is sealed by a scope proof and verified by the isolated worker. The new input limit is a positive signed 64-bit integer; control bundle is fixed at the existing worker 32 MiB structural limit. Preflight checks free disk bytes before approval. A sparse 2 GiB unsealed fixture fails before hashing; an extra unsealed 619 MB work file remains charged to the worker residual limit. The Arrow path is restricted to a named, regular, nonsymlinked workspace input. No decompression fallback or adaptive quota is introduced. These checks do not claim to eliminate concurrent local filesystem mutation between checks; run start must repeat preflight and child digest verification remains required.

## Q. Tests

Targeted resource/coordinator/runner and historical authorization tests: 268 passed; the additional disk-space preflight test passed, as did all four PRE2 isolation tests after updating their development policy fixture. Full V6/Gate6 suite: **1,373 passed**. Python `compileall` and `git diff --check` passed. `ruff`, `pyright`, `mypy`, and `bandit` are not installed, so no separate lint, type, or automated security scan was claimed. Manual security review is in section P.

## R. Q1-R4 evidence disposition

Runtime `0dbc7cac275407a82eec1f5c902d5479f3fc018fd2c4f042005a563656c6aab1` remains `FAILED_RESOURCE_QUALIFICATION_TASK_168337`. The context and 58 materializations remain unqualified. The 57 parity attestations remain partial failed-qualification evidence; inventory V2 was not created and pre-registration qualification was not run. PRE6 did not mutate these artifacts or any V4 evidence.

Machine-readable disposition and preservation hashes: `backend/outputs/successor_preparation/pre6_resource/q1_r4_disposition.json`.

## S. Runtime identity

Production source changed. Post-PRE6 RuntimeSourceIdentityManifest/v2: `7a5bbe886a4e7afa4cc64e1f2ae6d4f79b4c7d497197c89fb89bad0142cef9b5`, 72 files. The manifest at `backend/outputs/successor_preparation/pre6_resource/runtime_source_identity_manifest_v2.json` includes all four modified production files. No production source was edited after this calculation.

## T. Side effects

PRE6 made one N58 physical size inventory: 174 temporary scoped Feather writes (one 168337 reproduction retained; other inventory views removed), plus four isolated worker scope builds, for 178 temporary materializations total. It made three memory probes and four development learner fits (tasks 168337 twice, 189356, 190412). It made one canonical task-189356 engineering parity run. It made no confirmatory fit, live model send, confirmatory evaluator invocation, confirmatory metric/task/comparison evidence, or V4 artifact modification. All new runtime products are under ignored `pre6_resource/`.

| Counter | PRE6 result |
|---|---:|
| `RESOURCE_FORENSIC_RUNS` | 1 roster inventory, 1 deterministic 168337 reproduction, 3 memory probes |
| `TEMP_RESOURCE_PROBES` | 4 isolated worker runs, 1 N58 size-preflight probe |
| `TEMP_MATERIALIZATIONS` | 178 physical scoped Feather writes |
| `ENGINEERING_PARITY_RUNS` | 1 canonical no-cache run |
| `DEVELOPMENT_LEARNER_FITS` | 4 |
| `CONFIRMATORY_FITS` | 0 |
| `LIVE_MODEL_SENDS` | 0 |
| `CONFIRMATORY_EVALUATOR_INVOCATIONS` | 0 |
| `NEW_CONFIRMATORY_METRIC_EVIDENCE` | 0 |
| `NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE` | 0 |
| `NEW_CONFIRMATORY_COMPARISON_EVIDENCE` | 0 |
| `V4_ARTIFACT_MODIFICATIONS` | 0 |

## U. Remaining blockers

The final prospective input limit and any headroom require protocol review. Q1-R4 remains a failed, unqualified run and must not be promoted. No PRE6 engineering diagnostic remains pending.

## V. Readiness

`READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: NO` until the final protocol resource value is selected.

`RESOURCE_POLICY_VALUE_PENDING_FINAL_REVIEW: YES`

`READY_FOR_FINAL_SCIENTIFIC_PROTOCOL_REVIEW: NO`

`READY_FOR_S24C_FREEZE: NO`

## W. Stop

`NEXT_STEP_STARTED: NO`

`STOP_MARKER: READY_FOR_HUMAN_REVIEW`. No Q1 restart or Claude review was started.
