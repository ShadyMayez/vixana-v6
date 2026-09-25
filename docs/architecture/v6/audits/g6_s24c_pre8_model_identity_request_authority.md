# G6-S24C-PRE8 MODEL IDENTITY / REQUEST AUTHORITY REPORT

This is a forensic stop before implementation. It is performance-blinded and non-confirmatory. No production source, configuration, Q1-R6 artifact, or scientific value was changed.

## A. Status

- `STEP_STATUS: STOPPED_AT_SERVING_RUNTIME_IDENTITY_GATE`
- `FINAL_CLASSIFICATION: MODEL_RUNTIME_IDENTITY_CANNOT_BE_BOUND`
- PRE8 section 7 requires stopping if the actual serving runtime cannot be identity-bound sufficiently. The current user cannot inspect the running Ollama process executable or its bytes. No TDD implementation was begun.

## B. C1 Baseline

- `MODEL_IDENTITY_BLOCKER_REPRODUCED: YES`. The [production send](../../../../backend/automl/v6/tier_c_campaign.py) serializes six options. The [successor spec v2](../../../../backend/automl/v6/successor_execution_contract.py) has no frozen server-runtime identity.
- `REQUEST_AUTHORITY_BLOCKER_REPRODUCED: YES`. The successor authority lists planned fits, but only numeric maxima for logical model requests, physical sends, and repairs. [Preflight](../../../../backend/automl/v6/successor_runner.py) compares those maxima and does not validate exact request/send slot membership.

## C. Model

- `MODEL_NAME: qwen2.5-coder:3b-instruct-q4_K_M`
- `FULL_MODEL_DIGEST: f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`, confirmed by the local read-only `/api/tags` response. This matches the historical [V4 treatment record](../../../../backend/outputs/protocol/tier_c_v4_treatment_identity.json).
- `MODEL_METADATA_IDENTITY: observed, not frozen`. `/api/show` returned template, system, details, model_info, modelfile and capabilities; its top-level `parameters` field was absent. A locally normalized SHA-256 over these seven fields was `02938834c28eba5caeea8ffb9629ad21cc4ac58bc220c67fc95789f649848129`. This observation does not establish a durable future preflight binding.

## D. Serving Runtime

- `SERVER_VERSION: 0.24.0`, from local read-only `/api/version`; its normalized response SHA-256 was `a071cec9ca14cbf577c76f1ea3abc2fd6d657a590b3d2bc5bf3dca14465a15cc`.
- `SERVER_EXECUTABLE: /usr/bin/ollama` according to the systemd unit and process command line (`MainPID=1180`, user `ollama`, `ExecStart=/usr/bin/ollama serve`). The current user receives `Permission denied` for `/proc/1180/exe` and `/proc/1180/fd`. Thus the process's actual executable target was **not verified**.
- `SERVER_EXECUTABLE_SHA256: NOT VERIFIED FOR RUNNING PROCESS`. The currently installed `/usr/bin/ollama` file hashes to `b2e45ade9cb754a079f74645e1183d613f582d98f7354b05f4f9a5bd81f8e0c9`, but this is only the pathname's present bytes. `sudo -n` requires a password, so privileged read-only process verification was unavailable.
- `SERVER_RUNTIME_IDENTITY: INCOMPLETE`. The port listener and systemd process are observable separately, but the current user cannot prove the listener's executable bytes equal the hashed pathname bytes. Version strings and a unit `ExecStart` are insufficient for the requested exact process binding.
- `API_IDENTITY: observed /api/version; no verified serving-binary/API implementation binding`.
- `MODEL_SHOW_IDENTITY: observed normalization digest above; not frozen`.

## E. Generation Semantics

- `SEMANTICS_SCHEMA: NOT CREATED`; proposed `vixana.v6.model-generation-semantics/1.0` was not instantiated.
- `EXPLICIT_A_PARAMETERS: seed=20260922, num_ctx=8192, temperature=0.0, top_p=1.0, top_k=1, num_predict=2048 in the production payload; stream=false and structured format are top-level fields`. These are observed explicit send values, not yet v3 spec-bound.
- `IMPLICIT_B_PARAMETERS: NONE PROVEN`.
- `UNBOUND_C_PARAMETERS: nonempty`. At minimum the omitted generation behaviors identified by C1 remain delegated to model or serving defaults. A complete parameter inventory was not claimed, because the actual serving implementation cannot be bound. No `generation_semantics_parameter_inventory.json` was written as if it were complete.

## F. Request Payload Preservation

- `REQUEST_PAYLOAD_KEYS_CHANGED: NO SOURCE CHANGE`; `REQUEST_OPTION_VALUES_CHANGED: NO SOURCE CHANGE`; `MODEL_BEHAVIOR_OVERRIDE_ADDED: NO`.
- No before/after fake-server equality claim is made because the stop occurred before implementation. The current production body remains the `model`, `prompt`, `stream`, `format`, `options` object in `tier_c_campaign.py`.

## G. Successor Spec

