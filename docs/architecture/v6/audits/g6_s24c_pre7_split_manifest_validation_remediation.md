# G6-S24C-PRE7 SPLIT-MANIFEST VALIDATION REMEDIATION REPORT

## A. Status

`STEP_ID = G6-S24C-PRE7`. `STEP_STATUS = COMPLETE_FOR_PRE7_HUMAN_REVIEW`. `FINAL_CLASSIFICATION = SPLIT_MANIFEST_VALIDATION_CONTRACT_REMEDIATED`. This was non-confirmatory, performance-blinded engineering validation. Q1 was not restarted.

## B. Q1-R5 failure reproduction

Before production edits, the genuine Q1-R5 read-only request again raised `ValueError: successor structured artifact exceeds size limit` from `SuccessorRunner._verify_inventory → _read_json`. The first oversized frozen input in roster order was Task **189354**, dataset **1169**, split `nested_split_openml_task_189354_r0f0`: `backend/outputs/custody/batch_04/task_189354/manifests/split_manifest.json`, **14,138,032 bytes** against the generic **8,388,608-byte** limit. Raw SHA-256 `ffb2b2003eef967482a0b5970aeccf9b85ba84b01048d0d070095827f22c24b5`; canonical digest `352791e9acf4f8dcf5caad223c4fdb78d6bd82f4c7c3a86c2b4d30df269a7dad`, equal to the frozen roster. Schema: `vixana.v6.development-nested-split-manifest/1.0`. `REPRODUCED = YES`.

## C. Structured artifact taxonomy

The table records the production validation routes audited. “Strict” means the runner's duplicate-key-rejecting JSON parser. Size maxima are the observed Q1-R5 N58 graph, not new policy values. A dash means the artifact is not present in that graph.

| Class and schema | N58 maximum | Reader and cap | Root / identity / structure |
|---|---:|---|---|
| Frozen roster V1 | 97,606 B | runner strict, **8 MiB** | Protocol root; fixed canonical digest, 58 ordered tasks. |
| Successor spec `/2.0`; prospective authorization `/1.0` | — | runner strict, **1 MiB each** | Separate specification/authorization roots; expected canonical digests and exact schemas. |
| Pre-registration request `/1.0` | 3,509 B | qualification runner strict, **1 MiB** | Request root; expected canonical digest, exact provenance and field schema. |
| Inventory V2 | 102,256 B | runner strict reference, **32 MiB** | Preparation root; raw SHA and canonical reference, exact 58-task graph schema. |
| Final context projection | 40,173 B | runner strict reference, **8 MiB** | Preparation root; raw SHA and canonical reference, exact routing/identity checks. |
| Custody snapshot `/1.0` | 129,681 B | runner strict, **8 MiB** | Custody root; canonical inventory binding and split-parent cross-check. |
| Custody task manifest `/1.0` | 743 B | runner strict, **8 MiB** | Custody root; canonical inventory binding and split-parent cross-check. |
| Custody role assignment `/1.0` | 713 B | runner strict, **8 MiB** | Custody root; frozen roster canonical digest, DEVELOPMENT role and parent cross-check. |
| **Frozen nested split `/1.0`** | **61,018,430 B** | **new dedicated strict reader, 64 MiB** | Custody root only; frozen canonical digest, exact schema, lineage, policy, row counts/IDs and partitions. No trusted enclosing raw SHA exists. |
| Materialization manifest `/1.0` | 18,119,316 B | existing `load` has no pre-read cap; qualification re-reads strictly at **32 MiB** | Preparation root; inventory canonical binding, typed manifest checks. This separate existing route was not changed. |
| Parity attestation | 2,463 B | runner strict, **1 MiB** | Parity root; inventory canonical digest and typed task/source/split bindings. |
| Isolation readiness `/1.0` | 1,794 B | isolation validator, **1 MiB** | Confined readiness root in preflight; expected canonical digest, exact fields, host/primitive re-probe. Uses its existing JSON decoder. |
| Worker reference bundle `/2.0` | 6,227 B in representative run | worker structured input, **32 MiB** | SEARCH workspace; raw SHA and typed reference checks; separate from custody split loading. |
| Resource policy `/2.0` | 1,057 B qualification receipt | dataclass/spec validation, no shared JSON reader | Exact policy digest, separate input/residual/artifact/memory/time fields. |

