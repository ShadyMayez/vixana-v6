# G6-S24C-PRE14 external execution root custody remediation

## A. Status

**PASS — EXTERNAL_EXECUTION_ROOT_CUSTODY_REMEDIATED.** No Q1-R12 or S24C freeze was started.

## B. Q1-R11 root cause

Q1-R11 remains `FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED`. Census V1 accepts only repository relative execution roots while the real test evidence was under `/tmp`. The sealed failure artifact remains unchanged: canonical `9844ad1da1f7f7c1bcd682f9e2f4820a7b47c129715c73a9d6280d96a316cec1`, raw SHA-256 `2519fa5275f42dfcdde704931f93b723d73fc0bd4a9e5b5ad0cba06a3ba2dddb`. Its 58 materializations and 37 parity checks remain failed-run partial evidence.

## C. Existing root and custody semantics

See [PRE14 forensic trace](g6_s24c_pre14_forensic_trace.md). PRE11 physical records use absolute `work_dir_identity`, and their file locations must match it. Gate6 proof, ledger, model, and prediction files are checked against those identities and SHA-256 values. The ordinary repository artifact reader remains confined to repository relative paths.

## D. External root snapshot architecture

Schema: `vixana.v6.external-execution-root-snapshot/1.0`. Capture API: `capture_external_execution_root(repo_root, source_root, capture_mode="DEVELOPMENT_TEST_QUALIFICATION", step_id=...)`. Source policy: real, owner-controlled `/tmp/vixana-*` root, no symlink components or nonregular children, explicit size ceilings, safe `preN` or `q1_rN` step namespace. Durable location: `backend/outputs/successor_preparation/<step>/execution_root_snapshots/<snapshot_id>/`. The exact file tree is copied and a complete ordered file manifest is sealed. Original absolute custody paths remain data; no provenance bytes are rewritten.

## E. Live validation

Capture first runs the existing Census V1 builder against the original live root. It repeats the live census and file manifest after copying and compares copied bytes. The real test corpus required one additional engineering correction: Gate6 must send its allocated ledger attempt ID to the child, and isolated worker identity capture must select namespace PID 2's host start token. PRE13 reconciliation rules were not relaxed.

## F. Snapshot manifest and identity

The snapshot binds source absolute identity, device/inode, UTC capture time, capture source hash, ordered path/type/size/raw SHA-256 file manifest, physical fit rows and counts, and nonconfirmatory/no-authority flags. A complete manifest rehash and detached PRE13 scan are required at verification. The final-source representative 27-file sealed snapshot is at `backend/outputs/successor_preparation/pre14/execution_root_snapshots/72238055281441ba8ef5b10f46cd3429/snapshot.json`, canonical `fbb9838127322f4b1c17dec533aee4ce7344db4381e188b1526938739f575621`, raw SHA-256 `dd1afb4f2ba67378df8bab2652a7b41a4f04f9f0e4cd01c2cbfbca1aceba9bca`. The earlier valid PRE14 test snapshot remains append-only evidence. Both are development evidence only. The original `/tmp` sources were deleted after capture.

## G. Census contract disposition

V1 remains unchanged: live repository relative roots. V2 is `vixana.v6.physical-fit-census/2.0` with explicit `REPOSITORY_EXECUTION_ROOT` and `SEALED_EXTERNAL_EXECUTION_ROOT_SNAPSHOT` typed sources. It reconstructs from bound snapshots without `/tmp`; mixed source counts and fit rows are parsed and verified. No V1 historical artifact was rewritten.

## H. Qualification contract disposition

Qualification V2 explicitly requires Census V1. New `vixana.v6.final-successor-runtime-qualification/3.0` binds Census V2 and otherwise retains V2 fields, count invariants, runtime identity, evidence references, and final trusted-root verification. A synthetic final-classification fixture reloaded and verified in a separate process after source deletion. No real final runtime qualification was created.

## I. Scientific specification and freeze disposition

Scientific Spec V3 and Freeze V3 change only the referenced qualification schema to V3. All scientific fields and verification semantics remain unchanged. V2/V3 downgrade rejection is tested. No real specification, treatment digest, or freeze record was created.

## J. Live versus snapshot equivalence

The representative live census had 2 physical fits: 1 real Gate6-managed completed fit and 1 real direct TEST_ONLY completed fit; completed 2, all defect counts 0. The final-source Census V2 canonical identity was `b6cbcc0ec726e0bcebe6b5d1b833545526360e30aa4997f1347f0c411afd74b9`; it reproduced after the original `/tmp` root was deleted. The mixed development test fixture also exercised Gate6 completed and fault terminal semantics.

## K. Restart without original `/tmp`

Fresh-process tests reload and verify the snapshot and Census V2, then separately load a sealed synthetic Qualification V3, Census V2, and runtime manifest and verify the full qualification contract with its source root absent.

