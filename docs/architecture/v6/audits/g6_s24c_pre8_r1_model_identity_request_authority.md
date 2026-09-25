# G6-S24C-PRE8-R1 MODEL IDENTITY / REQUEST AUTHORITY REPORT

Performance-blinded engineering remediation. The artifacts under `backend/outputs/successor_preparation/pre8_r1/` are forensic candidates and a post-repair source manifest; they are not a final experiment specification or workload authorization.

## A. Status

- `STEP_STATUS: ENGINEERING_REPAIR_IMPLEMENTED; PRIVILEGED DEPLOYMENT PENDING`
- `FINAL_CLASSIFICATION: MODEL_READINESS_ATTESTATION_INCOMPLETE`
- The code now defines stable model/runtime identities, a root-owned readiness protocol, exact logical request and physical send slots, and strict successor spec/authority versions. No root-owned helper was installed or invoked in this session.

## B. External Runtime Gate

- `PROCESS_EXECUTABLE_VERIFIED: YES, BY USER-SUPPLIED HUMAN-AUTHORIZED PRIVILEGED READ-ONLY PROBE`; this session could not independently repeat `/proc/1180/exe` inspection as the ordinary user.
- `LISTENER_PID_MATCH: YES`, per that probe: listener and `ollama.service` MainPID 1180.
- `RUNNING_EXECUTABLE_SHA256: b2e45ade9cb754a079f74645e1183d613f582d98f7354b05f4f9a5bd81f8e0c9`, per the probe; local installed-file hash matched.
- `SERVER_VERSION: 0.24.0`; `MODEL_DIGEST: f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225` from local metadata API.
- `OLLAMA_ENV_OVERRIDES: {}` and no device-selection override, per the privileged probe. A future run requires a new privileged receipt; the earlier observation is not a reusable receipt.

## C. Stable Runtime Bundle

- `BUNDLE_SCHEMA: vixana.v6.ollama-runtime-bundle/1.0`
- `MAIN_EXECUTABLE: /usr/bin/ollama`; `MAIN_SHA256: b2e45ade9cb754a079f74645e1183d613f582d98f7354b05f4f9a5bd81f8e0c9`
- `EXTERNAL_RUNTIME_FILES: 18 regular files and 9 symlinks under /usr/lib/ollama`, in addition to the executable. File bytes and link targets are ordered and identity-bound by relative path.
- `BUNDLE_DIGEST: edc70bc7f08bdc0626bdccac2049ca4ba07ea8aea628f9b8df6315d61434c51e` in `ollama_runtime_bundle_identity.json`.

## D. Model Metadata

- `MODEL_METADATA_SCHEMA: vixana.v6.ollama-model-metadata/1.0`
- `MODEL_METADATA_DIGEST: 36e41d41a2d34ae5653fbe6275a5a8e0d1d2e6731afbd570edca1bc1a2778ced`
- `TEMPLATE_DIGEST: 1e65450c30670713aa47fe23e8b9662bdf4065e81cc8e3cbfaa98924fcc0d320` and `SYSTEM_DIGEST: 66b9ea09bd5b7099cbb4fc820f31b575c0366fa439b08245566692c6784e281e` are SHA256 of each UTF-8 string; the full `model_metadata_identity.json` binds both, plus details, model_info, modelfile, capabilities, model name/digest and field presence.
- `PARAMETERS_PRESENT: NO`, distinct from a present empty parameter string.

## E. Generation Semantics

- `SCHEMA: vixana.v6.model-generation-semantics/1.0`; candidate digest `df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21`.
- `A_PARAMETERS: seed=20260922, num_ctx=8192, temperature=0.0, top_p=1.0, top_k=1, num_predict=2048, stream=false, structured format`; all are already explicit in the unchanged production request.
- `B_PARAMETERS: 22 omitted runtime/model-controlled behaviors`, including repeat, sampling, stop, runner placement and omitted top-level request fields. They are bound by exact executable/backend bytes, model metadata, server version and the behavior-environment policy. The versioned API source is interpretive evidence; the installed bundle is the actual identity anchor.
- `C_PARAMETERS: []`, conditional on a matching fresh root-owned receipt and successful ordinary preflight. The inventory in `generation_semantics_parameter_inventory.json` is explicitly a forensic candidate until deployment.

## F. Environment Policy

