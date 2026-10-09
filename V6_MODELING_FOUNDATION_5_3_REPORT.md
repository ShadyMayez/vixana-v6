# V6 Modeling Foundation 5.3 Implementation Report
**Step Identifier**: `STEP_ID: V6-MODELING-FOUNDATION-5.3`  
**Title**: Isolated Ollama Transport, Model Identity Verification, Structured Generation Client, and Response Custody  
**Branch**: `v6/automl-next`  
**Status**: COMPLETE — ALL 41 GATES PASSING  
**Verified Regression Baseline**: **352 / 352 PASS (100% Green)** (+ 2 opt-in live tests PASS)  

---

## 1. Executive Summary & Core Architectural Deliverables

`V6-MODELING-FOUNDATION-5.3` establishes the production transport layer that allows Vixana to communicate with the configured local Ollama runtime and the exact configured Qwen model (`qwen2.5-coder:3b-instruct-q4_K_M`).

This is the **FIRST** milestone permitted to communicate with Ollama. However, strict architectural isolation is enforced:

### Absolute Architectural Law Enforced:
```text
MODELING AGENT PROPOSES
          ↓
DETERMINISTIC SYSTEM VALIDATES
          ↓
DETERMINISTIC SYSTEM EXECUTES
          ↓
COMPLETE-OOF EVIDENCE DECIDES
```
**The Ollama client is TRANSPORT with ZERO scientific authority.**
- `MODELING_LLM_INTEGRATED_IN_SEARCH = NO`
- `AUTOML_SEARCH_USING_QWEN = NO`
- `Qwen DOES NOT participate in AutoML candidate search.`
- It does NOT connect to `ModelingAgentBoundaryOrchestrator`.
- It does NOT perform candidate search or shadow evaluation.
- It does NOT perform fine-tuning.
- It does NOT evaluate candidates or fit learners.

---

## 2. Files Added & Modified

1. **[`backend/automl/v6/ollama_qwen_client.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/ollama_qwen_client.py)** *(NEW)*:
   - Core production module implementing `OllamaQwenClient`, `ModelingAgentRawGenerationArtifact` (aliased as `OllamaGenerationResponse`), `OllamaOperationalTelemetry`, `HttpTransport` protocol, `DefaultUrllibTransport`, and typed transport exceptions.
2. **[`tests/v6/test_v6_ollama_qwen_client.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_ollama_qwen_client.py)** *(NEW)*:
   - Dedicated 41-gate hermetic test suite covering Gates A through AO using `MockHttpTransport`.
