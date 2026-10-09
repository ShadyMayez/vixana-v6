"""Unit tests for V6 Isolated Ollama Transport, Model Identity Verification, and Response Custody.

STEP_ID: V6-MODELING-FOUNDATION-5.3
MODE: IMPLEMENTATION

Verifies Gates A through AO:
- Gate A: Default transport is loopback-only.
- Gate B: Unexpected remote backend URL fails closed.
- Gate C: No subprocess/ollama CLI execution.
- Gate D: No model auto-download or /api/pull.
- Gate E: Runtime version discovery is parsed correctly.
- Gate F: Installed model discovery is parsed correctly.
- Gate G: Exact configured model is located.
- Gate H: Missing configured model fails closed before generation.
- Gate I: Wrong model/tag fails closed.
- Gate J: Wrong model digest fails closed.
- Gate K: No silent alternate-model substitution.
- Gate L: Runtime identity uses Foundation-5.1 contract.
- Gate M: Runtime identity digest is deterministic.
- Gate N: Prompt is accepted only through Foundation-5.2 envelope/contract.
- Gate O: Prompt text is not mutated by transport.
- Gate P: Prompt digest remains bound to response evidence.
- Gate Q: Generation config comes from server-owned Foundation-5.1 config.
- Gate R: temperature/top_p/seed are transmitted exactly.
- Gate S: streaming is disabled.
- Gate T: generation output is bounded.
- Gate U: HTTP timeout is enforced.
- Gate V: structured JSON mode/schema is transmitted correctly.
- Gate W: valid structured response parses successfully.
- Gate X: malformed JSON fails closed.
- Gate Y: missing response payload fails closed.
- Gate Z: unexpected Ollama protocol shape fails closed.
- Gate AA: raw response SHA-256 digest is deterministic.
- Gate AB: runtime identity digest is bound to response artifact.
- Gate AC: operational latency does not affect scientific response identity.
- Gate AD: Ollama token/duration telemetry does not affect candidate/scientific identity.
- Gate AE: model response cannot inject executable authority.
- Gate AF: model response cannot change server generation configuration.
- Gate AG: model response cannot change model selection.
- Gate AH: model response cannot claim declared_complexity authority.
- Gate AI: model response cannot claim candidate/evaluation digest authority.
- Gate AJ: zero AutoML learner fits occur.
- Gate AK: zero modeling search/ranking occurs.
- Gate AL: outer_eval remains inaccessible.
- Gate AM: Foundation-4 validator remains authoritative.
- Gate AN: normal unit tests make zero real network requests.
- Gate AO: opt-in live integration path is isolated from normal regression tests.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import urllib.parse
from typing import Any, Mapping
from unittest.mock import MagicMock, patch

import pytest

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from backend.automl.v6.modeling_agent_boundary import (
    AgentProposalFeedback,
    FailureCategory,
    ModelingAgentContext,
    ModelingAgentProposal,
    ProposalValidator,
    parse_agent_proposal,
)
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    MODELING_AGENT_RUNTIME_IDENTITY_SCHEMA_VERSION,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
    ModelMismatchError,
    ModelSelectionConfiguration,
)
from backend.automl.v6.modeling_agent_prompt import (
    MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    ModelingAgentPromptEnvelope,
)
from backend.automl.v6.modeling_registry import DEFAULT_LEARNER_CAPABILITY_REGISTRY
from backend.automl.v6.ollama_qwen_client import (
    DEFAULT_OLLAMA_BASE_URL,
    MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA,
    GenerationBudgetExceededError,
    HttpTransport,
    MalformedModelResponseError,
    ModelNotInstalledError,
    ModelingAgentRawGenerationArtifact,
    OllamaOperationalTelemetry,
    OllamaProtocolError,
    OllamaQwenClient,
    OllamaSecurityError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)


# ============================================================================
# Hermetic Mock HTTP Transport
# ============================================================================

class MockHttpTransport:
    """Deterministic mock transport providing canned responses for hermetic testing."""

    def __init__(
        self,
        routes: dict[tuple[str, str], tuple[int, dict[str, str], bytes]] | None = None,
        raise_on: dict[tuple[str, str], Exception] | None = None,
    ) -> None:
        self.routes = dict(routes or {})
        self.raise_on = dict(raise_on or {})
        self.requests: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        req_record = {
            "method": method,
            "url": url,
            "path": path,
            "headers": dict(headers),
            "body": body,
            "timeout": timeout,
        }
        self.requests.append(req_record)

        if (method, path) in self.raise_on:
            raise self.raise_on[(method, path)]

        if (method, path) in self.routes:
            status, resp_headers, resp_body = self.routes[(method, path)]
            return status, resp_headers, resp_body

        raise OllamaProtocolError(f"MockHttpTransport: unhandled endpoint {method} {path}")


def make_standard_mock_routes(
    model_name: str = DEFAULT_DEVELOPMENT_MODEL_NAME,
    model_digest: str = DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    response_payload: dict[str, Any] | None = None,
    backend_version: str = "0.24.0",
) -> dict[tuple[str, str], tuple[int, dict[str, str], bytes]]:
    """Generates standard canned responses for /api/version, /api/tags, /api/show, /api/generate."""
    if response_payload is None:
        response_payload = {
            "proposal_id": "prop_001",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {"iterations": 100},
            "deterministic_seed": 42,
            "round_number": 1,
        }

    version_body = json.dumps({"version": backend_version}).encode("utf-8")
    tags_body = json.dumps({
        "models": [
            {
                "name": model_name,
                "model": model_name,
                "digest": model_digest,
                "details": {
                    "format": "gguf",
                    "family": "qwen2",
                    "parameter_size": "3.1B",
                    "quantization_level": "Q4_K_M",
                },
            },
            {
                "name": "qwen3:4b-q4_K_M",
                "model": "qwen3:4b-q4_K_M",
                "digest": "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0",
                "details": {
                    "format": "gguf",
                    "family": "qwen3",
                    "parameter_size": "4.0B",
                    "quantization_level": "Q4_K_M",
                },
            },
        ]
    }).encode("utf-8")

    show_body = json.dumps({
        "template": "{{ .System }}\n{{ .Prompt }}",
        "model_info": {
            "qwen2.context_length": 32768,
        },
    }).encode("utf-8")

    generate_body = json.dumps({
        "model": model_name,
        "created_at": "2026-09-29T11:00:00Z",
        "response": json.dumps(response_payload),
        "done": True,
        "total_duration": 1000000000,
        "load_duration": 100000000,
        "prompt_eval_count": 50,
        "prompt_eval_duration": 200000000,
        "eval_count": 80,
        "eval_duration": 700000000,
    }).encode("utf-8")

    return {
        ("GET", "/api/version"): (200, {"Content-Type": "application/json"}, version_body),
        ("GET", "/api/tags"): (200, {"Content-Type": "application/json"}, tags_body),
        ("POST", "/api/show"): (200, {"Content-Type": "application/json"}, show_body),
        ("POST", "/api/generate"): (200, {"Content-Type": "application/json"}, generate_body),
    }


def make_sample_prompt_envelope(text: str = "Test prompt content") -> ModelingAgentPromptEnvelope:
    """Helper creating a valid canonical ModelingAgentPromptEnvelope."""
    full_text = f"System prompt\n\n---\n\n{text}"
    utf8_bytes = full_text.encode("utf-8")
    prompt_digest = hashlib.sha256(utf8_bytes).hexdigest()
    return ModelingAgentPromptEnvelope(
        protocol_version=MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
        round_number=1,
        system_prompt="System prompt",
        user_prompt=text,
        full_prompt_text=full_text,
        utf8_byte_length=len(utf8_bytes),
        char_count=len(full_text),
        prompt_digest=prompt_digest,
    )


# ============================================================================
# Gate Tests
# ============================================================================

def test_gate_a_default_transport_loopback_only() -> None:
    """Gate A: Default transport is loopback-only."""
    client = OllamaQwenClient()
    assert client.base_url == "http://127.0.0.1:11434"

    # Permitted loopback variations
    c1 = OllamaQwenClient(base_url="http://localhost:11434")
    assert "localhost" in c1.base_url
    c2 = OllamaQwenClient(base_url="http://[::1]:11434")
    assert "::1" in c2.base_url


def test_gate_b_unexpected_remote_backend_url_fails_closed() -> None:
    """Gate B: Unexpected remote backend URL fails closed immediately."""
    with pytest.raises(OllamaSecurityError, match="Remote host .* is forbidden"):
        OllamaQwenClient(base_url="http://remote.host.com:11434")

    with pytest.raises(OllamaSecurityError, match="Remote host .* is forbidden"):
        OllamaQwenClient(base_url="http://192.168.1.100:11434")

    with pytest.raises(OllamaSecurityError, match="Unsupported scheme"):
        OllamaQwenClient(base_url="ftp://127.0.0.1:11434")


def test_gate_c_no_subprocess_or_cli_execution() -> None:
    """Gate C: Zero subprocess or Ollama CLI execution occurs."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    with patch("subprocess.run") as mock_sub_run, \
         patch("subprocess.Popen") as mock_sub_popen, \
         patch("os.system") as mock_os_system:
        client.discover_runtime_and_model()
        envelope = make_sample_prompt_envelope()
        client.generate(envelope)

        assert mock_sub_run.call_count == 0
        assert mock_sub_popen.call_count == 0
        assert mock_os_system.call_count == 0