- `BOUND_BEHAVIOR_ENV: OLLAMA_* plus CUDA_VISIBLE_DEVICES, HIP_VISIBLE_DEVICES, ROCR_VISIBLE_DEVICES, GGML_VK_VISIBLE_DEVICES`; receipt and preflight require this map to be empty for this treatment.
- `VOLATILE_ENV_EXCLUDED: INVOCATION_ID, SYSTEMD_EXEC_PID and other unrelated process environment`.
- `EXPECTED_OLLAMA_ENV: {}`. A nonempty behavior override fails readiness instead of changing treatment silently.

## G. Readiness Attestation

- `SCHEMA: vixana.v6.ollama-runtime-readiness/1.0`
- `ATTESTOR_IDENTITY: SHA256 1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850` for the reviewed checkout source, to be matched against an exact root-owned installed copy.
- `PRIVILEGE_MODEL: fixed-argument standalone helper`, installed by a human administrator at `/usr/local/libexec/vixana-ollama-runtime-attest`; no general sudo grant to the scientific coordinator.
- `RECEIPT_PROVENANCE: fixed root-owned /var/lib/vixana/ollama_runtime_readiness.json`. The helper checks systemd MainPID, actual `/proc/PID/exe` bytes and stat, listener socket ownership, bundle, model metadata, version and behavior environment. It never requests generation.
- `FRESHNESS_BINDINGS: boot ID, PID, process start ticks, attestor SHA, timestamp (policy max 120 seconds)`, with root-owned, nonwritable receipt path.
- `ORDINARY_VERIFICATION: rechecks process identity, installed bundle hash, version/tags/show API and semantics digest at preflight and immediately before every physical send`.
- The helper remains undeployed. The current historical privileged observation cannot satisfy the production receipt check. See `g6_s24c_pre8_r1_attestor_deployment.md`.

## H. Payload Preservation

- `KEYS_CHANGED: NO`; `OPTIONS_CHANGED: NO`; `OVERRIDE_ADDED: NO`; `PROMPT_CHANGED: NO`.
- `tier_c_campaign.py` remains raw SHA256 `f00606b1fd2f8af8a118a076ee1c44906915240eabc385ecdb2a248144ee378b`; its request AST still constructs only `model`, `prompt`, `stream`, `format`, `options` with the original six options. Task359994 regression fixes prompt at 4403 UTF-8 bytes, 1189 tokens, SHA256 `da4e3a5eeb7629df1a23bdbc7910b11f579d0619b2663af2972f91c6588ae135`.

## I. Successor Spec

- `OLD_SCHEMA: vixana.v6.successor-execution-spec/2.0` (historical development fixtures accepted).
- `NEW_SCHEMA: vixana.v6.successor-execution-spec/3.0` required for locked evaluation.
- `NEW_REQUIRED_RUNTIME_FIELDS: model_generation_semantics_identity, ollama_runtime_bundle_identity, model_metadata_identity, server_version, model_runtime_readiness_policy`, all included in treatment identity.
- `DEFAULTED_SCIENTIFIC_FIELDS: 0`. Existing scientific values remain explicit and strict.

## J. Authorization

- `OLD_SCHEMA: vixana.v6.successor-workload-authorization/1.0`
- `NEW_SCHEMA: vixana.v6.successor-workload-authorization/2.0`
- `MODEL_ADMISSIBLE_TASKS: 37` in the sealed Q1-R6 projection; `LOGICAL_SLOTS: 222`; `PHYSICAL_SEND_SLOTS: 222`; `REPAIR_SLOTS: 0` are prospective counts. No real authority was minted.
- Slot IDs canonically bind specification digest, experiment ID, task ID, Arm3, kind and ordinal 1..6. Preflight requires the exact set; numeric ceilings are consistency checks.

## K. Authority Negative Matrix

- Exact synthetic sets pass. Count-equal wrong ID, missing/additional/duplicate slot, wrong arm/task/ordinal/spec/experiment, forged slot digest, repair slot, send before logical receipt, duplicate logical request ID and consumed physical slot fail closed. Context-fallback tasks have zero slots. Unused slots stay task-specific and cannot transfer.
- Wrong runtime/spec and altered auth digest fail the successor preflight. The synthetic tests never create real scientific authority.

## L. Send Durability

- `AMBIGUOUS_REPLAYS: 0`; `AMBIGUOUS_FALLBACK: 0`; `NEXT_REQUEST_AFTER_AMBIGUITY: 0`; `NEXT_TASK_AFTER_AMBIGUITY: 0` in fake HTTP/crash regressions.
- Logical authority is sealed before request work. The send ledger records physical slot IDs by `REQUEST_PREPARED` before network transmission. A refused connection, malformed response or possible send remains terminal under the existing no-replay policy.