3. **[`tests/v6/test_v6_ollama_qwen_client_live.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_ollama_qwen_client_live.py)** *(NEW)*:
   - Isolated opt-in integration test suite connecting to the actual local Ollama daemon (`http://127.0.0.1:11434`), verifying discovery and performing real structured generation.
4. **[`backend/automl/v6/modeling_agent_identity.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_agent_identity.py)** *(MODIFIED)*:
   - Defined `MAX_AGENT_CORRECTION_ROUNDS = 3` locally to eliminate top-level circular import with `modeling_agent_boundary.py`.

---

## 3. Transport Architecture & Security Policies

### Local-Only Transport Security
- **Default Base URL**: `http://127.0.0.1:11434`.
- **Allowed Hosts**: Strictly restricted to loopback addresses (`127.0.0.1`, `localhost`, `::1`, `[::1]`).
- **Fail Closed**: Any remote host (e.g. `http://remote.host.com`, `http://192.168.1.50`, public IPs) raises `OllamaSecurityError` immediately at construction time.
- **Strict Redirect Prohibition**: Configured custom `_NoRedirectHandler` on `urllib.request` that immediately raises `OllamaSecurityError` upon any HTTP 3xx redirect attempt.
- **Hermetic Process Security**: Zero execution of subprocesses, `os.system`, shell commands, or Ollama CLI tools.
- **Model Download Prohibition**: Missing model != permission to download. The client has zero auto-pull mechanisms and NEVER calls `/api/pull`. If a model is not installed, it raises `ModelNotInstalledError` immediately.

---

## 4. Ollama Discovery & Exact Anti-Substitution

Before generation, `OllamaQwenClient.discover_runtime_and_model()` executes authoritative runtime verification:

1. `GET /api/version` -> Discovers Ollama backend version (e.g. `0.24.0`).
2. `GET /api/tags` -> Inspects installed models. Searches strictly for configured model name (`qwen2.5-coder:3b-instruct-q4_K_M`).
   - If missing: raises `ModelNotInstalledError` (fail closed, no pull).
   - Extracts format (`gguf`), family (`qwen2`), parameter size (`3.1B`), quantization level (`Q4_K_M`), and model digest.
3. `POST /api/show` -> Extracts modelfile template and context capacity (`qwen2.context_length = 32768`).
   - Computes deterministic SHA-256 digest of template.
4. **Exact Anti-Substitution Verification**:
   - Calls `ModelSelectionConfiguration.validate_runtime_identity(identity)`.
   - Verifies model tag matches requested tag.
   - Verifies model SHA-256 digest matches expected digest (`f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`).
   - Rejects any silent alternate substitution (e.g. `qwen3:4b-q4_K_M` or `latest`) with `ModelMismatchError`.
5. Constructs frozen canonical `ModelingAgentRuntimeIdentity` matching Foundation-5.1 contracts.

---

## 5. Generation Request & Budget Enforcement

Generation input strictly requires the immutable Foundation-5.2 `ModelingAgentPromptEnvelope`.

- **Zero Prompt Mutation**: Transmits `envelope.full_prompt_text` verbatim in `POST /api/generate` without string trimming, modification, or re-wrapping.
- **Server-Controlled Generation Options**:
  - `temperature = 0.0`
  - `top_p = 1.0`
  - `seed = 42` (server-controlled seed)
  - `stream = False` (streaming strictly disabled)
  - `num_predict = min(generation_config.num_predict, budget.max_generated_tokens)`
  - `num_ctx = effective_context_limit` (4096)
- **Structured Output Syntax Assistance**:
  - Transmits explicit JSON schema `MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA` in Ollama `format` parameter.
  - Ollama structured output acts as syntax assistance, NOT scientific validation.
- **Budget Limits**:
  - HTTP timeout enforced via `budget.per_request_timeout_sec` (e.g. 30s). Socket timeouts raise `OllamaTimeoutError`.
  - Maximum response body ceiling (`MAX_RESPONSE_BYTES_LIMIT = 512 KB`) protects memory from unbounded generation payloads.

---

## 6. Response Custody Artifact & Telemetry Separation

`OllamaQwenClient.generate(...)` returns an immutable `ModelingAgentRawGenerationArtifact`:

```python
@dataclass(frozen=True, slots=True)
class ModelingAgentRawGenerationArtifact:
    prompt_digest: str
    runtime_identity_digest: str
    model_name: str
    model_digest: str
    generation_config_digest: str
    raw_response_text: str
    raw_response_sha256: str
    response_byte_length: int
    telemetry: OllamaOperationalTelemetry
    schema_version: str
```

### Telemetry vs. Scientific Provenance Separation:
- **Scientific Fields**: `prompt_digest`, `runtime_identity_digest`, `model_name`, `model_digest`, `generation_config_digest`, `raw_response_sha256`, `response_byte_length`.
- **Scientific Digest**: Canonical RFC-8785 digest computed strictly over `to_scientific_dict()`.
- **Operational Telemetry**: `total_duration_ns`, `load_duration_ns`, `prompt_eval_count`, `prompt_eval_duration_ns`, `eval_count`, `eval_duration_ns`, `round_trip_latency_sec`.
- **Guarantee**: Varying latency or token timings across runs/machines CANNOT alter `scientific_digest`, `prompt_digest`, `runtime_identity_digest`, or proposal identity.

---

## 7. Strict Untrusted Response Handling

All output returned by Qwen is treated as untrusted:
- `artifact.parse_json_payload()` strictly parses the JSON string.
- Rejects non-JSON, empty strings, or non-object payloads with `MalformedModelResponseError`.
- Validates transport schema shape: `proposal_id`, `learner_id`, `preprocessing_program_id`, `hyperparameters`.
- **Rejects Authority Injections**: Scanning prohibits any attempt to supply authority control keys (`declared_complexity`, `candidate_digest`, `evaluation_digest`, `cv_score`, `oof_score`, `ranking`, `winner`, `outer_eval`, `holdout`).
- **Rejects Executable Code**: Scans strings for dangerous tokens (`os.system`, `subprocess`, `eval(`, `exec(`, `import `, etc.).
- **Foundation-4 Authority Preserved**: Parsed payloads pass directly into Foundation-4 `ProposalValidator.validate(...)`, which retains absolute authoritative judgment.

---

## 8. Typed Failure Taxonomy

| Exception Class | Base | Trigger Condition |
|---|---|---|
| `OllamaTransportError` | `Exception` | Base transport exception |
| `OllamaSecurityError` | `OllamaTransportError` | Non-loopback host or HTTP redirect detected |
| `OllamaUnavailableError` | `OllamaTransportError` | Connection refused or network daemon unreachable |
| `OllamaTimeoutError` | `OllamaTransportError` | Connection/read exceeds budget timeout |
| `OllamaProtocolError` | `OllamaTransportError` | HTTP status != 200 or unexpected protocol structure |
| `ModelNotInstalledError` | `OllamaTransportError` | Requested model not present in `/api/tags` |
| `ModelMismatchError` | `ValueError` | Configured model name or digest mismatches runtime |
| `StructuredGenerationError` | `OllamaTransportError` | Generation processing failure |
| `MalformedModelResponseError` | `StructuredGenerationError` | Response is empty, non-JSON, or contains prohibited fields |
| `GenerationBudgetExceededError` | `StructuredGenerationError` | Response exceeds token or byte ceilings |

---

## 9. Dedicated Test Suite Verification (41 / 41 PASS)

Located in [`tests/v6/test_v6_ollama_qwen_client.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_ollama_qwen_client.py):

| Gate Identifier | Description | Status |
|---|---|---|
| `test_gate_a_default_transport_loopback_only` | Default URL is loopback only (`127.0.0.1:11434`) | **PASS** |
| `test_gate_b_unexpected_remote_backend_url_fails_closed` | Remote URLs fail closed with `OllamaSecurityError` | **PASS** |
| `test_gate_c_no_subprocess_or_cli_execution` | 0 subprocess, popen, or os.system calls | **PASS** |
| `test_gate_d_no_model_auto_download_or_pull` | 0 calls to `/api/pull` | **PASS** |
| `test_gate_e_runtime_version_discovery_parsed_correctly` | `GET /api/version` parsed accurately | **PASS** |
| `test_gate_f_installed_model_discovery_parsed_correctly` | `GET /api/tags` details (gguf, qwen2, 3.1B, Q4_K_M) parsed | **PASS** |
| `test_gate_g_exact_configured_model_located` | Exact model located from tags roster | **PASS** |
| `test_gate_h_missing_configured_model_fails_closed_before_generation` | Missing model raises `ModelNotInstalledError` before generation | **PASS** |
| `test_gate_i_wrong_model_tag_fails_closed` | Tag mismatch raises `ModelNotInstalledError` | **PASS** |
| `test_gate_j_wrong_model_digest_fails_closed` | Digest mismatch raises `ModelMismatchError` | **PASS** |
| `test_gate_k_no_silent_alternate_model_substitution` | No silent fallback to `qwen3` or other models | **PASS** |
| `test_gate_l_runtime_identity_uses_foundation_5_1_contract` | `ModelingAgentRuntimeIdentity` constructed faithfully | **PASS** |
| `test_gate_m_runtime_identity_digest_is_deterministic` | Bit-for-bit identical identity digest | **PASS** |
| `test_gate_n_prompt_accepted_only_through_foundation_5_2_envelope` | Rejects raw strings or dicts with `TypeError` | **PASS** |
| `test_gate_o_prompt_text_not_mutated_by_transport` | Outgoing prompt matches `full_prompt_text` verbatim | **PASS** |
| `test_gate_p_prompt_digest_remains_bound_to_response_evidence` | `artifact.prompt_digest == envelope.prompt_digest` | **PASS** |
| `test_gate_q_generation_config_comes_from_foundation_5_1_config` | Bound to server-owned generation config digest | **PASS** |
| `test_gate_r_temperature_top_p_seed_transmitted_exactly` | Exact `options` (temperature=0.0, top_p=1.0, seed=42) | **PASS** |
| `test_gate_s_streaming_is_disabled` | `stream: False` transmitted | **PASS** |
| `test_gate_t_generation_output_is_bounded` | `num_predict` bounded to `max_generated_tokens` | **PASS** |
| `test_gate_u_http_timeout_is_enforced` | Socket timeout raises `OllamaTimeoutError` | **PASS** |
| `test_gate_v_structured_json_mode_schema_transmitted_correctly` | Schema transmitted in `format` parameter | **PASS** |
| `test_gate_w_valid_structured_response_parses_successfully` | Valid JSON parsed into structured proposal dict | **PASS** |
| `test_gate_x_malformed_json_fails_closed` | Non-JSON text raises `MalformedModelResponseError` | **PASS** |
| `test_gate_y_missing_response_payload_fails_closed` | Empty text raises `MalformedModelResponseError` | **PASS** |
| `test_gate_z_unexpected_ollama_protocol_shape_fails_closed` | Non-200 HTTP status raises `OllamaProtocolError` | **PASS** |
| `test_gate_aa_raw_response_sha256_digest_is_deterministic` | Exact SHA-256 hash of response bytes | **PASS** |
| `test_gate_ab_runtime_identity_digest_bound_to_response_artifact` | `artifact.runtime_identity_digest` bound | **PASS** |
| `test_gate_ac_operational_latency_does_not_affect_scientific_identity` | Changing latency does not alter `scientific_digest` | **PASS** |
| `test_gate_ad_ollama_token_duration_telemetry_does_not_affect_scientific_identity` | Changing token counts does not alter `scientific_digest` | **PASS** |
| `test_gate_ae_model_response_cannot_inject_executable_authority` | Code injection strings fail closed | **PASS** |
| `test_gate_af_model_response_cannot_change_server_generation_config` | Model cannot alter generation settings | **PASS** |
| `test_gate_ag_model_response_cannot_change_model_selection` | Model cannot alter model selection | **PASS** |
| `test_gate_ah_model_response_cannot_claim_declared_complexity_authority` | Claiming `declared_complexity` fails closed | **PASS** |
| `test_gate_ai_model_response_cannot_claim_candidate_or_evaluation_digest_authority` | Claiming digests fails closed | **PASS** |
| `test_gate_aj_zero_automl_learner_fits_occur` | 0 learner fits executed | **PASS** |
| `test_gate_ak_zero_modeling_search_or_ranking_occurs` | 0 search space or ranking operations | **PASS** |
| `test_gate_al_outer_eval_remains_inaccessible` | `outer_eval` strictly quarantined | **PASS** |
| `test_gate_am_foundation_4_validator_remains_authoritative` | Output validated by Foundation-4 `ProposalValidator` | **PASS** |
| `test_gate_an_normal_unit_tests_make_zero_real_network_requests` | Mock transport ensures 0 real network calls | **PASS** |
| `test_gate_ao_opt_in_live_integration_path_is_isolated` | Live test skips cleanly when env var absent | **PASS** |

---

## 10. Live Ollama Integration Test Verification (2 / 2 PASS)

Executed via:
```bash
VIXANA_RUN_LIVE_OLLAMA_TEST=1 pytest -v tests/v6/test_v6_ollama_qwen_client_live.py
```

Results:
```text
tests/v6/test_v6_ollama_qwen_client_live.py::test_live_ollama_runtime_discovery_and_model_verification PASSED [ 50%]
tests/v6/test_v6_ollama_qwen_client_live.py::test_live_ollama_structured_generation_and_response_custody PASSED [100%]
============================== 2 passed in 15.97s ==============================
```

- **Runtime Discovered**: Ollama `0.24.0` at `http://127.0.0.1:11434`.
- **Model Discovered**: `qwen2.5-coder:3b-instruct-q4_K_M`.
- **Model Digest Verified**: `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`.
- **Real Prompt Generation**: Transmitted prompt envelope compiled from `ModelingAgentPromptCompiler`, received real structured proposal response, verified raw response custody artifact, and strictly parsed proposal JSON payload with valid proposal fields.

---

## 11. Full Authoritative V6 Regression Suite (352 / 352 PASS)

Ran all 13 test suites across V6:
1. `tests/v6/test_v6_modeling_search.py` (26 tests)
2. `tests/v6/test_v6_modeling_execution.py` (31 tests)
3. `tests/v6/test_v6_modeling_foundation.py` (28 tests)
4. `tests/v6/test_v6_preprocessing_search.py` (41 tests)
5. `tests/v6/test_v6_preprocessing_foundation.py` (18 tests)
6. `tests/v6/test_v6_preprocessing_execution.py` (22 tests)
7. `tests/v6/test_v6_mainline_core.py` (11 tests)
8. `tests/v6/test_gate6_s20c_operational.py` (16 tests)
9. `tests/v6/test_v6_modeling_agent_boundary.py` (30 tests)
10. `tests/v6/test_v6_modeling_agent_identity.py` (55 tests)
11. `tests/v6/test_v6_modeling_agent_prompt.py` (33 tests)
12. `tests/v6/test_v6_ollama_qwen_client.py` (41 tests)
13. `tests/v6/test_v6_ollama_qwen_client_live.py` (2 skipped - opt-in)

```text
============================= test session starts ==============================
platform linux -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/shady/Vixana-V6-automl
configfile: pytest.ini
plugins: dash-4.4.1, typeguard-4.6.0, anyio-4.13.0
collected 354 items

tests/v6/test_v6_modeling_search.py ..........................           [  7%]
tests/v6/test_v6_modeling_execution.py ...............................   [ 16%]
tests/v6/test_v6_modeling_foundation.py ............................     [ 24%]
tests/v6/test_v6_preprocessing_search.py ............................... [ 32%]
..........                                                               [ 35%]
tests/v6/test_v6_preprocessing_foundation.py ..................          [ 40%]
tests/v6/test_v6_preprocessing_execution.py ......................       [ 46%]
tests/v6/test_v6_mainline_core.py ...........                            [ 50%]
tests/v6/test_gate6_s20c_operational.py ................                 [ 54%]
tests/v6/test_v6_modeling_agent_boundary.py ............................ [ 62%]
..                                                                       [ 62%]
tests/v6/test_v6_modeling_agent_identity.py ............................ [ 70%]
...........................                                              [ 78%]
tests/v6/test_v6_modeling_agent_prompt.py .............................. [ 87%]
...                                                                      [ 87%]
tests/v6/test_v6_ollama_qwen_client.py ................................. [ 97%]
........                                                                 [ 99%]
tests/v6/test_v6_ollama_qwen_client_live.py ss                           [100%]

============ 352 passed, 2 skipped, 8 warnings in 484.94s (0:08:04) ============
```

---

## 12. Official Success Markers

```text
STEP_ID:
V6-MODELING-FOUNDATION-5.3

STEP_STATUS:
PASS

OLLAMA_TRANSPORT:
COMPLETE

LOCAL_ONLY_DEFAULT:
ENFORCED

MODEL_IDENTITY_VERIFICATION:
PASS

MODEL_ANTI_SUBSTITUTION:
PASS

STRUCTURED_GENERATION:
PASS

GENERATION_BUDGET:
ENFORCED

RESPONSE_CUSTODY:
PASS

FOUNDATION_4_AUTHORITY:
PRESERVED

OUTER_EVAL_VISIBLE_TO_MODEL:
NO

MODELING_LLM_INTEGRATED_IN_SEARCH:
NO

AUTOML_SEARCH_USING_QWEN:
NO

REGRESSION_BASELINE:
352 passed, 2 skipped in 484.94s

LIVE_OLLAMA_TEST:
PASS (2 / 2 PASS in 15.97s)

READY_FOR_MODELING_FOUNDATION_5.4:
YES

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
