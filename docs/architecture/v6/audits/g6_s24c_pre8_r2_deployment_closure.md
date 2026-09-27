# G6-S24C-PRE8-R2 DEPLOYMENT CLOSURE REPORT

Verification only. Performance-blinded and non-confirmatory. This report records an ordinary-user check of the genuine root-generated receipt and separate temporary-copy negative checks. No production source or installed helper was changed.

## A. Status

- `STEP_STATUS: PASS`.
- `FINAL_CLASSIFICATION: MODEL_IDENTITY_AND_REQUEST_AUTHORITY_REMEDIATED`.
- PRE8-R1's root-owned attestation deployment gap is closed. A new fresh receipt is required whenever the 120-second policy expires.

## B. Runtime Identity

- `RuntimeSourceIdentityManifest/v2: 4167f686b1915ca5119bcf4c42234a47acb675acf2c3192939755b8c188821b2`.
- `RUNTIME_FILE_COUNT: 75`; recomputation exactly matched the PRE8-R1 sealed manifest. `PRODUCTION_EDITS_SINCE_PRE8_R1_SEALING: 0`.
- The standalone attestor is an external trust component with its own SHA-256, outside the 75-file runtime manifest.

## C. Installed Attestor

- `PATH: /usr/local/libexec/vixana-ollama-runtime-attest`
- `TYPE: regular file, not symlink`; `OWNER: root`; `GROUP: root`; `MODE: 0755`.
- `SHA256: 1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850`.
- `SOURCE_BYTE_MATCH: YES` against `deploy/vixana_ollama_runtime_attestor.py` using `cmp`.
- `/usr/local/libexec` is root:root, mode 0755. Neither the installed helper nor its parent was writable by the ordinary user.

## D. Trust Root / Receipt

- `DIRECTORY: /var/lib/vixana`; `DIRECTORY_OWNER: root:root`; `DIRECTORY_MODE: 0755`; ordinary-user writable `NO`.
- `RECEIPT: /var/lib/vixana/ollama_runtime_readiness.json`; regular file, not symlink; `RECEIPT_OWNER: root:root`; `RECEIPT_MODE: 0644`; ordinary-user writable `NO`.
- The genuine receipt was read only. All mutation tests used files in a temporary directory.

## E. Genuine Receipt

- `SCHEMA: vixana.v6.ollama-runtime-readiness/1.0`; `AGE_SECONDS: 47` at the passing production verifier call.
- `BOOT_ID: 4a123552-e6cd-4502-a6f6-bf7217e8862a`; `PID: 1127`; `PROCESS_START_TICKS: 1113`; `LISTENER_PID: 1127`.
- `RUNNING_EXECUTABLE_SHA: b2e45ade9cb754a079f74645e1183d613f582d98f7354b05f4f9a5bd81f8e0c9`.
- `RUNTIME_BUNDLE_DIGEST: edc70bc7f08bdc0626bdccac2049ca4ba07ea8aea628f9b8df6315d61434c51e`, recomputed from 19 regular files and 9 symlink targets; the receipt carries their raw observations.
- `SERVER_VERSION: 0.24.0`; `MODEL_DIGEST: f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225` for `qwen2.5-coder:3b-instruct-q4_K_M`.
- `MODEL_METADATA_DIGEST: 36e41d41a2d34ae5653fbe6275a5a8e0d1d2e6731afbd570edca1bc1a2778ced`; template UTF-8 SHA256 `1e65450c30670713aa47fe23e8b9662bdf4065e81cc8e3cbfaa98924fcc0d320`; system UTF-8 SHA256 `66b9ea09bd5b7099cbb4fc820f31b575c0366fa439b08245566692c6784e281e`.
- `BEHAVIOR_ENVIRONMENT: {}`. The expected attestor SHA, loopback listener and exact current process identity matched.

## F. Ordinary Verification

- `MODEL_RUNTIME_READINESS: PASS` using `verify_model_runtime_readiness` with the genuine fixed receipt path, development mode disabled, installed-bundle rehash enabled and live API rechecks enabled. The verifier checked current systemd MainPID/start ticks, API version/tag/show, root ownership/mode, freshness and stable identity candidates. It made metadata requests only.

## G. Negative / Freshness Matrix

- A baseline temporary copy passed in development-test mode with bundle/API rechecks disabled solely for isolated receipt mutations. The genuine receipt had already passed all production rechecks.
- Temporary copies with expired timestamp, wrong boot, PID, process start ticks, listener PID, executable SHA, bundle file SHA, server version, model digest, model metadata, nonempty behavior environment, or attestor SHA each failed closed.
- A temporary world-writable receipt and a symlinked receipt path each failed closed. Production also pins the fixed receipt path and root-owned directory/file; that ownership cannot be simulated as an ordinary user, so those properties were verified directly on the genuine deployment.

## H. Generation Identity