The custody access ledger, Gate 6 receipt ledger, independent parity reconstruction, and isolated worker reconstruction have their own existing JSON paths. The last two split consumers use existing trusted source/worker paths (the worker/scope builders have 128 MiB guards); PRE7 did not change them. They do not dispatch through the runner's generic reader. The initial materialization-manifest `load` and those existing JSON decoders are separate hardening surfaces, not a reason to broaden the ordinary runner limit. The generic runner remains **8 MiB** and strict about duplicate keys and nonfinite constants. Every PRE7 split read is confined before parsing and has exact structural and canonical checks.

## D. N58 split size distribution

The sealed size inventory is `backend/outputs/successor_preparation/pre7_split_manifest/n58_split_size_inventory.json`. Quantiles use nearest rank over exactly 58 frozen files.

| Min | P50 | P90 | P95 | P99 | Max | Max task |
|---:|---:|---:|---:|---:|---:|---:|
| 3,486 | 103,497 | 2,402,343 | 14,138,032 | 61,018,430 | **61,018,430** | **359994** |

Counts **strictly above** 1/2/4/8/16/32/64 MiB: **13 / 7 / 4 / 4 / 1 / 1 / 0**. The four above 8 MiB are 189354 (14,138,032 B), 189356 (11,101,888 B), 359994 (61,018,430 B), and 360113 (15,623,085 B). A 64 MiB parser bound admits them all; its margin is a parser limit, **not** permission to change frozen custody bytes.

## E. Root cause

`PRIMARY_CLASSIFICATION = GENERIC_JSON_LIMIT_APPLIED_TO_WRONG_ARTIFACT_CLASS`. The default `_read_json` cap is 8 MiB and is used by ordinary roster/custody JSON. `_verify_inventory` previously sent the nested split through that default, despite the frozen split schema's four explicit row-ID lists. The same validator already has separate 1 MiB and 32 MiB bounds for other classes, so 8 MiB was not a universal V6 JSON contract. Source/tests show an ordinary-input defense; V6 production source is untracked in Git, so no earlier commit establishes a stronger historical claim. The 61,018,430-byte genuine split has 2,215,023 dataset rows and is a representation of frozen IDs, not a detected serialization-bloat defect.

## F. Specialized split reader

Entrypoint: `SuccessorRunner._read_frozen_split_manifest` in `backend/automl/v6/successor_runner.py`. Schema: `vixana.v6.development-nested-split-manifest/1.0`. Hard size limit: **67,108,864 bytes (64 MiB)**, fixed in source and used only after final inventory-to-roster equality. It requires repository-relative custody-root confinement; rejects symlink components and nonregular files; checks size with `lstat`, opens with `O_NOFOLLOW`, and checks the opened inode, size and mtime before/after a bounded read. The strict decoder rejects duplicate keys and nonfinite constants; recursion/UTF-8 failures fail closed.

The reader requires the exact split schema fields; DEVELOPMENT provenance; frozen task, dataset, task-manifest, snapshot and role-assignment bindings; exact Tier C policy/repeat/fold/seed and split ID; four row-list lengths matching declared counts; decimal, in-range row IDs; no duplicates; disjoint and complete outer/inner partitions; four ordered-row digests; policy lineage digest; and the frozen canonical manifest digest. The trusted roster exposes only a **canonical** split digest, not a raw SHA. Root/type/size checks therefore precede parsing, and canonical verification follows bounded structural checks. PRE7 did not invent a raw-hash authority from the unparsed file.

## G. Generic reader preservation