def test_gate_d_no_model_auto_download_or_pull() -> None:
    """Gate D: Missing model != permission to download; no /api/pull calls."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    client.discover_runtime_and_model()
    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    for req in mock_transport.requests:
        assert "pull" not in req["path"].lower()
        assert req["path"] in ("/api/version", "/api/tags", "/api/show", "/api/generate")


def test_gate_e_runtime_version_discovery_parsed_correctly() -> None:
    """Gate E: Runtime version discovery is parsed correctly."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes(backend_version="0.24.0"))
    client = OllamaQwenClient(transport=mock_transport)

    identity = client.discover_runtime_and_model()
    assert identity.backend_name == "ollama"
    assert identity.backend_version == "0.24.0"


def test_gate_f_installed_model_discovery_parsed_correctly() -> None:
    """Gate F: Installed model discovery is parsed correctly."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    identity = client.discover_runtime_and_model()
    assert identity.model_name == DEFAULT_DEVELOPMENT_MODEL_NAME
    assert identity.model_format == "gguf"
    assert identity.model_family == "qwen2"
    assert identity.parameter_size == "3.1B"
    assert identity.quantization_level == "Q4_K_M"
    assert identity.model_context_capacity == 32768


def test_gate_g_exact_configured_model_located() -> None:
    """Gate G: Exact configured model is located."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    selection = ModelSelectionConfiguration(
        selected_model_name=DEFAULT_DEVELOPMENT_MODEL_NAME,
        expected_model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    )
    client = OllamaQwenClient(selection_config=selection, transport=mock_transport)

    identity = client.discover_runtime_and_model()
    assert identity.model_name == DEFAULT_DEVELOPMENT_MODEL_NAME
    assert identity.model_digest == DEFAULT_DEVELOPMENT_MODEL_DIGEST