- `A_PARAMETERS: seed=20260922, num_ctx=8192, temperature=0.0, top_p=1.0, top_k=1, num_predict=2048, stream=false, structured format`, explicit in the unchanged production request.
- `B_PARAMETERS: 22 omitted behaviors`, bound by the model digest and metadata, server version, exact installed runtime bundle and empty behavior-relevant environment policy.
- `C_PARAMETERS: []`; `MODEL_TREATMENT_IDENTITY_COMPLETE: YES` for a matching fresh readiness receipt.
- `MODEL_GENERATION_SEMANTICS_IDENTITY: df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21`. No generation option was added and no `/api/generate` call was made.

## I. Request Authority

- The sealed Q1-R6 projection has `MODEL_ADMISSIBLE_TASKS: 37` of 58.
- With a **synthetic** prospective specification digest, exact slot construction and validation produced `LOGICAL_SLOTS: 222`, `PHYSICAL_SEND_SLOTS: 222`, `REPAIR_SLOTS: 0`. No real authority was created.
- `NEGATIVE_MATRIX: PASS`. Count-equal wrong logical/physical IDs; missing, additional and duplicate slots; wrong arm, task, ordinal, experiment and spec; forged/unregistered slot; repair slot; cross-task logical/physical use; and consumed physical slot reuse were rejected. Five unused logical slots after a synthetic early stop remained assigned to their original task and could not transfer. Existing strict successor preflight rejects a changed runtime identity.

## J. Send Durability

- Fake HTTP and crash regressions passed: `AMBIGUOUS_REPLAYS=0`, `AMBIGUOUS_FALLBACK=0`, `NEXT_REQUEST_AFTER_AMBIGUITY=0`, `NEXT_TASK_AFTER_AMBIGUITY=0`.
- Wrong or unauthorized physical-send slots were rejected before the fake server accepted a request: `NETWORK_TRANSMISSIONS=0` for those cases. The genuine Ollama generation endpoint was never called.

## K. Refresh Mode

- `RUNTIME_ATTESTATION_REFRESH_MODE: HUMAN_ADMINISTRATOR`. The fixed installed helper can be invoked as `sudo /usr/local/libexec/vixana-ollama-runtime-attest` by the administrator to produce another short-lived receipt.
- `GENERAL_SUDO_GRANTED: NO NEW GRANT IN THIS STEP`. No sudoers change was made; the ordinary coordinator has not been given a general privilege path by this work. A fresh administrator-produced receipt is needed after expiration.

## L. Frozen Scientific Values

- `K=8`; `logical max=6`; `physical send max=6`; `repair max=0`; `context=6144 tokens`; `model timeout=300 seconds`; `worker watchdog decision=120 seconds`; `input ceiling=734003200 bytes`. No scientific value was chosen or changed in R2.

## M. Q1-R6 Disposition

- Q1-R6's `FINAL_RUNTIME_QUALIFIED_PRE_S24C` result for old runtime `9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4` was not invalidated. Its source runtime differs from the proposed 75-file runtime, so it does not authorize S24C.
- The separate immutable `backend/outputs/successor_preparation/pre8_r2/q1_r6_runtime_supersession.json` classifies it `QUALIFIED_PRE_S24C_RUNTIME_SUPERSEDED_BY_PRE8_R1` (canonical digest `72aec75973c6476b8e0f6074a45aa16e80fe568258cc3110d7807153529bd9b6`). The Q1-R6 artifacts themselves remain untouched.

## N. Tests

- `GENUINE_RECEIPT: PASS`; `TEMPORARY_NEGATIVE_CASES: 14 rejected`; `PRE8_R1_TARGETED: 115 passed`.
- The first full run had `1416 passed, 8 failed`: an old parity test's fallback materialized into a temporary directory and then attempted to read its deleted Arrow file. `/tmp/bench_materialized_s24a_r`, the cache the test prefers, was absent after the host restart. Only that disposable test cache was restored from existing custody inputs; the eight cases then passed. No source or scientific evidence was changed.
- `FULL_TESTS_V6: 1424 passed in 362.12 seconds` on a complete rerun; `COMPILEALL: PASS`; `GIT_DIFF_CHECK: PASS`.
- No source repair was needed or made in R2.

## O. Scientific Side Effects

- `LIVE_MODEL_GENERATION_REQUESTS=0`; `CONFIRMATORY_FITS=0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS=0`; `NEW_CONFIRMATORY_METRIC_EVIDENCE=0`; `NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE=0`; `NEW_CONFIRMATORY_COMPARISON_EVIDENCE=0`; `V4_ARTIFACT_MODIFICATIONS=0`.

## P. Remaining Blockers

- `PRE8 BLOCKERS: NONE`. Operationally, the 120-second receipt must be refreshed by the administrator when needed. Q1-R7 must still qualify the new runtime before S24C can be frozen.

## Q. Readiness

- `READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: YES`, with a fresh matching administrator-produced receipt at its readiness checks.
- `READY_FOR_S24C_FREEZE: NO`.

## R. Stop

- `NEXT_STEP_STARTED: NO`
- `STOP_MARKER: READY_FOR_HUMAN_REVIEW`