## M. Frozen Scientific Values

- `K: 8`; `LOGICAL_MAX: 6`; `SEND_MAX: 6`; `REPAIRS: 0`; `CONTEXT: 6144 tokens`; `MODEL_TIMEOUT: 300 seconds`; `WATCHDOG_DECISION: 120 seconds`; `INPUT_CEILING: 734003200 bytes`. No new scientific choice was made.

## N. Scientific Behavior

- `SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED: NO`. Request body construction, prompt builder, routing and fallback semantics were not edited. New checks control eligibility and fail closed before model sends.

## O. Security

- Privilege stays in the reviewed, fixed-path root helper. Mutable checkout code is not accepted as proof of the running process. Receipt owner/mode/path, boot/PID/starttime, attestor hash and short age reject spoofing, mutation, restart and stale receipts. Live ordinary checks detect bundle, tag and metadata drift; the helper binds the socket owner and actual executable.
- Exact slots prevent count-only authority, duplicate/cross-task consumption and repair bypass. The ledger rejects replay after an ambiguous transmit. The production endpoint is fixed to loopback; test URL substitution is permitted only in development mode.
- A privileged receipt must still be deployed and refreshed. Root itself and changes between a fresh privileged observation and a physical send remain trust/time boundaries; the ordinary process cannot inspect privileged `/proc/PID/exe` or socket FDs. No reachable HIGH/BLOCKER was found in the implemented checks under the stated trusted-root model, but runtime readiness cannot pass today.

## P. Tests

- `TARGETED: 115 passed` across model identity/slots, send ledger and successor runner.
- `FULL_V6_GATE6: 1424 passed in 366.81 seconds` after the final production edits.
- `COMPILE: PASS`; `git diff --check: PASS`.
- `LINT: ruff unavailable`; `TYPECHECK: pyright unavailable`; `SECURITY: bandit unavailable; manual boundary review completed`.

## Q. Q1-R6 Disposition

- Q1-R6 remains historically `FINAL_RUNTIME_QUALIFIED_PRE_S24C` for source identity `9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4`. It was not invalidated. Its runtime no longer matches the proposed S24C code, so it cannot directly authorize S24C.
- The instruction conditions a sealed `QUALIFIED_PRE_S24C_RUNTIME_SUPERSEDED_BY_PRE8_R1` record on PRE8-R1 passing. With deployment/readiness incomplete, no supersession record was sealed and no Q1-R6 artifact was modified.

## R. Runtime Identity

- `POST_PRE8_R1_RUNTIME_SOURCE_IDENTITY: 4167f686b1915ca5119bcf4c42234a47acb675acf2c3192939755b8c188821b2`, from sealed `post_pre8_r1_runtime_source_manifest.json` using RuntimeSourceIdentityManifest/v2.
- `RUNTIME_FILE_COUNT: 75`, including the new V6 model identity, request-slot and readiness modules. The standalone external attestor is bound separately.
- `EXTERNAL_ATTESTOR_IDENTITY: 1c0fe8d52b31be418300e195f4263c21d7bc00edfa4ceaacce0ce47cc3a9d850` (source file SHA; installed copy still pending).
- No production source edit followed computation of this source manifest.

## S. Scientific Side Effects

- `LIVE_MODEL_GENERATION_REQUESTS=0`; `CONFIRMATORY_FITS=0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS=0`; `NEW_CONFIRMATORY_METRIC_EVIDENCE=0`; `NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE=0`; `NEW_CONFIRMATORY_COMPARISON_EVIDENCE=0`; `V4_ARTIFACT_MODIFICATIONS=0`. Only local metadata requests and fake HTTP sends occurred.

## T. Remaining Blockers

- The reviewed attestor must be installed as an exact root-owned copy and produce a fresh receipt through a human-managed invocation. A future frozen spec must bind the installed helper hash and sealed identity candidates, then Q1-R7 must rebuild and qualify the final preparation graph. No such final artifacts were created here.

## U. Readiness

- `READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: NO` until the privileged attestor is installed and a fresh receipt can be verified.
- `READY_FOR_S24C_FREEZE: NO`.

## V. Stop

- `NEXT_STEP_STARTED: NO`
- `STOP_MARKER: READY_FOR_HUMAN_REVIEW`