`GENERIC_LIMIT_BYTES = 8,388,608`. `GLOBAL_LIMIT_CHANGED = NO`. The ordinary reader still rejects an 8 MiB plus one-byte fixture. The successor spec, authorization, context, inventory, parity and other JSON limits were not enlarged. No filename-based or generic `allow_large_json` escape exists.

## H. N58 validation

The new reader accepted **58/58** frozen split manifests with their roster canonical digests. All four above 8 MiB passed: task 189354 `352791e9...`, task 189356 `76f90c08...`, task 359994 `695a88de...`, task 360113 `0ecf377d...`. Exact per-task digests and timings are sealed in `backend/outputs/successor_preparation/pre7_split_manifest/n58_split_validation.json`. No manifest was edited or regenerated.

## I. Canonical equivalence

For every split at or below 8 MiB, the generic strict reader and new specialized reader returned identical parsed objects and canonical digests: **54/54 dual-reader passes**. For the four larger splits, the specialized reader matched the already-frozen roster canonical identity. All 58 retained their original bytes and row membership.

## J. Task359994 stress

The largest frozen split was **61,018,430 bytes**. In a fresh process, specialized parsing plus structural and canonical validation took **9.131 seconds** and reached **756,187,136 bytes VmHWM/RSS**, below the existing 8 GiB worker memory candidate. Result: **PASS**. Evidence: `backend/outputs/successor_preparation/pre7_split_manifest/task_359994_parser_stress.json`. This is an engineering measurement, not a new scientific memory limit.

## K. Negative / adversarial tests

The new PRE7 tests cover: generic 8 MiB+1 rejection; split 64 MiB+1 rejection **before parse**; symlink denial; wrong custody root; wrong schema and arbitrary JSON; duplicate keys; extreme nesting; invalid UTF-8; a huge scalar; missing/extra fields; wrong task/dataset/digest; locked-role provenance; negative, duplicate, nonstring, out-of-cardinality and overlong row IDs. A separate **20 MiB split-shaped JSON** file outside custody was rejected before parsing (`untrusted_root_20mib_probe.json`). Existing PRE3/PRE4 fixture tests remained green, so a test graph did not gain real-final provenance through the larger bound.

## L. Q1-R5 dry validation

Using the **old Q1-R5 graph read-only**, PRE7 directly exercised the repaired `_verify_inventory` over all 58 tasks. The four large frozen splits passed; the whole inventory check completed in 25.853 seconds. `LARGE_SPLITS_ALL_PASS = YES`; `NEXT_BLOCKER_IF_ANY = NONE` within that forensic inventory check. This was **not** a full pre-registration qualification: its old runtime identity is deliberately incompatible with the post-PRE7 source, and no Q1-R5 PASS result was created. Evidence: `backend/outputs/successor_preparation/pre7_split_manifest/q1_r5_dry_inventory_validation.json`.

## M. Scientific semantics

`SPLIT_BYTES_CHANGED = NO`; `SPLIT_DIGESTS_CHANGED = NO`; `SPLIT_MEMBERSHIP_CHANGED = NO`. No split, roster, materializer, learner, prompt, routing, or resource-policy value was changed. The selected scientific-input ceiling remains **734,003,200 bytes (700 MiB)**. Watchdog selection remains pending. A full Q1 restart must still build a new runtime-bound preparation graph.

## N. Security review

ECC-guided manual review found **zero reachable HIGH/BLOCKER findings in the PRE7 split-validation scope**. Fixed-size, custody-root and identity gates precede the split decoder; no ordinary JSON caller can select the 64 MiB path. Structural bounds and frozen canonical identity reject schema confusion and row-ID bombs after parsing. The 64 MiB file cap bounds parser input; the largest genuine case peaked at 756 MB. `lstat`/`fstat` and `O_NOFOLLOW` narrow check/use races, while a privileged writer mutating trusted parent directories remains an existing local-filesystem caveat; repeated preflight and identity checks remain necessary. Other legacy readers in section C were audited but not silently represented as converted to the new reader. This was a **manual** review; no unavailable automated ECC scanner was claimed. Receipt: `backend/outputs/successor_preparation/pre7_split_manifest/security_review.json`.