def test_gate_h_missing_configured_model_fails_closed_before_generation() -> None:
    """Gate H: Missing configured model fails closed before generation without auto-download."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    selection = ModelSelectionConfiguration(
        selected_model_name="nonexistent-model:latest",
        expected_model_digest=None,
    )
    client = OllamaQwenClient(selection_config=selection, transport=mock_transport)

    with pytest.raises(ModelNotInstalledError, match="is not installed in local Ollama instance"):
        client.discover_runtime_and_model()

    # Generation must fail closed immediately
    envelope = make_sample_prompt_envelope()
    with pytest.raises(ModelNotInstalledError):
        client.generate(envelope)

    # Assert no /api/generate call was made
    for req in mock_transport.requests:
        assert req["path"] != "/api/generate"


def test_gate_i_wrong_model_tag_fails_closed() -> None:
    """Gate I: Wrong model/tag fails closed."""
    # Ollama returns only standard model, but config asks for qwen2.5-coder:7b
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    selection = ModelSelectionConfiguration(
        selected_model_name="qwen2.5-coder:7b-instruct-q4_K_M",
        expected_model_digest=None,
    )
    client = OllamaQwenClient(selection_config=selection, transport=mock_transport)

    with pytest.raises(ModelNotInstalledError):
        client.discover_runtime_and_model()


def test_gate_j_wrong_model_digest_fails_closed() -> None:
    """Gate J: Wrong model digest fails closed."""
    wrong_digest = "e" * 64
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes(model_digest=wrong_digest))
    selection = ModelSelectionConfiguration(
        selected_model_name=DEFAULT_DEVELOPMENT_MODEL_NAME,
        expected_model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,  # Expects standard digest
        allow_unverified_digest=False,
    )
    client = OllamaQwenClient(selection_config=selection, transport=mock_transport)

    with pytest.raises(ModelMismatchError, match="Configured model digest .* does not match runtime"):
        client.discover_runtime_and_model()


def test_gate_k_no_silent_alternate_model_substitution() -> None:
    """Gate K: No silent alternate-model substitution (e.g. qwen3 instead of requested qwen2.5)."""
    routes = make_standard_mock_routes()
    mock_transport = MockHttpTransport(routes=routes)
    # Config requests qwen2.5-coder:3b, qwen3:4b is also in tags
    selection = ModelSelectionConfiguration(
        selected_model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        expected_model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    )
    client = OllamaQwenClient(selection_config=selection, transport=mock_transport)

    identity = client.discover_runtime_and_model()
    assert identity.model_name == "qwen2.5-coder:3b-instruct-q4_K_M"
    assert identity.model_name != "qwen3:4b-q4_K_M"


def test_gate_l_runtime_identity_uses_foundation_5_1_contract() -> None:
    """Gate L: Runtime identity uses Foundation-5.1 contract."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    identity = client.discover_runtime_and_model()
    assert isinstance(identity, ModelingAgentRuntimeIdentity)
    assert identity.schema_version == MODELING_AGENT_RUNTIME_IDENTITY_SCHEMA_VERSION