## L. PRE13 reconciliation preservation

Both live and detached scanners call the same `reconcile_managed_fit_outcome`. Physical `COMPLETED` plus Gate6 `INTEGRITY_FAILED`, missing terminals, and conflicting receipts remain defects. The producer now emits a proof matching the ledger's allocated attempt ID; no acceptance condition was weakened.

## M. Namespace PID preservation

For isolated search, Gate6 now obtains the host PID/start token of namespace PID 2 from the launcher's process group and `/proc` `NSpid`; the detached census preserves both the original physical namespace PID and ledger host start token. Five repeated real-fit capture runs passed. Wrong isolated token and ordinary-mode PID mutations remain rejected by PRE13 tests.

## N. Negative matrix

Capture rejects outside-prefix and parent traversal roots, source symlinks, wrong work directory, and invalid live provenance. Snapshot/census verification rejects changed or missing files, added files, symlink escapes, changed provenance/receipts/model/prediction bytes, wrong raw or canonical outer reference, changed source identity, duplicate manifest paths, wrong schema, scientific authority, LOCKED_EVALUATION classification, changed inner manifest digest, and snapshot source substitution. PRE13 covers receipt/proof, nonce, PID, start token, attempt, dual provenance, and terminal contradiction mutations. Original root deletion passes.

## O. Security

Review covered absolute path expansion, traversal, symlink and hardlink behavior, copy mutation windows, post-capture mutation, source and snapshot substitution, work directory rewriting, Gate6/test-only confusion, terminal and PID identity, version downgrades, and scientific authority. `REACHABLE_HIGH_OR_BLOCKER_FINDINGS = 0` after remediation and tests. Capture is explicitly nonconfirmatory and has no locked-evaluation authority.

## P. Scientific behavior preservation

`SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED = NO`; `STATISTICAL_METHOD_CHANGED = NO`; `DATASET_POPULATION_CHANGED = NO`; `MODEL_GENERATION_BEHAVIOR_CHANGED = NO`; `RESOURCE_POLICY_CHANGED = NO`; `AUTHORITY_BUDGET_CHANGED = NO`. The Gate6 attempt/PID corrections concern evidence identity only.

## Q. Historical dispositions

Q1-R8 V1, Q1-R9 failure, Q1-R10 failure, Q1-R11 failure, PRE11, PRE12 stop, and PRE13 pass remain unchanged. Q1-R11 is neither invalidated nor converted to pass.

## R. Tests

TARGETED: PRE14 capture/restart/security, PRE13 reconciliation, PRE12 Qualification V2, PRE10 scientific contracts passed (125 in the earlier combined gate; the final source was included in the full suite). FULL_V6: **1,600 passed, 0 failed**, 53 sklearn `FutureWarning`s, 371.44 seconds. Log SHA-256: `0ff76ded76b004ff0b5d39c69a82113237c57690bf8faac1d50df5f13f900eaa`. `compileall` and `git diff --check`: passed. Ruff, mypy, bandit, and pip-audit were unavailable.

## S. Runtime transition

OLD_RUNTIME: `ec7da8f4602755ea46fb7cd96c7f018eec32c16345ce684253350d9b9520bcdb` (79 files). NEW_RUNTIME: `b02cc921ccc84eecd9d1939350a06c618fe6dae80c3126f0e25e4da9d2fbb83d` (82 files). Sealed manifest raw SHA-256: `d8d26cc37dda37915918e99c08eb7d7fbd16b32a21800805fb248c176ca3b19a`; sealed verification canonical digest: `e3c66b593c06cf9ad7b776a85797dff9451ba36ab8510e5f1fbc331d9108011a`; transition canonical digest: `a7ee33d17d5cc56fa7e05c5619abba02f64129ba0ff5aef8d5432a6e518c55d6`. Reason: `EXTERNAL_QUALIFICATION_EXECUTION_ROOT_CUSTODY_REMEDIATION`. The new manifest was recomputed unchanged after sealing.

## T. Side effects

`CONFIRMATORY_FITS = 0`; `LIVE_MODEL_GENERATION_REQUESTS = 0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS = 0`; new confirmatory metric/task-effect/comparison evidence = 0; real final runtime qualification/specification/treatment digest/freeze/workload authorization/scientific execution commitment = 0; canary started = 0; V4 artifact modifications = 0. Development test fits are accounted in provenance and sealed snapshot evidence.

## U. Readiness

`READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION = YES`. `READY_FOR_S24C_FREEZE = NO`.

## V. Stop

`NEXT_STEP_STARTED = NO`; `STOP_MARKER = READY_FOR_HUMAN_REVIEW`. No Q1-R12 work or Ollama readiness refresh was performed.