- `OLD_SCHEMA: vixana.v6.successor-execution-spec/2.0`
- `NEW_SCHEMA: NOT CREATED`
- `MODEL_RUNTIME_BOUND: NO`; `GENERATION_SEMANTICS_BOUND: NO`.
- Historical v2 validation was left intact.

## H. Request Authority

- `AUTHORIZATION_SCHEMA: vixana.v6.successor-workload-authorization/1.0` (unchanged).
- `MODEL_ADMISSIBLE_TASKS: 37` from the sealed [Q1-R6 context projection](../../../../backend/outputs/successor_preparation/q1_r6/context_projection.json).
- `LOGICAL_REQUEST_SLOTS: NOT CREATED`; `PHYSICAL_SEND_SLOTS: NOT CREATED`; `REPAIR_SLOTS: NOT CREATED`. The conceptual future counts 222/222/0 were not materialized or treated as authority.
- The [DurableModelSender](../../../../backend/automl/v6/model_send_ledger.py) records `REQUEST_PREPARED`, `SEND_INTENT_RECORDED`, and `SEND_TRANSMITTING` before HTTP; ambiguous sends terminalize. No new send or retry behavior was introduced.

## I. Authority Negative Matrix

- `NOT RUN FOR PRE8`: no new authority implementation exists. Existing fit-level tests and Q1-R6 evidence remain historical evidence only.

## J. Send Durability

- `AMBIGUOUS_REPLAYS: 0 new executions`; `FALLBACK_AFTER_AMBIGUITY: 0 new executions`; `NEXT_REQUEST_AFTER_AMBIGUITY: 0 new executions`; `NEXT_TASK_AFTER_AMBIGUITY: 0 new executions`.
- PRE8's fake HTTP matrix was not rerun because the stop preceded code changes. No assertion about a newly integrated slot boundary is made.

## K. Frozen Scientific Values

- `K=8`; `LOGICAL_MAX=6`; `SEND_MAX=6`; `REPAIRS=0`; `CONTEXT=6144`; `MODEL_TIMEOUT=300 seconds`; `WATCHDOG_DECISION=120 seconds`; `INPUT_CEILING=734003200 bytes`. All remain decisions, not newly frozen S24C artifacts.

## L. Scientific Behavior

- `SCIENTIFIC_TREATMENT_BEHAVIOR_CHANGED: NO`; no production/configuration edit or live generation occurred.

## M. Security

- The local API and model tag are reachable. Model metadata was read with `/api/version`, `/api/tags`, and `/api/show` only. No generation endpoint was called.
- The installed binary hash, systemd `ExecStart`, API version, and server PID do not together verify the executable mapped into the serving process under this user's process inspection permissions. Binding them as exact would be a false security claim. No remote endpoint was introduced.
- A read-only process executable inspection under an account permitted to resolve and hash `/proc/1180/exe`, with listener-to-process verification, is the smallest missing external condition. If that cannot be supplied, a different exact runtime attestation mechanism is needed before PRE8 can proceed.

## N. Tests

- `TARGETED: NOT RUN`; `FULL_V6_GATE6: NOT RUN`; `COMPILE: NOT RUN`; `LINT: NOT RUN`; `TYPECHECK: NOT RUN`; `SECURITY: FORENSIC REVIEW ONLY`.
- The required RED/GREEN and full regression gates apply after a viable runtime binding is established and implementation can begin. Running them now would imply a repair that has not occurred.

## O. Q1-R6 Disposition

- `FINAL_RUNTIME_QUALIFIED_PRE_S24C` remains the historical classification. Its runtime `9bc367cbeeeb1779f3fb256571b08428f8ca270a6094cef71ea1509c505e6da4` is **not superseded by this stopped PRE8**, because no production source changed. No supersession record was created and no Q1-R6 artifact was mutated.

## P. Runtime Identity

- `POST_PRE8_RUNTIME_SOURCE_IDENTITY: NOT COMPUTED`; `RUNTIME_FILE_COUNT: UNCHANGED, HISTORICAL Q1-R6 COUNT 72`.

## Q. Scientific Side Effects

- `CONFIRMATORY_FITS=0`; `LIVE_MODEL_SENDS=0`; `CONFIRMATORY_EVALUATOR_INVOCATIONS=0`; `NEW_CONFIRMATORY_METRIC_EVIDENCE=0`; `NEW_CONFIRMATORY_TASK_EFFECT_EVIDENCE=0`; `NEW_CONFIRMATORY_COMPARISON_EVIDENCE=0`; `V4_ARTIFACT_MODIFICATIONS=0`.
- Only local metadata reads and this audit report were produced.

## R. Remaining Blockers

- The serving process executable identity cannot currently be proved from this account; `MODEL_RUNTIME_IDENTITY_CANNOT_BE_BOUND`.
- The C1 model-default and request-coordinate gaps remain unremediated. No scientific value is being requested or chosen.

## S. Readiness

- `READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: NO`
- `READY_FOR_S24C_FREEZE: NO`

## T. Stop

- `NEXT_STEP_STARTED: NO`
- `STOP_MARKER: READY_FOR_HUMAN_REVIEW`