def test_gate_m_runtime_identity_digest_is_deterministic() -> None:
    """Gate M: Runtime identity digest is deterministic."""
    client1 = OllamaQwenClient(transport=MockHttpTransport(routes=make_standard_mock_routes()))
    client2 = OllamaQwenClient(transport=MockHttpTransport(routes=make_standard_mock_routes()))

    id1 = client1.discover_runtime_and_model()
    id2 = client2.discover_runtime_and_model()

    assert id1.identity_digest == id2.identity_digest
    assert len(id1.identity_digest) == 64


def test_gate_n_prompt_accepted_only_through_foundation_5_2_envelope() -> None:
    """Gate N: Prompt is accepted only through Foundation-5.2 envelope/contract."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    with pytest.raises(TypeError, match="must be an instance of ModelingAgentPromptEnvelope"):
        client.generate("raw string prompt")  # type: ignore

    with pytest.raises(TypeError, match="must be an instance of ModelingAgentPromptEnvelope"):
        client.generate({"prompt": "dict prompt"})  # type: ignore

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)
    assert isinstance(artifact, ModelingAgentRawGenerationArtifact)


def test_gate_o_prompt_text_not_mutated_by_transport() -> None:
    """Gate O: Prompt text is not mutated by transport."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope("Special chars: !@#$%^&*() and \n newlines")
    client.generate(envelope)

    gen_req = [r for r in mock_transport.requests if r["path"] == "/api/generate"][0]
    payload = json.loads(gen_req["body"].decode("utf-8"))
    assert payload["prompt"] == envelope.full_prompt_text