## O. Tests

TDD RED: the two genuine large-manifest tests failed because no dedicated reader existed; the generic 8 MiB rejection test passed. GREEN: **20 PRE7 tests** passed. Targeted PRE7, strict runner/PRE4, PRE5 precision, PRE6 resource, parity and isolation tests: **119 passed**. Full `python -m pytest tests/v6 -q`: **1,393 passed in 374.37 seconds**. `compileall` and `git diff --check` passed. Ruff, mypy, pyright, bandit and semgrep are not installed, so no result from them is claimed. Test evidence and full log SHA are in `backend/outputs/successor_preparation/pre7_split_manifest/test_gate_evidence.json`.

## P. Q1-R5 evidence disposition

Old runtime `7a5bbe886a4e7afa4cc64e1f2ae6d4f79b4c7d497197c89fb89bad0142cef9b5` is `FAILED_PRE_REGISTRATION_SPLIT_MANIFEST_SIZE_BOUND`. Its context candidate and 58 materializations are **UNQUALIFIED**; 58/58 parity is `FAILED_QUALIFICATION_SUPPORTING_EVIDENCE`; Inventory V2 is `SEALED_BUT_UNQUALIFIED`; pre-registration result is `NOT_CREATED`. The original Q1-R5 context, 58 Arrow/manifests, 58 parity attestations, 58 prompts, inventory, request and failure receipt matched their original raw hashes. Inventory V1 and Q1-R3/Q1-R4/PRE6 historical evidence were preserved. V4's 5,862-file tree digest remains `8d73fda576a3d81e4369d617c68304a5541aa2f29f8dbe0a312383631431bb6b`, with zero changes. The immutable disposition is `backend/outputs/successor_preparation/pre7_split_manifest/q1_r5_disposition.json`. None of this evidence was promoted.

## Q. Runtime identity

Production source changed only in `backend/automl/v6/successor_runner.py` and `backend/automl/v6/successor_qualification.py`; the new test is `tests/v6/test_s24c_pre7_split_manifest.py`. RuntimeSourceIdentityManifest/v2 includes both changed production files, with **72** bound files. `POST_PRE7_RUNTIME_SOURCE_IDENTITY = 9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4`. The sealed manifest is `backend/outputs/successor_preparation/pre7_split_manifest/post_pre7_runtime_source_identity_manifest_v2.json`, raw SHA-256 `464575e3fc9aefafdf4fbb0b7a6fe6d660a7f1100aa79901455d42972df7c1ad`. No production source edit occurred after the identity was computed.

## R. Scientific side effects

`CONFIRMATORY_FITS = 0`; `LIVE_MODEL_SENDS = 0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS = 0`; `NEW_CONFIRMATORY_METRIC_EVIDENCE = 0`; `NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE = 0`; `NEW_CONFIRMATORY_COMPARISON_EVIDENCE = 0`; `V4_ARTIFACT_MODIFICATIONS = 0`. PRE7 only parsed and checked frozen manifests, used temporary adversarial fixtures, and ran regressions. No real experiment specification, workload authorization, scientific execution commitment, final context, materialization, parity set, Inventory V2, or successful pre-registration result was created by PRE7.

## S. Remaining blockers

No PRE7 split-validation blocker remains. Q1-R5 remains a failed runtime and cannot be promoted. A new full final-runtime qualification must be explicitly started from the beginning under the post-PRE7 identity, with fresh context/materializations/parity/inventory and remaining resource/security gates. The final watchdog still requires later scientific protocol review.

## T. Readiness

`READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION = YES` for a separately authorized Q1-R6. `READY_FOR_FINAL_SCIENTIFIC_PROTOCOL_REVIEW = NO`. `READY_FOR_S24C_FREEZE = NO`.

## U. Stop

`NEXT_STEP_STARTED = NO`. `STOP_MARKER = READY_FOR_HUMAN_REVIEW`. No Q1-R6, full Claude protocol review, final watchdog choice, S24C freeze, commit, or push was started.