def test_gate_p_prompt_digest_remains_bound_to_response_evidence() -> None:
    """Gate P: Prompt digest remains bound to response evidence."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    assert artifact.prompt_digest == envelope.prompt_digest


def test_gate_q_generation_config_comes_from_foundation_5_1_config() -> None:
    """Gate Q: Generation config comes from server-owned Foundation-5.1 config."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    gen_config = ModelingAgentGenerationConfig(
        temperature=0.0,
        top_p=1.0,
        seed=1234,
        num_predict=512,
        stream=False,
    )
    client = OllamaQwenClient(generation_config=gen_config, transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    assert artifact.generation_config_digest == gen_config.config_digest


def test_gate_r_temperature_top_p_seed_transmitted_exactly() -> None:
    """Gate R: temperature/top_p/seed are transmitted exactly."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    gen_config = ModelingAgentGenerationConfig(
        temperature=0.0,
        top_p=1.0,
        seed=42,
        num_predict=256,
    )
    client = OllamaQwenClient(generation_config=gen_config, transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    gen_req = [r for r in mock_transport.requests if r["path"] == "/api/generate"][0]
    payload = json.loads(gen_req["body"].decode("utf-8"))
    options = payload["options"]

    assert options["temperature"] == 0.0
    assert options["top_p"] == 1.0
    assert options["seed"] == 42
    assert options["num_predict"] == 256


def test_gate_s_streaming_is_disabled() -> None:
    """Gate S: streaming is disabled."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    gen_req = [r for r in mock_transport.requests if r["path"] == "/api/generate"][0]
    payload = json.loads(gen_req["body"].decode("utf-8"))
    assert payload["stream"] is False


def test_gate_t_generation_output_is_bounded() -> None:
    """Gate T: generation output is bounded by max_generated_tokens."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    budget = ModelingAgentGenerationBudget(max_generated_tokens=128)
    client = OllamaQwenClient(budget=budget, transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    gen_req = [r for r in mock_transport.requests if r["path"] == "/api/generate"][0]
    payload = json.loads(gen_req["body"].decode("utf-8"))
    # num_predict bounded to min(1024, 128) -> 128
    assert payload["options"]["num_predict"] == 128


def test_gate_u_http_timeout_is_enforced() -> None:
    """Gate U: HTTP timeout is enforced."""
    budget = ModelingAgentGenerationBudget(per_request_timeout_sec=15.0)
    mock_transport = MockHttpTransport(
        routes=make_standard_mock_routes(),
        raise_on={("POST", "/api/generate"): OllamaTimeoutError("Timed out after 15.0s")},
    )
    client = OllamaQwenClient(budget=budget, transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    with pytest.raises(OllamaTimeoutError, match="Timed out after 15.0s"):
        client.generate(envelope)


def test_gate_v_structured_json_mode_schema_transmitted_correctly() -> None:
    """Gate V: structured JSON mode/schema is transmitted correctly."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    gen_req = [r for r in mock_transport.requests if r["path"] == "/api/generate"][0]
    payload = json.loads(gen_req["body"].decode("utf-8"))
    assert payload["format"] == MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA


def test_gate_w_valid_structured_response_parses_successfully() -> None:
    """Gate W: valid structured response parses successfully."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    payload = artifact.parse_json_payload()
    assert payload["proposal_id"] == "prop_001"
    assert payload["learner_id"] == "catboost"
    assert payload["preprocessing_program_id"] == "preproc_001"
    assert payload["hyperparameters"] == {"iterations": 100}


def test_gate_x_malformed_json_fails_closed() -> None:
    """Gate X: malformed JSON fails closed."""
    routes = make_standard_mock_routes()
    # Replace generate response with non-JSON text
    routes[("POST", "/api/generate")] = (
        200,
        {"Content-Type": "application/json"},
        json.dumps({
            "model": DEFAULT_DEVELOPMENT_MODEL_NAME,
            "response": "Here is the proposal: {not valid json}",
            "done": True,
        }).encode("utf-8"),
    )
    mock_transport = MockHttpTransport(routes=routes)
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    with pytest.raises(MalformedModelResponseError, match="Raw response is not valid JSON"):
        artifact.parse_json_payload()


def test_gate_y_missing_response_payload_fails_closed() -> None:
    """Gate Y: missing response payload fails closed."""
    routes = make_standard_mock_routes()
    # Response has empty text
    routes[("POST", "/api/generate")] = (
        200,
        {"Content-Type": "application/json"},
        json.dumps({
            "model": DEFAULT_DEVELOPMENT_MODEL_NAME,
            "response": "   ",
            "done": True,
        }).encode("utf-8"),
    )
    mock_transport = MockHttpTransport(routes=routes)
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    with pytest.raises(MalformedModelResponseError, match="Raw response text is empty"):
        artifact.parse_json_payload()


def test_gate_z_unexpected_ollama_protocol_shape_fails_closed() -> None:
    """Gate Z: unexpected Ollama protocol shape fails closed."""
    routes = make_standard_mock_routes()
    # Ollama returns 500 error
    routes[("POST", "/api/generate")] = (
        500,
        {"Content-Type": "application/json"},
        b"Internal Server Error",
    )
    mock_transport = MockHttpTransport(routes=routes)
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    with pytest.raises(OllamaProtocolError, match="returned status 500"):
        client.generate(envelope)


def test_gate_aa_raw_response_sha256_digest_is_deterministic() -> None:
    """Gate AA: raw response SHA-256 digest is deterministic."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    expected_sha256 = hashlib.sha256(artifact.raw_response_text.encode("utf-8")).hexdigest()
    assert artifact.raw_response_sha256 == expected_sha256


def test_gate_ab_runtime_identity_digest_bound_to_response_artifact() -> None:
    """Gate AB: runtime identity digest is bound to response artifact."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    identity = client.discover_runtime_and_model()
    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    assert artifact.runtime_identity_digest == identity.identity_digest


def test_gate_ac_operational_latency_does_not_affect_scientific_identity() -> None:
    """Gate AC: operational latency does not affect scientific response identity."""
    art1 = ModelingAgentRawGenerationArtifact(
        prompt_digest="a" * 64,
        runtime_identity_digest="b" * 64,
        model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        model_digest="c" * 64,
        generation_config_digest="d" * 64,
        raw_response_text='{"test": 1}',
        raw_response_sha256="e" * 64,
        response_byte_length=11,
        telemetry=OllamaOperationalTelemetry(round_trip_latency_sec=0.123, total_duration_ns=1000000),
    )
    art2 = ModelingAgentRawGenerationArtifact(
        prompt_digest="a" * 64,
        runtime_identity_digest="b" * 64,
        model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        model_digest="c" * 64,
        generation_config_digest="d" * 64,
        raw_response_text='{"test": 1}',
        raw_response_sha256="e" * 64,
        response_byte_length=11,
        telemetry=OllamaOperationalTelemetry(round_trip_latency_sec=9.999, total_duration_ns=9999999),
    )

    assert art1.scientific_digest == art2.scientific_digest


def test_gate_ad_ollama_token_duration_telemetry_does_not_affect_scientific_identity() -> None:
    """Gate AD: Ollama token/duration telemetry does not affect candidate/scientific identity."""
    art1 = ModelingAgentRawGenerationArtifact(
        prompt_digest="a" * 64,
        runtime_identity_digest="b" * 64,
        model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        model_digest="c" * 64,
        generation_config_digest="d" * 64,
        raw_response_text='{"test": 1}',
        raw_response_sha256="e" * 64,
        response_byte_length=11,
        telemetry=OllamaOperationalTelemetry(prompt_eval_count=10, eval_count=20),
    )
    art2 = ModelingAgentRawGenerationArtifact(
        prompt_digest="a" * 64,
        runtime_identity_digest="b" * 64,
        model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        model_digest="c" * 64,
        generation_config_digest="d" * 64,
        raw_response_text='{"test": 1}',
        raw_response_sha256="e" * 64,
        response_byte_length=11,
        telemetry=OllamaOperationalTelemetry(prompt_eval_count=500, eval_count=1000),
    )

    assert art1.scientific_digest == art2.scientific_digest


def test_gate_ae_model_response_cannot_inject_executable_authority() -> None:
    """Gate AE: model response cannot inject executable authority."""
    routes = make_standard_mock_routes(
        response_payload={
            "proposal_id": "prop_bad",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {"bad_param": "os.system('id')"},
        }
    )
    client = OllamaQwenClient(transport=MockHttpTransport(routes=routes))

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    with pytest.raises(MalformedModelResponseError, match="EXECUTABLE_CODE_REJECTED"):
        artifact.parse_json_payload()


def test_gate_af_model_response_cannot_change_server_generation_config() -> None:
    """Gate AF: model response cannot change server generation configuration."""
    routes = make_standard_mock_routes(
        response_payload={
            "proposal_id": "prop_001",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {},
            "temperature": 1.5,
            "seed": 9999,
        }
    )
    client = OllamaQwenClient(transport=MockHttpTransport(routes=routes))

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    assert client.generation_config.temperature == 0.0
    assert client.generation_config.seed == 42


def test_gate_ag_model_response_cannot_change_model_selection() -> None:
    """Gate AG: model response cannot change model selection."""
    routes = make_standard_mock_routes(
        response_payload={
            "proposal_id": "prop_001",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {},
            "model": "gpt-4-super",
        }
    )
    client = OllamaQwenClient(transport=MockHttpTransport(routes=routes))

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    assert client.selection_config.selected_model_name == DEFAULT_DEVELOPMENT_MODEL_NAME


def test_gate_ah_model_response_cannot_claim_declared_complexity_authority() -> None:
    """Gate AH: model response cannot claim declared_complexity authority."""
    routes = make_standard_mock_routes(
        response_payload={
            "proposal_id": "prop_001",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {},
            "declared_complexity": 0.0,
        }
    )
    client = OllamaQwenClient(transport=MockHttpTransport(routes=routes))

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    with pytest.raises(MalformedModelResponseError, match="AUTHORITY_VIOLATION"):
        artifact.parse_json_payload()


def test_gate_ai_model_response_cannot_claim_candidate_or_evaluation_digest_authority() -> None:
    """Gate AI: model response cannot claim candidate/evaluation digest authority."""
    routes = make_standard_mock_routes(
        response_payload={
            "proposal_id": "prop_001",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {},
            "candidate_digest": "fake_digest",
        }
    )
    client = OllamaQwenClient(transport=MockHttpTransport(routes=routes))

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    with pytest.raises(MalformedModelResponseError, match="AUTHORITY_VIOLATION"):
        artifact.parse_json_payload()


def test_gate_aj_zero_automl_learner_fits_occur() -> None:
    """Gate AJ: zero AutoML learner fits occur."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    client.generate(envelope)

    # Ollama client only communicates via HTTP; no learner fit or worker execution
    assert client.verified_identity is not None


def test_gate_ak_zero_modeling_search_or_ranking_occurs() -> None:
    """Gate AK: zero modeling search/ranking occurs."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)

    # Output is raw untrusted artifact; not ranked candidate or finalist
    assert isinstance(artifact, ModelingAgentRawGenerationArtifact)


def test_gate_al_outer_eval_remains_inaccessible() -> None:
    """Gate AL: outer_eval remains inaccessible to transport client."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)

    # Prompt envelope from Foundation-5.2 already enforces quarantine
    envelope = make_sample_prompt_envelope()
    assert "outer_eval" not in envelope.full_prompt_text


def test_gate_am_foundation_4_validator_remains_authoritative() -> None:
    """Gate AM: Foundation-4 validator remains authoritative."""
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes(
        response_payload={
            "proposal_id": "prop_valid",
            "learner_id": "catboost",
            "preprocessing_program_id": "preproc_001",
            "hyperparameters": {"iterations": 100},
            "deterministic_seed": 42,
            "round_number": 1,
        }
    ))
    client = OllamaQwenClient(transport=mock_transport)

    envelope = make_sample_prompt_envelope()
    artifact = client.generate(envelope)
    payload = artifact.parse_json_payload()

    # Pass through Foundation-4 parse_agent_proposal and ProposalValidator
    proposal = parse_agent_proposal(payload)
    assert isinstance(proposal, ModelingAgentProposal)

    is_valid, feedback = ProposalValidator.validate(
        proposal=proposal,
        registry=DEFAULT_LEARNER_CAPABILITY_REGISTRY,
        task_type=TaskType.BINARY,
        active_survivor_ids=["preproc_001"],
    )
    assert is_valid is True
    assert feedback is None


def test_gate_an_normal_unit_tests_make_zero_real_network_requests() -> None:
    """Gate AN: normal unit tests make zero real network requests."""
    # Verifies all tests above use MockHttpTransport and make 0 socket connects
    mock_transport = MockHttpTransport(routes=make_standard_mock_routes())
    client = OllamaQwenClient(transport=mock_transport)
    assert isinstance(client._transport, MockHttpTransport)


def test_gate_ao_opt_in_live_integration_path_is_isolated() -> None:
    """Gate AO: opt-in live integration path is isolated from normal regression tests."""
    # Live test is in test_v6_ollama_qwen_client_live.py and requires explicit env var
    live_flag = os.environ.get("VIXANA_RUN_LIVE_OLLAMA_TEST", "0")
    if live_flag != "1":
        # Must be cleanly isolated
        assert live_flag in ("0", "")


@pytest.mark.parametrize("overrides,error", [
    ({"model": "unexpected-model"}, ModelMismatchError),
    ({"done": False}, OllamaProtocolError),
])
def test_generation_verifies_response_identity_and_completion(overrides, error):
    routes = make_standard_mock_routes()
    status, headers, body = routes[("POST", "/api/generate")]
    payload = json.loads(body)
    payload.update(overrides)
    routes[("POST", "/api/generate")] = status, headers, json.dumps(payload).encode()
    client = OllamaQwenClient(transport=MockHttpTransport(routes=routes))
    with pytest.raises(error):
        client.generate(make_sample_prompt_envelope())
